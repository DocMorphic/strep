"""Replay the same generated five-second clip with and without mesh fitting in Godot."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

from prompt_rig_export import export_motion
from prompt_foot_contact import source_contacts
from segmented_motion import generate
from strep import ROOT, read, sha256


PLAN = [
    dict(prompt='Run forward.', seconds=2.),
    dict(prompt='Do a forward roll.', seconds=1.5),
    dict(prompt='Get back up and stand.', seconds=1.5),
]


def run_engine(godot, project, *args):
    # Godot can report an import or script error and still exit successfully.
    result = subprocess.run([godot, '--headless', *args], cwd=project, capture_output=True,
                            encoding='utf-8', errors='replace', timeout=300)
    if result.returncode or 'ERROR:' in result.stderr or 'ERROR:' in result.stdout:
        raise RuntimeError(f'Godot failed in {project}\n{result.stdout}\n{result.stderr}')


def preserve_keys(glb):
    """Apply the same import settings as Studio's Godot ZIP before the first import."""
    shutil.copyfile(ROOT / 'scripts/godot_prompt_animation.cfg', glb.with_suffix('.glb.import'))


def write_viewer(folder, heights, godot, keep_keys):
    """Assemble a local comparison project using the exact measured files."""
    preview = folder / 'preview'
    preview.mkdir()
    for stem in heights:
        version = stem.split('-')[-1]
        glb = preview / f'{stem}.glb'
        shutil.copyfile(folder / version / glb.name, glb)
        if keep_keys:
            preserve_keys(glb)
    shutil.copyfile(ROOT / 'scripts/godot_prompt_floor_preview.gd', preview / 'main.gd')
    (preview / 'heights.json').write_text(json.dumps(heights, allow_nan=False), encoding='utf-8')
    (preview / 'project.godot').write_text('''config_version=5
[application]
config/name="Strep • Floor comparison"
run/main_scene="res://main.tscn"
config/features=PackedStringArray("4.7", "GL Compatibility")
[display]
window/size/viewport_width=1200
window/size/viewport_height=792
window/size/window_width_override=1080
window/size/window_height_override=713
window/stretch/mode="canvas_items"
window/stretch/aspect="keep"
[rendering]
renderer/rendering_method="gl_compatibility"
environment/defaults/default_clear_color=Color(0.055, 0.145, 0.17, 1)
''', encoding='utf-8')
    (preview / 'main.tscn').write_text('''[gd_scene load_steps=2 format=3]

[ext_resource path="res://main.gd" type="Script" id="1"]

[node name="Comparison" type="Control"]
layout_mode = 3
anchors_preset = 15
anchor_right = 1.0
anchor_bottom = 1.0
grow_horizontal = 2
grow_vertical = 2
script = ExtResource("1")
''', encoding='utf-8')
    run_engine(godot, preview, '--editor', '--import')
    run_engine(godot, preview, '--quit-after', '3')
    print(f"Compare in Godot by opening {preview / 'project.godot'} and pressing F5.")


def run_contact_stats(data, labels):
    """Measure both versions on the same source intervals, including missed contacts."""
    hz = data['hz']
    ratio = hz // 20
    traces = data['foot_samples']
    schedule = [None] * (2 * hz)
    samples = []
    for side, mask in labels.items():
        for key, planted in enumerate(mask[:40]):
            if not planted:
                continue
            for step in range(key * ratio, (key + 1) * ratio):
                gap = traces[side]['minimum_y_m'][step]
                speed = traces[side]['distance_m'][step] * hz
                samples.append((gap, speed))
                # The viewer shows one foot. Include both feet in aggregate stats.
                if schedule[step] is None:
                    schedule[step] = dict(side=side, gap=gap, speed=speed)
    if not samples:
        raise ValueError('No support detected in the source run')
    return dict(samples=len(samples), mean_slide_m_s=sum(v for _, v in samples) / len(samples),
                mean_gap_m=sum(y for y, _ in samples) / len(samples),
                above_3cm=sum(y > .03 for y, _ in samples)), schedule


def check(kaykit, cesium, godot, dense, feet=False, keep_keys=False):
    if kaykit is None and cesium is None:
        from prompt_mannequins import comparison_rigs
        rigs = comparison_rigs()
        feet = keep_keys = True
    else:
        rigs = {
            'kaykit': (kaykit, read(ROOT / 'assets/characters/kaykit-skeleton-minion/rig-profile.json')),
            'cesium': (cesium, read(ROOT / 'assets/characters/cesium-man/rig-profile-v2.json')),
        }
    motion = generate(PLAN, 27)
    labels = source_contacts(motion)
    reports = ROOT / 'reports'
    reports.mkdir(exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix='prompt-floor-', dir=reports))
    print(f'Godot floor test in {folder}', flush=True)
    probe = 'godot_prompt_floor_probe.gd'
    results, heights = {}, {}
    for version in ('before', 'after'):
        project = folder / version
        project.mkdir()
        (project / 'project.godot').write_text(
            'config_version=5\n[application]\nconfig/name="Strep floor check"\n'
            '[rendering]\nrenderer/rendering_method="gl_compatibility"\n', encoding='utf-8')
        shutil.copyfile(ROOT / 'scripts' / probe, project / probe)
        for name, (source, profile) in rigs.items():
            output = project / f'{name}-{version}.glb'
            receipt = export_motion(source, profile, motion, output, ground=feet or version == 'after',
                                    plant_feet=feet and version == 'after')
            if keep_keys:
                preserve_keys(output)
            output.with_suffix('.json').write_text(json.dumps(receipt, indent=2), encoding='utf-8')
        run_engine(godot, project, '--editor', '--import')
        for name in rigs:
            stem = f'{name}-{version}'
            flags = ['--dense'] if dense else []
            if feet:
                flags.append('--feet')
            if version == 'after':
                flags.append('--require-clear')
            run_engine(godot, project, '--script', f'res://{probe}', '--', f'{stem}.glb', *flags)
            suffix = ('-960hz' if dense else '') + ('-feet.json' if feet else '-floor.json')
            data = read(project / (stem + suffix))
            if (data['sha256'] != sha256(project / f'{stem}.glb')
                    or data['whole']['samples'] != (4801 if dense else 601)):
                raise RuntimeError(f'Incomplete or mismatched Godot report for {stem}')
            if keep_keys and data['hip_position_keys'] != 101:
                raise RuntimeError(f'Godot changed the hip key count for {stem}')
            heights[stem] = dict(sha256=data['sha256'], hz=data['hz'], minimum_y_m=data['minimum_y_by_sample_m'])
            if version == 'after':
                run, roll, rise = data['inverted_samples_by_part']
                if run or not roll or rise or data['recovery_rise_m'] < .12:
                    raise RuntimeError(f'Expected an inversion during the roll and a return to standing for {name}')
                if abs(data['run_travel_m'] - results[name]['before']['run_travel_m']) > .001:
                    raise RuntimeError(f'Changed horizontal run distance for {name}')
            results.setdefault(name, {})[version] = {
                'run_travel_m': data['run_travel_m'], 'minimum_y_m': data['whole']['minimum_y_m'],
                'below_floor_samples': data['whole']['below_floor_samples'],
                'maximum_gap_m': data['whole']['maximum_y_m'],
            }
            if feet:
                stats, schedule = run_contact_stats(data, labels)
                if version == 'after':
                    previous = results[name]['before']['run_contact']
                    if (stats['mean_slide_m_s'] >= previous['mean_slide_m_s']
                            or stats['above_3cm'] > previous['above_3cm']):
                        raise RuntimeError(f'Foot fit failed to reduce slip without losing contact for {name}')
                results[name][version]['run_contact'] = stats
                heights[stem]['run_contact'] = schedule
    write_viewer(folder, heights, godot, keep_keys)
    return results


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('kaykit', nargs='?', type=Path, help='Original KayKit Skeleton_Minion.glb')
    parser.add_argument('cesium', nargs='?', type=Path, help='Original CesiumMan.glb')
    parser.add_argument('--godot', default='godot', help='Godot executable on PATH or an absolute path')
    parser.add_argument('--dense', action='store_true', help='Sample at 960 Hz instead of 120 Hz')
    parser.add_argument('--feet', action='store_true', help='Compare the floor fit against foot contact fitting')
    parser.add_argument('--keep-keys', action='store_true', help="Use Studio's Godot ZIP import settings")
    args = parser.parse_args()
    if (args.kaykit is None) != (args.cesium is None):
        parser.error('Supply both character files or omit both to use the gray mannequins.')
    print(json.dumps(check(args.kaykit, args.cesium, args.godot, args.dense, args.feet, args.keep_keys), indent=2))
