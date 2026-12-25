"""Measure the last animation on Quaternius mannequins (2 s run, 1.5 s roll, 1.5 s rise).

Resample the exported GLB at 120 Hz irrespective of the generation rate. Coordinates
are metres, +Y up, +Z forward. Phases use half-open intervals. Skin speeds
require the same vertex near the floor at both ends of a sample. Foot speeds
pool both feet. Near-floor skin is a proxy for contact.
"""
import argparse
import json
from pathlib import Path

import numpy as np

from native_support_clock import NativeSupportSampler
from rig_asset import RigAsset
from strep import sha256

HZ = 120
NEAR_M = .03
RUN_END, ROLL_END = 2 * HZ, 7 * HZ // 2
RUN, ROLL, RISE = slice(0, RUN_END), slice(RUN_END, ROLL_END), slice(ROLL_END, 5 * HZ)


def skin_owner(rig):
    """Dominant joint per vertex in RigAsset.vertices order."""
    owners = []
    for primitive in rig.primitives:
        if primitive['joints'] is None:
            owners.append(np.full(len(primitive['positions']), primitive['node']))
        else:
            top = primitive['weights'].argmax(axis=1)
            owners.append(np.asarray(rig.joints)[primitive['joints'][np.arange(len(top)), top]])
    return np.concatenate(owners)


def contact_speeds(points):
    # Track one material point through each interval so rolling from heel to toe
    # doesn't register as a sudden slide between two different vertices.
    highest = np.maximum(points[:-1, :, 1], points[1:, :, 1])
    i, j = np.arange(len(highest)), highest.argmin(axis=1)
    delta = points[i + 1, j] - points[i, j]
    speed = np.linalg.norm(delta[:, [0, 2]], axis=1) * HZ
    return np.where(highest[i, j] <= NEAR_M, speed, np.nan)


def hand_metrics(points, wrist):
    speeds = contact_speeds(points)[ROLL]
    near = np.isfinite(speeds)
    delta = np.diff(wrist[:, [0, 2]], axis=0)[ROLL]
    return dict(
        tracked_s=float(near.sum() / HZ),
        speed_mean_mps=float(speeds[near].mean()) if near.any() else None,
        speed_peak_mps=float(speeds[near].max()) if near.any() else None,
        wrist_travel_xz_m=float(np.linalg.norm(delta[near], axis=1).sum()) if near.any() else None,
    )


def floor_metrics(speeds, gap, phase):
    speeds = speeds[phase]
    near = np.isfinite(speeds)
    return dict(
        feet_near_floor_s=(near.sum(axis=0) / HZ).tolist(),
        foot_speed_mean_mps=float(speeds[near].mean()) if near.any() else None,
        foot_speed_p95_mps=float(np.percentile(speeds[near], 95)) if near.any() else None,
        airborne_s=float((gap[phase] > NEAR_M).sum() / HZ),
        peak_gap_m=float(gap[phase].max()),
    )


def momentum_metrics(world, ids, gap, direction):
    """Estimate flight acceleration and backward motion from segment mass fractions."""
    from motion_momentum import _mass_center

    joints = {'Hips': ids['pelvis'], 'Neck1': ids['neck_01'], 'Head': ids['Head']}
    for side, suffix in [('Left', '_l'), ('Right', '_r')]:
        for role, bone in [('Leg', 'thigh'), ('Shin', 'calf'), ('Foot', 'foot'),
                           ('ToeBase', 'ball'), ('Arm', 'upperarm'), ('ForeArm', 'lowerarm'),
                           ('Hand', 'hand')]:
            joints[side + role] = ids[bone + suffix]
    center = _mass_center(world, joints)
    forward = center[ROLL_END:] @ direction
    recoil = np.maximum.accumulate(forward) - forward
    # Fit one parabola per complete flight. Ignore truncated steps at either
    # boundary and brief threshold crossings that yield an unstable fit.
    air = gap[RUN] > NEAR_M
    accelerations = []
    for start, stop in np.flatnonzero(np.diff(np.r_[False, air, False])).reshape(-1, 2):
        if start and stop < RUN_END and stop - start >= HZ // 15:
            time = np.arange(stop - start) / HZ
            accelerations.append(2 * np.polyfit(time, center[start:stop, 1], 2)[0])
    return dict(rise_backtrack_m=float(recoil.max()), complete_flights=len(accelerations),
                flight_vertical_accel_mean_mps2=float(np.mean(accelerations)) if accelerations else None)


def measure(path):
    rig = RigAsset.load(path)
    animations = rig.document['animations']
    sampler = NativeSupportSampler(rig.document, rig.binary, len(animations) - 1)
    timeline = animations[-1].get('extras', {}).get('strep_timeline', {})
    durations = [s['seconds'] for s in timeline.get('segments', [])]
    if sampler.duration != 5 or (durations and durations != [2, 1.5, 1.5]):
        raise ValueError(f'{path}: expected a 2 + 1.5 + 1.5 second sequence')
    nodes = rig.document['nodes']
    ids = {node.get('name'): i for i, node in enumerate(nodes)}
    world = np.stack([sampler.sample(i / HZ) for i in range(5 * HZ + 1)])
    owners = skin_owner(rig)
    points = np.empty((len(world), len(owners), 3))
    for i, frame in enumerate(world):
        points[i] = rig.vertices(frame)

    def skin(name):
        joints, pending = [], [ids[name]]
        while pending:
            joint = pending.pop()
            joints.append(joint)
            pending.extend(nodes[joint].get('children', []))
        return points[:, np.isin(owners, joints)]

    def joint(name):
        return world[:, ids[name], :3, 3]

    gap = points[:, :, 1].min(axis=1)
    sides = ('l', 'r')
    speeds = np.column_stack([contact_speeds(skin('foot_' + side)) for side in sides])
    hip = joint('pelvis')
    travel = hip[RUN_END] - hip[0]
    travel[1] = 0
    distance = np.linalg.norm(travel)
    direction = travel / distance if distance > 1e-8 else np.array([0., 0., 1.])
    heading = np.degrees(np.arctan2(direction[0], direction[2]))
    speed = np.diff(hip @ direction) * HZ
    hands = (joint('hand_l') - joint('hand_r'))[RUN] @ direction
    knees = (joint('calf_r') - joint('calf_l'))[RUN] @ direction
    run = dict(
        heading_from_z_deg=float(heading) if distance > 1e-8 else None,
        travel_m=float(distance),
        quarter_s_speed_mps=speed[RUN].reshape(8, HZ // 4).mean(axis=1).tolist(),
        opposite_wrist_knee_corr=(float(np.corrcoef(hands, knees)[0, 1])
                                  if min(hands.std(), knees.std()) > 1e-8 else None),
        **floor_metrics(speeds, gap, RUN),
    )

    axis = joint('Head') - hip
    pitch = np.degrees(np.unwrap(np.arctan2(axis @ direction, axis[:, 1])))
    inverted = axis[ROLL, 1] < 0
    tuck = np.maximum.reduce([np.linalg.norm(joint('calf_' + s) - joint('spine_03'), axis=1)
                              for s in sides])[ROLL][inverted]
    # Only count spine skin while the chest's reference forward vector faces up.
    chest = ids['spine_03']
    facing_up = world[ROLL, chest, 1, :3] @ rig.reference[chest, 2, :3] > 0
    spine = np.isin(owners, [ids[f'spine_0{i}'] for i in (1, 2, 3)])
    back_gap = points[ROLL, :, 1][:, spine].min(axis=1)
    palms = [skin('hand_' + s) for s in sides]
    roll = dict(
        pitch_change_deg=float(pitch[ROLL_END] - pitch[RUN_END]),
        pitch_peak_speed_deg_s=float(np.abs(np.diff(pitch)[ROLL]).max() * HZ),
        pitch_reverse_total_deg=float(np.maximum(0, -np.diff(pitch)[ROLL]).sum()),
        inverted_s=float(inverted.sum() / HZ),
        inverted_max_pelvis_m=float(hip[ROLL, 1][inverted].max()) if inverted.any() else None,
        inverted_mean_farther_knee_to_chest_m=float(tuck.mean()) if tuck.size else None,
        hands_near_floor_s=[float((p[ROLL, :, 1].min(axis=1) <= NEAR_M).sum() / HZ) for p in palms],
        hand_contacts=[hand_metrics(p, joint('hand_' + s)) for p, s in zip(palms, sides)],
        back_near_floor_s=float((facing_up & (back_gap <= NEAR_M)).sum() / HZ),
        head_min_gap_m=float(skin('Head')[ROLL, :, 1].min()),
        **floor_metrics(speeds, gap, ROLL),
    )
    return dict(path=str(path), sha256=sha256(path), sample_hz=HZ, near_floor_m=NEAR_M,
                sides=sides, min_gap_m=float(gap.min()), run=run, roll=roll,
                rise=floor_metrics(speeds, gap, RISE),
                momentum=momentum_metrics(world, ids, gap, direction))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('clips', nargs='+', type=Path)
    print(json.dumps([measure(path) for path in parser.parse_args().clips], indent=2, allow_nan=False))
