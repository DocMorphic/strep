"""Measure the run, roll and recovery on the exported character's native bones."""
import argparse
import json

import numpy as np

from native_support_clock import NativeSupportSampler
from retarget_rig import resolve_profile
from rig_asset import RigAsset
from strep import read, sha256


def sample_positions(path, profile, frames, fps, index):
    """Decode four mapped bones from the selected exported GLB at the frame clock."""
    rig = RigAsset.load(path)
    mapping, _ = resolve_profile(rig, profile)
    sampler = NativeSupportSampler(rig.document, rig.binary, index)
    times = np.arange(frames, dtype=np.float32) / fps
    if sampler.channels[0][2][-1] < times[-1]:
        raise ValueError('The comparison clip ends before the scheduled recovery')
    world = np.stack([sampler.sample(float(t)) for t in times])
    return {k: world[:, mapping[k], :3, 3] for k in ('Hips', 'Head', 'LeftFoot', 'RightFoot')}


def measure(path, profile, spans, fps, index):
    frames = spans[-1][1]
    pos = sample_positions(path, profile, frames, fps, index)
    hips = pos['Hips']
    torso = pos['Head'] - hips
    tilt = np.degrees(np.arccos(np.clip(torso[:, 1] / np.linalg.norm(torso, axis=1), -1, 1)))
    (start, roll), (_, rise), _ = spans
    # Assign frame 40 to the roll while counting the preceding 39→40 travel
    # interval towards the run. The signed foot test ignores tiny oscillations.
    run = hips[start:roll+1, [0, 2]]
    travel = run[-1] - run[0]
    distance = np.linalg.norm(travel)
    direction = travel / max(distance, 1e-12)
    lead = (pos['LeftFoot'][start:roll] - pos['RightFoot'][start:roll])[:, [0, 2]] @ direction
    lead = np.sign(lead[np.abs(lead) > .02])
    midpoint = len(run) // 2
    displacement = (run - run[0]) @ direction
    inverted = np.flatnonzero(tilt > 90)
    return dict(
        sha256=sha256(path), animation_index=index, frames=frames, fps=fps,
        run_net_travel_m=round(float(distance), 3),
        run_half_travel_m=np.round([displacement[midpoint], displacement[-1]-displacement[midpoint]], 3).tolist(),
        run_foot_lead_changes=int(np.count_nonzero(np.diff(lead))),
        run_max_torso_tilt_deg=round(float(max(tilt[start:roll])), 1),
        first_inversion_s=None if not len(inverted) else float(inverted[0]/fps),
        inverted_frames_by_part=[int(np.count_nonzero(tilt[a:b] > 90)) for a, b in spans],
        recovery_pelvis_rise_from_start_m=round(float(hips[-1, 1] - hips[rise, 1]), 3),
        recovery_pelvis_rise_from_lowest_m=round(float(hips[-1, 1] - min(hips[rise:, 1])), 3),
        final_torso_tilt_deg=round(float(tilt[-1]), 1))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('animated_glb')
    parser.add_argument('rig_profile')
    parser.add_argument('--baseline', help='Single-prompt export of the same original rig and duration')
    args = parser.parse_args()
    rig = RigAsset.load(args.animated_glb)
    index = len(rig.document['animations']) - 1
    timeline = rig.document['animations'][index]['extras']['strep_timeline']
    spans = [(s['start_frame'], s['end_frame']) for s in timeline['segments']]
    if len(spans) != 3 or spans[0][0] != 0 or spans[-1][1] != timeline['frames']:
        raise ValueError('Expected three parts in the order run, roll, recover')
    profile = read(args.rig_profile)
    result = dict(segments=timeline['segments'], timed=measure(args.animated_glb, profile, spans, timeline['fps'], index))
    if args.baseline:
        base = RigAsset.load(args.baseline)
        if base.document['skins'] != rig.document['skins'] or base.document['animations'][:index] != rig.document['animations'][:index]:
            raise ValueError('Baseline must use the same rig and original animation library')
        result['single_prompt'] = measure(args.baseline, profile, spans, timeline['fps'], index)
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
