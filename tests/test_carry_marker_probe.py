"""Synthetic checks for the carry-marker study. No C3D data or reader required."""

import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import carry_marker_probe as probe


def markers(size=26):
    """A fixed pelvis in mm translated along a curved path."""
    points = {}
    for name in (*probe.BACKS, *probe.FRONTS, *probe.LIMBS):
        raw = np.zeros((size, 4))
        raw[:, 0] = {"L": -100, "R": 100}.get(name[0], 0)
        raw[:, 1] = np.arange(size) ** 2 + (150 if name in probe.FRONTS else 0)
        raw[:, 2] = 1250 if name in ("C7", "T10") else 1000
        points[name] = raw
    return points


def test_missing_points_and_degenerate_bases_exclude_whole_frames():
    raw = markers()
    raw["LFWT"][1, 3] = -1
    raw["RFWT"][2, 0] = np.nan
    raw["C7"][3, 3] = -1
    raw["LBWT"][4] = raw["RBWT"][4]
    take = probe.prepare(raw)
    assert take["coverage"] == {"total": 26, "labels": 24, "eligible": 22}
    assert np.flatnonzero(~take["valid"]).tolist() == [1, 2, 3, 4]


def test_hidden_targets_cannot_change_inputs():
    raw = markers()
    before = probe.prepare(raw)
    for name in probe.FRONTS:
        raw[name][1:-1, :3] = np.nan
    hidden = probe.prepare(raw)
    for key in ("X", "basis", "back"):
        np.testing.assert_array_equal(before[key], hidden[key])
    with pytest.raises(ValueError, match="boundaries"):
        probe.reconstruct(
            hidden["back"], hidden["basis"], hidden["X"], hidden["front"], None
        )


def test_disjoint_windows_require_both_visible_boundaries():
    valid = np.ones(105, dtype=bool)
    valid[25] = valid[78] = False
    assert list(probe.blocks(valid, 24)) == [(26, 51), (52, 77), (79, 104)]


def test_curved_travel_and_constant_local_offsets():
    take = probe.prepare(markers())
    model = probe.train({0: take})
    errors, report = probe.evaluate(take, 24, model)
    assert report["first_hidden_indices"] == [1]
    assert report["scored_frames"] == 24
    # In mm, the chord midpoint misses this parabola by 12 * 13.
    assert errors[0].max() == pytest.approx(156.0)
    np.testing.assert_allclose(errors[1:], 0, atol=1e-10)
    _, empty = probe.evaluate(take, 48, model)
    assert empty["scores"] is None and empty["gaps"] == 0


@pytest.mark.parametrize("index", [6, 7, 8])
def test_box_family_excluded(index):
    with pytest.raises(ValueError, match="held out"):
        probe.train({index: probe.prepare(markers())})


def test_gain_requires_coverage_each_take_and_tail():
    result = {
        "macro_mean_mm": {"world": 3.0, "moving": 2.0, "ridge": 1.0},
        "represented": 3,
        "by_take": {
            i: {"scores": {"moving": {"mean_mm": 2.0}, "ridge": {"mean_mm": 1.0}}}
            for i in probe.TEST
        },
        "pooled": {"moving": {"p95_mm": 3.0}, "ridge": {"p95_mm": 3.0}},
    }
    assert probe.development_win(result)
    assert not probe.development_win({**result, "represented": 2})
    result["by_take"][6]["scores"]["ridge"]["mean_mm"] = 2.0
    assert not probe.development_win(result)
    result["by_take"][6]["scores"]["ridge"]["mean_mm"] = 1.0
    result["pooled"]["ridge"]["p95_mm"] = 3.1
    assert not probe.development_win(result)


def test_wrong_archive_rejected_before_decoding(tmp_path):
    archive = tmp_path / "other.zip"
    archive.write_bytes(b"other")
    with pytest.raises(ValueError, match="SHA-256"):
        probe.run(archive)


def test_output_refuses_to_replace_prior_results(tmp_path, monkeypatch):
    prior = tmp_path / "prior.json"
    prior.write_text("original")
    monkeypatch.setattr(probe, "run", lambda _: {"result": True})
    monkeypatch.setattr(sys, "argv", ["probe", "archive.zip", "--output", str(prior)])
    with pytest.raises(SystemExit) as exc:
        probe.main()
    assert exc.value.code == 2
    assert prior.read_text() == "original"
