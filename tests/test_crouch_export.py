"""Replay idle and moving crouches on the two gray mannequins after GLB export."""

import os
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import sprong_motion
from athletic_clearance import _subtree
from measure_run_roll import skin_owner
from native_support_clock import NativeSupportSampler
from prompt_mannequins import comparison_rigs
from prompt_refinement import export_refined_motion
from rig_asset import RigAsset


def _check_crouch(path, index, mode):
    rig = RigAsset.load(path)
    sampler = NativeSupportSampler(rig.document, rig.binary, index)
    assert sampler.duration == 3.0
    poses = np.stack([sampler.sample(t) for t in np.arange(181) / 60])
    ids = {node['name']: i for i, node in enumerate(rig.document['nodes'])}
    hips = poses[:, ids['pelvis'], :3, 3]
    assert hips[:, 1].max() < 0.60
    if mode == 'walk':
        assert hips[-1, 2] - hips[0, 2] > 1.0
        assert np.ptp(hips[:, 0]) < 0.25
    else:
        assert np.ptp(hips, axis=0).max() < 0.06

    # Rotate the mannequin's reference forward vector into the animated head frame.
    head = ids['Head']
    facing = poses[:, head, :3, :3] @ rig.reference[head, 2, :3]
    assert facing[:, 2].min() > np.cos(np.radians(15))
    owner = skin_owner(rig)
    bind = rig.vertices(rig.reference)
    skin_y = np.stack([rig.vertices(pose)[:, 1] for pose in poses])
    for side in ('_l', '_r'):
        hand = np.isin(owner, _subtree(rig, ids['hand' + side]))
        clearance = poses[:, head, 1, 3] - skin_y[:, hand].max(axis=1)
        assert clearance.min() > 0.18

        hip, knee, ankle = [poses[:, ids[role + side], :3, 3] for role in ('thigh', 'calf', 'foot')]
        thigh, shin = knee - hip, ankle - knee
        bend = np.degrees(
            np.arctan2(np.linalg.norm(np.cross(thigh, shin), axis=1), (thigh * shin).sum(axis=1))
        )
        assert bend.min() > 65

        # A low toe can mask an elevated heel. Require a still ankle during heel contact.
        foot = ids['foot' + side]
        sole = np.isin(owner, [foot, ids['ball' + side]])
        reach = bind[:, 2] - rig.reference[foot, 2, 3]
        heel = sole & (reach < 0.23 * reach[sole].max())
        low = skin_y[:, heel].min(axis=1) < 0.012
        speed = np.linalg.norm(np.diff(ankle[:, [0, 2]], axis=0), axis=1) * 60
        planted = low[:-1] & low[1:] & (speed < 0.06)
        if mode == 'walk':
            assert 0.25 < planted.mean() < 0.80
            assert ankle[-1, 2] - ankle[0, 2] > 0.75
        else:
            assert planted.mean() > 0.95


@pytest.mark.skipif(
    os.environ.get('STREP_TEST_KIMODO_MPS') != '1',
    reason='Requires the optional local SprongMotion and Kimodo workers and gray mannequins',
)
@pytest.mark.parametrize('body', ['male', 'female'])
@pytest.mark.parametrize(
    'mode,prompt',
    [
        ('idle', 'A person stays still in a low crouch.'),
        ('walk', 'A person walks forward while crouching low.'),
    ],
)
def test_crouch_export(body, mode, prompt, tmp_path):
    target, profile = comparison_rigs()[body]
    motion = sprong_motion.generate(prompt, 3, 7)
    output = tmp_path / 'crouch.glb'
    receipt = export_refined_motion(target, profile, motion, output)
    assert receipt['fps'] == 60 and receipt['frames'] == 180
    floor = receipt['floor']
    assert floor['sample_hz'] == 240 and floor['samples'] == 721
    assert floor['margin_m'] == 0.006 and floor['minimum_y_m'] >= 0.00599
    _check_crouch(output, receipt['animation_index'], mode)
