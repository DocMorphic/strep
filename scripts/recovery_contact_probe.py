"""Forecast near-floor hand marker displacement 100 ms ahead on ACCAD Male2General.

This same-performer development probe tests motion near possible hand contacts.
It cannot measure loading, label actual contact, or establish animation quality.
Crouch-to-lie, lie and lie-to-crouch are held out together. Uses raw millimetres.
"""

import argparse
import hashlib
import io
import json
import platform
import warnings
import zipfile
from dataclasses import dataclass
from pathlib import Path
from unittest.mock import patch

import numpy as np

PROTOCOL_SHA256 = "c20e229acf6a8d624e06891506b9b2c1fa69f9e68cdbdaccba41dce52022926f"
ARCHIVE_SHA256 = "277fc0096d5c51eebac73b095a841c9ad94ae04c0a7fbb3f8050ccdab4f85ff7"
HOLDOUT = (8, 9, 10)
PRIMARY = 10
BASELINES = ("stationary", "velocity", "damped")
SIDES = ("L", "R")
HORIZON = 12  # 100 ms at 120 Hz
STRIDE = 2  # evaluate at 60 Hz
LIMIT = 130.0
LIFT = 30.0


def read_take(data):
    """Read point tracks without smoothing, interpolation or calibration."""
    try:
        import c3d
    except ImportError as exc:
        raise RuntimeError("The archive reader requires c3d==0.6.0") from exc

    # c3d 0.6.0 misreads scalar DEC zero in the analog rate field.
    convert = c3d.c3d.DEC_to_IEEE

    def decode(value):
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
            raise ValueError("Expected 120 Hz data in millimetres")
        names = [name.strip().split(":")[-1] for name in reader.point_labels]
        points = np.stack([p for _, p, _ in reader.read_frames()]).astype(float)
    return dict(zip(names, points.transpose(1, 0, 2)))


def valid(points):
    return (points[..., 3] >= 0) & np.isfinite(points[..., :3]).all(axis=-1)


def predictors(history):
    """Consume only three causal poses ordered oldest first, in mm.

    Each row contains FIN, wrist midpoint, elbow, shoulder, C7, T10 heights.
    No intercept or static position terms, so a held pose predicts zero motion.
    """
    now = history[:, 2]
    changes = np.column_stack((now - history[:, 1], history[:, 1] - history[:, 0]))
    return np.column_stack(
        (changes, changes * now[:, :1], changes * (now[:, 1:2] - now[:, :1]))
    )


@dataclass
class Rows:
    side: np.ndarray
    time: np.ndarray
    height: np.ndarray
    x: np.ndarray
    target: np.ndarray
    counts: dict


def samples(markers):
    """Use the future FIN observation solely as the label and to check scorable coverage."""
    times = np.arange(HORIZON, len(markers["C7"]) - HORIZON, STRIDE)
    index = times[:, None] + [-HORIZON, -HORIZON // 2, 0]
    counts = {"candidates": len(times) * 2, "context": 0, "near": 0, "scored": 0}
    parts = []
    for side in SIDES:
        names = [side + k for k in ("FIN", "WRA", "WRB", "ELB", "SHO")] + ["C7", "T10"]
        history = np.stack([markers[k][index] for k in names], axis=2).astype(float)
        context = valid(history).all(axis=(1, 2))
        fin = history[:, -1, 0, 2]
        near = context & (fin >= 0) & (fin <= LIMIT)
        future = markers[side + "FIN"][times + HORIZON]
        score = near & valid(future)
        counts["context"] += int(context.sum())
        counts["near"] += int(near.sum())
        counts["scored"] += int(score.sum())
        z = history[score, :, :, 2]
        poses = z[:, :, [0, 1, 3, 4, 5, 6]]
        poses[:, :, 1] = (z[:, :, 1] + z[:, :, 2]) / 2
        parts.append(
            (
                np.full(score.sum(), side),
                times[score],
                fin[score],
                predictors(poses),
                future[score, 2] - fin[score],
            )
        )
    return Rows(
        *(np.concatenate(parts_for_field) for parts_for_field in zip(*parts)), counts
    )


@dataclass
class Forecast:
    damping: float
    weights: np.ndarray

    def predict(self, x, height):
        velocity = 2 * x[:, 0]
        estimates = {
            "stationary": np.zeros_like(velocity),
            "velocity": velocity,
            "damped": self.damping * velocity,
            "ridge": x @ self.weights,
        }
        return {k: np.maximum(-height, d) for k, d in estimates.items()}


def fit(train):
    """Fit once, without any information about the held-out frames."""
    if set(train).intersection(HOLDOUT):
        raise ValueError("A8, A9 and A10 are held out")
    if not any(len(r.target) for r in train.values()):
        raise ValueError("No eligible training observations")
    x = np.concatenate([r.x for r in train.values()])
    y = np.concatenate([r.target for r in train.values()])
    v = 2 * x[:, 0]
    damping = float(np.clip((v @ y) / (v @ v), 0, 1)) if v @ v else 0.0
    rms = np.maximum(np.sqrt((x * x).mean(axis=0)), 1e-8)
    z = x / rms
    weights = np.linalg.solve(
        z.T @ z / len(z) + 0.01 * np.eye(z.shape[1]), z.T @ y / len(z)
    )
    return Forecast(damping, weights / rms)


def evaluate(rows, model):
    upward = rows.target >= LIFT
    runs = 0
    for side in SIDES:
        times = rows.time[upward & (rows.side == side)]
        if len(times):
            runs += 1 + int((np.diff(times) != STRIDE).sum())
    scores = {}
    if len(rows.target):
        for name, estimate in model.predict(rows.x, rows.height).items():
            error = np.abs(estimate - rows.target)
            scores[name] = {
                "mae_mm": float(error.mean()),
                "p95_mm": float(np.percentile(error, 95)),
                "upward_mae_mm": float(error[upward].mean()) if upward.any() else None,
            }
    return {"upward_rows": int(upward.sum()), "upward_runs": runs, "scores": scores}


def summarize(test):
    represented = [take["scores"] for take in test.values() if take["scores"]]
    macro = (
        {
            k: float(np.mean([t[k]["mae_mm"] for t in represented]))
            for k in (*BASELINES, "ridge")
        }
        if represented
        else {}
    )
    checks = {
        "all_three_takes": len(represented) == len(HOLDOUT),
        "upward_coverage": test[PRIMARY]["upward_rows"] > 0,
        "primary_gain": None,
        "upward_gain": None,
        "primary_tail": None,
        "macro_gain": None,
    }
    primary = test[PRIMARY]["scores"]
    if primary:

        def best(key):
            return min(primary[b][key] for b in BASELINES)

        ridge = primary["ridge"]
        reference = best("mae_mm")
        checks["primary_gain"] = reference > 0 and ridge["mae_mm"] <= 0.9 * reference
        checks["primary_tail"] = ridge["p95_mm"] <= best("p95_mm")
        if checks["upward_coverage"]:
            checks["upward_gain"] = ridge["upward_mae_mm"] < best("upward_mae_mm")
    if represented:
        checks["macro_gain"] = macro["ridge"] < min(macro[b] for b in BASELINES)
    return {
        "macro_mae_mm": macro,
        "checks": checks,
        "development_win": all(checks.values()),
    }


def run(path):
    archive = path.read_bytes()
    digest = hashlib.sha256(archive).hexdigest()
    if digest != ARCHIVE_SHA256:
        raise ValueError(
            f"Expected original Male2General ZIP SHA-256 {ARCHIVE_SHA256}, got {digest}"
        )
    with zipfile.ZipFile(io.BytesIO(archive)) as source:
        names = {
            i: next(k for k in source.namelist() if k.startswith(f"A{i}-"))
            for i in range(1, 16)
        }
        data = {i: source.read(k) for i, k in names.items()}
    if len({hashlib.sha256(d).digest() for d in data.values()}) != len(names):
        raise ValueError("Duplicate motion data in the archive")
    train = {i: samples(read_take(d)) for i, d in data.items() if i not in HOLDOUT}
    model = fit(train)
    withheld = {i: samples(read_take(data[i])) for i in HOLDOUT}
    test = {i: evaluate(rows, model) for i, rows in withheld.items()}
    return {
        "archive_sha256": digest,
        "protocol_sha256": PROTOCOL_SHA256,
        "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "python": platform.python_version(),
        "numpy": np.__version__,
        "primary": PRIMARY,
        "coverage": {
            i: {
                "name": names[i],
                "split": "test" if i in HOLDOUT else "train",
                **rows.counts,
            }
            for i, rows in (train | withheld).items()
        },
        "training_rows": sum(len(r.target) for r in train.values()),
        "training_takes_with_rows": sum(bool(len(r.target)) for r in train.values()),
        "damping": model.damping,
        "test": test,
        **summarize(test),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "archive", type=Path, help="Original ACCAD Male2General C3D ZIP"
    )
    parser.add_argument(
        "--output",
        type=Path,
        help="Create a new JSON file instead of printing to stdout",
    )
    args = parser.parse_args()
    try:
        text = json.dumps(run(args.archive), indent=2, allow_nan=False)
        if args.output is None:
            print(text)
        else:
            with args.output.open("x", encoding="utf-8") as file:
                print(text, file=file)
    except (OSError, RuntimeError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
