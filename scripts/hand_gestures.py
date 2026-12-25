"""Shape the hands of the gray mannequins in their +X left, +Z forward frame."""

import numpy as np
from athletic_clearance import separate_hands
from athletic_motion import local_tracks, smooth, turn
from prompt_mesh_floor import _worlds
from scipy import sparse
from scipy.interpolate import PchipInterpolator
from scipy.ndimage import gaussian_filter1d
from scipy.spatial.transform import Rotation


def _unit(a):
    return a / np.maximum(np.linalg.norm(a, axis=1, keepdims=True), 1e-8)


def _basis(direction, thumb, sign):
    # The reference character points its fingers out to the sides with palms down.
    x = sign * _unit(direction)
    y = _unit(np.cross(thumb, x))
    return np.stack((x, y, np.cross(x, y)), axis=-1)


def _arc(progress, side, up, forward):
    return _unit(
        PchipInterpolator([0.0, 0.32, 0.62, 1.0], np.array([side, up, forward]).T)(progress)
    )


def gesture(seconds, fps, sign, broad, cycles=None):
    """Raise the elbow, turn the hand out, lead each beat with the forearm and settle."""
    t = np.arange(round(seconds * fps) + 1) / fps
    lift = min(0.67, seconds * 0.25)
    lower = min(0.78, seconds * 0.27)
    beat_time = seconds - lift - lower
    cycles = cycles or max(1, round(beat_time * (1.42 if broad else 1.68)))

    def envelope(delay):
        # The delayed hand completes its return in the last few frames.
        return smooth((t - delay) / lift) * smooth((seconds - t - 0.09 + delay) / lower)

    def beat(delay):
        u = np.clip((t - lift + 0.12 - delay) / (beat_time + 0.16), 0.0, 1.0)
        angle = 2 * np.pi * cycles * u
        # A long first sweep followed by successively smaller, quicker beats.
        return np.sin(angle - 0.21 * np.sin(np.pi * u)) * (1.08 - 0.30 * u)

    raise_arm = envelope(0.0)
    raise_fore = envelope(0.035)
    raised = envelope(0.075)
    upper = _arc(
        raise_arm,
        [0.24, 0.42, 0.64, 0.83 if broad else 0.70],
        [-0.97, -0.84, -0.63, -0.22 if broad else -0.55],
        [0.04, 0.34, 0.45, 0.44],
    )
    fore = _arc(
        raise_fore,
        [0.01, 0.04, 0.04, -0.055 if broad else -0.18],
        [-0.96, -0.46, 0.32, 0.96],
        [0.26, 0.91, 0.92, 0.23],
    )
    upper[:, 0] *= sign
    fore[:, 0] *= sign
    upper = (turn('z', sign * (7 if broad else 3) * beat(0.0)) @ upper[:, :, None])[:, :, 0]
    fore = (turn('z', -sign * (21 if broad else 12) * beat(0.041)) @ fore[:, :, None])[:, :, 0]
    # Keep the thumb forward when the hand relaxes at the hip.
    rest = np.array([0.0, 0.0, 1.0]) * (1 - raised[:, None])
    arm_turn = _basis(upper, fore + 0.48 * rest, sign)
    fore_turn = _basis(fore, -upper + 0.55 * rest, sign)

    # Roll the palm toward the viewer once the elbow has flexed. The wrist
    # follows the forearm with a delay instead of rotating the arm as one stick.
    thumb = (
        0.85 * rest
        + 0.15 * fore_turn[:, :, 2] * (1 - raised[:, None])
        + np.array([-sign, 0.0, -0.12]) * raised[:, None]
    )
    palm = _basis(fore, thumb, sign)
    flex = (18 if broad else 21) * beat(0.095) - 5 * raised
    palm = turn('z', -sign * flex) @ turn('x', -13 * raised) @ palm
    return arm_turn, fore_turn, palm, raised


def wave(rig, mapping, mesh, delta, side, fps, broad, cycles=None):
    """Return additional node turns for the fingers and adjust the waving chain."""
    sign = 1 if side == 'Left' else -1
    count = len(delta['Hips'])
    upper, fore, hand, raised = gesture((count - 1) / fps, fps, sign, broad, cycles)
    chest = delta['Chest']
    # Preserve the learned ribcage turn while keeping the palm approximately upright.
    carry = Rotation.from_rotvec(0.72 * Rotation.from_matrix(chest).as_rotvec()).as_matrix()
    for role, value in [('Arm', upper), ('ForeArm', fore), ('Hand', hand)]:
        smooth_turn = gaussian_filter1d(carry @ value, 0.028 * fps, axis=0, mode='nearest')
        delta[side + role] = Rotation.from_matrix(smooth_turn).as_matrix()
    # Let the other arm move with the generated torso. Soften the stiff,
    # splayed off-hand and keep it at the hip if the draft picked the wrong side.
    other = 'Right' if side == 'Left' else 'Left'
    for role, value in [('Arm', upper), ('ForeArm', fore)]:
        mirror = np.diag([-1.0, 1.0, 1.0])
        idle = carry @ mirror @ value[0] @ mirror
        deviation = Rotation.from_matrix(delta[other + role] @ idle.swapaxes(1, 2)).as_rotvec()
        weight = np.minimum(
            0.58, np.radians(9) / np.maximum(np.linalg.norm(deviation, axis=1), 1e-8)
        )
        delta[other + role] = Rotation.from_rotvec(weight[:, None] * deviation).as_matrix() @ idle
    direction = -sign * delta[other + 'ForeArm'][:, :, 0]
    delta[other + 'Hand'] = _basis(
        direction, np.broadcast_to([0.0, 0.0, 1.0], direction.shape), -sign
    )
    extra = _fingers(rig, mapping, delta, side, fps, raised, sign)
    extra.update(_fingers(rig, mapping, delta, other, fps, np.zeros(count), -sign))
    turns = {mapping[name]: value for name, value in delta.items()}
    turns.update(extra)
    world = _worlds(rig, *local_tracks(rig, turns, count), sparse.eye(count, format='csr'))
    separate_hands(rig, mapping, mesh, world, delta, np.ones(count), 0.045 * fps)
    return extra


def _fingers(rig, mapping, delta, side, fps, raised, sign):
    """Relaxed fingers open at slightly different times."""
    count = len(raised)
    wrist = mapping[side + 'Hand']
    extra = {}
    spread = {'index': -7, 'middle': -2, 'ring': 4, 'pinky': 11}
    for node, entry in enumerate(rig.document['nodes']):
        finger = entry.get('name', '').split('_')[0]
        if finger not in spread and finger != 'thumb':
            continue
        parent, depth = node, 0
        while parent >= 0 and parent != wrist:
            parent = rig.parents[parent]
            depth += 1
        if parent != wrist or depth > 3:
            continue
        if finger == 'thumb':
            pose = turn('z', sign * (29 * raised - 8))
        else:
            amount = np.interp(np.arange(count) - depth * 0.009 * fps, np.arange(count), raised)
            curl = (16 - 12 * amount) * depth
            pose = turn('y', sign * spread[finger] * amount) @ turn('z', -sign * curl)
        extra[node] = delta[side + 'Hand'] @ pose
    return extra


def guard(rig, mapping, mesh, delta, pos, fps):
    """Recheck fist clearance as each shoulder correction turns the elbow."""
    from planted_stance import _arms, _forward

    extra = _fists(rig, mapping, delta)
    for _ in range(2):
        poses = _forward(rig, mapping, delta, pos, extra)
        _arms(rig, mapping, mesh, poses, delta, fps)
        extra = _fists(rig, mapping, delta)
    return extra


def _fists(rig, mapping, delta):
    """Fold fingers from knuckles to tips and oppose the thumb for a boxing guard."""
    extra = {}
    for side, sign in [('Left', 1), ('Right', -1)]:
        wrist = mapping[side + 'Hand']
        pending = [(wrist, 0)]
        for node, depth in pending:
            if depth < 3:
                pending.extend(
                    (child, depth + 1) for child in rig.document['nodes'][node].get('children', [])
                )
            if depth == 0:
                continue
            if rig.document['nodes'][node].get('name', '').startswith('thumb'):
                angle = (24, 49, 66)[depth - 1]
                bent = turn('y', sign * angle) @ turn('z', -sign * 6)
            else:
                bent = turn('z', -sign * (67, 151, 207)[depth - 1])
            extra[node] = delta[side + 'Hand'] @ bent
    return extra
