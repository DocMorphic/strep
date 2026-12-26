import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from strike_response import CROSS, HEEL, JAB, Response, fit_recoil


def test_unit_impulse_matches_analytic_decay_and_truncates():
    # sqrt(5² - 3²) = 4 radians/s. An impulse at t=0.2 s has area 1 N·s.
    force = np.zeros(210)
    force[40] = 200
    actual = Response(2, 5, 3).displacement(force, hz=200, tail_s=0.5)
    t = np.arange(100) / 200
    expected = np.exp(-3 * t) * np.sin(4 * t) / 8
    np.testing.assert_allclose(actual[40:140], expected)
    assert not actual[:41].any()
    assert not actual[140:].any()


@pytest.mark.parametrize("model", [JAB, CROSS, HEEL])
def test_separated_impulses_rebound_and_superpose(model):
    force = np.zeros(390)
    force[77:80] = 100
    a = model.displacement(force)
    assert a[80] > 0 and a.min() < 0
    pair = force - np.roll(force, 50)
    np.testing.assert_allclose(model.displacement(pair), a - np.roll(a, 50), atol=1e-14)
    assert not model.displacement([0]).any()


def test_refit_load_depends_on_actual_pose_and_other_limb_misses():
    def simulate(offsets):
        force = np.zeros((2, 241))
        force[0, 60:85] = 45_000 * np.maximum(
            0, 0.02 - np.repeat(offsets[0, 5:8], 12)[:25]
        )
        return force

    fit = fit_recoil(simulate, [JAB, CROSS], 21)
    air_load = simulate(np.zeros_like(fit))
    assert 0 < fit[0].max() < JAB.displacement(air_load[0]).max()
    assert not fit[0, :6].any() and not fit[1].any()
    np.testing.assert_allclose(
        fit[0], JAB.displacement(simulate(fit)[0])[::12], atol=5e-5
    )


def test_refuse_wrong_clock_or_nonconvergent_fit():
    with pytest.raises(ValueError, match="shape"):
        fit_recoil(lambda x: x, [HEEL], 10)
    with pytest.raises(RuntimeError, match="residual"):
        fit_recoil(lambda x: np.full((1, 109), 1000), [HEEL], 10, max_steps=1)


@pytest.mark.parametrize("bad", [[], [[0, 1]], [np.nan], [1, np.inf]])
def test_require_finite_vector(bad):
    with pytest.raises(ValueError):
        JAB.displacement(bad)


@pytest.mark.parametrize("args", [(0, 1, 0.5), (1, 1, 1), (2, 1, -1), (np.inf, 2, 1)])
def test_require_underdamped_positive_parameters(args):
    with pytest.raises(ValueError):
        Response(*args).displacement([1])


def test_nondefault_clock_and_inclusive_endpoint():
    trace = np.zeros(91)
    trace[88] = 900
    expected = HEEL.displacement(trace, hz=90)[::3]
    assert expected[-1] > 0
    result = fit_recoil(lambda x: [trace], [HEEL], 31, fps=30, substeps=3)
    np.testing.assert_allclose(result[0], expected, atol=5e-5)


@pytest.mark.parametrize(
    "bad", [{"fps": 0}, {"substeps": 2.5}, {"tolerance_m": np.nan}]
)
def test_bad_clock_or_threshold_fails_before_simulation(bad):
    with pytest.raises(ValueError):
        fit_recoil(lambda x: pytest.fail("unexpected simulation"), [JAB], 10, **bad)
