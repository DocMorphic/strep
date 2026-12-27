import sys
from pathlib import Path

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from shield_tracking import recover_shield


def motion(n, planar=False):
    template = np.array(
        [
            [0.2, 0.3, 0],
            [-0.2, 0.3, 0],
            [-0.2, 0.02, 0.015],
            [-0.2, -0.3, 0],
            [0.2, -0.3, 0],
            [0.2, -0.02, 0.026],
        ]
    )
    if planar:
        template[:, 2] = 0
    template -= template.mean(axis=0)
    rng = np.random.default_rng(42)
    centers = rng.uniform(-5, 5, (n, 3))
    rotations = Rotation.random(n, random_state=rng).as_matrix()
    points = template @ rotations.swapaxes(1, 2) + centers[:, None]
    return points, centers, rotations, template


@pytest.mark.parametrize("planar", [True, False])
@pytest.mark.parametrize("n", [1, 40])
def test_rigid_with_arbitrary_pose_changes_and_no_mutation(planar, n):
    points, centers, rotations, template = motion(n, planar)
    before = points.copy()
    points.setflags(write=False)
    c, r, shape, rms = recover_shield(points)
    np.testing.assert_array_equal(points, before)
    np.testing.assert_allclose(c, centers, atol=1e-12)
    np.testing.assert_allclose(r, rotations, atol=1e-12)
    np.testing.assert_allclose(shape, template, atol=1e-12)
    assert rms.shape == (n,)
    assert rms.max() < 1e-12


def test_noise_and_outlier_preserved_in_error_but_not_in_template():
    points, _, truth, template = motion(121)
    points += np.random.default_rng(17).normal(0, 0.001, points.shape)
    points[0, 2, 2] += 0.15
    c, r, shape, rms = recover_shield(points)
    np.testing.assert_allclose(shape, template, atol=0.0006)
    np.testing.assert_allclose(r[1:], truth[1:], atol=0.01)
    np.testing.assert_allclose(np.linalg.det(r), 1.0, atol=1e-12)
    distances = np.linalg.norm(points - (shape @ r.swapaxes(1, 2) + c[:, None]), axis=2)
    np.testing.assert_allclose(rms, np.sqrt(np.mean(distances**2, axis=1)), atol=1e-12)
    assert rms[0] > 0.03 and rms[1:].max() < 0.003
    # A least-squares rigid fit leaves no residual torque about the centroid.
    fit = shape @ r.swapaxes(1, 2)
    np.testing.assert_allclose(
        np.cross(fit, points - c[:, None]).sum(axis=1), 0, atol=1e-12
    )


def test_reflected_nonplanar_frame_cannot_be_fitted_by_reflection():
    points, *_ = motion(9)
    points[2, :, 0] *= -1
    _, r, _, rms = recover_shield(points)
    np.testing.assert_allclose(np.linalg.det(r), 1.0)
    assert rms[2] > 0.005


@pytest.mark.parametrize("shape", [(0, 6, 3), (6, 3), (4, 5, 3), (5, 6, 2)])
def test_wrong_shape(shape):
    with pytest.raises(ValueError, match="nonempty"):
        recover_shield(np.zeros(shape))


@pytest.mark.parametrize("value", [np.nan, np.inf, -np.inf])
def test_missing_marker(value):
    points, *_ = motion(5)
    points[1, 4, 0] = value
    with pytest.raises(ValueError, match="finite"):
        recover_shield(points)


@pytest.mark.parametrize("line", [False, True])
def test_degenerate_pose_rejected_even_when_rest_of_clip_is_valid(line):
    points, *_ = motion(5)
    points[3] = 0
    if line:
        points[3, :, 0] = [3, 2, 1, 0, 1, 2]
    with pytest.raises(ValueError, match="frame 3"):
        recover_shield(points)


def test_freeze_calibration_across_a_deforming_sequence():
    points, *_ = motion(20)
    _, _, template, _ = recover_shield(points[:10])
    before = template.copy()
    # Scaling the shield at every held-out frame would disappear in a new fit.
    deformed = 1.1 * points[10:]
    _, _, fixed, errors = recover_shield(deformed, template=template)
    np.testing.assert_array_equal(template, before)
    np.testing.assert_allclose(fixed, before, atol=1e-14)
    expected = 0.1 * np.sqrt(np.mean(np.sum(before**2, axis=1)))
    np.testing.assert_allclose(errors, expected)
    assert recover_shield(deformed)[-1].max() < 1e-12


@pytest.mark.parametrize(
    "bad", [np.zeros((2, 3)), np.zeros((6, 3)), np.full((6, 3), np.nan)]
)
def test_bad_frozen_calibration(bad):
    points, *_ = motion(10)
    with pytest.raises(ValueError):
        recover_shield(points, template=bad)
