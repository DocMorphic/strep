import sys
from pathlib import Path

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from leg_transfer_probe import compare_leg


def leg(bend):
    a = np.radians(bend)
    track = np.zeros((len(a), 3, 3))
    track[:, 0, 1] = 0.4
    track[:, 2, 1] = -0.5 * np.cos(a)
    track[:, 2, 2] = 0.5 * np.sin(a)
    return track


def test_knee_angle_and_signed_error_across_rigs():
    source = leg([0, 40, 90, 60])
    edited = (
        1.17
        * leg([10, 15, 90, 75])
        @ Rotation.from_rotvec([0.75, 0.1, 0.2]).as_matrix()
    )
    report = compare_leg(source, edited + [1, 2, 3], 60)
    assert report["mean_error_deg"] == pytest.approx(0)
    assert report["mean_abs_error_deg"] == pytest.approx(12.5)
    assert report["worst_frame"] == 1
    assert report["worst_error_deg"] == pytest.approx(-25)


def test_an_ankle_snap_keeps_its_interior_frame_and_physical_units():
    source = leg([20] * 6)
    edited = source.copy()
    edited[3, 2, 0] += 0.01
    report = compare_leg(source, edited, 50)
    assert report["reference_peaks"]["ankle"]["peak_m_s2"] == 0
    assert report["transferred_peaks"]["knee"]["peak_m_s2"] == 0
    assert report["transferred_peaks"]["ankle"]["frame"] == 3
    assert report["transferred_peaks"]["ankle"]["peak_m_s2"] == pytest.approx(50)


@pytest.mark.parametrize("rate", [np.nan, 0, -30, np.inf])
def test_bad_clock(rate):
    track = leg([0, 30, 50])
    with pytest.raises(ValueError):
        compare_leg(track, track, rate)


def test_bad_positions_and_alignment():
    x = leg([20, 20, 20])
    for y in (x[:2], x[:, :2], np.zeros_like(x), x * np.nan):
        with pytest.raises(ValueError):
            compare_leg(x, y, 60)
    with pytest.raises(ValueError):
        compare_leg(x[:2], x[:2], 60)
