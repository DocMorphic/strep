"""Model-free guide and rotation checks, with an opt-in real MPS regression."""

import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import kimodo_refinement as engine
from athletic_motion import FPS, poses, timeline, turn
from kimodo_worker import read_guide
from measure_run_roll import measure
from prompt_mannequins import comparison_rigs


@pytest.mark.parametrize(
    'durations',
    [
        [0.6, 0.8, 0.6],
        [2, 1.5, 1.5],
        [2.7, 1.3, 1.1],
        [8.6, 0.8, 0.6],
        [0.6, 0.8, 8.6],
        [0.6, 8.8, 0.6],
    ],
)
def test_constraints_anchor_every_segment(durations):
    plan = timeline(durations)
    frames = engine.constraint_frames(plan)
    assert frames[0] == 0 and frames[-1] == plan[-1]['end_frame'] // 2
    assert min(np.diff(frames)) >= 1 and max(np.diff(frames)) <= 24
    assert plan[0]['end_frame'] // 2 - 1 in frames
    assert plan[1]['end_frame'] // 2 in frames
    if durations == [2, 1.5, 1.5]:
        assert frames == [
            0,
            10,
            20,
            30,
            40,
            50,
            59,
            66,
            72,
            78,
            84,
            89,
            95,
            101,
            105,
            114,
            126,
            150,
        ]


def test_short_arc_and_rotation_limit():
    current = turn('x', [178, 0, 20])
    prediction = turn('x', [-178, 100, 90])
    result = engine._blend_rotation(current, prediction, np.array([0.5, 1.0, 0.0]), 30)
    relative = Rotation.from_matrix(result @ current.swapaxes(1, 2))
    np.testing.assert_allclose(np.degrees(relative.as_rotvec())[:, 0], [2, 30, 0], atol=1e-10)


def test_refine_preserves_bind_rotations_and_changes_gait():
    durations = [2.7, 1.3, 1.1]
    count = round(sum(durations) * FPS) + 1
    delta, phase, stride = poses(np.arange(count) / FPS, durations, 0.42)
    original = delta['Head'].copy()
    names = list(reversed(delta))
    motion = {
        'names': np.array(names),
        'neutral': np.zeros((len(names), 3)),
        'root_positions': np.zeros((count // 2 + 1, 3)),
        'global_rot_mats': np.stack([delta[key][::2] for key in names], axis=1),
    }
    motion['global_rot_mats'][:, names.index('Head')] = turn('y', 8) @ original[::2]
    engine._validate(motion, count // 2 + 1, delta)
    sway = engine._blend_motion(delta, phase, motion)
    engine._shape_pose(delta, phase, stride)
    engine.settle(delta, phase)
    assert len(sway) == count and not np.allclose(delta['Head'][0], original[0])
    for frames in delta.values():
        np.testing.assert_allclose(np.linalg.det(frames), np.ones(count), atol=1e-8)
        np.testing.assert_allclose(
            frames @ frames.swapaxes(1, 2), np.tile(np.eye(3), (count, 1, 1)), atol=1e-8
        )


@pytest.mark.parametrize('failure', ['missing', 'timeout', 'bad_data', 'none'])
def test_local_worker_contract(tmp_path, monkeypatch, failure):
    plan = timeline([2, 1.5, 1.5])
    rig = SimpleNamespace(reference=np.tile(np.eye(4), (2, 1, 1)))
    rig.reference[1, :3, :3] = turn('y', 15)
    world = np.tile(rig.reference, (301, 1, 1, 1))
    world[:, 1, 2, 3] = np.arange(301) / 60
    monkeypatch.setattr(engine, 'INSTALL', tmp_path)
    monkeypatch.setattr(engine, 'available', lambda: failure != 'missing')

    def fake_worker(command, **kwargs):
        assert failure != 'missing'
        assert command[:3] == [engine.PYTHON, '-I', engine.WORKER]
        assert kwargs['check'] and kwargs['timeout'] > 0
        delta, hips, frames = read_guide(command[3])
        np.testing.assert_allclose(hips[:, 2], np.arange(151) / 30, rtol=1e-6)
        np.testing.assert_allclose(delta['Hips'], np.tile(np.eye(3), (151, 1, 1)), atol=1e-7)
        assert frames.tolist() == engine.constraint_frames(plan)
        if failure == 'timeout':
            raise subprocess.TimeoutExpired(command, kwargs['timeout'])
        if failure == 'bad_data':
            hips[125, 0] = np.nan
        np.savez(
            command[4],
            names=['Hips'],
            neutral=np.zeros((1, 3)),
            root_positions=hips,
            global_rot_mats=delta['Hips'][:, None],
        )

    monkeypatch.setattr(engine.subprocess, 'run', fake_worker)
    if failure == 'none':
        assert engine.generate(rig, {'Hips': 1}, plan, world)['root_positions'].shape == (151, 3)
    else:
        with pytest.raises(RuntimeError, match='Kimodo'):
            engine.generate(rig, {'Hips': 1}, plan, world)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize('bad_frames', [[-1, 2], [0, 2, 2], [0, 3, 2], [0, 5], [1.5, 3.0]])
def test_bad_keys_are_rejected_before_model_load(tmp_path, bad_frames):
    path = tmp_path / 'guide.npz'
    np.savez(
        path,
        names=['Hips'],
        delta=np.tile(np.eye(3), (5, 1, 1, 1)),
        hips=np.zeros((5, 3)),
        frames=bad_frames,
    )
    with pytest.raises(ValueError, match='guide'):
        read_guide(path)


@pytest.mark.skipif(
    os.environ.get('STREP_TEST_KIMODO_MPS') != '1',
    reason='Optional Apple MPS model and local gray mannequins',
)
@pytest.mark.parametrize('body', ['male', 'female'])
def test_apple_mps_refines_both_mannequins(tmp_path, body):
    target, profile = comparison_rigs()[body]
    output = tmp_path / f'{body}.glb'
    receipt = engine.export_refined_run_roll(target, profile, [2, 1.5, 1.5], output)
    assert receipt['backend'] == engine.BACKEND
    assert receipt['frames'] == 300 and receipt['last_key_time_s'] == 5
    assert receipt['fidelity']['original_target_payload_preserved']
    assert receipt['floor']['minimum_y_m'] >= 0.005 and receipt['floor']['samples'] == 1201
    result = measure(output)
    assert result['run']['opposite_wrist_knee_corr'] > 0.9
    assert result['run']['foot_speed_mean_mps'] < 0.07
    assert min(result['roll']['hands_near_floor_s']) >= 0.09
    assert result['roll']['head_min_gap_m'] > 0.01
    assert result['roll']['back_near_floor_s'] > 0.25
    assert result['roll']['pitch_reverse_total_deg'] < 1
    assert result['rise']['foot_speed_mean_mps'] < 0.015
    assert result['momentum']['rise_backtrack_m'] < 0.07
    assert result['momentum']['complete_flights'] >= 4
    assert -12.0 < result['momentum']['flight_vertical_accel_mean_mps2'] < -8.0
