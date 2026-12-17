"""Fit the supporting leg to the uploaded shoe using SprongMotion stance cues."""
import numpy as np
from scipy import sparse
from scipy.ndimage import gaussian_filter1d, maximum_filter1d
from scipy.sparse.linalg import spsolve
from scipy.spatial.transform import Rotation

from retarget_rig import swing


SIDES = ('Left', 'Right')


def source_contacts(motion):
    """Estimate supported intervals i -> i+1 in the original metric skeleton.

    A swinging shoe can be the lowest thing on a retargeted mesh. Use the
    generator's ankle and toe positions to distinguish that from stance.
    """
    joints = np.asarray(motion['joint_positions'], dtype=float)
    names = list(motion['joint_names'])

    def both(mask):
        return mask[:-1] & mask[1:]

    def low_and_slow(points, height, speed):
        velocity = np.linalg.norm(np.diff(points, axis=0), axis=1) * motion['fps']
        return both(points[:, 1] <= height) & (velocity < speed)

    hip_y = joints[:, names.index('pelvis'), 1]
    upright = both((hip_y > .50) & (joints[:, names.index('head'), 1] - hip_y > .33))
    contacts = {}
    for side, prefix in zip(SIDES, ('l_', 'r_')):
        ankle = joints[:, names.index(prefix + 'ankle')]
        toe = joints[:, names.index(prefix + 'foot')]
        contacts[side] = upright & (low_and_slow(ankle, .15, .45) | low_and_slow(toe, .055, .50))
    return contacts


def _flight(motion, contacts, scale):
    """Keep the lift of a two-foot takeoff bounded by two supported poses."""
    joints = np.asarray(motion['joint_positions'])
    hip = joints[:, 0, 1]
    low = joints[:, :, 1].min(axis=1)
    planted = contacts['Left'] & contacts['Right']
    lift = np.zeros(len(joints))
    if not planted.any():
        return lift
    # Both ankles can slow down enough to look planted at the apex of a hop.
    # Anchor takeoff and landing near the lower double-support poses instead.
    close = low <= np.percentile(low[:-1][planted], 20) + .04
    planted &= close[:-1] & close[1:]
    frames = np.flatnonzero(np.r_[False, planted] | np.r_[planted, False])
    for a, b in zip(frames, frames[1:]):
        if not 3 <= b - a <= motion['fps']:
            continue
        # A crouch, a turn on the floor or a stationary high toe isn't flight.
        height = low[a:b+1] - np.linspace(low[a], low[b], b-a+1)
        if (height.max() > .045 and (height > .025).sum() >= 2
                and hip[a:b+1].max() > max(hip[a], hip[b]) + .035):
            lift[a:b+1] = scale * np.maximum(0., height)
    return lift


def _unit(vectors):
    return vectors / np.maximum(np.linalg.norm(vectors, axis=1, keepdims=True), 1e-10)


def _cap(vectors, limit):
    length = np.linalg.norm(vectors, axis=1, keepdims=True)
    return vectors * np.minimum(1., limit / np.maximum(length, 1e-10))


def _shoe(rig, mesh, ankle):
    nodes = [ankle]
    for node in nodes:
        nodes.extend(rig.document['nodes'][node].get('children', []))
    # Every fourth column is the coefficient of a joint's world translation.
    weight = mesh.skin[:, 4 * np.asarray(nodes) + 3].sum(axis=1)
    return nodes, mesh.skin[np.asarray(weight).ravel() >= .65]


def _shoe_travel(skin, poses):
    """Reduce in batches to bound memory even for dense uploaded shoes."""
    rows = poses[:, :, :3, :].transpose(0, 2, 1, 3).reshape(len(poses) * 3, -1)
    height = np.full(len(poses), np.inf)
    best = np.full(len(poses)-1, np.inf)
    travel = np.zeros((len(best), 2))
    for start in range(0, skin.shape[0], 2048):
        points = (skin[start:start+2048] @ rows.T).reshape(-1, len(poses), 3).transpose(1, 0, 2)
        height = np.minimum(height, points[:, :, 1].min(axis=1))
        # Track the same point on both ends of each interval. Differencing
        # two unrelated lowest vertices mistakes a heel-to-toe pivot for slip.
        pair = points[:-1, :, 1] + points[1:, :, 1]
        low = pair.argmin(axis=1)
        i = np.flatnonzero(pair.min(axis=1) < best)
        best[i] = pair[i, low[i]]
        travel[i] = (points[i + 1, low[i]] - points[i, low[i]])[:, [0, 2]]
    return height, travel


def _horizontal(travel, intervals):
    i = np.flatnonzero(intervals)
    n = len(travel) + 1
    diff = sparse.diags([-1., 1.], [0, 1], shape=(n - 1, n), format='csr')
    curvature = diff[1:] - diff[:-1]
    locked = diff[i]
    # Minimize contact travel while penalizing changes to the original pose
    # and abrupt changes of the correction across takeoff and landing.
    cost = locked.T @ locked + .012 * sparse.eye(n) + .04 * curvature.T @ curvature
    return spsolve(cost.tocsc(), -locked.T @ travel[i])


def _leg_turns(poses, chain, delta):
    """Two-bone IK in each original knee plane, with bounded flexion change."""
    hip, knee, ankle = [poses[:, node, :3, 3] for node in chain]
    upper, lower = np.linalg.norm(knee[0] - hip[0]), np.linalg.norm(ankle[0] - knee[0])
    line = ankle - hip
    goal = line + delta
    old = np.linalg.norm(line, axis=1)
    new = np.clip(np.linalg.norm(goal, axis=1), abs(upper - lower) + 1e-8, upper + lower)
    pole = np.cross(_unit(line), knee - hip)
    # Fade flexion when the pole is ill-defined. Normalizing tiny displacements
    # can otherwise flip the knee from one side of a straight leg to the other.
    bend = pole / np.maximum(np.linalg.norm(pole, axis=1, keepdims=True), .02 * upper)
    valid = (old > 1e-6) & (np.linalg.norm(goal, axis=1) > 1e-6)

    def angle(distance, a, b):
        cosine = (a*a + distance**2 - b*b) / (2 * a * np.maximum(distance, 1e-8))
        return np.arccos(np.clip(cosine, -1, 1))

    thigh = angle(new, upper, lower) - angle(old, upper, lower)
    shin = angle(new, lower, upper) - angle(old, lower, upper)
    ratio = np.minimum(1., .47 / np.maximum(abs(thigh + shin), 1e-8))
    bend[~valid] = 0.
    aim = Rotation.from_matrix(np.stack([swing(a, b) if ok else np.eye(3)
                                         for a, b, ok in zip(line, goal, valid)]))
    return [(aim * Rotation.from_rotvec(bend * (change * ratio)[:, None])).as_matrix()
            for change in (thigh, -shin)]


def fit_feet(rig, mapping, mesh, world, rotations, motion, scale):
    """Adjust local leg rotations only. The full mesh floor solve runs next."""
    contacts = source_contacts(motion)
    joints = np.asarray(motion['joint_positions'])
    names = list(motion['joint_names'])
    n = len(joints)
    poses = world[:n].copy()
    chains = {side: [mapping[side + role] for role in ('Leg', 'Shin', 'Foot')] for side in SIDES}
    stance, shoes = {}, {}
    for side in SIDES:
        mask = contacts[side]
        # Ignore isolated one-interval detections when fitting, keep them in audits.
        contacts[side] = mask & (np.r_[False, mask[:-1]] | np.r_[mask[1:], False])
    flight = _flight(motion, contacts, scale)
    for side, mask in contacts.items():
        mask &= (flight[:-1] == 0.) & (flight[1:] == 0.)
        stance[side] = np.r_[mask, False] | np.r_[False, mask]
        shoes[side] = _shoe(rig, mesh, chains[side][-1])
    support = stance['Left'].astype(int) + stance['Right']
    if not support.any() or any(skin.shape[0] < 3 for _, skin in shoes.values()):
        return rotations, None, np.zeros(len(world)), np.zeros(len(world))

    # Tip the shoe toward its authored ground orientation, preserving heading.
    # Fade around stance and allow more pitch in the swinging foot.
    near = maximum_filter1d(support, 5) > 0
    strength = gaussian_filter1d(near.astype(float), 1.)
    height, offset, source_y = {}, {}, {}
    for side, prefix in zip(SIDES, ('l_', 'r_')):
        indices = [names.index(prefix + role) for role in ('ankle', 'foot')]
        source_y[side] = joints[:, indices, 1].min(axis=1)
        nodes, skin = shoes[side]
        ankle = nodes[0]
        up = poses[:, ankle, :3, :3] @ rig.reference[ankle, 1, :3]
        tilt = Rotation.from_matrix(np.stack([swing(v, [0, 1, 0]) for v in up])).as_rotvec()
        planted = gaussian_filter1d(maximum_filter1d(stance[side].astype(float), 3), 1.)
        # Preserve the orientation of a raised leg, for example during a kick.
        low = np.clip((.38 - source_y[side]) / .16, 0., 1.)
        # Near upside down there is no stable shortest way to turn upright.
        confidence = np.clip(2 * (1 + up[:, 1]), 0., 1.)
        weight = strength * (.65 + .20 * planted) * low * confidence
        turn = Rotation.from_rotvec(_cap(tilt * weight[:, None], .98)).as_matrix()
        pivot = poses[:, ankle, :3, 3]
        for node in nodes:
            poses[:, node, :3, :3] = turn @ poses[:, node, :3, :3]
            relative = poses[:, node, :3, 3] - pivot
            poses[:, node, :3, 3] = pivot + (turn @ relative[..., None])[..., 0]
        height[side], travel = _shoe_travel(skin, poses)
        offset[side] = _horizontal(travel, contacts[side])

    # Bring both shoes to the same plane in double support. When just one is
    # planted, give the other clearance proportional to the source swing.
    plane = sum(height[s] * stance[s] for s in SIDES) / np.maximum(support, 1)
    output = rotations.copy()
    for side in SIDES:
        chain = chains[side]
        leg = sum(np.linalg.norm(poses[0, a, :3, 3] - poses[0, b, :3, 3]) for a, b in zip(chain, chain[1:]))
        delta = np.zeros((n, 3))
        delta[:, [0, 2]] = _cap(offset[side], .12 * leg)
        clearance = np.clip(source_y[side] - .035, 0., .15) * scale * .7
        dy = plane - height[side]
        dy = np.where(stance[side], dy, np.maximum(0., dy + clearance))
        delta[:, 1] = np.clip(gaussian_filter1d(np.where(support, dy, 0.), .55), -.22 * leg, .25 * leg)
        delta[~near | (source_y[side] >= .38)] = 0.
        turns = _leg_turns(poses, chain, delta)
        parent_turn = np.eye(3)
        # Helpers inherit their parent's world turn. Counter-rotate the ankle
        # so the IK step keeps the fitted world-space foot orientation.
        for node, turn in zip(chain, [*turns, np.eye(3)]):
            parent = parent_turn @ poses[:, rig.parents[node], :3, :3]
            local = parent.transpose(0, 2, 1) @ turn @ poses[:, node, :3, :3]
            values = Rotation.from_matrix(local).as_quat()
            unchanged = (strength == 0.) | (source_y[side] >= .38)
            values[unchanged] = rotations[node][:n][unchanged]
            values[1:] *= np.where(np.sum(values[1:] * values[:-1], axis=1) < 0, -1., 1.).cumprod()[:, None]
            output[node] = np.vstack([values, values[-1]]) if len(world) > n else values
            parent_turn = turn
    # A flatter shoe can leave the entire body above the floor, especially
    # after standing up. Permit a small downward refit only around stance.
    # Human base meshes can need 13 cm in source units to settle after a
    # roll. This is a limit, not a fixed translation. The skin sets the floor.
    allowance = .15 * scale * gaussian_filter1d((support > 0).astype(float), .65)
    allowance[flight > 0] = 0.
    if len(world) > n:
        allowance = np.r_[allowance, allowance[-1]]
        flight = np.r_[flight, flight[-1]]
    report = dict(intervals={s: int(contacts[s].sum()) for s in SIDES},
                  source_flight_scaled_m=float(flight.max()))
    return output, report, allowance, flight
