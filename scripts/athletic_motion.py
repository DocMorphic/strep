"""A timed, forward-moving athletic preset for Strep's two gray mannequins.

All poses are authored in target space, Y up, +Z forward. Pitch in degrees
is measured from the bind pose, positive for forward trunk flexion. The
support solver uses the skinned mesh, including shoes, fingers and helpers.
"""

from pathlib import Path

import numpy as np
from scipy import sparse
from scipy.interpolate import CubicSpline, PchipInterpolator
from scipy.ndimage import gaussian_filter1d, maximum_filter1d
from scipy.spatial.transform import Rotation

from gltf_tools import local_matrix
from prompt_foot_contact import _cap, _horizontal, _leg_turns, _shoe, _shoe_travel
from prompt_mesh_floor import MeshFloor, _worlds, _blend, _rotations, MARGIN, HZ
from prompt_rig_export import publish_motion
from retarget_rig import resolve_profile
from rig_asset import RigAsset
from strep import sha256

FPS = 60
STRIDE_SECONDS = 0.64
BACKEND = 'procedural-run-roll-v1'
LABELS = ('Run forward', 'Forward roll', 'Get up and stand')


def timeline(durations):
    if not isinstance(durations, list) or len(durations) != 3:
        raise ValueError('Enter the three durations for run, roll and stand.')
    start, plan = 0, []
    for label, seconds, minimum in zip(LABELS, durations, (0.6, 0.8, 0.6)):
        if (
            type(seconds) not in (int, float)
            or not minimum <= seconds <= 10
            or abs(seconds * 10 - round(seconds * 10)) > 1e-8
        ):
            raise ValueError(f'{label} needs at least {minimum} s in 0.1 s steps.')
        end = start + round(seconds * FPS)
        plan.append(dict(prompt=label, seconds=(end - start) / FPS, start_frame=start, end_frame=end))
        start = end
    if start > 10 * FPS:
        raise ValueError('Shorten the sequence to 10 seconds total or less.')
    return plan


def turn(axis, angles):
    return Rotation.from_euler(axis, angles, degrees=True).as_matrix()


def smooth(t):
    x = np.clip(t, 0.0, 1.0)
    return x * x * (3 - 2 * x)


# One left stride from foot strike. The right side starts half a cycle later.
# World thigh, knee flexion, foot, toe, upper arm and forearm pitch. A flexed
# elbow leads the backswing. Toe extension lets the heel lift before flight.
# fmt: off
STRIDE = np.array([
    [0,    -29,  24,  -5,  -5,  56, -21],
    [.08,  -25,  45,   0,   0,  44, -33],
    [.16,  -15,  49,   4,   0,  21, -66],
    [.24,    5,  35,  23,   1,  -8, -99],
    [.31,   19,  22,  47,  14, -30,-126],
    [.4,    13,  58,  76,  61, -41,-135],
    [.5,   -10, 106,  89,  89, -29,-117],
    [.6,   -41, 126,  67,  67,  -5, -91],
    [.7,   -66, 116,  33,  33,  22, -61],
    [.8,   -70,  88,   6,   6,  48, -32],
    [.91,  -48,  42, -13, -13,  60, -14],
    [1,    -29,  24,  -5,  -5,  56, -21],
])


# The turn continues through 360 degrees so interpolation follows the roll.
# Phase 0..1 = entry, hand support, tuck, shoulder, back, squat. 1..2 = rise.
#       pelvis spine chest neck head  thigh knee foot  upper forearm hand
ROLL = np.array([
    [0,      8,  12,  15,   6,   2,   -29,  24,  -5,    56, -21, -21],
    [.09,   29,  37,  42,  28,  22,   -22,  70,  17,     6, -61, -60],
    [.17,   54,  71,  78,  64,  62,   -18, 106,  55,   -39, -63, -70],
    [.24,   76,  99, 114, 125, 141,   -33, 134,  85,   -31, -45, -90],
    [.30,   88, 121, 142, 175, 198,   -17, 107,  85,     6, -26, -90],
    [.38,  116, 159, 186, 222, 248,    10, 106, 118,    99, -13, -88],
    [.44,  144, 191, 220, 256, 278,    17, 128, 149,   161,  61,  58],
    [.5,   174, 218, 246, 281, 301,    38, 141, 181,   195, 115, 122],
    [.58,  205, 248, 276, 306, 324,    70, 145, 210,   228, 172, 184],
    [.67,  245, 283, 308, 332, 347,   110, 145, 238,   261, 205, 225],
    [.75,  286, 317, 336, 351, 363,   158, 144, 277,   280, 233, 251],
    [.83,  324, 348, 366, 373, 378,   197, 144, 311,   281, 249, 259],
    [.91,  354, 377, 389, 389, 387,   231, 143, 342,   272, 245, 239],
    [1,    380, 397, 406, 393, 386,   265, 141, 364,   290, 271, 270],
    [1.12, 389, 402, 409, 392, 382,   282, 127, 366,   303, 283, 282],
    [1.28, 387, 395, 400, 384, 374,   303,  93, 361,   329, 305, 303],
    [1.45, 374, 379, 383, 370, 365,   331,  48, 360,   361, 338, 336],
    [1.63, 361, 363, 365, 360, 359,   355,   9, 360,   381, 363, 361],
    [1.77, 359, 359, 359, 359, 360,   358,   5, 360,   374, 358, 356],
    [1.93, 361, 362, 362, 361, 360,   356,   7, 360,   366, 351, 349],
    [2,    361, 362, 362, 361, 360,   356,   7, 360,   367, 352, 350],
])


# The last step puts the right foot ahead of the left. From the tuck on,
# both sides use the same leg angles and the pelvis sets their separation.
RIGHT_ENTRY = np.array([
    [-10, 106,  89, -29, -117, -117],
    [-62,  98,  25, -49,  -81,  -81],
    [-57,  91,   1, -50,  -65,  -75],
    [-38, 109,  28, -34,  -47,  -90],
    [-24, 112,  62,   2,  -30,  -90],
    [  0, 107, 105,  95,  -11,  -84],
    *ROLL[6:, 6:]
])
# fmt: on


def poses(t, durations, shoulder_width):
    """World-space rotations relative to each bone's bind orientation."""
    run, roll, rise = durations
    elapsed = t - run
    phase = np.clip(np.minimum(elapsed, roll) / roll + np.maximum(0.0, elapsed - roll) / rise, 0, 2)
    # Phase-lock the stride to the first roll key. Changing the run time
    # adds strides at the start instead of stretching the gait.
    stride = (np.minimum(0.0, elapsed) + 1.5 * phase) / STRIDE_SECONDS
    cycle = stride * 2 * np.pi
    running = 1 - smooth(phase / 0.2)
    trunk = PchipInterpolator(ROLL[:, 0], ROLL[:, 1:])(phase).T
    pelvis, spine, chest, neck, head = trunk[:5]
    swing = np.cos(cycle + 0.52) * running
    twist = np.sin(cycle + 0.24) * running
    shoulder = np.exp(-(((phase - 0.42) / 0.10) ** 2))
    # Lead the recovery with one hip. Keep this yaw once the heels
    # touch so the feet stay staggered through the rise.
    lead = smooth((phase - 0.64) / 0.16)
    balance = lead * (1 - smooth((phase - 1.22) / 0.48))
    yaw = 3 * shoulder - 4 * lead
    bank = 10 * shoulder
    delta = {
        'Hips': turn('y', -8 * swing - 14 * lead) @ turn('z', 4 * twist) @ turn('x', pelvis),
        'Spine2': turn('y', yaw + 2 * swing) @ turn('x', spine) @ turn('z', bank * 0.35),
        'Chest': turn('y', yaw + 13 * swing)
        @ turn('x', chest + 1.5 * np.sin(2 * cycle) * running)
        @ turn('z', bank),
        'Neck1': turn('y', 2 * swing) @ turn('x', neck) @ turn('z', bank),
        'Head': turn('x', head) @ turn('z', bank),
    }
    gait = CubicSpline(STRIDE[:, 0], STRIDE[:, 1:], bc_type='periodic')
    for side, sign in [('Left', 1), ('Right', -1)]:
        u = (stride + (0 if sign == 1 else 0.5)) % 1
        thigh, knee, foot, toe = gait(u).T[:4]
        upper, fore = gait((u + 0.066) % 1).T[4:]
        hand = fore
        motion = np.array([thigh, knee, foot, upper, fore, hand])
        entry = trunk[5:] if sign > 0 else PchipInterpolator(ROLL[:, 0], RIGHT_ENTRY)(phase).T
        weight = smooth(phase / 0.09)
        thigh, knee, foot, upper, fore, hand = motion * (1 - weight) + entry * weight
        toe = toe * (1 - weight) + np.minimum(foot, np.maximum(0.0, foot - 30)) * weight
        toe += (foot - toe) * smooth((phase - 0.28) / 0.12)
        toe -= (foot - 360).clip(0, 10) * smooth((phase - 0.9) / 0.1)
        tuck = smooth((phase - 0.28) / 0.16) * (1 - smooth((phase - 0.65) / 0.25))
        open_hip = 9 * smooth((phase - 0.39) / 0.12) * (1 - smooth((phase - 0.85) / 0.16))
        open_hip += 6 * smooth((phase - 0.68) / 0.11) * (1 - smooth((phase - 1.0) / 0.09))
        thigh += 17 * tuck + open_hip
        knee -= 6 * tuck + 0.8 * open_hip
        foot += 13 * tuck
        toe += 13 * tuck
        trail = sign * (6 * balance - 2 * lead)
        upper += trail
        fore += 1.4 * trail
        hand += trail
        shin = thigh + knee
        # The lower leg has a small posterior bind tilt, removed by the caller.
        flare = 2 + 3 * tuck - 4 * running
        delta[side + 'Leg'] = turn('x', thigh) @ turn('z', sign * flare)
        delta[side + 'Shin'] = turn('x', shin)
        delta[side + 'Foot'] = turn('x', foot)
        delta[side + 'ToeBase'] = turn('x', toe)
        down = turn('z', -sign * 90)
        relax = smooth((phase - 1.17) / 0.36)
        # A narrower shoulder line needs more clearance on the backswing.
        narrow = np.clip((0.424 - shoulder_width) / 0.12, 0.0, 1.0)
        back = smooth((upper + 17) / 51) * (1 - smooth(phase / 0.14))
        spread = 15 + 5 * shoulder + 16 * tuck + (3 + 8 * narrow) * back + (1 + 6 * narrow) * relax
        if sign < 0:
            spread += 6 * smooth((phase - 0.55) / 0.12) * (1 - smooth((phase - 0.79) / 0.12))
        fore_spread = -5 - 8 * shoulder + 11 * tuck + (8 + 5 * narrow) * back + (10 + 5 * narrow) * relax
        reach = smooth((phase - 0.13) / 0.13) * (1 - smooth((phase - 0.36) / 0.12))
        delta[side + 'Arm'] = turn('x', upper) @ turn('z', sign * spread) @ down
        delta[side + 'ForeArm'] = turn('x', fore) @ turn('z', sign * fore_spread) @ down
        # Rotate clear of the floor at release before gathering the shins.
        release = np.exp(-(((phase - 0.41) / 0.042) ** 2))
        delta[side + 'Hand'] = (
            turn('x', hand)
            @ turn('z', sign * (71 * release - 5 * tuck + 8 * relax + 5 * back))
            @ turn('y', -sign * 90 * reach)
            @ down
        )
    return delta, phase, stride


def tracks(rig, mapping, delta, phase):
    """Convert to local TRS while preserving the original helper hierarchy."""
    ref = rig.reference
    world = {mapping[role]: value for role, value in delta.items()}
    for side, sign in [('Left', 1), ('Right', -1)]:
        for role, child in [('Leg', 'Shin'), ('Shin', 'Foot')]:
            node = mapping[side + role]
            _, dy, dz = ref[mapping[side + child], :3, 3] - ref[node, :3, 3]
            world[node] = world[node] @ turn('x', -np.degrees(np.arctan2(-dz, -dy)))
        # Curl the fingers around a loose fist. Open before the hands land.
        curl = (
            54 * (1 - smooth(phase / 0.18))
            + 29 * smooth((phase - 0.39) / 0.10)
            - 13 * smooth((phase - 0.71) / 0.22)
        )
        hand = mapping[side + 'Hand']
        for node, entry in enumerate(rig.document['nodes']):
            parent = node
            depth = 0
            while parent >= 0 and parent != hand:
                parent = rig.parents[parent]
                depth += 1
            if parent == hand and 0 < depth <= 3:
                bend = curl * depth
                if entry['name'].startswith('thumb'):
                    bend = 0.24 * bend - 30 * smooth(phase / 0.20) * (1 - smooth((phase - 0.4) / 0.15))
                world[node] = world[hand] @ turn('z', -sign * bend)
    return local_tracks(rig, world, len(phase))


def local_tracks(rig, world, count):
    """Convert global bind-relative turns to local tracks, inheriting through helpers."""
    ref = rig.reference
    rotations, translations = {}, {}
    for node, matrix in world.items():
        parent = rig.parents[node]
        ancestor = parent
        while ancestor >= 0 and ancestor not in world:
            ancestor = rig.parents[ancestor]
        inherited = world.get(ancestor, np.eye(3)) @ ref[parent, :3, :3]
        local = inherited.swapaxes(-1, -2) @ matrix @ ref[node, :3, :3]
        quat = Rotation.from_matrix(local).as_quat()
        flip = np.sum(quat[1:] * quat[:-1], axis=1) < 0
        quat[1:] *= np.cumprod(np.where(flip, -1, 1))[:, None]
        rotations[node] = quat
        origin = local_matrix(rig.document['nodes'][node])[:3, 3]
        translations[node] = np.tile(origin, (count, 1))
    return translations, rotations


def support_path(mesh, world, phase, stride, hips):
    """Integrate horizontal contact velocity at a change of support.

    Track the same material point across each pair of frames. Differencing
    per-frame minima would drag the character backwards during toe-off.
    """
    count = len(world)
    y = (mesh.skin @ world[:, :, 1, :].reshape(count, -1).T).T
    low = np.min(y, axis=1)
    closest = np.argmin(y[1:] + y[:-1], axis=1)
    forward = (
        (mesh.skin[closest].multiply((world[:-1, :, 2, :] - world[1:, :, 2, :]).reshape(count - 1, -1)))
        .sum(axis=1)
        .A1
    )
    # In flight no skin point is stationary. Carry horizontal momentum and
    # move the hips over a shallow arc until the opposite foot takes weight.
    u = (stride[:-1] + 0.5 / (FPS * STRIDE_SECONDS)) % 0.5
    flight = (phase[1:] == 0) & (u > 0.3)
    scale = mesh.height / 1.82
    forward[flight] = scale * 4.18 / FPS
    # As the hands leave the floor, the wrists no longer constrain speed.
    # Carry the push-off into a smooth transfer of support onto the back.
    forward = gaussian_filter1d(forward, 2.0)
    p = phase[1:]
    through = smooth((p - 0.23) / 0.055) * (1 - smooth((p - 0.44) / 0.11))
    forward = forward * (1 - through) + through * scale * 5.45 * np.diff(phase)
    z = np.r_[0.0, np.cumsum(forward)]
    required = MARGIN - low
    cycle = stride % 0.5
    airborne = (phase == 0.0) & (cycle > 0.29)
    arc = np.maximum(0.0, 1 - ((cycle - 0.395) / 0.105) ** 2)
    height = scale * (0.918 + 0.031 * arc)
    required[airborne] = np.maximum(required[airborne], height[airborne] - world[airborne, hips, 1, 3])
    # Round off the corners at contact changes, always from above.
    lift = gaussian_filter1d(required, 1.45)
    residual = np.maximum(required - lift, 0)
    lift = np.maximum(required, lift + gaussian_filter1d(residual, 0.75))
    return np.column_stack((np.zeros(count), lift, z))


def plant(rig, mapping, mesh, world, delta, phase, stride, shift, *, roll_contacts=False):
    """Fit the ankle and wrist paths without changing the heel or palm angle."""
    posed = world.copy()
    posed[:, :, :3, 3] += shift[:, None, :]
    mid = (phase[1:] + phase[:-1]) * 0.5
    for side, offset in [('Left', 0), ('Right', 0.5)]:
        u = (stride[:-1] + offset + 0.5 / (FPS * STRIDE_SECONDS)) % 1
        stance = (mid == 0) & ((u <= 0.31) | (u > 0.99))
        palms = (mid >= 0.273) & (mid <= 0.375)
        for mask, roles in [(stance, ('Leg', 'Shin', 'Foot')), (palms, ('Arm', 'ForeArm', 'Hand'))]:
            names = [side + role for role in roles]
            chain = [mapping[name] for name in names]
            # The contact utilities operate on an entire weighted subtree.
            # The same two-link IK works for hip-knee and shoulder-elbow.
            _, skin = _shoe(rig, mesh, chain[-1])
            low, travel = _shoe_travel(skin, posed)
            goal = np.zeros_like(shift)
            limit = 0.055
            if roll_contacts and roles[-1] == 'Foot':
                # The last step extends into the dive and the leading heel
                # touches down well before the squat. Follow the actual sole.
                # The heel includes blended ankle vertices outside the shoe
                # subtree, so allow more height while landing on the heel.
                near = np.maximum(low[:-1], low[1:]) < np.where(mid > 0.69, 0.042, 0.029)
                mask = mask | (near & (mid > 0) & ((mid < 0.212) | (mid > 0.69)))
                limit = 0.095
            goal[:, [0, 2]] = _cap(_horizontal(travel, mask), limit)
            if roles[-1] == 'Hand':
                # Both palms take weight even with a leading shoulder.
                weight = smooth((phase - 0.24) / 0.04) * (1 - smooth((phase - 0.36) / 0.04))
                goal[:, 1] = np.clip(MARGIN - low, -0.045, 0.0) * weight
                goal[:, 1] += 0.085 * smooth((phase - 0.365) / 0.035) * (1 - smooth((phase - 0.426) / 0.055))
            for name, correction in zip(names, _leg_turns(posed, chain, goal)):
                delta[name] = correction @ delta[name]


def export_run_roll(character_path, profile, durations, output_glb, *, refine=False):
    """Append a 60 Hz clip, checking target integrity and the full skinned floor."""
    plan = timeline(durations)
    output_glb = Path(output_glb)
    if output_glb.exists():
        raise FileExistsError(output_glb)
    if sha256(character_path) != profile.get('character_sha256'):
        raise ValueError('Saved mapping belongs to a different character')
    rig = RigAsset.load(character_path)
    mapping, _ = resolve_profile(rig, profile)
    hips = mapping['Hips']
    mesh = MeshFloor(rig, hips)
    if not np.allclose(mesh.response, 1.0) or rig.document['nodes'][hips].get('name') != 'pelvis':
        raise ValueError('Select a gray mannequin for the athletic preset.')
    expected, tr, rot = _solve(rig, mapping, mesh, plan)
    backend = BACKEND
    if refine:
        from kimodo_refinement import BACKEND as backend, generate

        learned = generate(rig, mapping, plan, expected)
        expected, tr, rot = _solve(rig, mapping, mesh, plan, learned)
    motion = dict(prompt=' → '.join(LABELS), fps=FPS, segments=plan)
    floor = dict(floor_y_m=0.0, margin_m=MARGIN, vertices=mesh.skin.shape[0])
    result = publish_motion(rig, mapping, motion, output_glb, expected, tr, rot, mesh, floor)
    return dict(result, backend=backend)


def _solve(rig, mapping, mesh, plan, learned=None):
    """Solve the guide and refined clip with identical contact and floor checks."""
    hips = mapping['Hips']
    keys = np.arange(plan[-1]['end_frame'] + 1) / FPS
    shoulders = rig.reference[[mapping['LeftArm'], mapping['RightArm']], :3, 3]
    seconds = [part['seconds'] for part in plan]
    delta, phase, stride = poses(keys, seconds, np.linalg.norm(shoulders[0] - shoulders[1]))
    tr, rot = tracks(rig, mapping, delta, phase)
    identity = sparse.eye(len(keys), format='csr')
    world = _worlds(rig, tr, rot, identity)
    shift = support_path(mesh, world, phase, stride, hips)
    if learned is not None:
        from kimodo_refinement import apply_motion, settle

        world, shift = apply_motion(rig, mapping, mesh, delta, phase, stride, shift, learned)
    plant(rig, mapping, mesh, world, delta, phase, stride, shift, roll_contacts=learned is not None)
    if learned is not None:
        settle(delta, phase)
    tr, rot = tracks(rig, mapping, delta, phase)
    # Refit just the hand-to-shoulder transition. Once the wrists lift,
    # their original path can no longer determine the floor height.
    world = _worlds(rig, tr, rot, identity)
    _, support = mesh.measure(world)
    handoff = smooth((phase - 0.36) / 0.025) * (1 - smooth((phase - 0.435) / 0.035))
    shift[:, 1] = (1 - handoff) * shift[:, 1] + handoff * (gaussian_filter1d(support, 1.7) + 0.017)
    if learned is not None:
        from motion_momentum import momentum_delta

        shift[:, 1] = np.maximum(shift[:, 1], support)
        placed = world.copy()
        placed[:, :, :3, 3] += shift[:, None, :]
        shift += momentum_delta(placed, mapping, seconds)
    basis = rig.reference[rig.parents[hips], :3, :3]
    tr[hips] += shift @ np.linalg.inv(basis).T
    # Rotational interpolation can bring a point below both bracketing
    # samples. Lift both endpoints of any affected interval before publishing.
    steps = HZ // FPS
    at = np.linspace(0.0, keys[-1], steps * (len(keys) - 1) + 1)
    dense = _worlds(rig, tr, _rotations(rot, keys, at), _blend(keys, at))
    _, extra = mesh.measure(dense)
    deficit = maximum_filter1d(extra, 2 * steps - 1)[::steps].clip(0)
    tr[hips] += deficit[:, None] * np.linalg.solve(basis, [0.0, 1.0, 0.0])
    expected = _worlds(rig, tr, rot, identity)
    return expected, tr, rot
