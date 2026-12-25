"""Model-free checks for the squat and stand phase alignment."""

import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from athletic_motion import FPS, turn
from prompt_refinement import _intent
from squat_recovery import _arm_clock, _window, coordinate_squat


def _plan(start, bottom):
    prep = [{'prompt': 'Stand upright', 'start_frame': 0}] if start else []
    return prep + [
        {'prompt': 'Squat down', 'start_frame': start},
        {'prompt': 'Stand up', 'start_frame': bottom},
    ]


def _draft():
    frames = np.arange(181)
    mapping = {'Hips': 0}
    ref = np.tile(np.eye(4), (7, 1, 1))
    nodes = [{'children': [1, 4]}]
    turns = {'Hips': turn('y', np.interp(frames, [0, 90, 150, 180], [0, 0, 20, 18]))}
    for side, sign in [('Left', 1), ('Right', -1)]:
        for i, role in enumerate(['Arm', 'ForeArm', 'Hand']):
            node = len(nodes)
            nodes.append({'children': [node + 1] if i < 2 else []})
            mapping[side + role] = node
            ref[node, :3, 3] = [sign * 0.18, 0.6 - 0.25 * i, 0.0]
            reach = np.interp(frames, [0, 36, 72, 120, 180], [0, 0, 85, 0, 0])
            turns[side + role] = turns['Hips'] @ turn('x', -reach)
    rig = SimpleNamespace(reference=ref, document={'nodes': nodes})
    world = np.tile(ref, (len(frames), 1, 1, 1))
    # A draft that starts to stand at 1.5 s, then twists before the knees straighten.
    world[:, 0, 1, 3] = np.interp(frames, [0, 36, 90, 150, 180], [1, 1, 0.46, 1, 0.99])
    return rig, mapping, world, turns


@pytest.mark.parametrize('start,bottom', [(0, 72), (36, 90), (36, 108), (36, 126)])
def test_turn_at_the_cue_and_keep_the_arms_forward_through_the_drive(start, bottom):
    rig, mapping, world, turns = _draft()
    original = world.copy()
    posed, result = coordinate_squat(rig, mapping, world, turns, _plan(start, bottom), FPS)
    np.testing.assert_array_equal(world, original)
    height = posed[:, 0, 1, 3]
    assert height.argmin() == bottom and np.ptp(height) == pytest.approx(0.54)
    assert np.all(height[: start + 1] == height[0])
    assert np.diff(height[: bottom + 1]).max() <= 0
    assert np.diff(height[bottom:]).min() >= 0
    assert height[-1] == pytest.approx(height[0])
    assert abs(result['Hips'][-1, 2, 0]) < np.sin(np.radians(3))
    for side in ['Left', 'Right']:
        reach = posed[:, mapping[side + 'Hand'], 2, 3] - posed[:, mapping[side + 'Arm'], 2, 3]
        half = bottom + np.flatnonzero(height[bottom:] >= 0.73)[0]
        assert reach[half] > 0.25
        assert abs(reach[-1]) < 0.02


def test_preserve_other_arm_gestures_and_the_turn_in_a_single_prompt():
    rig, mapping, world, turns = _draft()
    turns['RightArm'] = turns['RightForeArm'] = turns['Hips']
    assert _arm_clock(rig, mapping, turns, 36, 108, 180, np.arange(181)) is None
    single = [{'prompt': 'Squat down and stand up.', 'start_frame': 0}]
    assert _window(world[:, 0, 1, 3], single, FPS) == (0, 90, 180)


def test_dont_retime_holds_unrelated_parts_or_partial_and_repeated_dips():
    for text in ['Squat, pause, then stand.', 'Squat and hold for two seconds before standing.']:
        assert _intent({'prompt': text, 'fps': FPS, 'root_positions': np.zeros((180, 3))}) is None
    rig, mapping, world, turns = _draft()
    plan = _plan(36, 108)
    for endpoints in [[1, 0.9, 1], [0.5, 0.4, 1], [1, 0.5, 0.5], [1, 0.45, 1, 0.45, 1]]:
        world[:, 0, 1, 3] = np.interp(
            np.linspace(0, len(endpoints) - 1, len(world)), np.arange(len(endpoints)), endpoints
        )
        original, unchanged = coordinate_squat(rig, mapping, world, turns, plan, FPS)
        assert original is world and unchanged is turns
    plan[0]['prompt'] = 'Pick up a bag'
    assert _window(_draft()[2][:, 0, 1, 3], plan, FPS) is None
