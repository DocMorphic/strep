"""Replay a timed squat on the two local gray mannequins after GLB export."""

import os
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import segmented_motion
from measure_run_roll import skin_owner
from native_support_clock import NativeSupportSampler
from prompt_mannequins import comparison_rigs
from prompt_refinement import export_refined_motion
from rig_asset import RigAsset


def _check_recovery(path, index):
    rig = RigAsset.load(path)
    sampler = NativeSupportSampler(rig.document, rig.binary, index)
    assert sampler.duration == 3.0
    timeline = rig.document['animations'][index]['extras']['strep_timeline']
    assert timeline['fps'] == 60 and timeline['frames'] == 180
    assert [s['start_frame'] for s in timeline['segments']] == [0, 36, 108]
    poses = np.stack([sampler.sample(t) for t in np.arange(181) / 60])
    ids = {node['name']: i for i, node in enumerate(rig.document['nodes'])}
    heights = poses[:, ids['pelvis'], 1, 3]
    bottom = int(np.argmin(heights))
    assert bottom == 108  # Stand-up cue at 1.8 s.
    assert min(heights[0], heights[-1]) - heights[bottom] > 0.50

    # Measure progress by recovered height, independent of the speed of the rise.
    progress = (heights[bottom:] - heights[bottom]) / (heights[-1] - heights[bottom])
    halfway = bottom + np.flatnonzero(progress >= 0.50)[0]
    late = bottom + np.flatnonzero(progress >= 0.75)[0]
    owner = skin_owner(rig)
    bind = rig.vertices(rig.reference)
    skin_y = np.stack([rig.vertices(pose)[:, 1] for pose in poses])
    for side in ('_l', '_r'):
        arm = (
            poses[halfway, ids['lowerarm' + side], :3, 3]
            - poses[halfway, ids['upperarm' + side], :3, 3]
        )
        # These mannequins face +Z. Both arms should still be reaching forward.
        assert np.degrees(np.arctan2(arm[2], -arm[1])) > 30

        hip, knee, ankle = [
            poses[late:, ids[role + side], :3, 3] for role in ('thigh', 'calf', 'foot')
        ]
        thigh, shin = knee - hip, ankle - knee
        bend = np.degrees(
            np.arctan2(np.linalg.norm(np.cross(thigh, shin), axis=1), (thigh * shin).sum(axis=1))
        )
        assert (bend - np.minimum.accumulate(bend)).max() < 2
        assert bend[-1] < 12

        # Include the shin's contribution to heel deformation through the actual skin.
        foot = ids['foot' + side]
        sole = np.isin(owner, [foot, ids['ball' + side]])
        reach = bind[:, 2] - rig.reference[foot, 2, 3]
        heel = sole & (reach < 0.23 * reach[sole].max())
        gaps = skin_y[:, heel].min(axis=1)
        assert gaps.min() >= 0.00599 and gaps.max() < 0.007


@pytest.mark.skipif(
    os.environ.get('STREP_TEST_KIMODO_MPS') != '1',
    reason='Requires the optional local SprongMotion and Kimodo workers and gray mannequins',
)
@pytest.mark.parametrize('body', ['male', 'female'])
def test_timed_squat_recovery_export(body, tmp_path):
    target, profile = comparison_rigs()[body]
    motion = segmented_motion.generate(
        [
            {'prompt': 'Stand still upright with arms at sides.', 'seconds': 0.6},
            {'prompt': 'Bend both knees and squat down low.', 'seconds': 1.2},
            {'prompt': 'Stand back up straight.', 'seconds': 1.2},
        ],
        7,
    )
    output = tmp_path / 'squat.glb'
    receipt = export_refined_motion(target, profile, motion, output)
    floor = receipt['floor']
    assert floor['sample_hz'] == 240 and floor['samples'] == 721
    assert floor['margin_m'] == 0.006 and floor['minimum_y_m'] >= 0.00599
    _check_recovery(output, receipt['animation_index'])
