"""Model-free checks for the athletic preset's hip path correction."""

import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from motion_momentum import momentum_delta


def _trajectory(seconds, fps=60):
    limbs = ('Leg', 'Shin', 'Foot', 'ToeBase', 'Arm', 'ForeArm', 'Hand')
    names = ['Hips', 'Neck1', 'Head'] + [s + j for s in ('Left', 'Right') for j in limbs]
    mapping = {name: i for i, name in enumerate(names)}
    time = np.arange(round(fps * sum(seconds)) + 1) / fps
    world = np.tile(np.eye(4), (len(time), len(names), 1, 1))
    world[:, :, 1, 3] = 1.0
    world[:, :, 2, 3] = 3.2 * time[:, None]
    for side in ('Left', 'Right'):
        world[:, mapping[side + 'Foot'], 1, 3] = 0.08
        world[:, mapping[side + 'ToeBase'], 1, 3] = 0.03
    return world, mapping


def test_grounded_uniform_travel_needs_no_correction():
    seconds = [2, 1.5, 1.5]
    world, mapping = _trajectory(seconds)
    np.testing.assert_allclose(momentum_delta(world, mapping, seconds), 0.0, atol=1e-6)


@pytest.mark.parametrize('seconds', [[2, 1.5, 1.5], [0.6, 0.8, 0.6], [3.7, 2.4, 3.9]])
def test_smooths_jolts_at_both_joins_without_changing_endpoints_or_lowering_feet(seconds):
    world, mapping = _trajectory(seconds)
    joins = np.rint(60 * np.cumsum(seconds[:2])).astype(int)
    # A one-key dip and forward jump shared by the whole skeleton.
    world[joins, :, 1, 3] -= 0.01
    world[joins, :, 2, 3] += 0.02
    original = world.copy()
    delta = momentum_delta(world, mapping, seconds)
    np.testing.assert_array_equal(world, original)
    assert delta.shape == (len(world), 3) and np.isfinite(delta).all()
    np.testing.assert_array_equal(delta[[0, -1]], 0.0)
    np.testing.assert_array_equal(delta[:, 0], 0.0)
    assert 0.0 <= delta[:, 1].min() <= delta[:, 1].max() <= 0.015
    assert np.abs(delta[:, 2]).max() <= 0.027
    assert np.abs(np.diff(delta[:, 2])).max() * 60 <= 0.125 + 1e-6
    for i in joins:
        region = slice(i - 5, i + 6)
        hip = world[region, mapping['Hips'], 1:3, 3]
        before = np.abs(np.diff(hip, n=3, axis=0)).max(axis=0)
        after = np.abs(np.diff(hip + delta[region, 1:], n=3, axis=0)).max(axis=0)
        assert np.all(after < before)


def test_airborne_feet_allow_more_forward_correction_than_planted_feet():
    seconds = [2, 1.5, 1.5]
    world, mapping = _trajectory(seconds)
    world[45, :, 2, 3] += 0.01
    grounded = momentum_delta(world, mapping, seconds)
    for side in ('Left', 'Right'):
        for joint in ('Foot', 'ToeBase'):
            world[41:50, mapping[side + joint], 1, 3] += 0.14
    airborne = momentum_delta(world, mapping, seconds)
    assert airborne[45, 2] < grounded[45, 2] < 0.0
    assert np.max(np.abs(np.diff(grounded[40:51, 2]))) * 60 <= 0.02 + 1e-6


def test_rejects_bad_timings_and_nonfinite_worlds_before_the_solver():
    world, mapping = _trajectory([2, 1.5, 1.5])
    for seconds in ([1, 1], [1, np.nan, 1], [1, 0, 1]):
        with pytest.raises(ValueError, match='durations'):
            momentum_delta(world, mapping, seconds)
    world[10, 0, 2, 3] = np.inf
    with pytest.raises(ValueError, match='world matrices'):
        momentum_delta(world, mapping, [2, 1.5, 1.5])
