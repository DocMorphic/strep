"""Measure guard and forward lean in the last animation of each comparison GLB.

Assumes Y up, strikes along world +Z, and a palms-down T-pose reference
with anatomical left along +X. Raised means the wrist-to-knuckles axis
points up. Exposed means palm forward, inward means palm toward the other
side along X. Each direction test requires a dot product above 0.70.
These independent counts use distinct stored key times, without weighting
by duration. They describe orientation only, regardless of hand height.
Pitch measures lean from the pelvis to the shoulder midpoint or head
joint in the YZ plane. Positive values lean toward the target.
"""

import argparse
import json
from pathlib import Path

import numpy as np
from native_support_clock import NativeSupportSampler
from rig_asset import RigAsset

JOINTS = ("pelvis", "Head", "upperarm_l", "upperarm_r", "hand_l", "hand_r")
THRESHOLD = 0.70


def guard(reference, rotations, sign):
    """Transport the T-pose directions into world space, +1 left, -1 right."""
    delta = rotations @ reference.T
    knuckles = sign * delta[:, :, 0]
    palm = -delta[:, :, 1]
    raised = knuckles[:, 1] > THRESHOLD
    return {
        "raised": int(raised.sum()),
        "exposed_raised": int((palm[raised, 2] > THRESHOLD).sum()),
        "inward_raised": int((-sign * palm[raised, 0] > THRESHOLD).sum()),
    }


def pitch(offset):
    """Signed angle from vertical in the YZ plane, positive toward +Z."""
    if np.any(np.linalg.norm(offset[:, 1:], axis=1) == 0):
        raise ValueError("Undefined vertical projection")
    degrees = np.degrees(np.arctan2(offset[:, 2], offset[:, 1]))
    return {
        "min": float(degrees.min()),
        "median": float(np.median(degrees)),
        "max": float(degrees.max()),
    }


def probe(path):
    rig = RigAsset.load(path)
    if not rig.document.get("animations"):
        raise ValueError("Expected an animated comparison rig")
    indices = []
    for name in JOINTS:
        found = [i for i in rig.joints if rig.document["nodes"][i].get("name") == name]
        if len(found) != 1:
            raise ValueError(f"Expected one comparison joint named {name}")
        indices.append(found[0])

    animation = len(rig.document["animations"]) - 1
    sampler = NativeSupportSampler(rig.document, rig.binary, animation)
    times = np.unique(np.concatenate([c[2] for c in sampler.channels]))
    world = np.stack([sampler.sample(float(t))[indices] for t in times])
    pelvis, head, left, right = world[:, :4, :3, 3].transpose(1, 0, 2)
    result = {
        "file": str(path),
        "animation_index": animation,
        "keys": len(times),
        "shoulder_pitch_deg": pitch((left + right) / 2 - pelvis),
        "head_pitch_deg": pitch(head - pelvis),
    }
    for side, sign, arm, hand in (("left", 1, 2, 4), ("right", -1, 3, 5)):
        rest = rig.reference[indices[hand]]
        axis = rest[:3, 3] - rig.reference[indices[arm], :3, 3]
        if sign * axis[0] <= THRESHOLD * np.linalg.norm(axis):
            raise ValueError("Expected a T-pose reference with left pointing along +X")
        result[side] = guard(rest[:3, :3], world[:, hand, :3, :3], sign)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("clips", nargs="+", type=Path)
    args = parser.parse_args()
    print(json.dumps([probe(p) for p in args.clips], indent=2, allow_nan=False))
