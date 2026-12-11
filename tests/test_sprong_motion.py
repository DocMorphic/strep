"""Model-free input and output contracts, plus an opt-in real CPU inference probe."""
from pathlib import Path
import sys

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import sprong_motion


@pytest.mark.parametrize('prompt,seconds,seed', [
    ('', 3., 7), (' \n', 3., 7), ('a\0b', 3., 7), ('å'*257, 3., 7),
    ('walks', False, 7), ('walks', float('nan'), 7), ('walks', 0.4, 7), ('walks', 11., 7),
    ('walks', 3., 0.5), ('walks', 3., True), ('walks', 3., -1), ('walks', 3., 2**31),
])
def test_bad_request_rejected_before_starting_a_worker(prompt, seconds, seed):
    with pytest.raises(ValueError):
        sprong_motion.generate(prompt, seconds, seed)


def test_missing_installation_is_offline_and_actionable(tmp_path, monkeypatch):
    monkeypatch.setattr(sprong_motion, '_installation', lambda: tmp_path)
    assert not sprong_motion.is_installed()
    with pytest.raises(RuntimeError, match='python3 scripts/sprong_motion.py setup'):
        sprong_motion.generate('leans forward')
    assert not list(tmp_path.iterdir())


def test_changed_installation_refused_before_execution(tmp_path, monkeypatch):
    monkeypatch.setattr(sprong_motion, '_installation', lambda: tmp_path)
    (tmp_path/'generate').touch()
    (tmp_path/sprong_motion.MODEL_FILENAME).write_bytes(b'wrong weights')
    (tmp_path/'binary.sha256').write_text('0'*64)
    with pytest.raises(RuntimeError, match='model checksum mismatch'):
        sprong_motion.generate('leans forward')


def test_malformed_motion_rejected():
    rotations = np.tile([0., 0., 0., 1.], 10 * 22).tolist()
    payload = dict(frames=10, fps=20, joint_names=[f'bone_{j}' for j in range(22)],
                   parents=list(range(-1, 21)), rest_offsets=[0.]*(22*3), root_positions=[0.]*30,
                   local_rotations=rotations, joint_positions=[0.]*(10*22*3))
    assert sprong_motion._decode(payload)['local_rotations'].shape == (10, 22, 4)
    for change in (dict(fps=0), dict(parents=list(range(22))), dict(local_rotations=[0.] * len(rotations)),
                   dict(rest_offsets=[0.] * 65), dict(root_positions=[np.nan] * 30)):
        with pytest.raises(ValueError):
            sprong_motion._decode({**payload, **change})


@pytest.mark.skipif(not sprong_motion.is_installed(), reason='requires opt-in SprongMotion CPU installation')
def test_real_prompt_conditioning_and_seed_replay():
    wave = 'The dancer greets the audience by waving her right hand.'
    walk = 'A tired walker slowly takes long steps straight ahead.'
    a = sprong_motion.generate(wave)
    b = sprong_motion.generate(walk)
    repeat = sprong_motion.generate(wave)
    assert a['local_rotations'].shape == (60, 22, 4)
    assert a['joint_positions'].shape == (60, 22, 3)
    assert a['joint_names'] == b['joint_names']
    assert a['prompt'] == wave and b['prompt'] == walk
    for key in ('local_rotations', 'joint_positions', 'root_positions'):
        np.testing.assert_array_equal(a[key], repeat[key])
        assert not np.array_equal(a[key], b[key])
    # The moving wrist relative to its own pelvis, and the walking root's travel,
    # exercise articulation and translation independently of recognizing a label.
    hand = a['joint_names'].index('r_wrist')
    displacement = a['joint_positions'][:, hand] - a['root_positions']
    assert np.ptp(displacement, axis=0).max() > 0.05
    assert np.linalg.norm(b['root_positions'][-1] - b['root_positions'][0]) > 0.5
