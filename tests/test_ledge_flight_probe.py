import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import ledge_flight_probe as lp


def test_exact_gravity_and_coordinate_shift():
    seconds = np.array([0.0, 0.11, 0.14, 0.18, 0.52, 0.65])
    vel = np.array([0.1, 3.8, 3.5])
    x = seconds[:, None] * vel - 0.5 * seconds[:, None] ** 2 * [0.0, 9.81, 0.0]
    r = lp.gravity_fit(x + [3.0, 1.0, -5.0], seconds + 17.0)
    np.testing.assert_allclose(r["velocity_m_s"], vel, atol=1.0e-10)
    assert r["peak_mm"] < 1.0e-8
    assert lp.gravity_fit(lp.cubic_lift(x, seconds, 0.38), seconds)["rms_mm"] > 5.0


def test_cubic_not_quintic():
    v = np.zeros((5, 3))
    x = lp.cubic_lift(v, np.arange(5) + 6, 1.0)
    np.testing.assert_array_equal(x[:, 1], [0.0, 0.15625, 0.5, 0.84375, 1.0])
    np.testing.assert_array_equal(x[:, [0, 2]], 0.0)
    np.testing.assert_array_equal(v, 0.0)


def test_trajectory_comparison(monkeypatch):
    def sample(path, seconds):
        t = seconds - seconds[0]
        return t[:, None] * [
            0.0,
            3.0 if path == "flat" else 3.0 + 0.38 / 0.65,
            3.0,
        ] - 0.5 * t[:, None] ** 2 * [0.0, 9.81, 0.0]

    monkeypatch.setattr(lp, "sample", sample)
    result = lp.compare("flat", "high", 0.38)
    assert result["samples"] == 157
    assert 13.0 < result["cubic"]["rms_mm"] < 16.0
    assert result["adapted"]["rms_mm"] < 1e-8
    with pytest.raises(ValueError):
        lp.compare("flat", "high", 0.38, 20, 20)


def test_centroid_respects_translation():
    parts = ["Head", "pelvis"] + [
        part + "_" + side
        for side in "lr"
        for part in ("upperarm", "lowerarm", "hand", "thigh", "calf", "foot", "ball")
    ]
    a = {part: np.zeros((4, 3)) for part in parts}
    shift = np.array([0.0, 0.38, 1.0])
    b = {k: v + shift for k, v in a.items()}
    np.testing.assert_allclose(lp.centroid(b) - lp.centroid(a), np.tile(shift, (4, 1)))


@pytest.mark.parametrize("clock", [[0, 1], [0, 2, 1], [0, 0, 1], [0, 1, np.nan]])
def test_clock_rejected(clock):
    with pytest.raises(ValueError):
        lp.gravity_fit(np.zeros((len(clock), 3)), clock)
