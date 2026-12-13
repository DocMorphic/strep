"""Replay the same generated five-second clip with and without mesh fitting in Godot."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

from prompt_rig_export import export_motion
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


def write_viewer(folder, heights, godot):
    """Assemble a local comparison project using the exact measured files."""
    preview = folder / 'preview'
    preview.mkdir()
    for stem in heights:
        version = stem.split('-')[-1]
        shutil.copyfile(folder / version / f'{stem}.glb', preview / f'{stem}.glb')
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


def check(kaykit, cesium, godot, dense):
    rigs = {
        'kaykit': (kaykit, read(ROOT / 'assets/characters/kaykit-skeleton-minion/rig-profile.json')),
        'cesium': (cesium, read(ROOT / 'assets/characters/cesium-man/rig-profile-v2.json')),
    }
    motion = generate(PLAN, 27)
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
            receipt = export_motion(source, profile, motion, output, ground=version == 'after')
            output.with_suffix('.json').write_text(json.dumps(receipt, indent=2), encoding='utf-8')
        run_engine(godot, project, '--editor', '--import')
        for name in rigs:
            stem = f'{name}-{version}'
            flags = ['--dense'] if dense else []
            if version == 'after':
                flags.append('--require-clear')
            run_engine(godot, project, '--script', f'res://{probe}', '--', f'{stem}.glb', *flags)
            suffix = '-960hz-floor.json' if dense else '-floor.json'
            data = read(project / (stem + suffix))
            if (data['sha256'] != sha256(project / f'{stem}.glb')
                    or data['whole']['samples'] != (4801 if dense else 601)):
                raise RuntimeError(f'Incomplete or mismatched Godot report for {stem}')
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
    write_viewer(folder, heights, godot)
    return results


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('kaykit', type=Path, help='Original KayKit Skeleton_Minion.glb')
    parser.add_argument('cesium', type=Path, help='Original CesiumMan.glb')
    parser.add_argument('--godot', default='godot', help='Godot executable on PATH or an absolute path')
    parser.add_argument('--dense', action='store_true', help='Sample at 960 Hz instead of 120 Hz')
    args = parser.parse_args()
    print(json.dumps(check(args.kaykit, args.cesium, args.godot, args.dense), indent=2))
