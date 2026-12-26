"""Experimental fixed-bend shoulder correction for a known strike window.

All positions and rotations are in world space, in metres and radians. This
solves geometry only. See docs/bag-pilot.md for the failed shortening cases.
"""

from dataclasses import dataclass

import numpy as np
from scipy.spatial.transform import Rotation


@dataclass(frozen=True)
class Correction:
    shoulder: np.ndarray
    elbow: np.ndarray
    wrist: np.ndarray
    clavicle_delta: np.ndarray
    arm_delta: np.ndarray


def _norm(v):
    return np.linalg.norm(v, axis=-1, keepdims=True)


def _direction(v):
    length = _norm(v)
    if np.any(length < 1e-8):
        raise ValueError("Degenerate segment or undefined bend plane")
    return v / length


def _align(v, target):
    a, b = _direction(v), _direction(target)
    cross = np.cross(a, b)
    dot = (a * b).sum(axis=1, keepdims=True)
    if np.any(dot < -1 + 1e-8):
        raise ValueError("Antiparallel vectors do not determine a unique swing")
    return Rotation.from_quat(np.concatenate((cross, 1 + dot), axis=1)).as_matrix()


def _ease(x):
    u = np.clip(x, 0.0, 1.0)
    return u**3 * (10 + u * (-15 + 6 * u))


def fit_window(joints, cue, offset_m):
    """Fit a 60 Hz world-space chain at an authored contact key.

    Supply (frames, 4, 3) positions from clavicle base through shoulder and
    elbow to wrist, and a single translation vector. Left-multiply the original
    world rotations by the returned deltas, using arm_delta for both upper
    arm and forearm. Keep the world rotation of the hand. Convert back to local
    joint transforms before playback. Check the resulting mesh for collisions.
    """
    joints = np.asarray(joints, dtype=float)
    shift = np.asarray(offset_m, dtype=float)
    if joints.ndim != 3 or joints.shape[1:] != (4, 3) or shift.shape != (3,):
        raise ValueError("Expected (frames, 4, 3) joints and a 3-vector")
    if not np.isfinite(joints).all() or not np.isfinite(shift).all():
        raise ValueError("Nonfinite reach input")
    if not isinstance(cue, (int, np.integer)) or not 11 <= cue < len(joints) - 12:
        raise ValueError("A full 11-key lead and 12-key recovery are required")
    if np.linalg.norm(shift) > 0.030000001:
        raise ValueError("Offsets beyond 30 mm lie outside this pilot")
    base, shoulder, elbow, wrist = joints.transpose(1, 0, 2)
    t = np.arange(len(joints)) - cue
    weight = _ease((t + 11) / 8) * _ease((12 - t) / 8)
    active = (weight > 0) & np.any(shift != 0)
    result = shoulder.copy()
    elbow_out = elbow.copy()
    goal = wrist + weight[:, None] * shift
    collar = np.broadcast_to(np.eye(3), (len(t), 3, 3)).copy()
    arm = collar.copy()
    if active.any():
        start, s, e, w = joints[active].transpose(1, 0, 2)
        target = goal[active]
        vec = target - start
        direction = _direction(vec)
        length = _norm(vec)
        # Intersect the two spheres centred on the clavicle base and wrist.
        # The nearest old shoulder direction fixes the point on the circle.
        a = _norm(s - start)
        b = _norm(w - s)
        axial = (a * a + length * length - b * b) / (2 * length)
        height2 = a * a - axial * axial
        if np.any(height2 < 1e-5):
            raise ValueError("Unreachable or nearly singular shoulder correction")
        along = np.sum((s - start) * direction, axis=1, keepdims=True)
        pole = _direction(s - start - along * direction)
        adjusted = start + axial * direction + np.sqrt(height2) * pole
        collar[active] = _align(s - start, adjusted - start)
        arm[active] = _align(w - s, target - adjusted)
        result[active] = adjusted
        elbow_out[active] = adjusted + np.einsum("nij,nj->ni", arm[active], e - s)
    return Correction(result, elbow_out, goal, collar, arm)
