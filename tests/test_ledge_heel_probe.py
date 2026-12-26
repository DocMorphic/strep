import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import ledge_heel_probe as probe


def test_training_split():
    for k in range(1, 13):
        assert probe.eligible(f"A{k}- take.c3d")
    for name in (
        "A13- skip.c3d",
        "C19 - run to jump to walk.c3d",
        "A0- stand.c3d",
        "A6- folder/file.c3d",
    ):
        assert not probe.eligible(name)


def test_sentinel_is_masked_without_mutating_other_rows(monkeypatch):
    x = np.array(
        [[[1, 1, 1, 0], [11, 1, 1, 0], [2, 11, 1, 0], [-2, 1, 1, 0]]] * 4, dtype=float
    )
    x[1, 3, :3] = 0.0
    x[2, 0, :3] = 0.0
    x[3, 3, 3] = -1.0
    monkeypatch.setattr(probe.hp, "read_points", lambda data: x.copy())
    obs, truth, meta = probe.rows("demo", b"fixture")
    np.testing.assert_array_equal(obs, x[:1, :3, :3])
    np.testing.assert_array_equal(truth, x[:1, 3, :3])
    assert meta["zero_sentinels_additionally_excluded"] == 2
    assert meta["missing_heel"] == 2
    assert meta["scored"] == 1


def test_missing_take_fails_gate():
    assert probe.check({}) == {
        "by_take": {k: {"supported": False, "pass": False} for k in ["C18", "C19"]},
        "pass": False,
    }


def test_score_requires_each_clip_and_tail_metric():
    def row(value):
        return {"height_mae_mm": value, "height_p95_mm": value, "mean_3d_mm": value}

    def group():
        return {"offset": row(12.0), "rigid": row(10.0), "ridge": row(8.0)}

    scores = {"C18": group(), "C19": group()}
    assert probe.check(scores)["pass"]
    scores["C19"]["ridge"]["height_p95_mm"] = 10.1
    assert not probe.check(scores)["pass"]
    assert probe.check(scores)["by_take"]["C18"]["pass"]


def test_wrong_general_archive_is_rejected(tmp_path):
    p = tmp_path / "general.zip"
    p.write_bytes(b"fixture")
    with pytest.raises(ValueError, match="SHA-256"):
        probe.run(p, p)
