"""Keep the gray mannequins' hands clear of the trunk and thighs during playback."""

import numpy as np
from prompt_foot_contact import _leg_turns
from scipy.ndimage import gaussian_filter1d, maximum_filter1d
from scipy.spatial import cKDTree


def _subtree(rig, root):
    nodes = [root]
    for node in nodes:
        nodes.extend(rig.document['nodes'][node].get('children', []))
    return nodes


def _outward_shift(hand, body, sign):
    """Estimate lateral clearance using nearby skin vertices in the plane of travel."""
    # The YZ search radius bridges gaps between sampled surface vertices.
    radius, padding = 0.022, 0.005
    low = hand[:, 1:].min(axis=0) - radius
    high = hand[:, 1:].max(axis=0) + radius
    lateral = sign * hand[:, 0]
    nearby = body[
        (sign * body[:, 0] > lateral.min() - padding)
        & (body[:, 1:] > low).all(axis=1)
        & (body[:, 1:] < high).all(axis=1)
    ]
    if not len(nearby):
        return 0.0
    pairs = cKDTree(hand[:, 1:]).sparse_distance_matrix(
        cKDTree(nearby[:, 1:]), radius, output_type='coo_matrix'
    )
    return (sign * nearby[pairs.col, 0] - lateral[pairs.row] + padding).max(initial=0.0)


def _wrist_target(world, chain, outward):
    """Keep wrist height and depth close to the source as the elbow straightens."""
    shoulder, elbow, wrist = [world[:, node, :3, 3] for node in chain]
    reach = np.linalg.norm(elbow - shoulder, axis=1) + np.linalg.norm(wrist - elbow, axis=1)
    line = wrist - shoulder
    # Compare squared lengths. Ease toward the shoulder when the required
    # extra reach approaches the reserve, avoiding a snap to full extension.
    spare = np.maximum(0.0, reach**2 - np.sum(line**2, axis=1))
    demand = np.maximum(0.0, (line[:, 0] + outward) ** 2 - line[:, 0] ** 2)
    reduction = demand**2 / np.maximum(spare + demand, 1.0e-10)
    yz = line[:, 1:]
    scale = np.sqrt(np.maximum(0.0, 1 - reduction / np.maximum(np.sum(yz**2, axis=1), 1.0e-10)))
    return np.column_stack((outward, yz * (scale - 1)[:, None]))


def _smoothstep(x):
    u = np.clip(x, 0.0, 1.0)
    return u * u * (3 - 2 * u)


def fit_hands(rig, mapping, mesh, world, delta, phase, stride):
    """Adjust arm and forearm deltas in place before foot and palm placement.

    The preset travels along +Z. Use each shoulder's bind X for its outward
    direction. Leave hand orientation and the hand-support interval unchanged.
    Recompute world matrices after this pass.
    """
    free = 1 - _smoothstep((phase - 0.04) / 0.12) + _smoothstep((phase - 0.44) / 0.10)
    sigma = np.clip(0.042 / max(np.median(np.diff(stride)), 1.0e-6), 0.8, 3.0)
    separate_hands(rig, mapping, mesh, world, delta, free, sigma)


def separate_hands(rig, mapping, mesh, world, delta, free, sigma):
    """Fit the arms where the hand is free, using each character's skinned vertices."""
    sides = ('Left', 'Right')
    rows = world[:, :, :3, :].transpose(0, 2, 1, 3).reshape(len(world) * 3, -1)

    def skin(nodes, exclude=False):
        # Translation columns in the skin map contain the joint weights.
        weights = mesh.skin[:, 4 * np.asarray(nodes) + 3].sum(axis=1)
        selected = np.asarray(weights).ravel() >= 0.5
        points = mesh.skin[~selected if exclude else selected] @ rows.T
        return points.reshape(-1, len(world), 3).transpose(1, 0, 2)

    arms = [node for side in sides for node in _subtree(rig, mapping[side + 'Arm'])]
    body = skin(arms, exclude=True)
    for side in sides:
        names = [side + role for role in ('Arm', 'ForeArm', 'Hand')]
        chain = [mapping[name] for name in names]
        sign = np.sign(rig.reference[chain[0], 0, 3] - rig.reference[mapping['Hips'], 0, 3])
        hand = skin(_subtree(rig, chain[-1]))
        if not hand.shape[1]:
            continue
        raw = np.zeros(len(world))
        for i in np.flatnonzero(free > 0):
            raw[i] = _outward_shift(hand[i], body[i], sign)
        if not raw.any():
            continue
        envelope = maximum_filter1d(raw, 2 * round(sigma) + 1, mode='nearest')
        smooth = gaussian_filter1d(envelope, sigma, mode='nearest')
        outward = sign * free * np.minimum(np.maximum(smooth, raw), 0.11)
        goal = _wrist_target(world, chain, outward)
        for name, rotation in zip(names, _leg_turns(world, chain, goal)):
            adjusted = rotation @ delta[name]
            delta[name] = np.where((outward != 0)[:, None, None], adjusted, delta[name])
