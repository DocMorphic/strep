"""Model-free target export checks with an asymmetric pose and a travelling root."""
from pathlib import Path
import sys

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import prompt_rig_export as exporter
from native_support_clock import NativeSupportSampler
from retarget_rig import resolve_profile
from rig_asset import RigAsset
from strep import read, sha256
from test_native_rig_transfer import fixture


def source_motion():
    names = list(exporter.JOINTS)
    parents = list(exporter.PARENTS)
    offsets = np.array([
        [0,0,0], [.09,-.05,0], [-.09,-.05,0], [0,.12,0], [0,-.4,0], [0,-.4,0],
        [0,.12,0], [0,-.4,0], [0,-.4,0], [0,.12,0], [0,0,.12], [0,0,.12],
        [0,.12,0], [.08,.12,0], [-.08,.12,0], [0,.14,0], [.08,0,0], [-.08,0,0],
        [.26,0,0], [-.26,0,0], [.23,0,0], [-.23,0,0]], dtype=float)
    roots = np.array([[0,.9,0], [.1,.92,.3], [.2,.88,.6]])
    rotations = np.tile([0.,0.,0.,1.], (3,22,1))
    rotations[1:, 0] = Rotation.from_euler('y', [25, 50], degrees=True).as_quat()
    rotations[1:, names.index('l_shoulder')] = Rotation.from_euler('z', [25, 60], degrees=True).as_quat()
    rotations[1:, names.index('l_elbow')] = Rotation.from_euler('y', [-10, -20], degrees=True).as_quat()
    positions = np.empty((3,22,3))
    # Work up each joint's own ancestor chain independently of the exporter's
    # parent-first world-matrix accumulation.
    for f, root in enumerate(roots):
        for j in range(len(names)):
            point = np.zeros(3)
            node = j
            while parents[node] >= 0:
                point = Rotation.from_quat(rotations[f, parents[node]]).apply(offsets[node] + point)
                node = parents[node]
            positions[f,j] = root + point
    return dict(prompt='turn and lift the left arm', seed=5, joint_names=names, parents=parents,
                rest_offsets=offsets, fps=20, root_positions=roots, local_rotations=rotations,
                joint_positions=positions)


def test_preserves_existing_library_side_and_absolute_scaled_travel(tmp_path):
    character, profile_path = fixture(tmp_path, 'hero', helpers=True, axes=27, size=1.3)
    rig = RigAsset.load(character)
    rig.document['buffers'][0]['name'] = 'authored embedded buffer'
    exporter.write_glb(character, rig.document, rig.binary, preserve_buffer_metadata=True)
    profile = read(profile_path)
    profile.update(character_sha256=sha256(character), world_offset_m=[.4,.05,-.2])
    motion = source_motion()
    destination = tmp_path / 'animated.glb'
    result = exporter.export_motion(character, profile, motion, destination)
    assert result['animation_index'] == 1
    assert result['frames'] == 3 and result['fps'] == 20
    assert result['fidelity']['passed'] and result['fidelity']['source_fk_maximum_joint_error_m'] < 1e-12
    assert sha256(character) == profile['character_sha256']
    saved = RigAsset.load(destination)
    assert saved.binary[:len(rig.binary)] == rig.binary
    assert saved.document['animations'][0] == rig.document['animations'][0]
    assert saved.document['buffers'][0]['name'] == 'authored embedded buffer'
    mapping, offset = resolve_profile(saved, profile)
    reader = NativeSupportSampler(saved.document, saved.binary, result['animation_index'])
    for f, root in enumerate(motion['root_positions']):
        pose = reader.sample(float(np.float32(f / 20)))
        np.testing.assert_allclose(pose[mapping['Hips'],:3,3], root * result['leg_scale'] + offset, atol=1e-6)
        for side, prefix in [('Left', 'l_'), ('Right','r_')]:
            for a,b,source_a,source_b in [('Arm','ForeArm','shoulder','elbow'), ('ForeArm','Hand','elbow','wrist')]:
                line = pose[mapping[side+b],:3,3] - pose[mapping[side+a],:3,3]
                source = motion['joint_positions'][f]
                direction = source[motion['joint_names'].index(prefix+source_b)] - source[motion['joint_names'].index(prefix+source_a)]
                np.testing.assert_allclose(line/np.linalg.norm(line), direction/np.linalg.norm(direction), atol=1e-6)
    with pytest.raises(FileExistsError):
        exporter.export_motion(character, profile, motion, destination)


@pytest.mark.parametrize('bad', ['mapping','hierarchy','rotation','root','time'])
def test_bad_inputs_never_publish_asset(tmp_path, bad):
    character, profile_path = fixture(tmp_path, 'hero')
    profile = read(profile_path)
    motion = source_motion()
    if bad == 'mapping': profile['character_sha256'] = '0'*64
    if bad == 'hierarchy': motion['parents'][3] = 2
    if bad == 'rotation': motion['local_rotations'][-1,-1] = 0
    if bad == 'root': motion['joint_positions'][0,0,1] += .2
    if bad == 'time': motion['fps'] = 30
    with pytest.raises(ValueError):
        exporter.export_motion(character, profile, motion, tmp_path/'result.glb')
    assert not (tmp_path/'result.glb').exists()


def test_rejects_modified_export_before_publication(tmp_path, monkeypatch):
    character, profile_path = fixture(tmp_path, 'hero')
    original_write = exporter.write_glb
    def changed(path, doc, binary, **kwargs):
        doc['animations'][0]['name'] = 'wrong'
        original_write(path, doc, binary, **kwargs)
    monkeypatch.setattr(exporter,'write_glb',changed)
    with pytest.raises(ValueError,match='original character'):
        exporter.export_motion(character, read(profile_path), source_motion(), tmp_path/'result.glb')
    assert not (tmp_path/'result.glb').exists()


def test_timed_glb_carries_schedule_and_holds_last_frame_to_exact_end(tmp_path):
    character, profile = fixture(tmp_path, 'hero')
    motion = source_motion()
    # Repeat the first two source frames for a half second apiece.
    for key in ('root_positions', 'local_rotations', 'joint_positions'):
        motion[key] = np.repeat(motion[key][:2], 10, axis=0)
    motion['segments'] = [
        dict(prompt='stand', seconds=.5, start_frame=0, end_frame=10, seed=5),
        dict(prompt='reach', seconds=.5, start_frame=10, end_frame=20, seed=6)]
    destination = tmp_path / 'timed.glb'
    result = exporter.export_motion(character, read(profile), motion, destination)
    saved = RigAsset.load(destination)
    animation = saved.document['animations'][result['animation_index']]
    assert animation['extras']['strep_timeline'] == dict(fps=20, frames=20, segments=motion['segments'])
    assert result['frames'] == 20 and result['fidelity']['samples'] == 21
    assert result['segments'] == motion['segments'] and result['last_key_time_s'] == 1.
    reader = NativeSupportSampler(saved.document, saved.binary, result['animation_index'])
    for channel in reader.channels:
        np.testing.assert_array_equal(channel[2], np.arange(21, dtype=np.float32) / 20)
    np.testing.assert_array_equal(reader.sample(1.), reader.sample(float(np.float32(.95))))
