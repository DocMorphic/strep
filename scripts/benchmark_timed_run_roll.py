"""Compare timed and single-prompt runs on the original KayKit Skeleton Minion, seeds 0–9."""
import argparse
import json
from pathlib import Path
import tempfile

import numpy as np

from check_timed_run_roll import sample_positions
from prompt_rig_export import export_motion
import segmented_motion
import sprong_motion
from strep import ROOT, read, sha256


PARTS = [
    dict(prompt='run forward', seconds=2.0),
    dict(prompt='roll forward', seconds=1.5),
    dict(prompt='get back up', seconds=1.5),
]
SINGLE_PROMPT = 'Run forward, roll, then get back up.'
SCREENS = {
    'run': 'Frames 0–39: at least 1 m net forward (+Z) travel, torso stays under 90°, '
           'at least three changes in the leading foot along the net horizontal travel axis. '
           'Ignore foot separations below 0.05 m.',
    'roll': 'Frames 40–69: head below pelvis on at least three frames.',
    'recovery': 'Frame 99 pelvis at least 0.12 m higher than frame 70, head at or above '
                'pelvis on frames 78–99, final head-to-pelvis line within 25° of vertical.',
}


def score(pos):
    hips = pos['Hips']
    torso = pos['Head'] - hips
    tilt = np.degrees(np.arccos(np.clip(torso[:, 1] / np.linalg.norm(torso, axis=1), -1, 1)))
    travel = (hips[39] - hips[0])[[0, 2]]
    feet = (pos['LeftFoot'][:40] - pos['RightFoot'][:40])[:, [0, 2]]
    separation = feet @ (travel / max(1e-10, np.linalg.norm(travel)))
    lead = np.sign(separation[np.abs(separation) >= .05])
    changes = int(np.count_nonzero(np.diff(lead)))
    roll_inverted = int(np.count_nonzero(torso[40:70, 1] < 0))
    recovery_inverted = int(np.count_nonzero(torso[78:, 1] < 0))
    rise = hips[-1, 1] - hips[70, 1]
    run_ok = bool(travel[1] >= 1.0 and tilt[:40].max() < 90 and changes >= 3)
    roll_ok = roll_inverted >= 3
    recovery_ok = bool(rise >= .12 and not recovery_inverted and tilt[-1] <= 25)
    return dict(root_forward_m=round(float(travel[1]), 4), foot_lead_changes=changes,
                roll_inverted_frames=roll_inverted, recovery_late_inverted_frames=recovery_inverted,
                final_torso_tilt_deg=round(float(tilt[-1]), 2), recovery_rise_m=round(float(rise), 4),
                run=run_ok, roll=roll_ok, recovery=recovery_ok, all_three=run_ok and roll_ok and recovery_ok)


def benchmark(character):
    profile = read(ROOT / 'assets/characters/kaykit-skeleton-minion/rig-profile.json')
    if sha256(character) != profile['character_sha256']:
        raise ValueError('This benchmark requires the original KayKit Skeleton_Minion.glb.')
    report = dict(character_sha256=profile['character_sha256'], seeds=list(range(10)),
                  single_prompt=SINGLE_PROMPT, seconds=5, fps=20, segments=PARTS, screens=SCREENS)
    results = {'single_prompt': [], 'timed': []}
    work = ROOT / 'reports'
    work.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=work) as temp:
        for seed in report['seeds']:
            for mode, rows in results.items():
                if mode == 'timed':
                    motion = segmented_motion.generate(PARTS, seed)
                else:
                    motion = sprong_motion.generate(SINGLE_PROMPT, report['seconds'], seed)
                if len(motion['root_positions']) != 100 or motion['fps'] != report['fps']:
                    raise ValueError('The benchmark requires exactly 100 frames at 20 fps.')
                generator = {key: motion[key] for key in
                             ('backend', 'runtime_revision', 'model_sha256', 'binary_sha256')}
                if generator != report.setdefault('generator', generator):
                    raise ValueError('The generator changed during the paired benchmark.')
                output = Path(temp) / 'character.glb'
                # Preserve the original timing-only benchmark before floor fitting.
                receipt = export_motion(character, profile, motion, output, ground=False)
                positions = sample_positions(output, profile, 100, report['fps'], receipt['animation_index'])
                rows.append(dict(seed=seed, glb_sha256=sha256(output), **score(positions)))
                output.unlink()
    report['results'] = results
    report['totals'] = {mode: {key: sum(row[key] for row in rows) for key in (*SCREENS, 'all_three')}
                        for mode, rows in results.items()}
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('character', type=Path, help='Path to KayKit Skeletons 1.0 Skeleton_Minion.glb')
    args = parser.parse_args()
    print(json.dumps(benchmark(args.character), indent=2))
