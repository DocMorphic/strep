"""Synthetic regression for the held-out hand marker probe."""

import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import parry_midpoint_probe as probe


@pytest.mark.parametrize(
    "group,name,role",
    [
        ("punches", "E12 - backfist right.c3d", "E12"),
        ("evasions", "E13 - block right high.c3d", "E13"),
        ("punches", "E11 - backfist left.c3d", "exclude"),
        ("evasions", "E17 - block middle high.c3d", "exclude"),
        ("evasions", "E19 - dodge left t2.c3d", "exclude"),
        ("evasions", "E19 - dodge left.c3d", "train"),
    ],
)
def test_split(group, name, role):
    assert probe.split(group, name) == role


def curve():
    t = np.arange(25, dtype=float)
    return np.stack((t, t**2, t**3, np.ones_like(t)), axis=1)


def test_keys_and_gaps():
    points = curve()
    assert np.array_equal(probe.windows(points)[0][:, 2, 0], np.arange(3, 22, 2))
    assert np.array_equal(probe.windows(points, 1)[0][:, 2, 0], np.arange(4, 22, 2))
    points[6, 3] = -1
    points[15, 0] = np.nan
    rows, dropped = probe.windows(points)
    assert np.array_equal(rows[:, 2, 0], [11, 13, 17, 19, 21])
    assert dropped == 5


def test_cubic_and_independent_fit():
    rows, _ = probe.windows(curve())
    center, x, cubic, _ = probe.design(rows[:, [0, 1, 3, 4]])
    assert np.array_equal(cubic, rows[:, 2])
    assert np.array_equal(cubic, center - x.sum(axis=2) / 16)
    weights = probe.fit(rows)
    rot = np.array([[0, 1, 0], [0, 0, 1], [-1, 0, 0.0]])
    assert np.allclose(weights, probe.fit(rows @ rot + 211.0), atol=1e-12)
    z = x.reshape(-1, 2)
    alpha = 0.001 * np.mean(np.diag(z.T @ z))
    direct = np.linalg.lstsq(
        np.vstack([z, np.eye(2) * np.sqrt(alpha)]),
        np.r_[(rows[:, 2] - center).ravel(), 0.0, 0.0],
        rcond=None,
    )[0]
    assert np.allclose(weights, direct)


def test_strict_gate_and_observed_fast_threshold():
    ok = probe.summarize(np.array([[3.0, 2.0, 1.0], [2.0, 2.0, 1.0]]))
    tie = probe.summarize(np.array([[3.0, 2.0, 2.0]]))
    assert not tie["passed"]
    gate = {clip: {"all": ok, "fast": ok} for clip in ["E12", "E13"]}
    assert probe.passed(gate)
    gate["E12"]["fast"] = tie
    assert not probe.passed(gate)
    points = np.zeros((7, 4))
    points[4, 0] = 40
    points[3, 0] = 500
    assert probe.evaluate(points, np.zeros(2))["fast"] == {"n": 0, "passed": False}
    points[4, 0] = 40.01
    assert probe.evaluate(points, np.zeros(2))["fast"]["n"] == 1


def test_bad_inputs(tmp_path):
    with pytest.raises(ValueError, match="accelerations"):
        probe.fit(np.zeros((3, 5, 3)))
    with pytest.raises(ValueError, match="Empty"):
        probe.fit(np.empty((0, 5, 3)))
    with pytest.raises(ValueError, match="Nonfinite"):
        probe.summarize(np.full((1, 3), np.nan))
    bad = tmp_path / "test.zip"
    bad.write_bytes(b"wrong file")
    with pytest.raises(ValueError, match="archive"):
        probe.run(bad, bad)
