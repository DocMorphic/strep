"""Synthetic tests for the near-floor forecast. No C3D reader or data required."""

import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import recovery_contact_probe as probe


def markers(n=25, height=60.0):
    keys = ["C7", "T10"] + [
        s + m for s in ("L", "R") for m in ("FIN", "WRA", "WRB", "ELB", "SHO")
    ]
    return {k: np.tile([0.0, 0.0, height, 0.0], (n, 1)) for k in keys}


def test_100ms_label_and_features_are_causal_and_hand_specific():
    raw = markers()
    raw["LFIN"][[0, 6, 12, 24], 2] = [10, 20, 45, 98]
    raw["LWRA"][12, 2] = 90
    before = probe.samples(raw)
    assert before.time.tolist() == [12, 12]
    assert before.side.tolist() == ["L", "R"]
    assert before.target.tolist() == [53.0, 0.0]
    assert before.x.shape == (2, 36)
    assert before.x[0, :2].tolist() == [25.0, 15.0]
    assert before.x[0, 6] == 10.0
    assert before.x[0, 12] == 25.0 * 45.0
    assert before.x[0, 24] == 25.0 * (75.0 - 45.0)
    # Change every future observation and the opposite hand's past.
    for p in raw.values():
        p[13:, 2] += 500
    raw["RFIN"][0, 2] += 100
    after = probe.samples(raw)
    np.testing.assert_array_equal(before.x[0], after.x[0])
    assert after.target[0] == 553.0
    np.testing.assert_array_equal(before.height, after.height)


def test_current_gate_and_future_label_validity_are_distinct():
    raw = markers()
    raw["LFIN"][12, 2] = 0.0
    raw["RFIN"][12, 2] = 130.0
    raw["LFIN"][24, 2] = 600.0
    raw["RFIN"][24, 3] = -1.0
    raw["C7"][24, 3] = -1.0  # A future predictor dropout must not matter.
    rows = probe.samples(raw)
    assert rows.counts == {"candidates": 2, "context": 2, "near": 2, "scored": 1}
    assert rows.target.tolist() == [600.0]
    raw["LFIN"][12, 2] = -0.01
    raw["RFIN"][12, 2] = 130.01
    assert probe.samples(raw).counts["near"] == 0


@pytest.mark.parametrize(
    "key, t, dim, value",
    [("T10", 6, 0, np.nan), ("C7", 12, 3, -1), ("LWRB", 0, 2, np.inf)],
)
def test_bad_input_excludes_affected_row(key, t, dim, value):
    raw = markers()
    raw[key][t, dim] = value
    rows = probe.samples(raw)
    assert rows.counts["context"] == (1 if key == "LWRB" else 0)
    assert np.isfinite(rows.x).all()


@pytest.mark.parametrize("index", [8, 9, 10])
def test_no_holdout_in_training(index):
    rows = probe.samples(markers())
    with pytest.raises(ValueError, match="held out"):
        probe.fit({1: rows, index: rows})


def test_zero_motion_and_empty_training():
    rows = probe.samples(markers())
    model = probe.fit({7: rows})
    assert model.damping == 0
    assert np.all(model.weights == 0)
    assert all(
        (pred == 0).all() for pred in model.predict(rows.x, rows.height).values()
    )
    empty = probe.samples(markers(height=200))
    assert probe.evaluate(empty, model)["scores"] == {}
    with pytest.raises(ValueError, match="No eligible"):
        probe.fit({7: empty})


def test_damping_constant_velocity_and_floor():
    raw = markers()
    for side in probe.SIDES:
        raw[side + "FIN"][[6, 12, 24], 2] = [50.0, 60.0, 65.0]
    rows = probe.samples(raw)
    model = probe.fit({11: rows})
    assert model.damping == pytest.approx(0.25)
    result = model.predict(rows.x, rows.height)
    assert result["velocity"][0] == 20
    assert result["damped"][0] == 5
    assert 4.9 < result["ridge"][0] < 5
    falling = model.predict(-rows.x, np.full(2, 3.0))
    assert falling["ridge"][1] == falling["velocity"][1] == falling["damped"][1] == -3


def test_overlapping_rises_counted_by_side_and_run():
    raw = markers(35)
    raw["LFIN"][24::2, 2] = [90.0, 91.0, 60.0, 99.0, 100.0, 99.0]
    raw["RFIN"][24::2, 2] = [60.0, 90.0, 90.0, 90.0, 60.0, 60.0]
    rows = probe.samples(raw)
    model = probe.Forecast(0.5, np.zeros(36))
    result = probe.evaluate(rows, model)
    assert (result["upward_rows"], result["upward_runs"]) == (8, 3)
    assert result["scores"]["stationary"]["upward_mae_mm"] == pytest.approx(
        (30 + 31 + 39 + 40 + 39 + 30 * 3) / 8
    )


def test_gate_rejects_bad_tail_or_missing_upward_coverage():
    def report():
        scores = {
            name: {"mae_mm": 10.0, "p95_mm": 30.0, "upward_mae_mm": 20.0}
            for name in probe.BASELINES
        }
        scores["ridge"] = {"mae_mm": 9.0, "p95_mm": 30.0, "upward_mae_mm": 19.0}
        return {"scores": scores, "upward_rows": 1}

    takes = {i: report() for i in probe.HOLDOUT}
    assert probe.summarize(takes)["development_win"]
    takes[10]["scores"]["ridge"]["p95_mm"] = 31.0
    assert not probe.summarize(takes)["development_win"]
    takes[10] = report()
    takes[10]["upward_rows"] = 0
    assert not probe.summarize(takes)["development_win"]
    takes[10] = report()
    takes[9]["scores"] = {}
    assert not probe.summarize(takes)["development_win"]


def test_archive_must_match(tmp_path):
    p = tmp_path / "fixture.zip"
    p.write_bytes(b"synthetic")
    with pytest.raises(ValueError, match="SHA-256"):
        probe.run(p)


def test_exclusive_output(tmp_path, monkeypatch):
    prior = tmp_path / "probe.json"
    prior.write_text("untouched")
    monkeypatch.setattr(probe, "run", lambda _: {"result": True})
    monkeypatch.setattr(sys, "argv", ["probe", "input.zip", "--output", str(prior)])
    with pytest.raises(SystemExit) as exc:
        probe.main()
    assert exc.value.code == 2 and prior.read_text() == "untouched"
