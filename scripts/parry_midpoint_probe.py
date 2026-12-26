"""Test 60 to 120 Hz right hand marker reconstruction on two held-out ACCAD actions.

Give the original Male2 martial arts punches and evasions C3D archives. No
smoothing, extrapolation or retargeting. The two coefficients are shared by
all axes and learned only on other actions by the same performer.
"""

import argparse
import hashlib
import io
import json
import re
import zipfile
from pathlib import Path

import numpy as np

if __package__:
    from .recovery_contact_probe import read_take
else:
    from recovery_contact_probe import read_take

ARCHIVES = {
    "punches": "079ab13605c2bb35be00208c21ddf7eb795c5abb26b843cf18e28d540f8e5774",
    "evasions": "789d7d7a8654dcc51242f042f351c1e4dff6a08f2555debcc617e4f6547d210d",
}
HELD = {
    ("punches", "E12 - backfist right.c3d"): "E12",
    ("evasions", "E13 - block right high.c3d"): "E13",
}
METHODS = ("linear", "catmull_rom", "ridge")
FAST_MM = 40.0


def split(archive, name):
    if (archive, name) in HELD:
        return HELD[archive, name]
    words = re.sub(r"[^a-z0-9]+", " ", name.lower())
    if "backfist" in words.replace(" ", "") or "block" in words:
        return "exclude"
    if re.search(r"\b(?:t|take|trial)\s*\d+\b", words):
        return "exclude"
    return "train"


def records(archives):
    """Require the original ZIPs, in the intended roles, before reading members."""
    seen = set()
    for group, digest in ARCHIVES.items():
        data = archives[group].read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(
                f"Unexpected archive for {group}, expected SHA-256 {digest}"
            )
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            for name in sorted(archive.namelist()):
                role = split(group, name)
                if role == "exclude":
                    continue
                points = read_take(archive.read(name))["RFIN"][:, :4]
                key = hashlib.sha256(
                    np.ascontiguousarray(points[:, :3], dtype="<f8").tobytes()
                ).digest()
                if key in seen:
                    raise ValueError(f"Repeated marker sequence in {name}")
                seen.add(key)
                yield group, name, role, points


def windows(points, retained_parity=0):
    """Gather A, B, target, C, D from one capture. Exclude invalid targets too."""
    if retained_parity not in (0, 1):
        raise ValueError("Retained parity must be zero or one")
    ids = np.arange(3 + retained_parity, len(points) - 3, 2)
    offsets = np.array([-3, -1, 0, 1, 3])
    indices = ids[:, None] + offsets
    valid = np.isfinite(points).all(axis=1) & (points[:, 3] >= 0)
    keep = valid[indices].all(axis=1)
    return points[indices[keep], :3], int((~keep).sum())


def design(keys):
    """Four even-spaced observations only. The target lies halfway from B to C."""
    a, b, c, d = keys.transpose(1, 0, 2)
    linear = (b + c) * 0.5
    x = np.stack((a - 2 * b + c, b - 2 * c + d), axis=-1)
    cubic = (-a + 9 * b + 9 * c - d) / 16.0
    return linear, x, cubic, np.linalg.norm(c - b, axis=1)


def fit(samples):
    if not len(samples):
        raise ValueError("Empty training set")
    center, features, _, _ = design(samples[:, [0, 1, 3, 4]])
    target = (samples[:, 2] - center).ravel()
    x = features.reshape(-1, 2)
    gram = x.T @ x
    alpha = 0.001 * np.diag(gram).mean()
    if not np.isfinite(alpha) or alpha <= 0:
        raise ValueError("Need finite training accelerations with nonzero energy")
    return np.linalg.solve(gram + alpha * np.eye(2), x.T @ target)


def summarize(err):
    if not len(err):
        return {"n": 0, "passed": False}
    if not np.isfinite(err).all():
        raise ValueError("Nonfinite prediction error")
    metrics = {}
    for method, e in zip(METHODS, err.T):
        metrics[method] = {
            "mean_mm": float(e.mean()),
            "rmse_mm": float(np.sqrt((e**2).mean())),
            "median_mm": float(np.median(e)),
            "p95_mm": float(np.percentile(e, 95)),
            "max_mm": float(e.max()),
        }
    best = min(METHODS[:2], key=lambda m: metrics[m]["mean_mm"])
    gain = metrics[best]["mean_mm"] - metrics["ridge"]["mean_mm"]
    return {
        "n": len(err),
        "metrics": metrics,
        "best_simple": best,
        "mean_gain_mm": gain,
        "strict_wins": int((err[:, 2] < err[:, METHODS.index(best)]).sum()),
        "passed": gain > 0,
    }


def evaluate(points, weights, parity=0):
    rows, dropped = windows(points, parity)
    lin, x, cubic, span = design(rows[:, [0, 1, 3, 4]])
    pred = np.stack((lin, cubic, lin + x @ weights), axis=1)
    err = np.linalg.norm(pred - rows[:, 2, None, :], axis=2)
    return {
        "all": summarize(err),
        "fast": summarize(err[span > FAST_MM]),
        "invalid_windows": dropped,
    }


def passed(clips):
    return all(
        clips[role][group]["passed"]
        for role in HELD.values()
        for group in ("all", "fast")
    )


def run(punches, evasions):
    train, test, sources = [], {}, []
    for group, name, role, points in records(
        {"punches": punches, "evasions": evasions}
    ):
        rows, dropped = windows(points)
        sources.append(
            {
                "archive": group,
                "member": name,
                "split": role,
                "windows": len(rows),
                "invalid_windows": dropped,
            }
        )
        if role == "train":
            train.append(rows)
        else:
            test[role] = points
    if len(train) != 28 or set(test) != set(HELD.values()):
        raise ValueError("Unexpected action split")
    sample = np.vstack(train)
    weights = fit(sample)
    result = {
        "archives": ARCHIVES,
        "records": sources,
        "training_windows": len(sample),
        "weights": weights.tolist(),
        "numpy": np.__version__,
        "fast_strict_mm": FAST_MM,
    }
    for parity, label in enumerate(("primary", "opposite_parity_diagnostic")):
        clips = {key: evaluate(points, weights, parity) for key, points in test.items()}
        result[label] = {"clips": clips, "all_four_better": passed(clips)}
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("punches", type=Path)
    parser.add_argument("evasions", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(run(args.punches, args.evasions), indent=2, allow_nan=False))
    except (OSError, ValueError, RuntimeError) as exc:
        parser.error(str(exc))
