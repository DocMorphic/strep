"""Fit the gray mannequins to a planted stance with two loaded soles."""

import numpy as np
from athletic_clearance import _subtree
from prompt_foot_contact import SIDES, _unit
from prompt_mesh_floor import MARGIN
from scipy.ndimage import gaussian_filter1d, maximum_filter1d
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation

# Extra 0.3 mm for sag between keys. The exporter checks the dense skin again.
_CONTACT = MARGIN + 0.0003


def _skin(mesh, nodes):
    weight = mesh.skin[:, 4 * np.asarray(nodes) + 3].sum(axis=1)
    return np.asarray(weight).ravel() >= 0.5


def _forward(rig, mapping, delta, hips, extra=None):
    """Apply bind-relative rotations including inheritance through unmapped helpers."""
    poses = np.broadcast_to(rig.reference, (len(hips), *rig.reference.shape)).copy()
    pelvis = mapping['Hips']
    poses[:, pelvis, :3, 3] = hips
    turns = {mapping[role]: value for role, value in delta.items()}
    if extra:
        turns.update(extra)
    for node in _subtree(rig, pelvis):
        turn = turns.get(node, np.eye(3))
        poses[:, node, :3, :3] = turn @ rig.reference[node, :3, :3]
        for j in rig.document['nodes'][node].get('children', []):
            turns.setdefault(j, turn)
            vector = rig.reference[j, :3, 3] - rig.reference[node, :3, 3]
            poses[:, j, :3, 3] = poses[:, node, :3, 3] + turn @ vector
    return poses


def _aim(yaw, bind, posed):
    """Swing the yawed bind bone toward the fitted limb."""
    axis = np.cross(yaw @ bind, posed)
    angle = np.arctan2(np.linalg.norm(axis, axis=1), posed @ (yaw @ bind))
    return Rotation.from_rotvec(_unit(axis) * angle[:, None]).as_matrix() @ yaw


class _Leg:
    def __init__(self, rig, mapping, mesh, side, center, world, squat):
        self.side = side
        ref = rig.reference[:, :3, 3]
        i, j, k = [mapping[side + s] for s in ('Leg', 'Shin', 'Foot')]
        self.socket = world[:, i, :3, 3] - world[:, mapping['Hips'], :3, 3]
        self.upper, self.lower = ref[j] - ref[i], ref[k] - ref[j]
        self.a, self.b = np.linalg.norm(self.upper), np.linalg.norm(self.lower)
        self.skin = mesh.skin[_skin(mesh, _subtree(rig, k))]
        points = self.skin @ rig.reference[:, :3, :].transpose(1, 0, 2).reshape(3, -1).T - ref[k]
        forward = points[:, 2]
        self.heel = forward < 0.23 * forward.max()
        self.front = forward > 0.45 * forward.max()
        heel = points[self.heel][points[self.heel, 1].argmin()]
        self.pivot = points[self.front][points[self.front, 1].argmin()]
        self.span = self.pivot[2] - heel[2]
        self.pitch = np.zeros(len(world))
        self.rise = np.zeros(len(world))
        # Shoulder-width stance with toes and knees pointing slightly outward.
        x = ref[i, 0] - ref[mapping['Hips'], 0]
        self.yaw = Rotation.from_euler('y', np.sign(x) * 19, degrees=True).as_matrix()
        self.anchor = np.array([center[0] + 1.7 * x, _CONTACT - self.pivot[1], center[2] - 0.045])
        if not squat:
            # Retain the starting footprint for small standing gestures.
            self.anchor[[0, 2]] = world[0, k, [0, 2], 3]
            self.yaw = Rotation.from_euler('y', np.sign(x) * 7, degrees=True).as_matrix()

    def plant(self, hips):
        """Pitch around the ball of the foot and find the required hip drop."""
        self.tilt = self.yaw @ Rotation.from_euler('x', self.pitch).as_matrix()
        self.ankle = self.anchor + (self.yaw - self.tilt) @ self.pivot
        self.ankle[:, 1] += self.rise
        line = hips + self.socket - self.ankle
        reach = (self.a + self.b - 0.001) ** 2 - np.sum(line[:, [0, 2]] ** 2, axis=1)
        if np.any(reach <= 0):
            raise ValueError('Squat moved beyond the planted stance.')
        return (line[:, 1] - np.sqrt(reach)).max(initial=0.0)

    def solve(self, delta, hips):
        """Two-bone IK with the knee bending in the toe direction."""
        line = self.ankle - hips - self.socket
        along = _unit(line)
        reach = np.linalg.norm(line, axis=1)
        if np.any(reach <= abs(self.a - self.b)):
            raise ValueError('Squat is too low for the planted stance.')
        span = ((self.a**2 - self.b**2 + reach**2) / (2 * reach))[:, None]
        height = np.sqrt(np.maximum(0, self.a**2 - span**2))
        pole = self.yaw[:, 2]
        bend = _unit(pole - (along @ pole)[:, None] * along)
        thigh = span * along + height * bend
        delta[self.side + 'Leg'] = _aim(self.yaw, self.upper, thigh)
        delta[self.side + 'Shin'] = _aim(self.yaw, self.lower, line - thigh)
        delta[self.side + 'Foot'] = delta[self.side + 'ToeBase'] = self.tilt

    def settle(self, poses, *, roll=None, lift=None):
        # The shin influences some heel vertices. An ankle lock alone leaves
        # the heel raised at depth. Refit pitch and height from both patches.
        y = self.skin @ poses[:, :, 1, :].reshape(len(poses), -1).T
        heel, front = y[self.heel].min(0), y[self.front].min(0)
        if roll is None:
            self.pitch += (front - heel) / self.span
            self.rise += _CONTACT - front
        else:
            # Carry the planted heel correction through toe-off. A swinging
            # shoe clears the floor with its lowest patch, including the heel.
            self.pitch += (front - heel) / self.span * (roll == 0)
            self.rise += _CONTACT + lift - np.minimum(front, heel)


def _clearance_angle(arm, body, sign, lever):
    """Smallest outward shoulder swing estimated from nearby YZ skin pairs."""
    radius, padding = 0.02, 0.006
    low, high = arm[:, 1:].min(0) - radius, arm[:, 1:].max(0) + radius
    nearby = body[
        (sign * body[:, 0] > np.min(sign * arm[:, 0]) - padding)
        & (body[:, 1:] >= low).all(1)
        & (body[:, 1:] <= high).all(1)
    ]
    if not len(nearby):
        return 0.0
    pairs = cKDTree(arm[:, 1:]).sparse_distance_matrix(
        cKDTree(nearby[:, 1:]), radius, output_type='coo_matrix'
    )
    need = sign * (nearby[pairs.col, 0] - arm[pairs.row, 0]) + padding
    return (need / np.maximum(lever[pairs.row], 0.2)).max(initial=0.0)


def _arms(rig, mapping, mesh, poses, delta, fps):
    """Clear the thighs without changing the model's elbow and wrist articulation."""
    rows = poses[:, :, :3, :].transpose(0, 2, 1, 3).reshape(len(poses) * 3, -1)

    def points(mask):
        return (mesh.skin[mask] @ rows.T).reshape(-1, len(poses), 3).transpose(1, 0, 2)

    arms = [node for side in SIDES for node in _subtree(rig, mapping[side + 'Arm'])]
    body = points(~_skin(mesh, arms))
    for side in SIDES:
        roles = [side + role for role in ('Arm', 'ForeArm', 'Hand')]
        i, j, k = [mapping[role] for role in roles]
        arm = points(_skin(mesh, _subtree(rig, j)))
        if not arm.shape[1]:
            continue
        sign = np.sign(rig.reference[i, 0, 3] - rig.reference[mapping['Hips'], 0, 3])
        shoulder = poses[:, i, :3, 3]
        axis = _unit(np.cross(poses[:, k, :3, 3] - shoulder, [sign, 0, 0]))
        lever = sign * np.cross(axis[:, None], arm - shoulder[:, None])[:, :, 0]
        angle = np.array([_clearance_angle(a, b, sign, d) for a, b, d in zip(arm, body, lever)])
        width = 0.07 * fps
        peak = maximum_filter1d(angle, 2 * round(width) + 1, mode='nearest')
        curve = gaussian_filter1d(peak, width, mode='nearest')
        swing = np.clip(np.maximum(curve, angle), 0, 0.41)
        adjust = Rotation.from_rotvec(axis * swing[:, None]).as_matrix()
        for role in roles:
            delta[role] = adjust @ delta[role]


def fit_stance(rig, mapping, mesh, world, fps, *, turns=None, squat=True):
    """Return global bind-relative limb rotations and world hip positions.

    The stationary draft faces +Z. Optional turns supply the refined upper
    body used for measuring clearance against the new stance.
    """
    source = world[:, mapping['Hips'], :3, 3]
    hips = source.astype(float, copy=True)
    depth = source[:, 1].max() - source[:, 1]
    center = source[depth < 0.015].mean(0)
    # Dampen lateral drift and let the hips sit farther back as the heels settle.
    hips[:, 0] = center[0] + 0.55 * (source[:, 0] - center[0])
    hips[:, 2] -= 0.1 * depth
    hips[:, [0, 2]] = gaussian_filter1d(hips[:, [0, 2]], 0.04 * fps, axis=0, mode='nearest')
    if not squat:
        # A forward bow can tip up onto the toes in the source draft. Dampen
        # the resulting vertical rise and leave the torso in charge of the bow.
        hips[:, 1] = source[0, 1] + 0.1 * (source[:, 1] - source[0, 1])
    delta = {role: world[:, i, :3, :3] @ rig.reference[i, :3, :3].T for role, i in mapping.items()}
    if turns is not None:
        delta.update(turns)
    legs = [_Leg(rig, mapping, mesh, side, center, world, squat) for side in SIDES]
    for step in range(5):
        # One translation for the entire timeline preserves every vertical
        # difference, including the depth and timing of the lowest frame.
        hips[:, 1] -= max(leg.plant(hips) for leg in legs)
        for leg in legs:
            leg.solve(delta, hips)
        poses = _forward(rig, mapping, delta, hips)
        if step < 4:
            for leg in legs:
                leg.settle(poses)
    if 'LeftArm' in mapping:
        _arms(rig, mapping, mesh, poses, delta, fps)
    return {role: v for role, v in delta.items() if role.startswith(SIDES)}, hips
