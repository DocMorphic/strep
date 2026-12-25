"""Model-free checks for crouch timing, contact constraints and prompt scope."""

import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from crouch_motion import _bend, _phase, _reach, _steps
from prompt_refinement import _intent


def intent(*parts):
    motion = {'prompt': ' → '.join(parts), 'fps': 20, 'root_positions': np.zeros((60, 3))}
    if len(parts) > 1:
        motion['segments'] = [{'prompt': text} for text in parts]
    return _intent(motion)


@pytest.mark.parametrize(
    'text,mode',
    [
        ('A person stays still in a low crouch.', 'idle'),
        ('Crouch.', 'enter'),
        ('A person stands upright, crouches down, and stays crouched.', 'enter'),
        ('Crouch down then stand back up.', 'return'),
        ('A person walks slowly forward in a low crouch, looking straight ahead.', 'walk'),
        ('Crouch-walk forward.', 'walk'),
    ],
)
def test_identify_neutral_crouches(text, mode):
    assert intent(text) == ('crouch', mode)


@pytest.mark.parametrize(
    'prompt',
    [
        'Do not crouch.',
        'Crouch and look down.',
        'Crouch and raise both hands.',
        'Crouch and aim the rifle',
        'Crouch and walk backwards',
        'Crouch and walk back',
        'Walk in place in a crouch',
        'Crouch then dance',
        'Jump then crouch',
        'Crouch and turn left',
        'Start in a crouch and stand up.',
        'Crouch slightly.',
        'Crouch then walk forward',
        'Walk forward.',
        'Crouch, then wave.',
    ],
)
def test_respect_other_motion_requests(prompt):
    assert intent(prompt) is None


def test_timed_crouch_honors_stillness_turn_and_hold():
    plan = [
        {'prompt': 'Stand upright.', 'start_frame': 0, 'end_frame': 36},
        {'prompt': 'Crouch down low.', 'start_frame': 36, 'end_frame': 102},
        {'prompt': 'Stand back up straight.', 'start_frame': 102, 'end_frame': 180},
    ]
    assert intent(*(p['prompt'] for p in plan)) == ('crouch', 'return')
    a = _bend('return', plan, 181)
    assert a.argmax() == 102
    assert np.all(a[:37] == 0) and a[-1] == 0
    assert np.all(np.diff(a[:103]) >= 0) and np.all(np.diff(a[102:]) <= 0)
    plan[-1]['prompt'] = 'Stay crouched and hold still.'
    assert intent(*(p['prompt'] for p in plan)) == ('crouch', 'enter')
    assert np.all(_bend('enter', plan, 181)[102:] == 1)
    assert intent('Wave.', 'Crouch.', 'Stand.') is None
    assert intent('Crouch.', 'Dance.') is None


def test_walk_follows_foot_crossings_and_lead_side():
    # The right foot overtakes the left at frames 15, 75 and 135.
    separation = 0.35 * np.cos(np.pi * np.arange(181) / 30)
    phase = _phase(separation, 60)
    np.testing.assert_allclose(phase, (np.arange(181) - 15) / 30, atol=1e-6)
    np.testing.assert_allclose(_phase(-separation, 60), phase + 1, atol=1e-6)
    # No cadence inference from a static pose, a single pass or jitter.
    for values in [
        np.ones(181),
        np.linspace(-0.2, 0.2, 181),
        separation * 0.05,
        np.tile([-1.0, 1.0], 91),
    ]:
        assert _phase(values, 60) is None


def test_stance_anchor_is_stationary_until_foot_clears_the_ground():
    phase = np.linspace(-2, 4, 601)
    left, roll, lift = _steps(phase, 0.36, 0, 0.9)
    right, _, other_lift = _steps(phase - 1, 0.36, 0.36, 0.9)
    assert np.all(np.minimum(lift, other_lift) < 1e-6)
    for position, y in [(left, lift), (right, other_lift)]:
        contact = np.maximum(y[1:], y[:-1]) < 0.005
        assert np.max(np.abs(np.diff(position)[contact])) < 1e-7
        assert np.max(np.diff(position)) < 0.015
        np.testing.assert_allclose(position[200:] - position[:-200], 0.72, atol=1e-7)
    assert np.max(roll[lift < 0.001]) > 0.3


def test_shoulders_counter_swing_with_bent_elbows():
    turns = {}
    lead = np.sin(np.linspace(-np.pi, np.pi, 121))
    _reach(turns, np.ones_like(lead), lead)
    for side, sign in [('Left', 1), ('Right', -1)]:
        upper = turns[side + 'Arm'][:, :, 0] * sign
        lower = turns[side + 'ForeArm'][:, :, 0] * sign
        assert np.corrcoef(upper[:, 2], lead)[0, 1] * sign > 0.95
        assert (upper[:, 1] < 0).all()
        assert np.max((upper * lower).sum(1)) < 0.85
    for m in turns.values():
        np.testing.assert_allclose(np.linalg.det(m), 1, atol=1e-9)
