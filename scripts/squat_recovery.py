"""Synchronize one complete bodyweight squat before the planted-foot solve."""

import re

import numpy as np
from athletic_motion import smooth, turn
from planted_stance import _forward
from scipy.interpolate import PchipInterpolator
from scipy.ndimage import gaussian_filter1d
from scipy.spatial.transform import Rotation, Slerp


def _window(height, plan, fps):
    """Only retime a full down/up excursion with an identifiable turning point."""
    end = len(height) - 1
    low = int(height.argmin())
    depth = np.ptp(height)
    if depth < 0.18 or min(low, end - low) < 0.25 * fps:
        return None
    if height.max() - min(height[0], height[-1]) > 0.2 * depth:
        return None
    # The coordinated rise needs a single descent followed by a single ascent.
    if np.abs(np.diff(height)).sum() > 2.45 * depth:
        return None
    start, bottom = 0, low
    if len(plan) > 1:
        if not (
            re.search(r'\bsquat(?:s|ting)?\b', plan[-2]['prompt'], re.IGNORECASE)
            and re.search(
                r'\b(?:stands?|standing|rises?|gets? up)\b', plan[-1]['prompt'], re.IGNORECASE
            )
        ):
            return None
        start, bottom = plan[-2]['start_frame'], plan[-1]['start_frame']
        if low <= start or (
            start
            and not re.search(
                r'\b(?:stand|stands|standing|upright|idle)\b', plan[0]['prompt'], re.IGNORECASE
            )
        ):
            return None
    return start, bottom, end


def _arm_clock(rig, mapping, delta, start, bottom, end, frames):
    """Align the peak forward reach with the bottom and delay the release.

    Both sides use one clock to preserve the model's elbow and hand timing.
    Leave other gestures alone if the model didn't use a two-arm counterbalance.
    """
    reach = []
    for side in ('Left', 'Right'):
        i, j, k = [mapping[side + role] for role in ('Arm', 'ForeArm', 'Hand')]
        shoulder, elbow, wrist = rig.reference[[i, j, k], :3, 3]
        upper = delta[side + 'Arm'] @ (elbow - shoulder)
        lower = delta[side + 'ForeArm'] @ (wrist - elbow)
        length = np.linalg.norm(elbow - shoulder) + np.linalg.norm(wrist - elbow)
        reach.append((upper + lower)[:, 2] / length)
    forward = np.minimum(*reach)
    peak = int(forward.argmax())
    if forward[peak] < 0.70 or peak <= start or peak >= end:
        return None
    # Match the two crossings of 65% reach to the descent and rise. Ease
    # separately into the resting pose to discard any late swing behind the hips.
    extended = np.flatnonzero(forward[start:] > 0.65) + start
    release = extended[-1]
    if extended[0] == start or release <= peak or release >= end:
        return None
    clock = PchipInterpolator(
        [start, start + 0.36 * (bottom - start), bottom, bottom + 0.59 * (end - bottom), end],
        [start, extended[0], peak, release, min(end, release + round(0.35 * (end - bottom)))],
    )(frames.clip(min=start)).clip(start, end)
    return np.where(frames < start, frames, clock)


def coordinate_squat(rig, mapping, world, delta, plan, fps):
    """Keep the original depth, fit one smooth drive, then rebuild the hip sockets."""
    pelvis = world[:, mapping['Hips'], :3, 3]
    height = pelvis[:, 1]
    window = _window(height, plan, fps)
    if window is None:
        return world, delta
    start, bottom, end = window
    low = int(height.argmin())
    frames = np.arange(len(height))
    # Hip travel near upright is approximately quadratic in knee bend. Ease
    # into extension in angle space to keep the knee from snapping straight.
    finish = end - min(0.13 * fps, 0.12 * (end - bottom))
    phase = np.interp(frames, [start, bottom, finish], [0.0, 1.0, 0.0])
    bend = smooth(phase)
    depth = np.ptp(height)
    hips = pelvis.copy()
    hips[:, 1] = height.max() - depth * bend**1.5
    # Remove fore-aft lurches without losing the character's hip excursion.
    rest = pelvis[height > height.max() - 0.04 * depth, 2].mean()
    travel = np.clip(rest - pelvis[low, 2], 0.14 * depth, 0.34 * depth)
    hips[:, 2] = rest - travel * bend
    hips[:, 0] = gaussian_filter1d(hips[:, 0], 0.1 * fps) * bend + hips[0, 0] * (1 - bend)
    clock = np.interp(frames, [start, bottom, end], [start, low, end])
    clock[:start] = frames[:start]
    arms = _arm_clock(rig, mapping, delta, start, bottom, end, frames)
    # A turn near lockout changes the reach of each leg in opposite directions.
    # Keep a little twist, but bring both hip sockets back over their ankles.
    hip = delta['Hips']
    heading = np.degrees(np.unwrap(np.arctan2(-hip[:, 2, 0], hip[:, 0, 0])))
    align = turn('y', 0.92 * (heading[0] - heading))
    # Share the hinge across the spine. Angles in degrees are relative to the
    # generated starting pose so both mannequins keep their own posture.
    pitch = {'Hips': 24, 'Spine2': 34, 'Chest': 35, 'Neck1': 15, 'Head': 9}
    turns = delta.copy()
    for role, motion in delta.items():
        if role not in pitch and not role.endswith(('Arm', 'Hand')):
            continue
        at = arms if arms is not None and role.endswith(('Arm', 'Hand')) else clock
        facing = align @ motion
        sampled = Slerp(frames, Rotation.from_matrix(facing))(at).as_matrix()
        if role in pitch:
            if role == 'Hips':
                roll = np.degrees(np.arctan2(sampled[:, 1, 0], sampled[:, 0, 0]))
                sampled = turn('z', -(1 - 0.7 * bend) * roll) @ sampled
            angle = np.degrees(np.arctan2(-sampled[:, 1, 2], sampled[:, 2, 2]))
            target = angle[0] + pitch[role] * min(1, depth / 0.5) * bend
            sampled = turn('x', 0.81 * (target - angle)) @ sampled
        elif arms is not None:
            weight = smooth((frames - bottom) / (end - bottom)) ** 4
            difference = Rotation.from_matrix(facing[-1] @ sampled.swapaxes(1, 2)).as_rotvec()
            sampled = Rotation.from_rotvec(weight[:, None] * difference).as_matrix() @ sampled
        turns[role] = Rotation.from_matrix(
            gaussian_filter1d(sampled, 0.038 * fps, axis=0, mode='nearest')
        ).as_matrix()
    return _forward(rig, mapping, turns, hips), turns
