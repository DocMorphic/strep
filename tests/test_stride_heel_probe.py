"""Portable synthetic tests with no requirement for source archives or c3d."""

import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import stride_heel_probe as probe


def fixture():
    rng = np.random.default_rng(42)
    xyz = np.array([[0, 0, 0], [205, 0, 0], [139, 55, 0], [-65, -12, -43]], float)
    q, _ = np.linalg.qr(rng.normal(size=(60, 3, 3)))
    q[:, :, 2] *= np.linalg.det(q)[:, None]
    frames = xyz @ q + rng.normal(size=(60, 1, 3)) * 100
    return frames[:, :3], frames[:, 3]


def test_constant_template_in_arbitrary_rotations_and_translations():
    x, y = fixture()
    model = probe.fit(x[:35], y[:35])
    for predicted in model.predict(x[35:]).values():
        np.testing.assert_allclose(predicted, y[35:], atol=1e-8)


def test_select_complete_inputs_and_missing_counts():
    x, y = fixture()
    data = np.ones((8, 4, 4))
    data[:, :3, :3] = x[:8]
    data[:, 3, :3] = y[:8]
    data[0:2, 3, 3] = -1
    data[0, 0, 3] = -1
    data[3, 2, 1] = np.inf
    data[5, 1] = data[5, 0]
    data[6, 2] = data[6, 1]
    obs, ans, report = probe.select(data)
    np.testing.assert_allclose(obs, x[[2, 4, 7]])
    np.testing.assert_allclose(ans, y[[2, 4, 7]])
    assert report["degenerate_excluded"] == 2
    assert report["missing_spans"] == [[0, 1]]
    assert report["missing_with_inputs_spans"] == [[1, 1]]
    assert report["scored_spans"] == [[2, 2], [4, 4], [7, 7]]


def test_disallowed_inputs_and_finite_training():
    x, y = fixture()
    model = probe.fit(x, y)
    with pytest.raises(ValueError):
        model.predict(np.concatenate((x, y[:, None]), axis=1))
    with pytest.raises(ValueError):
        model.predict(np.zeros_like(x))
    with pytest.raises(ValueError):
        probe.fit(x, y * np.nan)


def test_held_out_targets_cannot_change_predictions():
    x, y = fixture()
    data = np.ones((60, 4, 4))
    data[:, :3, :3] = x
    data[:, 3, :3] = y
    model = probe.fit(x[:30], y[:30])
    before = model.predict(probe.select(data[30:])[0])
    data[30:, 3, :3] += 999
    after = model.predict(probe.select(data[30:])[0])
    for method in before:
        np.testing.assert_array_equal(before[method], after[method])


def test_axis_orientation_and_ridge_regression():
    x = np.broadcast_to(
        np.array([[0, 0, 0], [205, 0, 0], [139, 55, 0.0]]), (100, 3, 3)
    ).copy()
    x[:, 2, 1] += np.linspace(-12, 12, 100)
    center, axes, _, feats = probe.local(x)
    np.testing.assert_allclose(axes, np.broadcast_to(np.eye(3), axes.shape))
    y = center + np.column_stack((feats[:, 0], feats[:, 1], (feats[:, 2] - 85) * -3))
    model = probe.fit(x[::2], y[::2])
    preds = model.predict(x[1::2])
    errors = {name: probe.metrics(value, y[1::2]) for name, value in preds.items()}
    for simple in probe.SIMPLE:
        assert errors["ridge"]["height_mae_mm"] < 0.1 * errors[simple]["height_mae_mm"]
    assert np.isfinite(model.weights).all()


def test_kabsch_is_proper_and_removes_translation():
    x, _ = fixture()
    center, axes, local, _ = probe.local(x)
    rotation = probe.alignment(local.mean(axis=0), x - center[:, None])
    np.testing.assert_allclose(np.linalg.det(rotation), np.ones(len(x)), atol=1e-10)
    np.testing.assert_allclose(rotation, axes.transpose(0, 2, 1), atol=1e-10)


def test_gate_uses_best_simple_per_metric_and_requires_both_transitions():
    def row(mae, tail, three):
        return {"height_mae_mm": mae, "height_p95_mm": tail, "mean_3d_mm": three}

    one = {
        "offset": row(10, 25, 16),
        "rigid": row(11, 24, 15),
        "ridge": row(9, 24, 15.75),
    }
    checks = {"A14": one, "A15": one.copy()}
    assert probe.decision(checks)["pass"]
    assert not probe.decision({"A14": one, "A13": one})["pass"]
    for failure in (row(9.01, 24, 15), row(8, 24.01, 15), row(8, 24, 15.76)):
        checks["A15"]["ridge"] = failure
        assert not probe.decision(checks)["pass"]


def test_archive_must_match_frozen_bytes(tmp_path):
    p = tmp_path / "fake.zip"
    p.write_bytes(b"fixture")
    with pytest.raises(ValueError, match="SHA-256"):
        probe.read_archive(p, probe.GENERAL_SHA256)
