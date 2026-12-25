"""Model-free preset timing and motion tests. Full skin tests need local examples."""
from pathlib import Path
import sys

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from athletic_motion import FPS, export_run_roll, poses, timeline
from measure_run_roll import contact_speeds, measure
from prompt_mannequins import BODIES, available, comparison_rigs


@pytest.mark.parametrize('bad', [
    None, [], [2, 1], [True, 1, 1], [2, '1', 1], [2, float('nan'), 1], [2, 1, float('inf')],
    [.5, 1, 1], [1, .7, 1], [2, 1, .5], [2, 1.15, 1], [8, 1, 1.1],
])
def test_bad_timing(bad):
    with pytest.raises(ValueError):
        timeline(bad)


def test_timing_keeps_gait_cadence_and_anchors_the_roll_to_the_last_step():
    def solve(run):
        timing = [run, 1.2, 1.3]
        plan = timeline(timing)
        assert [x['start_frame'] for x in plan] == [0, round(run*FPS), round(run*FPS) + 72]
        assert plan[-1]['end_frame'] == round((run+2.5)*FPS)
        return poses(np.arange(plan[-1]['end_frame']+1)/FPS, timing, .35)

    original, phase, _ = solve(2.)
    longer, shifted, _ = solve(2.6)
    assert np.all(phase[:121] == 0.)
    np.testing.assert_allclose(phase[[192, -1]], [1., 2.], atol=1e-12, rtol=0.)
    np.testing.assert_allclose(shifted[36:], phase, atol=1e-12)
    for name, matrices in original.items():
        np.testing.assert_allclose(longer[name][36:], matrices, atol=1e-10)
        np.testing.assert_allclose(np.linalg.det(matrices), 1., atol=1e-10)
    # The upper body turns once, always forward. End upright with a slight lean.
    up = original['Chest'][:, :, 1]
    pitch = np.degrees(np.unwrap(np.arctan2(up[:, 2], up[:, 1])))
    assert np.all(up[:120, 1] > .9)
    assert np.all(up[192:, 1] > 0) and up[-1, 1] > .99
    assert np.all(np.diff(pitch[120:192]) >= -1e-6)
    assert 360 < pitch[192] - pitch[120] < 420


def test_contact_speeds_follow_one_material_point_per_interval():
    # The lowest point moves from heel to toe without any horizontal travel.
    points = np.array([[[0., 0., 0.], [0., .02, .2]],
                       [[0., .02, 0.], [0., 0., .2]],
                       [[0., .02, .01], [0., 0., .21]],
                       [[0., .1, .01], [0., .1, .21]]])
    np.testing.assert_allclose(contact_speeds(points), [0., 1.2, np.nan])


@pytest.mark.parametrize('body', BODIES)
def test_mannequin_export_and_contact(tmp_path, body):
    if set(available()) != set(BODIES):
        pytest.skip('Local Quaternius examples are optional and excluded from Git.')
    source, profile = comparison_rigs()[body]
    output = tmp_path / (body + '.glb')
    report = export_run_roll(source, profile, [2, 1.5, 1.5], output)
    assert (report['frames'], report['fps'], report['last_key_time_s']) == (300, 60, 5.)
    assert report['floor']['samples'] == 1201 and report['floor']['minimum_y_m'] >= 0
    assert report['fidelity']['original_target_payload_preserved']
    result = measure(output)
    run, roll, rise = result['run'], result['roll'], result['rise']
    assert min(run['quarter_s_speed_mps']) > 3.5 and abs(run['heading_from_z_deg']) < 1
    assert run['foot_speed_mean_mps'] < .10 and run['opposite_wrist_knee_corr'] > .85
    assert 0.3 < run['airborne_s'] < 1.
    assert roll['pitch_reverse_total_deg'] < 1. and roll['inverted_mean_farther_knee_to_chest_m'] < .45
    assert min(roll['hands_near_floor_s']) > .10 and roll['back_near_floor_s'] > .25
    assert roll['head_min_gap_m'] > .01
    assert rise['peak_gap_m'] < .015 and rise['feet_near_floor_s'] == [1.5, 1.5]
    with pytest.raises(FileExistsError):
        export_run_roll(source, profile, [2, 1.5, 1.5], output)
