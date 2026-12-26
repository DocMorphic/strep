"""Reproduce the fixed 350 ms waist trajectory study in docs/backpedal-pilot.md.

Expects the original ACCAD Male 2 Running C3D archive and c3d 0.6.0.
Prints per-take diagnostics as JSON. Does not publish or save the fit.
"""

import argparse
import hashlib
import io
import json
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import c3d
import numpy as np

EXPECTED = "d1d5bf202761dea81fe4ebedd247b5544e8f237fd7ef2a045c0f395a165f567b"
HELD = (0, 21, 23, 1, 22, 3, 4)
LABELS = [
    "LFWT",
    "RFWT",
    "LBWT",
    "RBWT",
    "LSHO",
    "RSHO",
    "LKNE",
    "RKNE",
    "LANK",
    "RANK",
]
KNOWN = np.r_[0:4, 24:28]
GAP = np.arange(4, 24)


def read_points(source):
    # These DEC files have zero analog rate. The default conversion in c3d
    # 0.6.0 underflows the exponent of an all-zero word. Scope to this reader.
    convert = c3d.c3d.DEC_to_IEEE

    def scalar(value):
        return 0.0 if int(value) == 0 else convert(int(value))

    with patch.object(c3d.c3d, "DEC_to_IEEE", scalar):
        reader = c3d.Reader(io.BytesIO(source))
        if reader.point_rate != 120:
            raise ValueError("Expected 120 Hz point data")
        names = [s.strip().split(":")[-1] for s in reader.point_labels]
        selected = [names.index(label) for label in LABELS]
        return np.stack([p[selected] for _, p, _ in reader.read_frames()])[::2]


def windows(source):
    obs = read_points(source)
    xyz = obs[:, :, [0, 2, 1]] * [-0.001, 0.001, 0.001]
    valid = (obs[:, :, 3] >= 0) & np.isfinite(xyz).all(axis=2)
    return {
        j + 3: normalize(xyz[j : j + 28])
        for j in range(0, len(obs) - 27, 6)
        if valid[j + KNOWN].all() and valid[j + GAP, :4].all()
    }


def normalize(p):
    """Align the starting waist centre and horizontal axis using only key 3."""
    centre = p[3, :4].mean(0)
    right = np.mean(p[3, [1, 3]], 0) - np.mean(p[3, [0, 2]], 0)
    right[1] = 0.0
    if not 0.10 < np.linalg.norm(right) < 0.6:
        raise ValueError("Invalid waist axis")
    x = right / np.linalg.norm(right)
    y = np.array([0.0, 1.0, 0.0])
    return (p - centre) @ np.column_stack((x, y, np.cross(x, y)))


def inputs(sides):
    if sides.shape[1:] != (8, 10, 3):
        raise ValueError("Expected eight known keys and ten markers")
    q = sides.reshape(len(sides), 2, 4, 10, 3)
    # One-sided least-squares slopes per frame over four known keys at each end.
    speed = np.einsum("t,nstjc->nsjc", [-0.3, -0.1, 0.1, 0.3], q)
    tips = sides[:, [3, 4]]
    features = np.concatenate([tips.reshape(len(q), -1), speed.reshape(len(q), -1)], 1)
    start, end = np.split(tips[:, :, :4].mean(2), 2, axis=1)
    a, b = np.split(speed[:, :, :4].mean(2), 2, axis=1)
    t = np.arange(1, 21)[None, :, None] / 21.0
    straight = start * (1 - t) + end * t
    curve = (
        start * (1 - 3 * t**2 + 2 * t**3)
        + end * (3 * t**2 - 2 * t**3)
        + 21 * (a * t * (1 - t) ** 2 - b * t * t * (1 - t))
    )
    return features, straight, curve


def target(q):
    return q[:, GAP, :4].mean(2)


def mirror(q):
    return q[:, :, [1, 0, 3, 2, 5, 4, 7, 6, 9, 8]] * [-1, 1, 1]


def fit(q):
    q = np.concatenate([q, mirror(q)])
    feat, _, curve = inputs(q[:, KNOWN])
    mu = feat.mean(0)
    sd = np.maximum(feat.std(0), 0.00001)
    x = (feat - mu) / sd
    y = (target(q) - curve).reshape(len(q), -1)
    bias = y.mean(0)
    wt = np.linalg.solve(x.T @ x + np.eye(x.shape[1]) * len(q) * 0.05, x.T @ (y - bias))
    return {"mu": mu, "sd": sd, "wt": wt, "bias": bias}


def predict(s, mu, sd, wt, bias):
    f, line, curve = inputs(s)
    delta = ((f - mu) / sd @ wt + bias).reshape(curve.shape)
    return {"linear": line, "hermite": curve, "ridge": curve + delta}


def score(q, pred):
    truth = target(q)
    err = np.linalg.norm(pred - truth, axis=-1) * 1000
    z = np.concatenate((q[:, 2:4, :4].mean(2), pred, q[:, 24:26, :4].mean(2)), 1)
    peak = np.linalg.norm(np.diff(z, n=2, axis=1)[:, [0, -1]], axis=-1).max() * 3600
    return {
        "mean_mm": float(err.mean()),
        "p95_mm": float(np.percentile(err, 95)),
        "join_peak_mss": float(peak),
    }


def evaluate(archive):
    # Bind the ordering, duplicate C4 and all split IDs to these exact bytes.
    if hashlib.sha256(archive.read_bytes()).hexdigest() != EXPECTED:
        raise ValueError(
            "Unexpected archive. Use the exact source identified in the study."
        )
    with ZipFile(archive) as source:
        names = source.namelist()
        train = {
            i: windows(source.read(name))
            for i, name in enumerate(names)
            if i not in HELD + (16,)
        }
        examples = np.array([clip for bank in train.values() for clip in bank.values()])
        weights = fit(examples)
        test = {}
        for i in HELD:
            batch = windows(source.read(names[i]))
            q = np.array(list(batch.values()))
            estimates = predict(q[:, KNOWN], **weights)
            test[i] = {
                "name": names[i],
                "starts": list(batch),
                "methods": {key: score(q, pred) for key, pred in estimates.items()},
            }
    means = {
        method: {
            metric: float(
                np.mean([row["methods"][method][metric] for row in test.values()])
            )
            for metric in ("mean_mm", "p95_mm")
        }
        for method in ("linear", "hermite", "ridge")
    }
    return {
        "train": {i: len(bank) for i, bank in train.items()},
        "originals": len(examples),
        "test": test,
        "means": means,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    print(json.dumps(evaluate(parser.parse_args().archive), indent=2, allow_nan=False))
