"""Measure a fixed-clock jump against a cubic height offset on a level take.

Inputs are Y-up, metre-scale GLBs on the comparison rig. The last animation
in each file must use the same timeline. No motion is written or modified.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np


def centroid(joints):
    """Estimate a point from world-space joint origins, excluding fingers."""
    p = 0.08 * (joints["Head"] + [0.0, 0.085, 0.0]) + 0.25 * joints["pelvis"]
    links = (
        ("upperarm", "lowerarm", 0.03, 0.45),
        ("lowerarm", "hand", 0.015, 0.45),
        ("thigh", "calf", 0.10, 0.43),
        ("calf", "foot", 0.045, 0.43),
        ("foot", "ball", 0.015, 0.50),
    )
    for s in ("_l", "_r"):
        p += 0.125 * joints["upperarm" + s] + 0.005 * joints["hand" + s]
        for a, b, weight, u in links:
            p += weight * ((1 - u) * joints[a + s] + u * joints[b + s])
    return p


def cubic_lift(centers, seconds, rise_m):
    """Translate a level trajectory, with zero added speed at each endpoint."""
    if not np.isfinite(rise_m):
        raise ValueError("Expected finite rise in metres")
    u = (seconds - seconds[0]) / (seconds[-1] - seconds[0])
    offset = rise_m * u * u * (3.0 - 2.0 * u)
    return centers + offset[:, None] * [0.0, 1.0, 0.0]


def gravity_fit(centers, seconds):
    """Least squares over initial position and velocity at fixed gravity."""
    p = np.asarray(centers, dtype=float)
    t = np.asarray(seconds, dtype=float)
    if (
        t.ndim != 1
        or len(t) < 3
        or p.shape != (len(t), 3)
        or not np.isfinite(t).all()
        or not np.isfinite(p).all()
        or np.any(np.diff(t) <= 0)
    ):
        raise ValueError("Expected XYZ at three or more increasing finite times")
    t = t - t[0]
    gravity = 0.5 * t[:, None] ** 2 * [0.0, -9.81, 0.0]
    design = np.column_stack([np.ones(len(t)), t])
    coefficients = np.linalg.lstsq(design, p - gravity, rcond=None)[0]
    delta = p - (design @ coefficients + gravity)
    residual = np.linalg.norm(delta, axis=1) * 1000.0
    return {
        "rms_mm": float(np.mean(residual**2) ** 0.5),
        "peak_mm": float(residual.max()),
        "velocity_m_s": coefficients[1].tolist(),
    }


def sample(path, seconds):
    from native_support_clock import NativeSupportSampler
    from rig_asset import RigAsset

    rig = RigAsset.load(path)
    animations = rig.document.get("animations", [])
    if not animations:
        raise ValueError("Expected a jump animation")
    sampler = NativeSupportSampler(rig.document, rig.binary, len(animations) - 1)
    if seconds[0] < 0 or seconds[-1] > sampler.duration + 1e-6:
        raise ValueError("Window outside animation")
    w = np.stack([sampler.sample(float(s)) for s in seconds])
    positions = {}
    for i, node in enumerate(rig.document["nodes"]):
        name = node.get("name")
        if not name:
            continue
        if name in positions:
            raise ValueError(f"Ambiguous node {name}")
        positions[name] = w[:, i, :3, 3]
    try:
        return centroid(positions)
    except KeyError as exc:
        raise ValueError(f"Missing comparison joint {exc}") from exc


def compare(level, adapted, rise_m, start=24, end=63):
    if not 0 <= start < end <= 1800:
        raise ValueError("Use an increasing interval within 30 seconds at 60 Hz")
    seconds = np.arange(4 * start, 4 * end + 1) / 240.0
    a = sample(level, seconds)
    b = sample(adapted, seconds)
    return {
        "rise_m": rise_m,
        "first_key": start,
        "last_key": end,
        "sample_hz": 240,
        "samples": len(seconds),
        "cubic": gravity_fit(cubic_lift(a, seconds, rise_m), seconds),
        "adapted": gravity_fit(b, seconds),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("level", type=Path)
    parser.add_argument("adapted", type=Path)
    parser.add_argument("rise_m", type=float)
    parser.add_argument("--first", type=int, default=24)
    parser.add_argument("--last", type=int, default=63)
    args = parser.parse_args()
    print(
        json.dumps(
            compare(args.level, args.adapted, args.rise_m, args.first, args.last),
            indent=2,
            allow_nan=False,
        )
    )
