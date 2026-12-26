"""Fresh class-held-out heel reconstruction, separate from the ledge clip."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

import numpy as np
import stride_heel_probe as hp

TEST_MEMBERS = {
    "C18": "C18 - run to hop to walk.c3d",
    "C19": "C19 - run to jump to walk.c3d",
}
PROTOCOL = "3468bbcc43e22dfab5264ed7108c3946386e6d77c4f078a9f69d19955f814abb"


def rows(name, data):
    points = hp.read_points(data)
    sentinel = np.all(points[:, :, :3] == 0.0, axis=2)
    newly_excluded = int(np.sum((points[:, :, 3] >= 0.0) & sentinel))
    points[:, :, 3][sentinel] = -1.0
    x, y, counts = hp.select(points)
    clean = np.where((points[:, :, 3] >= 0.0)[:, :, None], points[:, :, :3], np.nan)
    record = {
        "member": name,
        "sha256": hp.sha(data),
        "series_sha256": hp.sha(clean.astype("<f8").tobytes()),
        "zero_sentinels_additionally_excluded": newly_excluded,
        **counts,
    }
    return x, y, record


def check(scores):
    """Apply the same two-clip rule as the skip test, with new recording IDs."""
    aliases = {"A14": "C18", "A15": "C19"}
    result = hp.decision({k: scores.get(v) for k, v in aliases.items()})
    result["by_take"] = {aliases[k]: row for k, row in result["by_take"].items()}
    return result


def eligible(name):
    return bool(re.fullmatch(r"A([1-9]|1[0-2])- [^/]+\.c3d", name))


def run(general, running):
    train = hp.read_archive(general, hp.GENERAL_SHA256)
    held = dict(hp.read_archive(running, hp.RUN_SHA256))
    hashes = {}
    records = []
    pairs = []
    ignored = []
    for name, blob in train:
        if not eligible(name):
            ignored.append(name)
            continue
        x, y, rec = rows(name, blob)
        records.append(rec)
        duplicate = hashes.get(rec["sha256"]) or hashes.get(rec["series_sha256"])
        if duplicate:
            rec["duplicate_of"] = duplicate
            continue
        hashes[rec["sha256"]] = hashes[rec["series_sha256"]] = name
        if len(x):
            pairs.append((x, y))
    if len(records) != 12 or not pairs:
        raise ValueError("Unexpected training split")
    train_x, train_y = (np.concatenate(items) for items in zip(*pairs))
    model = hp.fit(train_x, train_y)
    scores = {}
    tested = {}
    for key, name in TEST_MEMBERS.items():
        x, y, rec = rows(name, held[name])
        for h in (rec["sha256"], rec["series_sha256"]):
            if h in hashes:
                raise ValueError("Test overlap with " + hashes[h])
            hashes[h] = name
        tested[key] = rec
        scores[key] = (
            {m: hp.metrics(v, y) for m, v in model.predict(x).items()} if len(x) else {}
        )
    return {
        "protocol_sha256": PROTOCOL,
        "estimator_sha256": hp.sha(Path(hp.__file__).read_bytes()),
        "archive_sha256": {"running": hp.RUN_SHA256, "general": hp.GENERAL_SHA256},
        "source_rate_hz": 120,
        "features": list(hp.FEATURES),
        "markers": list(hp.MARKERS),
        "training": {
            "recordings": len(pairs),
            "rows": len(train_x),
            "excluded_from_general": ignored,
            "members": records,
        },
        "parameters": {
            "regularization": hp.REGULARIZATION,
            **{name: value.tolist() for name, value in vars(model).items()},
        },
        "held_out": tested,
        "scores": scores,
        "gate": check(scores),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("general", type=Path)
    parser.add_argument("running", type=Path)
    args = parser.parse_args()
    print(json.dumps(run(args.general, args.running), indent=2, allow_nan=False))
