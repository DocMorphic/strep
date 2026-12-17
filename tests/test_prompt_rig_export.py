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


def pitch_motion(angles, heights):
    """Rigid rotation about the pelvis. A clear pair of endpoints can hide a collision."""
    motion = source_motion()
    root = np.column_stack((np.linspace(0, .3, len(angles)), heights, np.arange(len(angles)) / 10))
    local = np.tile([0., 0., 0., 1.], (len(angles), 22, 1))
    pitch = Rotation.from_euler('x', angles, degrees=True)
    local[:, 0] = pitch.as_quat()
    relative = motion['joint_positions'][0] - motion['root_positions'][0]
    motion.update(root_positions=root, local_rotations=local,
                  joint_positions=root[:, None] + relative @ pitch.as_matrix().transpose(0, 2, 1))
    return motion


def inspect_export(path, profile):
    rig = RigAsset.load(path)
    mapping, _ = resolve_profile(rig, profile)
    sampler = NativeSupportSampler(rig.document, rig.binary, len(rig.document['animations']) - 1)
    return rig, mapping, sampler


def stance_motion(heights, travel=0.):
    motion = pitch_motion(np.zeros(len(heights)), heights)
    roots = motion['root_positions']
    delta = np.zeros_like(roots)
    delta[:, 0] = np.linspace(0, travel, len(heights)) - roots[:, 0]
    delta[:, 2] = -roots[:, 2]
    roots += delta
    motion['joint_positions'] += delta[:, None]
    return motion


def test_stance_reduces_slip_on_skin_preserving_path_raised_leg_and_hold(tmp_path):
    character, profile_path = fixture(tmp_path, 'hero', helpers=True, reverse=True, axes=27, optional=False)
    profile = read(profile_path)
    motion = stance_motion([.85] * 20, travel=.05)
    motion['segments'] = [
        dict(prompt='kick', seconds=.5, start_frame=0, end_frame=10, seed=5),
        dict(prompt='hold', seconds=.5, start_frame=10, end_frame=20, seed=6)]
    # One leg is held forward. Preserve its authored orientation even while the
    # standing foot is sliding slowly enough to trigger the contact fit.
    hip, *leg = [motion['joint_names'].index('r_' + joint) for joint in ('hip', 'knee', 'ankle', 'foot')]
    raise_leg = Rotation.from_euler('x', -90, degrees=True)
    motion['local_rotations'][:, hip] = raise_leg.as_quat()
    joints = motion['joint_positions']
    pivot = joints[:, hip:hip+1]
    joints[:, leg] = pivot + (joints[:, leg] - pivot) @ raise_leg.as_matrix().T
    before, after = tmp_path / 'before.glb', tmp_path / 'after.glb'
    exporter.export_motion(character, profile, motion, before, plant_feet=False)
    result = exporter.export_motion(character, profile, motion, after)
    assert result['floor']['foot_contact']['intervals'] == {'Left': 19, 'Right': 0}
    rig, mapping, original = inspect_export(before, profile)
    saved, _, corrected = inspect_export(after, profile)
    shoe = np.asarray(rig.joints)[rig.primitives[0]['joints'][:, 0]] == mapping['LeftFoot']
    assert shoe.sum() == 3
    travel = []
    for t in np.linspace(0., 1., 121):
        a, b = original.sample(t), corrected.sample(t)
        vertices = saved.vertices(b)
        assert vertices[:, 1].min() >= 0.
        travel.append([v[shoe, 0].mean() for v in (rig.vertices(a), vertices)])
        np.testing.assert_allclose(a[mapping['Hips'], [0, 2], 3], b[mapping['Hips'], [0, 2], 3], atol=1e-6)
        for role in ('RightLeg', 'RightShin', 'RightFoot', 'Head'):
            np.testing.assert_allclose(a[mapping[role], :3, :3], b[mapping[role], :3, :3], atol=1e-6)
        for parent, child in (('LeftLeg', 'LeftShin'), ('LeftShin', 'LeftFoot')):
            lengths = [np.linalg.norm(p[mapping[child], :3, 3] - p[mapping[parent], :3, 3]) for p in (a, b)]
            assert lengths[0] == pytest.approx(lengths[1], abs=1e-6)
    prior, fitted = abs(np.diff(travel, axis=0)).sum(axis=0)
    assert prior > .05 and fitted < .4 * prior
    np.testing.assert_array_equal(corrected.sample(1.), corrected.sample(float(np.float32(.95))))


def test_standing_rig_can_settle_when_the_reference_feet_are_high(tmp_path):
    character, profile = fixture(tmp_path, 'hero')
    destination = tmp_path / 'stand.glb'
    receipt = exporter.export_motion(character, read(profile), stance_motion([.97] * 10), destination)
    assert receipt['floor']['maximum_lowering_m'] > .10 * receipt['leg_scale']
    saved, _, sampler = inspect_export(destination, read(profile))
    for t in (0., .2, .45):
        assert saved.vertices(sampler.sample(t))[:, 1].min() == pytest.approx(.006, abs=.0001)


def test_jump_keeps_scaled_clearance_between_two_foot_supports(tmp_path):
    character, profile_path = fixture(tmp_path, 'hero')
    profile = read(profile_path)
    motion = stance_motion([.77]*5 + [.80, .83, .88, .91, .88, .83, .80] + [.77]*5)
    before, after = tmp_path / 'before.glb', tmp_path / 'after.glb'
    exporter.export_motion(character, profile, motion, before, plant_feet=False)
    result = exporter.export_motion(character, profile, motion, after)
    rig, _, original = inspect_export(before, profile)
    saved, _, corrected = inspect_export(after, profile)
    lift = result['floor']['foot_contact']['source_flight_scaled_m']
    assert lift == pytest.approx(.14 * result['leg_scale'])
    assert rig.vertices(original.sample(.4))[:, 1].min() < lift
    assert saved.vertices(corrected.sample(.4))[:, 1].min() >= lift
    for t in (0., .8):
        assert 0. <= saved.vertices(corrected.sample(t))[:, 1].min() < .01


def test_slow_apex_of_short_hop_is_not_double_support(tmp_path):
    character, profile_path = fixture(tmp_path, 'hero')
    heights = [.85]*4 + [.885, .909, .909, .909, .885] + [.85]*4
    result = exporter.export_motion(character, read(profile_path), stance_motion(heights), tmp_path / 'hop.glb')
    contact = result['floor']['foot_contact']
    assert contact['source_flight_scaled_m'] == pytest.approx(.059 * result['leg_scale'])
    assert contact['intervals'] == {'Left': 6, 'Right': 6}


def test_missing_shoe_geometry_falls_back_to_floor_only(tmp_path):
    from prompt_foot_contact import fit_feet
    from prompt_mesh_floor import MeshFloor

    character, profile = fixture(tmp_path, 'hero', optional=False)
    rig = RigAsset.load(character)
    mapping, _ = resolve_profile(rig, read(profile))
    # Bind the left shoe to the shin instead. The mapped foot has no surface.
    joints = rig.primitives[0]['joints']
    left = list(rig.joints).index(mapping['LeftFoot'])
    rig.primitives[0]['joints'] = np.where(joints == left, list(rig.joints).index(mapping['LeftShin']), joints)
    world = np.repeat(rig.reference[None], 8, axis=0)
    rotations = {}
    fitted, report, allowance, flight = fit_feet(
        rig, mapping, MeshFloor(rig, mapping['Hips']), world, rotations, stance_motion([.85]*8), 1.)
    assert fitted is rotations and report is None
    assert not allowance.any() and not flight.any()


def test_nearly_straight_knee_does_not_flip_across_the_leg():
    from prompt_foot_contact import _leg_turns

    poses = np.tile(np.eye(4), (2, 3, 1, 1))
    poses[:, 0, 1, 3] = 1.
    poses[:, 1, 1, 3] = .5
    poses[:, 1, 2, 3] = [-1e-8, 1e-8]
    turns = _leg_turns(poses, [0, 1, 2], np.tile([0., .07, 0.], (2, 1)))
    for turn in turns:
        np.testing.assert_allclose(turn[0], turn[1], atol=1e-5)


@pytest.mark.parametrize('heights', [[1.25] * 8, [.85, .85]])
def test_airborne_and_isolated_support_keep_floor_only_result(tmp_path, heights):
    character, profile_path = fixture(tmp_path, 'hero')
    motion = stance_motion(heights)
    before, after = tmp_path / 'before.glb', tmp_path / 'after.glb'
    exporter.export_motion(character, read(profile_path), motion, before, plant_feet=False)
    result = exporter.export_motion(character, read(profile_path), motion, after)
    assert 'foot_contact' not in result['floor']
    assert sha256(before) == sha256(after)


def test_pivot_uses_same_material_point_even_when_lowest_vertex_changes_batch():
    from scipy import sparse
    from prompt_foot_contact import _shoe_travel

    poses = np.tile(np.eye(4), (2, 2, 1, 1))
    poses[1, 0, 1, 3] = .05
    poses[0, 1, 1, 3] = .02
    poses[:, 1, 0, 3] = [.20, .21]
    skin = sparse.csr_matrix((np.ones(2049), (np.arange(2049), [3]*2048 + [7])), shape=(2049, 8))
    height, travel = _shoe_travel(skin, poses)
    np.testing.assert_array_equal(height, [0., 0.])
    np.testing.assert_allclose(travel, [[.01, 0.]])


def test_run_score_counts_hovering_shoes_and_double_support():
    from check_prompt_floor import run_contact_stats

    data = dict(hz=120, foot_samples={
        'Left': dict(minimum_y_m=[.08]*6, distance_m=[.002]*6),
        'Right': dict(minimum_y_m=[.01]*6, distance_m=[0.]*6)})
    stats, schedule = run_contact_stats(data, {'Left': [True], 'Right': [True]})
    assert stats['samples'] == 12 and stats['above_3cm'] == 6
    assert stats['mean_slide_m_s'] == pytest.approx(.12)
    assert stats['mean_gap_m'] == pytest.approx(.045)
    assert schedule[0]['side'] == 'Left' and schedule[6] is None


def test_grounding_catches_between_key_dip_and_uses_world_up(tmp_path):
    character, profile_path = fixture(tmp_path, 'hero', helpers=True, reverse=True, axes=34)
    profile = read(profile_path)
    motion = pitch_motion([-60, 60, -60], [.7, .7, .7])
    raw, fixed = tmp_path / 'raw.glb', tmp_path / 'fixed.glb'
    exporter.export_motion(character, profile, motion, raw, ground=False)
    report = exporter.export_motion(character, profile, motion, fixed)
    rig, mapping, original = inspect_export(raw, profile)
    saved, _, corrected = inspect_export(fixed, profile)
    assert min(rig.vertices(original.sample(t))[:, 1].min() for t in (0., .05, .1)) > 0.
    assert rig.vertices(original.sample(.025))[:, 1].min() < -.1
    assert report['floor']['maximum_lift_m'] > .1
    assert report['floor']['maximum_pose_retime_s'] == 0.
    assert report['floor']['samples'] == 25
    assert report['floor']['minimum_y_m'] >= 0.
    for t in np.linspace(0., .1, 97):
        a, b = original.sample(t), corrected.sample(t)
        assert saved.vertices(b)[:, 1].min() >= 0.
        np.testing.assert_allclose(a[:, :3, :3], b[:, :3, :3], atol=1e-6)
        np.testing.assert_allclose(a[mapping['Hips'], [0, 2], 3], b[mapping['Hips'], [0, 2], 3], atol=1e-6)


def test_deep_contact_eases_inside_part_preserving_air_and_final_hold(tmp_path):
    character, profile_path = fixture(tmp_path, 'hero', axes=22)
    profile = read(profile_path)
    frames = np.arange(60)
    angles = np.interp(frames, [25, 30, 35], [0, 180, 360])
    heights = np.interp(frames, [0, 10, 20, 29, 34, 40], [1., 1.7, 1., .15, .16, 1.])
    motion = pitch_motion(angles, heights)
    motion['segments'] = [dict(prompt=part, start_frame=i*20, end_frame=(i+1)*20, seconds=1., seed=5+i)
                          for i, part in enumerate(['jump', 'flip', 'stand'])]
    raw, fixed = tmp_path / 'raw.glb', tmp_path / 'fixed.glb'
    exporter.export_motion(character, profile, motion, raw, ground=False)
    report = exporter.export_motion(character, profile, motion, fixed)
    _, mapping, original = inspect_export(raw, profile)
    saved, _, corrected = inspect_export(fixed, profile)
    assert report['floor']['maximum_pose_retime_s'] > 0.
    assert report['floor']['maximum_lift_m'] > .2
    assert report['segments'] == motion['segments']
    for node, path, times, values, _ in corrected.channels:
        np.testing.assert_array_equal(values[-1], values[-2])
        assert times[-1] == 3.
    for t in (0., .5, 1., 2., 2.5, 3.):
        np.testing.assert_allclose(corrected.sample(t), original.sample(t), atol=1e-6)
    poses = np.stack([corrected.sample(t) for t in np.linspace(1., 2., 121)])
    assert np.any(poses[:, mapping['Head'], 1, 3] < poses[:, mapping['Hips'], 1, 3])
    assert min(saved.vertices(pose)[:, 1].min() for pose in poses) >= 0.


def test_geometry_uses_mixed_skin_weights_and_rigid_attachments(tmp_path):
    from prompt_mesh_floor import MeshFloor

    character, profile_path = fixture(tmp_path, 'hero', helpers=True)
    rig = RigAsset.load(character)
    mapping, _ = resolve_profile(rig, read(profile_path))
    hips = mapping['Hips']
    wrapper = rig.parents[hips]
    # Add a second influence outside the pelvis hierarchy and a rigid mesh.
    rig.joints = [*rig.joints, wrapper]
    rig.inverse = np.concatenate((rig.inverse, np.linalg.inv(rig.reference[wrapper])[None]))
    part = rig.primitives[0]
    part['joints'][:, 1] = len(rig.joints) - 1
    part['weights'][:, :2] = [.25, .75]
    rig.primitives.append(dict(node=hips, positions=np.array([[0., .1, 0.]]), joints=None, weights=None))
    floor = MeshFloor(rig, hips)
    np.testing.assert_allclose(floor.response[:-1], .25)
    assert floor.response[-1] == 1.
    poses = np.repeat(rig.reference[None], 2, axis=0)
    poses[1, hips, 1, 3] -= 2.
    observed, required = floor.measure(poses)
    for i, pose in enumerate(poses):
        y = rig.vertices(pose)[:, 1]
        assert observed[i] == pytest.approx(y.min())
        assert required[i] == pytest.approx(.006 - np.min(y / floor.response))
    rig.primitives[-1].update(node=wrapper, positions=np.array([[0., -5., 0.]]))
    with pytest.raises(ValueError, match='outside the mapped hips'):
        MeshFloor(rig, hips).measure(poses)


def test_grounding_rejects_interpolation_change_before_publication(tmp_path, monkeypatch):
    character, profile_path = fixture(tmp_path, 'hero')
    original_write = exporter.write_glb

    def changed(path, doc, binary, **kwargs):
        doc['animations'][-1]['samplers'][0]['interpolation'] = 'STEP'
        original_write(path, doc, binary, **kwargs)

    monkeypatch.setattr(exporter, 'write_glb', changed)
    output = tmp_path / 'failed.glb'
    with pytest.raises(ValueError, match='interpolation'):
        exporter.export_motion(character, read(profile_path), source_motion(), output)
    assert not output.exists()
