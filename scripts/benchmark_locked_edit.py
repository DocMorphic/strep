"""Measure a middle-action edit on two five-second KayKit Skeleton Minion GLBs.

Both files must come from the same 2 / 1.5 / 1.5 s Studio timeline, with only
the middle prompt changed. Every result is measured from the exported GLB.
"""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import tempfile

import numpy as np
from scipy.spatial.transform import Rotation

from gltf_tools import append_accessor, write_glb
from native_support_clock import NativeSupportSampler
from retarget_rig import resolve_profile
from rig_asset import RigAsset
from rig_floor_comparison import compare
from strep import ROOT, read, sha256


# Studio retains this complete embedded buffer from Skeleton_Minion.glb.
ORIGINAL_BUFFER_SIZE = 2372320
ORIGINAL_BUFFER_SHA256 = '80ca99c3f0decf0cc780b1bfe0a814ea413bb40f7238a8f5848939250bb6046d'
ANIMATION_INDEX = 95
FPS = 20
TIMES = np.arange(101, dtype=np.float32) / FPS


def decode(rig):
    if (len(rig.joints) != 41 or len(rig.document['animations']) != ANIMATION_INDEX + 1
            or hashlib.sha256(rig.binary[:ORIGINAL_BUFFER_SIZE]).hexdigest() != ORIGINAL_BUFFER_SHA256):
        raise ValueError('Expected the KayKit Skeleton Minion with one appended Studio animation.')
    sampler = NativeSupportSampler(rig.document, rig.binary, ANIMATION_INDEX)
    tracks = {}
    for node, path, times, values, mode in sampler.channels:
        if mode != 'LINEAR' or not np.array_equal(times, TIMES) or path not in ('rotation', 'translation'):
            raise ValueError('Expected 101 linear position and rotation keys over five seconds.')
        tracks[node, path] = values
    keys = TIMES.astype(float)
    clock = np.sort(np.r_[keys, (keys[1:] + keys[:-1]) / 2])
    return tracks, np.stack([sampler.sample(t) for t in clock])


def check_character(original, other):
    for field in ('meshes', 'skins', 'nodes', 'materials', 'textures', 'images'):
        if original.document[field] != other.document[field]:
            raise ValueError(f'Character {field} changed.')
    if original.document['animations'][:ANIMATION_INDEX] != other.document['animations'][:ANIMATION_INDEX]:
        raise ValueError('The original animation library changed.')


def segments(rig):
    plan = rig.document['animations'][ANIMATION_INDEX]['extras']['strep_timeline']
    parts = plan['segments']
    spans = [(part['start_frame'], part['end_frame']) for part in parts]
    if plan['fps'] != FPS or plan['frames'] != 100 or spans != [(0, 40), (40, 70), (70, 100)]:
        raise ValueError('Expected 2 s run, 1.5 s roll and 1.5 s recovery.')
    return parts


def interpolate(a, b, weight, path):
    if path == 'rotation':
        start = Rotation.from_quat(a)
        delta = (start.inv() * Rotation.from_quat(b)).as_rotvec()
        return (start * Rotation.from_rotvec(weight[:, None] * delta)).as_quat()
    return (1 - weight[:, None]) * a + weight[:, None] * b


def render(source, original, edited, variant, path, original_hash, edited_hash):
    # Keep one extra key inside each locked boundary so the adjacent velocity
    # samples match. Apply a quintic envelope over the next 0.45 seconds.
    frames = np.arange(len(TIMES))
    distance = frames - 41
    if variant != 'prefix':
        distance = np.minimum(distance, 69 - frames)
    t = np.clip(distance / 9, 0, 1)
    weights = t**3 * (10 + t * (-15 + 6 * t))
    transition = (weights > 0) & (weights < 1)
    document, binary = copy.deepcopy(source.document), bytearray(source.binary)
    animation = document['animations'][ANIMATION_INDEX]
    animation['extras']['research_lock'] = dict(approved_sha256=original_hash,
        edited_sha256=edited_hash, variant=variant, protected_until_s=2.0)
    for channel in animation['channels']:
        target = channel['target']
        component = target['path']
        key = target['node'], component
        a, b = original[key], edited[key]
        values = a.copy()
        values[weights == 1] = b[weights == 1]
        values[transition] = interpolate(a[transition], b[transition], weights[transition], component)
        if variant == 'bridge':
            # Avoid following opposing poses during the exit by interpolating
            # from the last preserved edit to the guard key before recovery.
            u = np.arange(1, 9) / 9
            values[61:69] = interpolate(values[60], values[69], u * u * (3 - 2 * u), component)
        kind = 'VEC4' if component == 'rotation' else 'VEC3'
        animation['samplers'][channel['sampler']]['output'] = append_accessor(document, binary, values, kind)
    write_glb(path, document, binary, preserve_buffer_metadata=True)
    decoded = RigAsset.load(path)
    check_character(source, decoded)
    tracks, poses = decode(decoded)
    for key, values in tracks.items():
        for w, expected in ((0, original), (1, edited)):
            if not np.array_equal(expected[key][weights == w], values[weights == w]):
                raise ValueError('A protected or retained key changed during export.')
    return poses


def peak(values):
    return float(np.max(values))


def report(rig, mapping, world, original, raw):
    keys = world[::2]
    all_joints = rig.joints
    hips, head = mapping['Hips'], mapping['Head']
    drift = np.linalg.norm((world - original)[:, :, :3, 3], axis=-1)
    difference = np.linalg.norm((world - raw)[:, :, :3, 3], axis=-1)
    positions = keys[:, all_joints][:, :, :3, 3]
    velocity = np.diff(positions, axis=0) * FPS
    rotations = keys[:, all_joints, :3, :3]
    deltas = rotations[1:] @ rotations[:-1].swapaxes(-2, -1)
    angles = Rotation.from_matrix(deltas.reshape(-1, 3, 3)).as_rotvec().reshape(velocity.shape)
    angular_velocity = np.rad2deg(angles) * FPS

    def window(start, end):
        return dict(peak_joint_speed_m_s=peak(np.linalg.norm(velocity[start:end], axis=-1)),
                    peak_joint_angular_speed_deg_s=peak(np.linalg.norm(angular_velocity[start:end], axis=-1)))

    def join(frame):
        return dict(**window(frame - 1, frame + 1),
                    hip_speed_before_after_m_s=np.linalg.norm(
                        velocity[frame-1:frame+1, all_joints.index(hips)], axis=-1).tolist(),
                    peak_joint_velocity_jump_m_s=peak(np.linalg.norm(
                        velocity[frame] - velocity[frame-1], axis=-1)),
                    peak_joint_angular_velocity_jump_deg_s=peak(np.linalg.norm(
                        angular_velocity[frame] - angular_velocity[frame-1], axis=-1)))

    floor = np.array([rig.vertices(frame)[:, 1].min() for frame in world])
    return dict(
        approved_run_drift_m_18_mapped_keys=peak(drift[:80:2, list(mapping.values())]),
        approved_run_drift_m_41_skin_keys=peak(drift[:81:2, all_joints]),
        approved_run_drift_m_41_skin_midpoints=peak(drift[1:80:2, all_joints]),
        approved_run_matrix_max_delta=peak(abs(world[:81] - original[:81])),
        recovery_drift_from_approved_m=peak(drift[140:, all_joints]),
        recovery_drift_from_edited_m=peak(difference[140:, all_joints]),
        middle_roll_difference_from_approved_m=peak(drift[100:121, all_joints]),
        middle_roll_difference_from_edited_m=peak(difference[100:121, all_joints]),
        hip_final_xz_m=keys[-1, hips, [0, 2], 3].tolist(),
        upside_down_frames_recovery=int((keys[70:100, head, 1, 3] < keys[70:100, hips, 1, 3]).sum()),
        max_floor_depth_m=peak(np.maximum(-floor, 0.)),
        lowest_vertex_time_s=float(np.argmin(floor) / (2 * FPS)),
        first_blend_floor_depth_m=peak(np.maximum(-floor[80:101], 0.)),
        last_blend_floor_depth_m=peak(np.maximum(-floor[120:141], 0.)),
        at_2s=join(40), at_3_5s=join(70), first_blend=window(40, 50), last_blend=window(60, 70))


def contact_bound(rig, hips, times, lowest):
    """Bound the pelvis speed if a rigid translation alone must maintain roll contact."""
    sampler = NativeSupportSampler(rig.document, rig.binary, ANIMATION_INDEX)
    roll = (times >= 2.) & (times <= 3.5)
    clock = times[roll]
    pelvis = np.array([sampler.sample(t)[hips, 1, 3] for t in clock])
    # Each unchanged pose fixes the height difference between its hip and its
    # lowest vertex. With a [-1 cm, +3 cm] contact band, two poses can consume
    # at most 4 cm of this difference before the pelvis itself must move.
    height = pelvis - np.asarray(lowest)[roll]
    left, right = np.triu_indices(len(clock), k=1)
    speed = np.maximum(0., np.abs(height[right] - height[left]) - .04) / (clock[right] - clock[left])
    peak_pair = int(np.argmax(speed))
    return dict(minimum_peak_vertical_hip_speed_m_s=peak(speed),
                witness_s=[float(clock[left[peak_pair]]), float(clock[right[peak_pair]])],
                original_peak_vertical_hip_speed_m_s=peak(np.abs(np.diff(pelvis) / np.diff(clock))),
                assumed_lowest_vertex_y_band_m=[-.01, .03])


def benchmark(original, edited, output):
    if output.exists():
        raise FileExistsError('Choose a new directory for the experiment.')
    rig = RigAsset.load(original)
    candidate = RigAsset.load(edited)
    check_character(rig, candidate)
    mapping, _ = resolve_profile(rig, read(ROOT / 'assets/characters/kaykit-skeleton-minion/rig-profile.json'))
    approved_tracks, approved_poses = decode(rig)
    edited_tracks, raw = decode(candidate)
    required = {(node, component) for node in mapping.values() for component in ('translation', 'rotation')}
    if approved_tracks.keys() != required or edited_tracks.keys() != required:
        raise ValueError('Expected channels for the same 18 mapped bones.')
    a, b = segments(rig), segments(candidate)
    if a[1]['prompt'] == b[1]['prompt'] or [a[0], a[2]] != [b[0], b[2]] or a[1]['seed'] != b[1]['seed']:
        raise ValueError('Change the middle prompt only.')
    hashes = dict(original=sha256(original), edited=sha256(edited))
    results = dict(original=report(rig, mapping, approved_poses, approved_poses, raw),
                   unprotected=report(rig, mapping, raw, approved_poses, raw),
                   hashes=hashes, original_parts=a, edited_parts=b)
    output.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        staging = Path(temp)/'result'
        staging.mkdir()
        for variant in ('prefix', 'both', 'bridge'):
            path = staging/(variant + '.glb')
            poses = render(candidate, approved_tracks, edited_tracks, variant, path, hashes['original'], hashes['edited'])
            if not np.array_equal(poses[:83], approved_poses[:83]):
                raise ValueError('The run changed including its guard key.')
            if variant != 'prefix' and not np.array_equal(poses[138:], approved_poses[138:]):
                raise ValueError('The recovery changed including its guard key.')
            if not np.array_equal(poses[100:121], raw[100:121]):
                raise ValueError('The center of the generated roll changed.')
            results[variant] = report(rig, mapping, poses, approved_poses, raw)
            hashes[variant] = sha256(path)
        clock = np.linspace(0, 5, 601)
        floor = compare(original, staging/'bridge.glb', clock, source_animation=ANIMATION_INDEX,
                        target_animation=ANIMATION_INDEX, tolerance_m=.01)
        results['fixed_pose_contact_bound'] = contact_bound(
            rig, mapping['Hips'], clock, floor['source']['minimum_y_m'])
        (staging/'floor-120hz.json').write_text(json.dumps(floor, indent=2, allow_nan=False) + '\n')
        (staging/'result.json').write_text(json.dumps(results, indent=2, allow_nan=False) + '\n')
        staging.rename(output)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--original', type=Path, required=True)
    parser.add_argument('--edited', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True, help='New directory for the three clips and result.json')
    args = parser.parse_args()
    benchmark(args.original, args.edited, args.output)
