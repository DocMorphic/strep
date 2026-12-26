import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from heel_forecast_pilot import Observation, fit, label, observe


def rising(count=90):
    h = np.zeros((count, 2, 3))
    h[:, 1, 1] = np.arange(count) / 20
    k = h * 0.5
    k[:, :, 1] += 0.45
    return h, k, [0.0, 0.8, 0.0]


def test_constant_speed_and_earliest_minimum():
    h, k, goal = rising()
    event = observe(h, k, goal)
    assert (event.frame, event.side) == (4, 1)
    np.testing.assert_allclose(event.features, [0.6, 3.0, 3.0, 0.1])
    h[21, 1] = goal
    assert label(h, goal, event) == (0.2, 0.0, False)
    assert label(h[:10], goal, event)[2]
    h[16:65, 1, 1] = 0.65
    h[65, 1] = goal
    assert label(h, goal, event)[1] == pytest.approx(0.05)


def test_never_reads_beyond_trigger():
    h, k, goal = rising()

    def stream(data):
        yield from data[:5]
        raise AssertionError("Future sample requested")

    full = observe(h, k, goal)
    prefix = observe(stream(h), stream(k), goal)
    np.testing.assert_array_equal(prefix.features, full.features)
    h[:, 0] = h[:, 1]
    assert observe(h, k, goal).side == 0


def test_abstain_and_reject_missing_observations():
    h, k, goal = rising()
    assert observe(h[:4], k[:4], goal) is None
    h[2, 0, 1] = 0.3
    assert observe(h, k, goal) is None
    h[1, 0] = np.nan
    with pytest.raises(ValueError):
        observe(h, k, goal)
    with pytest.raises(ValueError):
        fit([], [])


def test_train_separately_and_bound_predictions():
    h, k, goal = rising()
    example = observe(h, k, goal)
    with pytest.raises(ValueError):
        fit([example, example], [0.3, 0.4])
    train = [Observation(3, 1, np.full(4, i)) for i in range(3)]
    result = fit(train, [0.0, 0.3, 0.9])
    predictions = result.predict(example)
    assert predictions["training_median"] == 0.3
    assert predictions["constant_velocity"] == pytest.approx(0.2)
    assert result.predict(train[1])["ridge"] == pytest.approx(0.4)
    assert result.predict(Observation(4, 1, np.full(4, 1e5)))["ridge"] == 1
    assert result.predict(Observation(4, 1, np.array([3, 1, -1, 0])))["constant_velocity"] == 0
