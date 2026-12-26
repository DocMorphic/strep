import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from kick_timing_pilot import features, fit, preview, sample_path


def motion(warp=0.0, count=121):
    t = np.linspace(0, 2, count)
    u = t + warp * np.sin(2 * np.pi * t) / (2 * np.pi)
    s = np.sin(np.pi * np.clip(u - 0.5, 0, 1)) ** 2
    poses = np.tile(
        np.array(
            [
                [0, 0, 0.98],
                [0.2, 0, 1.42],
                [-0.2, 0, 1.42],
                [0.1, 0, 0.47],
                [-0.1, 0, 0.47],
                [0.1, 0, 0.005],
                [-0.1, 0, 0.005],
            ]
        ),
        (count, 1, 1),
    )
    poses[:, 0, 0] += 0.04 * s
    poses[:, 3, 1] += 0.35 * s
    poses[:, 3, 2] += 0.46 * s
    poses[:, 5, 0] += 0.32 * s * (u - 1)
    poses[:, 5, 1] += 0.8 * s
    poses[:, 5, 2] += 0.67 * s
    return poses, t


def test_recovery_keeps_order_duration_and_still_frames():
    model = fit([sample_path(*motion(count=241))])
    q, t = motion(0.8)
    original = q.copy()
    revised = preview(q, t, model)
    path = sample_path(q, t)
    outer = (t <= path.times[0]) | (t >= path.times[-1])
    np.testing.assert_array_equal(t[outer], revised[outer])
    np.testing.assert_array_equal(original, q)
    ratio = np.diff(revised) / np.diff(t)
    assert np.all((ratio >= 0.5 - 1e-8) & (ratio <= 2 + 1e-8))
    ideal = t + 0.8 * np.sin(2 * np.pi * t) / (2 * np.pi)
    assert np.mean(np.abs(revised - ideal)) < np.mean(np.abs(t - ideal))
    np.testing.assert_array_equal(preview(q, t, model, strength=0), t)


def test_geometry_invariance_and_time_blindness():
    q, t = motion(0.4)
    reference = sample_path(q, t)
    model = fit([reference])
    changed = sample_path(q, t**2)
    np.testing.assert_allclose(features(reference), features(changed))
    mirror = q[:, [0, 2, 1, 4, 3, 6, 5]] * [-1.0, 1.0, 1.0]
    yawed = q @ np.array([[0.0, -1.0, 0.0], [1.0, 0.0, 0.0], [0.0, 0.0, 1.0]])
    for candidate in [mirror, yawed * 1.6 + [1.0, -2.0, 0.3]]:
        np.testing.assert_allclose(
            preview(candidate, t, model), preview(q, t, model), atol=1e-10
        )


def test_static_hold_and_truncated_inputs_are_unchanged():
    q, t = motion()
    frozen = q.copy()
    frozen[56:65] = q[56]
    for x, seconds in [
        (q * 0 + q[0], t),
        (frozen, t),
        (q[60:], t[60:]),
        (q[:60], t[:60]),
    ]:
        assert sample_path(x, seconds) is None
        np.testing.assert_array_equal(preview(x, seconds, None), seconds)


def test_reject_invalid_shapes_times_and_training_examples():
    q, t = motion()
    for x, seconds in [
        (q, t[::-1]),
        (q, t[:-1]),
        (q[:, :5], t),
        (q, np.zeros_like(t)),
        (q * np.nan, t),
        (q, np.full_like(t, np.inf)),
        (q * 0, t),
    ]:
        with pytest.raises(ValueError):
            sample_path(x, seconds)
    for paths in [[], [None]]:
        with pytest.raises(ValueError):
            fit(paths)
    with pytest.raises(ValueError, match="uniform"):
        preview(q, t**2, None)
    with pytest.raises(ValueError, match="strength"):
        preview(q, t, None, strength=1.1)


def test_exact_threshold_endpoints_remain_distinct_and_anchored():
    q, t = motion()
    # Fix the median shin length to the canonical scale, hit both endpoints exactly.
    q[:, 4] = q[:, 6] + [0.0, 0.0, 0.465]
    q[:, 5, 2] = 0.0
    q[:, 5, 2][41:80] = np.linspace(0.18, 0.36, 39)
    q[[40, 80], 5, 2] = 0.16
    q[:, 3] = q[:, 5] + [0.0, 0.0, 0.465]
    path = sample_path(q, t)
    assert np.all(np.diff(path.times) > 0)
    np.testing.assert_array_equal(path.times[[0, -1]], t[[40, 80]])
    revised = preview(q, t, fit([path]))
    np.testing.assert_array_equal(revised[[0, 40, 80, -1]], t[[0, 40, 80, -1]])
