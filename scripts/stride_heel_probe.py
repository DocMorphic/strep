"""Reconstruct a masked left heel from three same-frame foot markers.

Supply the original ACCAD Male2Running and Male2General C3D ZIPs in that
order. Writes a JSON report to stdout. NumPy 2.2.6 and c3d 0.6.0 suffice.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import warnings
import zipfile
from dataclasses import dataclass
from pathlib import Path
from unittest.mock import patch

import numpy as np

RUN_SHA256 = "d1d5bf202761dea81fe4ebedd247b5544e8f237fd7ef2a045c0f395a165f567b"
GENERAL_SHA256 = "277fc0096d5c51eebac73b095a841c9ad94ae04c0a7fbb3f8050ccdab4f85ff7"
PROTOCOL_SHA256 = "d9f91f4f70a18095724c83917ac6dd074569093df4dbeadf0600753fee2818b9"
TEST_MEMBERS = ("A13- skip.c3d", "A14- stand to skip.c3d", "A15- skip to stand.c3d")
MARKERS = ("LANK", "LTOE", "LMT5", "LHEE")
FEATURES = ("ank_toe", "ank_mt5", "toe_mt5", "long_up", "lateral_up", "normal_up")
SIMPLE = ("offset", "rigid")
REGULARIZATION = 0.01


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read_archive(path, expected):
    data = Path(path).read_bytes()
    if sha(data) != expected:
        raise ValueError(f"{path} does not match the specified ACCAD archive SHA-256")
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        return [(name, archive.read(name)) for name in archive.namelist()]


def read_points(data):
    import c3d

    convert = c3d.c3d.DEC_to_IEEE

    def decode(value):
        # The DEC analog-rate field in these point-only captures contains zero.
        return 0.0 if int(value) == 0 else convert(int(value))

    with patch.object(c3d.c3d, "DEC_to_IEEE", decode), warnings.catch_warnings():
        warnings.filterwarnings(
            "ignore", message=r"No analog data found in file\.", category=UserWarning
        )
        reader = c3d.Reader(io.BytesIO(data))
        if (
            reader.point_rate != 120
            or reader.get("POINT:UNITS").string_value.strip() != "mm"
        ):
            raise ValueError("Expected 120 Hz marker data in millimetres")
        names = [name.strip().split(":")[-1] for name in reader.point_labels]
        if any(names.count(m) != 1 for m in MARKERS):
            raise ValueError("Expected one track for each left foot marker")
        ids = [names.index(m) for m in MARKERS]
        rows = [p[ids, :4] for _, p, _ in reader.read_frames(check_nan=False)]
        if len(rows) != reader.last_frame - reader.first_frame + 1:
            raise ValueError("Truncated recording")
    return np.asarray(rows, dtype=float)


def magnitude(x):
    return np.linalg.norm(x, axis=-1)


def coordinates(x):
    """Return axes as columns. No heel observation is accepted here."""
    if x.ndim != 3 or x.shape[1:] != (3, 3):
        raise ValueError("Expected ankle, toe and fifth metatarsal XYZ per row")
    a, b, c = x.transpose(1, 0, 2)
    u = b - a
    length = magnitude(u)
    e = u / np.maximum(length[:, None], 1e-12)
    v = c - a
    v = v - np.sum(v * e, axis=1, keepdims=True) * e
    width = magnitude(v)
    f = v / np.maximum(width[:, None], 1e-12)
    axes = np.stack((e, f, np.cross(e, f)), axis=-1)
    return axes, (length >= 1.0) & (width >= 1.0)


def runs(mask):
    """Inclusive zero-based runs."""
    bounds = np.flatnonzero(np.diff(np.r_[False, mask, False])).reshape(-1, 2)
    return [[int(lo), int(hi - 1)] for lo, hi in bounds]


def select(points):
    if points.ndim != 3 or points.shape[1:] != (4, 4):
        raise ValueError("Expected all four markers with their residuals")
    valid = np.isfinite(points).all(axis=2) & (points[:, :, 3] >= 0)
    context = valid[:, :3].all(axis=1)
    target = valid[:, 3]
    inputs = points[:, :3, :3]
    usable = context.copy()
    usable[context] = coordinates(inputs[context])[1]
    score = usable & target
    counts = {
        "frames": len(points),
        "heel_observed": int(target.sum()),
        "input_complete": int(context.sum()),
        "degenerate_excluded": int((context & ~usable).sum()),
        "scored": int(score.sum()),
        "scored_spans": runs(score),
        "missing_heel": int((~target).sum()),
        "missing_with_inputs": int((usable & ~target).sum()),
        "missing_spans": runs(~target),
        "missing_with_inputs_spans": runs(usable & ~target),
    }
    return inputs[score], points[score, 3, :3], counts


def local(x):
    axes, ok = coordinates(x)
    if not ok.all() or not np.isfinite(x).all():
        raise ValueError("Missing or degenerate input triangle")
    center = x.mean(axis=1)
    points = (x - center[:, None]) @ axes
    a, b, c = x.transpose(1, 0, 2)
    features = np.column_stack(
        (magnitude(a - b), magnitude(a - c), magnitude(b - c), axes[:, 2, :])
    )
    return center, axes, points, features


def alignment(template, observations):
    """Best proper rotation of a centered row-vector template to each input."""
    left, _, right = np.linalg.svd(template.T @ observations)
    left[:, :, -1] *= np.linalg.det(left @ right)[:, None]
    return left @ right


@dataclass
class Estimators:
    template: np.ndarray
    heel: np.ndarray
    mean: np.ndarray
    scale: np.ndarray
    weights: np.ndarray

    def predict(self, x):
        center, axes, _, features = local(x)
        rotation = alignment(self.template, x - center[:, None])
        corrections = ((features - self.mean) / self.scale) @ self.weights
        return {
            "offset": center + axes @ self.heel,
            "rigid": center + np.einsum("i,nij->nj", self.heel, rotation),
            "ridge": center + np.einsum("nij,nj->ni", axes, self.heel + corrections),
        }


def fit(x, y):
    if not len(x) or y.shape != (len(x), 3) or not np.isfinite(y).all():
        raise ValueError("Training requires complete, paired observations")
    center, axes, points, features = local(x)
    target = np.einsum("ni,nij->nj", y - center, axes)
    mean = features.mean(axis=0)
    scale = np.maximum(features.std(axis=0), 1e-8)
    z = (features - mean) / scale
    heel = target.mean(axis=0)
    penalty = len(z) * REGULARIZATION * np.eye(z.shape[1])
    weights = np.linalg.solve(z.T @ z + penalty, z.T @ (target - heel))
    return Estimators(points.mean(axis=0), heel, mean, scale, weights)


def metrics(prediction, actual):
    difference = prediction - actual
    vertical = difference[:, 2]
    error = np.abs(vertical)
    return {
        "height_mae_mm": float(error.mean()),
        "height_median_mm": float(np.median(error)),
        "height_p95_mm": float(np.percentile(error, 95)),
        "height_rmse_mm": float(np.sqrt(np.mean(error**2))),
        "height_mean_signed_mm": float(vertical.mean()),
        "mean_3d_mm": float(magnitude(difference).mean()),
    }


def decision(scores):
    """Apply thresholds independently to each held-out transition."""
    checks = {}
    requirements = {
        "height_mae_mm": 0.90,
        "height_p95_mm": 1.00,
        "mean_3d_mm": 1.05,
    }
    for key in ("A14", "A15"):
        if not scores.get(key):
            checks[key] = {"supported": False, "pass": False}
            continue
        tests = {}
        for metric, factor in requirements.items():
            simple = min(SIMPLE, key=lambda method: scores[key][method][metric])
            value = scores[key][simple][metric]
            candidate = scores[key]["ridge"][metric]
            tests[metric] = {
                "reference": simple,
                "reference_value": value,
                "upper_limit": value * factor,
                "observed": candidate,
                "pass": bool(candidate <= value * factor),
            }
        checks[key] = {
            "supported": True,
            "metrics": tests,
            "pass": all(test["pass"] for test in tests.values()),
        }
    return {"by_take": checks, "pass": all(check["pass"] for check in checks.values())}


def run(running, general):
    train = read_archive(running, RUN_SHA256)
    held = dict(read_archive(general, GENERAL_SHA256))
    seen = {}
    records = []
    pairs = []
    for name, blob in train:
        if "skip" in name.lower() or not name.lower().endswith(".c3d"):
            raise ValueError(f"Unexpected training recording {name}")
        digest = sha(blob)
        record = {"name": name, "sha256": digest}
        records.append(record)
        if digest in seen:
            record["duplicate_of"] = seen[digest]
            continue
        seen[digest] = name
        x, y, counts = select(read_points(blob))
        record.update({k: v for k, v in counts.items() if not k.endswith("spans")})
        if len(x):
            pairs.append((x, y))
    train_x, train_y = (np.concatenate(series) for series in zip(*pairs))
    model = fit(train_x, train_y)
    scores = {}
    test_records = {}
    for member in TEST_MEMBERS:
        data = held[member]
        if sha(data) in seen:
            raise ValueError("Repeated recording across splits")
        seen[sha(data)] = member
        key = member.split("-")[0]
        x, y, counts = select(read_points(data))
        test_records[key] = {"member": member, "sha256": sha(data), **counts}
        scores[key] = (
            {m: metrics(pred, y) for m, pred in model.predict(x).items()}
            if len(x)
            else {}
        )
    return {
        "protocol_sha256": PROTOCOL_SHA256,
        "archive_sha256": {"running": RUN_SHA256, "general": GENERAL_SHA256},
        "source_rate_hz": 120,
        "features": list(FEATURES),
        "markers": list(MARKERS),
        "training": {
            "recordings": len(pairs),
            "rows": len(train_x),
            "members": records,
        },
        "parameters": {
            "regularization": REGULARIZATION,
            **{name: value.tolist() for name, value in vars(model).items()},
        },
        "held_out": test_records,
        "scores": scores,
        "gate": decision(scores),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("running", type=Path, help="Original Male2Running C3D ZIP")
    parser.add_argument("general", type=Path, help="Original Male2General C3D ZIP")
    args = parser.parse_args()
    print(json.dumps(run(args.running, args.general), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
