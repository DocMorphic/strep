import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from bag_reach_pilot import fit_window


def fixture():
    joints = np.array([[0, 1.4, 0], [.2, 1.4, 0], [.19, 1.31, .26], [.13, 1.42, .49]])
    return np.repeat(joints[None], 60, axis=0)


@pytest.mark.parametrize("offset", [-.03, 0., .01, .03])
def test_preserves_bone_lengths_bend_and_outside_window(offset):
    points = fixture()
    correction = fit_window(points, 30, [0, 0, offset])
    new = np.stack((points[:, 0], correction.shoulder, correction.elbow, correction.wrist), axis=1)
    np.testing.assert_array_equal(new[:20], points[:20])
    np.testing.assert_array_equal(new[42:], points[42:])
    np.testing.assert_allclose(new[27:35, 3, 2], .49 + offset)
    before, after = np.diff(points, axis=1), np.diff(new, axis=1)
    for i, rot in enumerate((correction.clavicle_delta, correction.arm_delta, correction.arm_delta)):
        moved = np.einsum("nij,nj->ni", rot, before[:, i])
        np.testing.assert_allclose(moved, after[:, i], atol=1e-12)
        np.testing.assert_allclose(np.linalg.det(rot), 1.0, atol=1e-12)
    np.testing.assert_allclose((before[:, 1]*before[:, 2]).sum(1),
                               (after[:, 1]*after[:, 2]).sum(1), atol=1e-12)


def test_refuses_bad_geometry_and_truncated_windows():
    joints = fixture()
    for cue, shift in [(3, [0., 0., .02]), (53, [0., 0., .01]),
                       (30, [np.nan, 0., 0.]), (30, [.02, .02, .02])]:
        with pytest.raises(ValueError):
            fit_window(joints, cue, shift)
    joints[30, 1] = joints[30, 0]
    with pytest.raises(ValueError, match="singular"):
        fit_window(joints, 30, [0., 0., .01])
