"""Append a motion clip to a mapped GLB and verify every stored pose."""
import copy
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace

import numpy as np
from scipy.spatial.transform import Rotation

from gltf_tools import append_accessor, authored_animation, local_matrix, write_glb
from native_rig_transfer import KEY_MATRIX_LIMIT, preserves_target
from native_support_clock import NativeSupportSampler
from prompt_mesh_floor import fit_floor, verify_floor
from retarget_rig import resolve_profile, transfer
from rig_asset import RigAsset
from strep import sha256


# SprongMotion v1.1 uses HumanML's 22-joint hierarchy. Its ankle drives the
# foot, and its "foot" joint is the terminal toe. Keep anatomical sides intact.
JOINTS = ('pelvis', 'l_hip', 'r_hip', 'spine1', 'l_knee', 'r_knee', 'spine2',
          'l_ankle', 'r_ankle', 'spine3', 'l_foot', 'r_foot', 'neck',
          'l_collar', 'r_collar', 'head', 'l_shoulder', 'r_shoulder',
          'l_elbow', 'r_elbow', 'l_wrist', 'r_wrist')
PARENTS = (-1, 0, 0, 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 9, 9, 12, 13, 14, 16, 17, 18, 19)
ROLES = {
    'Hips': 'pelvis', 'Spine2': 'spine2', 'Chest': 'spine3', 'Neck1': 'neck', 'Head': 'head',
    'LeftLeg': 'l_hip', 'LeftShin': 'l_knee', 'LeftFoot': 'l_ankle', 'LeftToeBase': 'l_foot',
    'RightLeg': 'r_hip', 'RightShin': 'r_knee', 'RightFoot': 'r_ankle', 'RightToeBase': 'r_foot',
    'LeftArm': 'l_shoulder', 'LeftForeArm': 'l_elbow', 'LeftHand': 'l_wrist',
    'RightArm': 'r_shoulder', 'RightForeArm': 'r_elbow', 'RightHand': 'r_wrist',
}


def _source_pose(motion):
    """Match upstream FK: parent world rotation turns each child's clip offset."""
    if (tuple(motion['joint_names']) != JOINTS or not np.array_equal(motion['parents'], PARENTS)
            or motion['fps'] != 20):
        raise ValueError('Expected the SprongMotion 22-joint skeleton at 20 fps')
    root = np.asarray(motion['root_positions'], dtype=float)
    if root.ndim != 2 or root.shape[1] != 3 or not 2 <= len(root) <= 200:
        raise ValueError('Expected a bounded clip of complete root positions')
    frames = len(root)
    offsets = np.asarray(motion['rest_offsets'], dtype=float)
    local = np.asarray(motion['local_rotations'], dtype=float)
    observed = np.asarray(motion['joint_positions'], dtype=float)
    if (offsets.shape != (22, 3) or local.shape != (frames, 22, 4)
            or observed.shape != (frames, 22, 3)
            or not all(np.isfinite(a).all() for a in (root, offsets, local, observed))
            or not np.allclose(np.linalg.norm(local, axis=-1), 1, atol=1e-4, rtol=0)):
        raise ValueError('Expected complete finite SprongMotion offsets, joints and unit XYZW rotations')
    if not np.allclose(root, observed[:, 0], atol=1e-5, rtol=0):
        raise ValueError('Generated root differs from its moving pelvis')
    rest = np.zeros_like(offsets)
    world = Rotation.from_quat(local.reshape(-1, 4)).as_matrix().reshape(frames, 22, 3, 3)
    posed = np.empty_like(observed)
    posed[:, 0] = root
    for joint, parent in enumerate(PARENTS[1:], 1):
        rest[joint] = rest[parent] + offsets[joint]
        posed[:, joint] = posed[:, parent] + world[:, parent] @ offsets[joint]
        world[:, joint] = world[:, parent] @ world[:, joint]
    # Published joints can change bone length frame to frame. Upstream's BVH
    # uses these clip-median offsets. Report the distance separately from export fidelity.
    discrepancy = np.linalg.norm(posed - observed, axis=-1)
    indices = [JOINTS.index(joint) for joint in ROLES.values()]
    skeleton = SimpleNamespace(bone_order_names=list(ROLES), neutral_joints=rest[indices])
    return skeleton, dict(root_positions=root, global_rot_mats=world[:, indices]), discrepancy


def _append_tracks(rig, label, times, translations, rotations):
    document = copy.deepcopy(rig.document)
    binary = bytearray(rig.binary)
    animation = authored_animation(label)
    accessor = append_accessor(document, binary, times, 'SCALAR')
    for node in translations:
        entry = document['nodes'][node]
        if 'matrix' in entry:
            matrix = local_matrix(entry)
            del entry['matrix']
            entry.update(translation=matrix[:3, 3].tolist(),
                         rotation=Rotation.from_matrix(matrix[:3, :3]).as_quat().tolist(), scale=[1, 1, 1])
        for path, values, kind in (('translation', translations[node], 'VEC3'), ('rotation', rotations[node], 'VEC4')):
            output = append_accessor(document, binary, values, kind)
            animation['channels'].append(dict(sampler=len(animation['samplers']), target=dict(node=node, path=path)))
            animation['samplers'].append(dict(input=accessor, output=output, interpolation='LINEAR'))
    document.setdefault('animations', []).append(animation)
    return document, binary


def export_motion(character_path, profile_dict, motion, output_glb, *, ground=True, plant_feet=True):
    """Transfer Sprong's absolute pelvis in metres, scaled to the target legs plus profile offset."""
    character_path, output_glb = Path(character_path), Path(output_glb)
    if output_glb.exists():
        raise FileExistsError(output_glb)
    if sha256(character_path) != profile_dict.get('character_sha256'):
        raise ValueError('Saved mapping belongs to a different character')
    rig = RigAsset.load(character_path)
    mapping, offset = resolve_profile(rig, profile_dict)
    expected, translations, rotations, mesh, floor, scale, discrepancy = fit_draft(
        rig, mapping, offset, profile_dict, motion, ground=ground, plant_feet=plant_feet)
    report = publish_motion(rig, mapping, motion, output_glb, expected, translations, rotations,
                            mesh, floor)
    report['leg_scale'] = scale
    report['fidelity'].update(source_fk_mean_joint_error_m=float(discrepancy.mean()),
                              source_fk_maximum_joint_error_m=float(discrepancy.max()))
    return report


def fit_draft(rig, mapping, offset, profile_dict, motion, *, ground=True, plant_feet=True):
    """Fit the SprongMotion draft in memory for export or further refinement."""
    skeleton, source, discrepancy = _source_pose(motion)
    timed = 'segments' in motion
    if timed:
        # A sampled frame owns one playback interval. glTF ends at the last
        # key, so hold the last sample through the requested timeline end.
        source = {key: np.concatenate((values, values[-1:])) for key, values in source.items()}
    expected, translations, rotations, scale, _ = transfer(
        rig, source, skeleton, mapping, offset, profile_dict.get('axis_alignment_xyzw'))
    mesh = floor = None
    if ground:
        expected, translations, rotations, mesh, floor = fit_floor(
            rig, mapping, translations, rotations, motion, scale, plant_feet=plant_feet)
    return expected, translations, rotations, mesh, floor, scale, discrepancy


def publish_motion(rig, mapping, motion, output_glb, expected, translations, rotations, mesh, floor):
    """Serialize and check target-space keys before publishing a new clip."""
    timed = 'segments' in motion
    frames = len(expected) - int(timed)
    times = np.arange(len(expected), dtype=np.float32) / motion['fps']
    document, binary = _append_tracks(rig, motion['prompt'], times, translations, rotations)
    index = len(document['animations']) - 1
    if timed:
        document['animations'][index]['extras']['strep_timeline'] = dict(
            fps=motion['fps'], frames=frames, segments=motion['segments'])
    output_glb.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output_glb.parent) as temp:
        candidate = Path(temp) / 'candidate.glb'
        write_glb(candidate, document, binary, preserve_buffer_metadata=True)
        decoded = RigAsset.load(candidate)
        if not preserves_target(rig, decoded, mapping):
            raise ValueError('Export changed the original character or its animation library')
        sampler = NativeSupportSampler(decoded.document, decoded.binary, index)
        if any(not np.array_equal(c[2], times) for c in sampler.channels):
            raise ValueError('Serialized animation time keys differ from the generated clip')
        error = max(float(np.max(np.abs(sampler.sample(float(t)) - pose)))
                    for t, pose in zip(times, expected))
        if not np.isfinite(error) or error > KEY_MATRIX_LIMIT:
            raise ValueError('Serialized target poses differ from the transfer')
        if mesh is not None:
            floor.update(verify_floor(mesh, decoded, sampler, times, fps=motion['fps']))
        # Publish only a fully checked file; never overwrite another writer or the input.
        os.link(candidate, output_glb)
    report = dict(animation_index=index, frames=frames, fps=motion['fps'], last_key_time_s=float(times[-1]),
                  fidelity=dict(passed=True, original_target_payload_preserved=True, samples=len(times),
                                maximum_key_matrix_component_error=error, key_matrix_limit=KEY_MATRIX_LIMIT))
    if mesh is not None:
        report['floor'] = floor
    if timed:
        report['segments'] = motion['segments']
    return report
