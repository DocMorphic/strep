"""Development comparison of recovery prompts and sample selection on uploaded rigs."""
import argparse
import json
from pathlib import Path
import tempfile
from time import perf_counter

import numpy as np

from benchmark_timed_run_roll import PARTS, SCREENS, score
from native_support_clock import NativeSupportSampler
from prompt_rig_export import export_motion
from retarget_rig import resolve_profile
from rig_asset import RigAsset
from segmented_motion import generate
from strep import ROOT, read, sha256


# Separate from the original 0–9 development seeds and reserved release trials.
GROUPS = range(1000, 1060, 3)
EXPLICIT = PARTS[:2] + [dict(prompt='Rise from the floor to stand upright and stay standing.', seconds=1.5)]


def standing_cost(clip):
    """Prefer a vertical, settled finish in source space, before seeing either rig."""
    joints = clip['joint_positions']
    head = joints[:, clip['joint_names'].index('head')]
    root = clip['root_positions']
    axis = head[-20:] - root[-20:]
    upright = axis[:, 1] / np.maximum(np.linalg.norm(axis, axis=1), 1e-8)
    speed = np.linalg.norm(np.diff(root[-6:], axis=0), axis=1) * clip['fps']
    # Normalise the speed penalty by 1 m/s, capping its contribution at 0.1.
    return float(1 - upright.mean() + 0.1 * np.minimum(speed, 1).mean())


def evaluate(character, profile, clip, output, ground, *, plant_feet=False):
    receipt = export_motion(character, profile, clip, output, ground=ground, plant_feet=plant_feet)
    rig = RigAsset.load(output)
    mapping, _ = resolve_profile(rig, profile)
    sampler = NativeSupportSampler(rig.document, rig.binary, receipt['animation_index'])
    if receipt['fps'] != 20 or receipt['frames'] != 100:
        raise ValueError('Expected 100 frames at 20 fps')
    world = np.stack([sampler.sample(float(t)) for t in sampler.channels[0][2][:100]])
    pos = {k: world[:, mapping[k], :3, 3] for k in ('Hips', 'Head', 'LeftFoot', 'RightFoot')}
    # Keep geometry independent of the action score to expose false positives.
    lowest = min(float(rig.vertices(pose)[:, 1].min()) for pose in world)
    result = dict(**score(pos), peak_floor_depth_m=max(0., -lowest), glb_sha256=sha256(output))
    if ground:
        result['floor'] = receipt['floor']
    return result


def summarize(groups, rig):
    first = [g['candidates'][0][rig] for g in groups]
    pool = [c[rig] for g in groups for c in g['candidates']]
    chosen = [g['candidates'][g['choice']][rig] for g in groups]
    explicit = [g['explicit'][rig] for g in groups]

    def metrics(rows):
        counts = {name: sum(row[name] for row in rows) for name in (*SCREENS, 'all_three')}
        return dict(n=len(rows), **counts, within_1cm=sum(row['peak_floor_depth_m'] <= .01 for row in rows),
                    median_peak_depth_m=float(np.median([row['peak_floor_depth_m'] for row in rows])))

    return dict(first=metrics(first), pooled=metrics(pool), chosen=metrics(chosen), explicit=metrics(explicit),
                chosen_gains=sum(b['all_three'] and not a['all_three'] for a, b in zip(first, chosen)),
                chosen_losses=sum(a['all_three'] and not b['all_three'] for a, b in zip(first, chosen)),
                groups_with_success=sum(any(c[rig]['all_three'] for c in g['candidates']) for g in groups))


def benchmark(kaykit, cesium, *, ground=False, plant_feet=False, paired=False):
    rigs = {'kaykit': (kaykit, read(ROOT / 'assets/characters/kaykit-skeleton-minion/rig-profile.json')),
            'cesium': (cesium, read(ROOT / 'assets/characters/cesium-man/rig-profile-v2.json'))}
    for path, profile in rigs.values():
        if sha256(path) != profile['character_sha256']:
            raise ValueError(f'Unexpected character file {path.name}')
    report = dict(segments=PARTS, explicit=EXPLICIT, screens=SCREENS, groups=[],
                  characters={key: profile['character_sha256'] for key, (_, profile) in rigs.items()})
    if plant_feet:
        report['plant_feet'] = True

    def candidate(parts, seed, folder):
        start = perf_counter()
        clip = generate(parts, seed)
        generator = {key: clip[key] for key in ('backend', 'runtime_revision', 'model_sha256', 'binary_sha256')}
        if generator != report.setdefault('generator', generator):
            raise ValueError('Generator changed during comparison')
        row = dict(seed=seed, cost=standing_cost(clip), inference_s=perf_counter() - start)
        for key, (character, profile) in rigs.items():
            output = folder / f'{key}.glb'
            row[key] = evaluate(character, profile, clip, output, ground or plant_feet, plant_feet=plant_feet)
            output.unlink()
        return row

    work = ROOT / 'reports'
    work.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=work) as folder:
        for start in GROUPS:
            candidates = [candidate(PARTS, seed, Path(folder)) for seed in range(start, start + 3)]
            choice = min(range(3), key=lambda i: candidates[i]['cost'])
            report['groups'].append(dict(candidates=candidates, choice=choice,
                                         explicit=candidate(EXPLICIT, start, Path(folder))))
            if paired:
                report['groups'][-1]['additional_endings'] = [
                    candidate(EXPLICIT, seed, Path(folder)) for seed in (start + 1, start + 2)]
    report['summary'] = {key: summarize(report['groups'], key) for key in rigs}
    if paired:
        pairs = [(old, new) for group in report['groups'] for old, new in zip(
            group['candidates'], [group['explicit'], *group['additional_endings']], strict=True)]
        for key in rigs:
            results = [(old[key]['all_three'], new[key]['all_three']) for old, new in pairs]
            report['summary'][key]['paired'] = dict(
                seeds=len(pairs), original=sum(a for a, _ in results), explicit=sum(b for _, b in results),
                gains=results.count((False, True)), losses=results.count((True, False)))
    report['median_generation_s'] = {
        'first': float(np.median([g['candidates'][0]['inference_s'] for g in report['groups']])),
        'explicit': float(np.median([g['explicit']['inference_s'] for g in report['groups']])),
        'three': float(np.median([sum(c['inference_s'] for c in g['candidates']) for g in report['groups']]))}
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('kaykit', type=Path)
    parser.add_argument('cesium', type=Path)
    parser.add_argument('--ground', action='store_true', help='Apply Studio mesh floor fitting to the original study')
    parser.add_argument('--contacts', action='store_true', help='Apply floor fitting with foot contacts')
    parser.add_argument('--paired', action='store_true', help='Compare both endings for every candidate seed')
    args = parser.parse_args()
    print(json.dumps(benchmark(args.kaykit, args.cesium, ground=args.ground,
                               plant_feet=args.contacts, paired=args.paired), indent=2, allow_nan=False))
