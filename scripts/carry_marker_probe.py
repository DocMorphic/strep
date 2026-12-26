"""Reproduce the ACCAD Male2Running synthetic waist-occlusion development probe.

Read a caller-provided archive. No model, source markers or generated motion are
saved. Error units are mm. Each gap hides both front markers between two visible
boundary frames. Gap sizes reuse data and are reported separately.
"""

import argparse
import hashlib
import io
import json
import platform
import warnings
import zipfile
from pathlib import Path
from unittest.mock import patch

import numpy as np

# Identify the original study design and input. ZIP order defines the take IDs.
PROTOCOL_SHA256 = "57efcb34da30a21e9c00488554a23b7ebd27437b15ede3e06dabfabcfd98c137"
ARCHIVE_SHA256 = "d1d5bf202761dea81fe4ebedd247b5544e8f237fd7ef2a045c0f395a165f567b"
TEST = (6, 7, 8)  # C20 pickup, C22 carry, C23 set-down
LENGTHS = (12, 24, 48)
METHODS = ("world", "moving", "ridge")
FRONTS = ("LFWT", "RFWT")
BACKS = ("LBWT", "RBWT")
LIMBS = ("T10", "C7", "LKNE", "RKNE", "LANK", "RANK")
UP = np.array([0.0, 1.0, 0.0])


def read_take(data):
    """Decode original C3D bytes, including zero-valued DEC metadata."""
    try:
        import c3d
    except ImportError as exc:
        raise RuntimeError("The archive reader requires c3d==0.6.0") from exc

    # This reader interprets scalar DEC zero as a large negative analog rate.
    # Limit the compatibility fix to this call. Point data are unchanged.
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
            raise ValueError("Expected 120 Hz marker data in millimetres")
        names = [name.strip().split(":")[-1] for name in reader.point_labels]
        points = np.stack([p for _, p, _ in reader.read_frames()])
    return prepare(dict(zip(names, points.transpose(1, 0, 2))))


def norm(a):
    return np.linalg.norm(a, axis=-1, keepdims=True)


def unit(a):
    return a / np.maximum(norm(a), 1e-10)


def prepare(markers):
    """Convert to metres with Y up. Use complete raw frames only."""
    xyz = {}
    ok = {}
    for key in (*FRONTS, *BACKS, *LIMBS):
        raw = markers[key]
        xyz[key] = raw[:, [0, 2, 1]] * np.array([-1.0, 1.0, 1.0]) * 0.001
        ok[key] = (raw[:, 3] >= 0) & np.isfinite(xyz[key]).all(1)

    # Build inputs from non-target points only. No temporal filters.
    back = np.stack([xyz[k] for k in BACKS], axis=1)
    center = back.mean(1)
    lateral = back[:, 0] - back[:, 1]
    vertical = xyz["T10"] - center
    x = unit(lateral)
    forward = np.cross(x, 0.73 * unit(vertical) + 0.27 * UP)
    z = unit(forward)
    basis = np.stack((x, np.cross(z, x), z), axis=2)
    joints = np.stack([xyz[k] - center for k in LIMBS], axis=1)
    features = np.column_stack(
        (UP @ basis, (joints @ basis).reshape(len(back), -1), norm(lateral))
    )
    good_basis = (
        np.minimum.reduce([norm(v)[:, 0] for v in (lateral, vertical, forward)]) > 1e-6
    )

    front = np.stack([xyz[k] for k in FRONTS], axis=1)
    has_labels = ok["LFWT"] & ok["RFWT"]
    valid = np.logical_and.reduce(list(ok.values())) & good_basis
    coverage = {
        "total": len(valid),
        "labels": int(has_labels.sum()),
        "eligible": int(valid.sum()),
    }
    assert np.allclose((basis[valid].transpose(0, 2, 1) @ basis[valid]), np.eye(3))
    return {
        "front": front,
        "back": back,
        "basis": basis,
        "X": features,
        "valid": valid,
        "coverage": coverage,
    }


def train(takes):
    """Predict local offsets with standardized inputs and unpenalized intercept."""
    xs, ys = [], []
    for i, d in takes.items():
        if i in TEST:
            raise ValueError("Box takes must be held out")
        valid = d["valid"]
        xs.append(d["X"][valid])
        ys.append(
            ((d["front"][valid] - d["back"][valid]) @ d["basis"][valid]).reshape(-1, 6)
        )
    x, y = np.vstack(xs), np.vstack(ys)
    mu, sigma, bias = x.mean(0), np.maximum(x.std(0), 1e-8), y.mean(0)
    x = (x - mu) / sigma
    weights = np.linalg.solve(
        x.T @ x / len(x) + 0.01 * np.eye(x.shape[1]), x.T @ (y - bias) / len(x)
    )

    def predict(features):
        return (((features - mu) / sigma) @ weights + bias).reshape(-1, 2, 3)

    return predict


def blocks(valid, gap):
    """Disjoint inclusive windows with one visible sample at each end."""
    edges = np.diff(np.r_[0, valid.astype(int), 0])
    for a, end in zip(np.flatnonzero(edges == 1), np.flatnonzero(edges == -1)):
        for lo in range(a, end - gap - 1, gap + 2):
            yield lo, lo + gap + 1


def reconstruct(back, basis, inputs, endpoints, model):
    # The only labels accepted by the reconstruction API are the two visible boundaries.
    if endpoints.shape != (2, 2, 3):
        raise ValueError("Provide only the visible boundaries")
    t = np.linspace(0, 1, len(back))[1:-1, None, None]

    def lerp(pair):
        return (1 - t) * pair[0] + t * pair[1]

    offset = (endpoints - back[[0, -1]]) @ basis[[0, -1]]
    length = lerp(norm(offset))
    predicted = model(inputs)
    # Correct only deviations from the line joining the two predicted endpoints.
    change = predicted[1:-1] - lerp(predicted[[0, -1]])

    def restore(v):
        return back[1:-1] + (unit(v) * length) @ basis[1:-1].transpose(0, 2, 1)

    return np.stack(
        (lerp(endpoints), restore(lerp(offset)), restore(lerp(offset) + change))
    )


def scores(errors):
    if not errors.shape[1]:
        return None
    return {
        k: {"mean_mm": float(v.mean()), "p95_mm": float(np.percentile(v, 95))}
        for k, v in zip(METHODS, errors)
    }


def evaluate(d, gap, model):
    windows = list(blocks(d["valid"], gap))
    used = np.zeros(len(d["valid"]), bool)
    err = []
    for lo, hi in windows:
        sel = slice(lo, hi + 1)
        assert not used[sel].any() and d["valid"][sel].all()
        used[sel] = True
        pred = reconstruct(
            d["back"][sel], d["basis"][sel], d["X"][sel], d["front"][[lo, hi]], model
        )
        target = d["front"][lo + 1 : hi]
        assert pred.shape == (3, gap, 2, 3) and np.isfinite(pred).all()
        err.append(np.linalg.norm(pred - target, axis=-1) * 1000)
    errors = np.concatenate(err, axis=1) if err else np.empty((3, 0, 2))
    report = {
        "gaps": len(windows),
        "scored_frames": len(windows) * gap,
        "first_hidden_indices": [int(a + 1) for a, _ in windows],
        "scores": scores(errors),
    }
    return errors, report


def development_win(primary):
    """Require coverage and lower mean error on all three takes plus a tail check."""
    mm = primary["macro_mean_mm"]
    return bool(
        primary["represented"] == len(TEST)
        and mm["ridge"] < min(mm["world"], mm["moving"])
        and all(
            t["scores"]["ridge"]["mean_mm"] < t["scores"]["moving"]["mean_mm"]
            for t in primary["by_take"].values()
        )
        and primary["pooled"]["ridge"]["p95_mm"]
        <= primary["pooled"]["moving"]["p95_mm"]
    )


def run(path):
    archive = path.read_bytes()
    digest = hashlib.sha256(archive).hexdigest()
    if digest != ARCHIVE_SHA256:
        raise ValueError(
            f"Expected original Male2Running ZIP SHA-256 {ARCHIVE_SHA256}, got {digest}"
        )
    with zipfile.ZipFile(io.BytesIO(archive)) as source:
        names = dict(enumerate(source.namelist()))
        if tuple(i for i, name in names.items() if "box" in name.lower()) != TEST:
            raise ValueError("Unexpected box take split")
        train_set = {
            i: read_take(source.read(name))
            for i, name in names.items()
            if i not in TEST
        }
        model = train(train_set)
        test_set = {i: read_take(source.read(names[i])) for i in TEST}
    cov = {
        i: dict(name=names[i], split="test" if i in TEST else "train", **d["coverage"])
        for i, d in {**train_set, **test_set}.items()
    }
    totals = {
        split: {
            k: sum(d[k] for d in cov.values() if d["split"] == split)
            for k in ("total", "labels", "eligible")
        }
        for split in ("test", "train")
    }
    detail = {}
    for gap in LENGTHS:
        errors, reports = [], {}
        for i, d in test_set.items():
            e, reports[i] = evaluate(d, gap, model)
            if reports[i]["gaps"]:
                errors.append(e)
        macro = (
            {
                name: float(np.mean([e[j].mean() for e in errors]))
                for j, name in enumerate(METHODS)
            }
            if errors
            else None
        )
        detail[gap] = {
            "by_take": reports,
            "macro_mean_mm": macro,
            "represented": len(errors),
            "pooled": scores(np.concatenate(errors, axis=1)) if errors else None,
        }
    return {
        "protocol_sha256": PROTOCOL_SHA256,
        "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "archive_sha256": digest,
        "python": platform.python_version(),
        "numpy": np.__version__,
        "totals": totals,
        "coverage": cov,
        "gaps": detail,
        "primary_gap": 24,
        "development_win": development_win(detail[24]),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "archive", type=Path, help="Original ACCAD Male2Running C3D ZIP"
    )
    parser.add_argument(
        "--output",
        type=Path,
        help="New JSON file (default stdout). Existing files are preserved.",
    )
    args = parser.parse_args()
    try:
        text = json.dumps(run(args.archive), indent=2, allow_nan=False)
        if args.output is None:
            print(text)
        else:
            with args.output.open("x", encoding="utf-8") as out:
                print(text, file=out)
    except (OSError, RuntimeError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
