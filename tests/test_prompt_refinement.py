"""Model-free prompt, gesture and timing checks plus real local mannequin exports."""

import os
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from scipy.signal import find_peaks
from scipy.spatial.transform import Rotation

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import prompt_refinement as engine
import segmented_motion
import sprong_motion
from hand_gestures import gesture
from prompt_mannequins import comparison_rigs


def _draft(prompt, frames=60):
    return {'prompt': prompt, 'fps': 20, 'root_positions': np.zeros((frames, 3)), 'seed': 7}


@pytest.mark.parametrize(
    'text,expected',
    [
        ('Wave enthusiastically with your right hand twice.', ('wave', 'Right', True, 2)),
        ('A person stands still and waves with their left hand.', ('wave', 'Left', False, None)),
        ('A person waving once.', ('wave', 'Auto', False, 1)),
        (
            'A boxer throws a single straight right punch and pulls the fist back to guard.',
            ('boxing',),
        ),
        ('A person standing still bows forward politely, then straightens back up.', ('bow',)),
        ('A person squats down low, then stands up straight.', ('squat',)),
    ],
)
def test_stationary_actions(text, expected):
    assert engine._intent(_draft(text)) == expected


@pytest.mark.parametrize(
    'text',
    [
        'Wave with both hands',
        'Wave a flag',
        'Do not wave',
        'Turn then wave',
        'Wave while walking',
        'A person walks and waves',
        'Left hand waves, right hand points',
        'Punch with an open palm from a boxing guard',
        'Draw a bow',
        'Start in a squat and stand',
        'Squat, wave, stand back up',
        'Jump and land with bent knees',
    ],
)
def test_other_actions_keep_general_refinement(text):
    assert engine._intent(_draft(text)) is None


def test_timed_actions_keep_boundaries_and_never_repeat_one_wave_across_the_clip():
    draft = _draft('Wave hello')
    assert engine._timeline(draft)['segments'][0]['end_frame'] == 60
    assert 'segments' not in draft
    assert engine._intent(_draft('Wave hello', 20)) is None
    parts = [{'start_frame': a, 'end_frame': b} for a, b in [(0, 12), (12, 36), (36, 60)]]
    draft['segments'] = parts
    assert engine._timeline(draft) is draft
    assert engine._intent(draft) is None
    draft['prompt'] = 'Stand still. → Squat down low. → Stand back up.'
    assert engine._intent(draft) == ('squat',)
    plan = [
        {'start_frame': 0, 'end_frame': 36},
        {'start_frame': 36, 'end_frame': 108},
        {'start_frame': 108, 'end_frame': 180},
    ]
    assert engine._keys(plan) == [0, 15, 18, 30, 45, 54, 60, 75, 90]


@pytest.mark.parametrize('frames', [36, 60, 62, 200])
def test_squat_retry_preserves_duration_and_seed(monkeypatch, frames):
    monkeypatch.setattr(segmented_motion, 'generate', lambda parts, seed: (parts, seed))
    parts, seed = engine._squat_draft(_draft('Squat then stand', frames))
    assert seed == 7 and len(parts) == 3
    assert sum(part['seconds'] for part in parts) == pytest.approx(frames / 20)
    assert min(part['seconds'] for part in parts) >= 0.5
    if frames == 60:
        assert [p['seconds'] for p in parts] == [0.6, 1.2, 1.2]


@pytest.mark.parametrize('cycles', [1, 2])
def test_wave_is_mirrored_with_an_open_palm_and_distinct_beats(cycles):
    mirror = np.diag([-1, 1, 1])
    spans = []
    for broad in [False, True]:
        arm, fore, hand, raised = gesture(3, 60, 1, broad, cycles)
        right = gesture(3, 60, -1, broad, cycles)
        for left, other in zip([arm, fore, hand], right):
            np.testing.assert_allclose(mirror @ left @ mirror, other, atol=1e-10)
            np.testing.assert_allclose(np.linalg.det(left), 1, atol=1e-10)
            np.testing.assert_allclose(
                left @ left.swapaxes(1, 2), np.tile(np.eye(3), (181, 1, 1)), atol=1e-10
            )
        assert raised[0] == raised[-1] == 0
        assert np.min(-hand[raised > 0.99, 2, 1]) > 0.9
        assert np.dot(arm[90, :, 0], fore[90, :, 0]) < np.cos(np.radians(50))
        # Estimate fingertip travel for a typical adult arm.
        x = 0.25 * arm[:, 0, 0] + 0.24 * fore[:, 0, 0] + 0.20 * hand[:, 0, 0]
        for direction in [-1, 1]:
            assert len(find_peaks(direction * x[33:148], prominence=0.05)[0]) == cycles
        spans.append(np.ptp(x[42:133]))
    assert 0.23 < spans[0] < spans[1] - 0.075


def test_motion_preserves_legs_and_loaded_hand_but_allows_bounded_free_hand_turn():
    names = ['Hips', 'RightLeg', 'RightShin', 'RightFoot', 'RightToeBase', 'RightHand']
    rig = SimpleNamespace(reference=np.tile(np.eye(4), (len(names), 1, 1)))
    world = np.tile(rig.reference, (5, 1, 1, 1))
    world[:, -1, 1, 3] = [0.05, 0.1, 0.2, 0.45, 0.6]
    turn = Rotation.from_euler('x', 90, degrees=True).as_matrix()
    learned = {'names': names, 'global_rot_mats': np.tile(turn, (3, len(names), 1, 1))}
    result = engine._turns(rig, {name: i for i, name in enumerate(names)}, world, learned)
    for name in names[:-1]:
        np.testing.assert_array_equal(result[name], np.tile(np.eye(3), (5, 1, 1)))
    angles = np.degrees(Rotation.from_matrix(result['RightHand']).magnitude())
    assert angles[0] == angles[1] == 0
    assert 0 < angles[2] < angles[3] < 45
    assert angles[-1] == pytest.approx(0.85 * 45)


@pytest.mark.skipif(
    os.environ.get('STREP_TEST_KIMODO_MPS') != '1',
    reason='Requires the optional local SprongMotion and Kimodo workers and gray mannequins',
)
@pytest.mark.parametrize(
    'body,prompt,treatment',
    [
        ('male', 'A person stands still and waves with their left hand.', 'Relaxed left wave'),
        ('female', 'A person squats down low, then stands up straight.', 'Planted squat'),
    ],
)
def test_hybrid_mannequin_export(body, prompt, treatment, tmp_path):
    target, profile = comparison_rigs()[body]
    source = sprong_motion.generate(prompt, 3, 7)
    result = engine.export_refined_motion(target, profile, source, tmp_path / 'motion.glb')
    assert result['backend'] == engine.BACKEND and result['treatment'] == treatment
    assert result['fps'] == 60 and result['frames'] == 180
    assert result['last_key_time_s'] == 3 and result['guide_frames_30hz'][-1] == 90
    assert result['fidelity']['original_target_payload_preserved']
    assert result['fidelity']['samples'] == 181
    assert result['floor']['minimum_y_m'] >= 0.00599 and result['floor']['samples'] == 721
