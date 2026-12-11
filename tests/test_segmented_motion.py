"""Verify exact native block clocks, model outcomes, and bounded offline requests."""
from pathlib import Path
import sys

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import segmented_motion as timed
import sprong_motion


def part(prompt='run forward', seconds=2):
    return dict(prompt=prompt, seconds=seconds)


@pytest.mark.parametrize('parts,seed', [
    (None, 7), ([], 7), ([part()], 7), ([part()] * 9, 7),
    ([part(), {'seconds': 1}], 7), ([part(), dict(part(), extra=True)], 7),
    ([part(), part(seconds=True)], 7), ([part(), part(seconds=float('nan'))], 7),
    ([part(), part(seconds=10**1000)], 7), ([part(), part(seconds=1.05)], 7),
    ([part(seconds=9), part(seconds=2)], 7), ([part(), part(prompt='')], 7),
    ([part(), part(prompt='å' * 257)], 7), ([part()] * 2, True), ([part()] * 2, -1),
])
def test_invalid_plan_never_starts_inference(parts, seed, monkeypatch):
    monkeypatch.setattr(sprong_motion, 'run_bridge', lambda *args: pytest.fail('executed invalid request'))
    with pytest.raises(ValueError):
        timed.generate(parts, seed)


def test_uses_native_block_prompts_clocks_and_seeds(monkeypatch):
    parts = [part('run forward', 2.), part('roll forward', .7), part('get back up', 1.3)]

    def run(arguments, label, seed):
        assert arguments == ['--timeline', 'run forward', '2.0', '2147483647',
                             'roll forward', '0.7', '0', 'get back up', '1.3', '1']
        assert label == 'run forward → roll forward → get back up' and seed == 2**31 - 1
        return dict(fps=20, root_positions=np.zeros((80, 3)), block_start_frames=[0, 40, 54, 80])

    monkeypatch.setattr(sprong_motion, 'run_bridge', run)
    clip = timed.generate(parts, 2**31 - 1)
    assert clip['segments'] == [
        dict(parts[0], start_frame=0, end_frame=40, seed=2**31 - 1),
        dict(parts[1], start_frame=40, end_frame=54, seed=0),
        dict(parts[2], start_frame=54, end_frame=80, seed=1),
    ]


@pytest.mark.parametrize('starts,frames', [([0, 38, 80], 80), ([0, 40, 82], 82),
                                          ([0, 40., 80], 80), ([0, 40, 80], 79), (None, 80)])
def test_disagreed_or_missing_native_frame_clock_is_never_published(starts, frames, monkeypatch):
    def run(*args):
        return dict(fps=20, root_positions=np.zeros((frames, 3)), block_start_frames=starts)
    monkeypatch.setattr(sprong_motion, 'run_bridge', run)
    with pytest.raises(RuntimeError, match='boundaries'):
        timed.generate([part(), part()], 0)


@pytest.mark.skipif(not sprong_motion.is_installed(), reason='requires installed SprongMotion')
def test_real_run_roll_recovery_and_seed_replay():
    parts = [part('run forward', 2), part('roll forward', 1.5), part('get back up', 1.5)]
    clip = timed.generate(parts, 17)
    assert [(s['start_frame'], s['end_frame']) for s in clip['segments']] == [(0, 40), (40, 70), (70, 100)]
    repeated = timed.generate(parts, 17)
    np.testing.assert_array_equal(clip['local_rotations'], repeated['local_rotations'])
    np.testing.assert_array_equal(clip['root_positions'], repeated['root_positions'])
    root = clip['root_positions']
    head = clip['joint_positions'][:, clip['joint_names'].index('head')]
    run_forward = root[:40, 2]
    assert np.min(np.diff(run_forward)) > 0 and run_forward[-1] - run_forward[0] > 4
    head_above_pelvis = head[:, 1] > root[:, 1]
    assert head_above_pelvis[:40].all() and (~head_above_pelvis[40:70]).sum() >= 4
    assert root[-1, 1] - root[70, 1] > 0.4 and head_above_pelvis[-1]


@pytest.mark.skipif(not sprong_motion.is_installed(), reason='requires installed SprongMotion')
@pytest.mark.parametrize('seconds', [(9.5, .5), (.5, 9.0, .5), (.5, 9.5)])
def test_long_blocks_can_use_the_full_budget_with_seam_context(seconds):
    clip = timed.generate([part('walk', duration) for duration in seconds], 7)
    assert len(clip['local_rotations']) == 200
    assert [s['end_frame'] for s in clip['segments']] == np.cumsum(np.asarray(seconds) * 20).tolist()
