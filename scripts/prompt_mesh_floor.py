"""Fit generated humanoid motion to the target skin over a flat world Y=0 floor."""
import clarabel
import numpy as np
from scipy import sparse
from scipy.ndimage import gaussian_filter1d, maximum_filter1d
from scipy.spatial.transform import Rotation, Slerp

from gltf_tools import local_matrix
from prompt_foot_contact import fit_feet

FPS = 20  # native SprongMotion keys
HZ = 240  # also includes the 30 Hz import samples
MARGIN = .006  # metres, for playback precision and importer key reduction


class MeshFloor:
    """Precompute the linear map from world matrix Y rows to every vertex Y."""

    def __init__(self, rig, hips):
        blocks = []
        for primitive in rig.primitives:
            positions = primitive['positions']
            points = np.c_[positions, np.ones(len(positions))]
            if primitive['joints'] is None:
                rows = np.arange(len(points))
                nodes = np.full(len(points), primitive['node'])
                vectors = points
            else:
                weights = primitive['weights']
                rows, slots = np.nonzero(weights)
                indices = primitive['joints'][rows, slots]
                nodes = np.asarray(rig.joints)[indices]
                vectors = np.einsum('ijk,ik->ij', rig.inverse[indices], points[rows])
                vectors *= weights[rows, slots, None]
            cols = nodes[:, None] * 4 + np.arange(4)
            blocks.append(sparse.csr_matrix((vectors.ravel(), (rows.repeat(4), cols.ravel())),
                                            shape=(len(points), 4 * len(rig.parents))))
        self.skin = sparse.vstack(blocks, format='csr')
        # An unmapped helper can still follow the hips. Mixed weights can make
        # a vertex move by only a fraction of a world-space pelvis adjustment.
        follows = np.zeros(len(rig.parents))
        for node in range(len(follows)):
            ancestor = node
            while ancestor >= 0 and ancestor != hips:
                ancestor = rig.parents[ancestor]
            follows[node] = ancestor == hips
        self.response = self.skin[:, 3::4] @ follows
        self.height = float(np.ptp(self.skin @ rig.reference[:, 1, :].ravel()))

    def measure(self, worlds):
        """Return the lowest point and the least vertical shift at each sample."""
        batch = max(1, 1_000_000 // self.skin.shape[0])
        moving = self.response > 1e-8
        minimum, required = [], []
        for start in range(0, len(worlds), batch):
            part = worlds[start:start + batch]
            y = self.skin @ part[:, :, 1, :].reshape(len(part), -1).T
            if not np.isfinite(y).all():
                raise ValueError('Non-finite mesh height')
            minimum.append(y.min(axis=0))
            if np.any(y[~moving] < 0):
                raise ValueError('Geometry outside the mapped hips is below ground. Check the rig and floor origin.')
            shift = MARGIN - y[moving] / self.response[moving, None]
            required.append(shift.max(axis=0, initial=-np.inf))
        return np.concatenate(minimum), np.concatenate(required)


def _blend(keys, at):
    """Sparse linear interpolation, including a possibly shorter last interval."""
    left = np.searchsorted(keys, at, side='right').clip(1, len(keys)-1) - 1
    t = (at - keys[left]) / (keys[left + 1] - keys[left])
    return sparse.csr_matrix((np.c_[1-t, t].ravel(), (np.arange(len(at)).repeat(2),
                              np.c_[left, left+1].ravel())), shape=(len(at), len(keys)))


def _rotations(rotations, keys, at):
    return {node: Slerp(keys, Rotation.from_quat(values))(at).as_quat()
            for node, values in rotations.items()}


def _worlds(rig, translations, rotations, blend):
    local = np.array([local_matrix(node) for node in rig.document['nodes']])
    world = np.broadcast_to(local, (blend.shape[0], *local.shape)).copy()
    for node, values in rotations.items():
        world[:, node, :3, :3] = Rotation.from_quat(values).as_matrix()
        world[:, node, :3, 3] = blend @ translations[node]
    done = set()

    def visit(node):
        if node not in done:
            parent = rig.parents[node]
            if parent >= 0:
                visit(parent)
                world[:, node] = world[:, parent] @ world[:, node]
            done.add(node)

    for node in range(len(local)):
        visit(node)
    return world


def _contact_spans(y, hip_y, height, segments):
    """Keep distinct impacts separate, even in a single long prompt."""
    end = len(y) - 1 - int(segments is not None)
    boundaries = [part['start_frame'] for part in segments] if segments else [0]
    reach = hip_y - y
    pad = round(.6 * FPS)
    for start, stop in zip(boundaries, boundaries[1:] + [end]):
        severe = np.flatnonzero(y[start:stop+1] < -.18 * height) + start
        if not len(severe):
            continue
        for group in np.split(severe, np.flatnonzero(np.diff(severe) > 2 * pad) + 1):
            a, b = max(start, group[0] - pad), min(stop, group[-1] + pad)
            # A constant calibration offset or a vertical jump alone doesn't
            # change the distance between the hips and the lowest point.
            if np.max(np.abs(np.diff(reach[a:b+1])), initial=0.) > .08 * height:
                yield a, b


def _ease_deep_contacts(rig, mesh, hips, translations, rotations, segments, keys, samples, blend):
    """Spread fast changes in required support height inside an authored part."""
    raw = _worlds(rig, translations, rotations, sparse.eye(len(keys), format='csr'))
    y, _ = mesh.measure(raw)
    height = max(mesh.height, 1e-4)
    spans = list(_contact_spans(y, raw[:, hips, 1, 3], height, segments))
    allowance = np.zeros(len(keys))
    if not spans:
        return rotations, 0., allowance
    smoothed = {node: values.copy() for node, values in rotations.items()}
    for a, b in spans:
        # A refitted pose can pull a formerly planted surface off the floor.
        # Permit a small downward adjustment that fades out for airborne poses.
        allowance[a:b+1] = np.clip(.04 * height - y[a:b+1], 0., .025 * height)
        weight = np.clip((maximum_filter1d(-y[a:b+1], 5) / height - .05) / .08, 0., 1.)
        weight = gaussian_filter1d(weight, 1.5)[:, None]
        weight[[0, -1]] = 0.
        for node, values in rotations.items():
            # transfer() already placed adjacent quaternions in the same hemisphere.
            q = values[a:b+1]
            eased = q + weight * (gaussian_filter1d(q, 2.4, axis=0) - q)
            smoothed[node][a:b+1] = eased / np.linalg.norm(eased, axis=1, keepdims=True)
    poses = _worlds(rig, translations, _rotations(smoothed, keys, samples), blend)
    lowest, _ = mesh.measure(poses)
    reach = poses[:, hips, 1, 3] - lowest
    # Allocate more of the existing time budget to poses that would otherwise
    # need a sudden upward/downward jump. A time term keeps the warp monotone.
    cost = np.hypot(np.diff(reach), height * np.diff(samples))
    distance = np.r_[0., np.cumsum(gaussian_filter1d(cost, HZ / 120))]
    warped = keys.copy()
    for a, b in spans:
        lo, hi = np.interp(keys[[a, b]], samples, distance)
        warped[a+1:b] = np.interp(np.linspace(lo, hi, b-a+1)[1:-1], distance, samples)
    adjusted = _rotations(smoothed, keys, warped)
    for node, values in adjusted.items():
        values[warped == keys] = smoothed[node][warped == keys]
        values[1:] *= np.where(np.sum(values[1:] * values[:-1], axis=1) < 0, -1., 1.).cumprod()[:, None]
    return adjusted, float(np.max(np.abs(warped - keys))), allowance


def _lift(hip_y, constraints, required, allowance, held):
    """Least excess height with a curvature penalty and hard clearance bounds."""
    count = len(hip_y) - int(held)
    # Share the final variable for the timed clip's duplicated last sample.
    variable = sparse.eye(count, format='csr')
    if held:
        variable = sparse.vstack((variable, variable[-1]), format='csr')
    lower = sparse.vstack(constraints, format='csr') @ variable
    bound = np.concatenate(required)
    if bound.max() <= 0. and not allowance.any():
        return np.zeros(len(hip_y))
    # Keep unrelated keys (including clear airborne motion) exactly fixed.
    # Only solve for keys contributing to a deficit or an eased contact.
    limits = -allowance[:count]
    needed = bound > lower @ limits
    active = np.union1d(lower[needed].nonzero()[1], np.flatnonzero(limits))
    variable = variable[:, active]
    curvature = sparse.diags([1., -2., 1.], [0, 1, 2], shape=(len(hip_y)-2, len(hip_y)))
    smooth = .15 * curvature.T @ curvature
    target = np.maximum(-allowance, required[0][::HZ // FPS])
    p = sparse.triu(variable.T @ (sparse.eye(len(hip_y)) + smooth) @ variable, format='csc')
    q = variable.T @ (smooth @ hip_y - target)
    matrix = sparse.vstack((sparse.eye(len(active)), lower[needed][:, active]), format='csc')
    rhs = np.r_[limits[active], bound[needed]]
    settings = clarabel.DefaultSettings()
    settings.verbose = False
    result = clarabel.DefaultSolver(p, q, -matrix, -rhs,
                                    [clarabel.NonnegativeConeT(len(rhs))], settings).solve()
    if result.status != clarabel.SolverStatus.Solved:
        raise ValueError('Unable to fit the character to the floor')
    return variable @ np.maximum(result.x, limits[active])


def fit_floor(rig, mapping, translations, rotations, motion, scale, *, plant_feet=True):
    """Adjust the new animation only. Keep the 20 Hz clock and world X/Z path."""
    hips = mapping['Hips']
    segments = motion.get('segments')
    mesh = MeshFloor(rig, hips)
    keys = np.arange(len(translations[hips])) / FPS
    samples = np.arange((len(keys)-1) * (HZ // FPS) + 1) / HZ
    native = _blend(keys, samples)
    rotations, retime, allowance = _ease_deep_contacts(
        rig, mesh, hips, translations, rotations, segments, keys, samples, native)
    contact = None
    flight = np.zeros(len(keys))
    if plant_feet:
        original = _worlds(rig, translations, rotations, sparse.eye(len(keys), format='csr'))
        rotations, contact, stance, flight = fit_feet(rig, mapping, mesh, original, rotations, motion, scale)
        allowance = np.maximum(allowance, stance)
    sampled = _rotations(rotations, keys, samples)
    poses = _worlds(rig, translations, sampled, native)
    _, required = mesh.measure(poses)
    # A default Godot import resamples the clip at 30 Hz, then plays back
    # between those keys. Constrain that second interpolation as well.
    indices = np.unique(np.r_[np.arange(0, len(samples), HZ // 30), len(samples)-1])
    baked = _blend(samples[indices], samples) @ native[indices]
    resampled = _rotations({n: q[indices] for n, q in sampled.items()}, samples[indices], samples)
    _, required_baked = mesh.measure(_worlds(rig, translations, resampled, baked))
    required += native @ flight
    required_baked += baked @ flight
    lift = _lift(poses[::HZ // FPS, hips, 1, 3], [native, baked], [required, required_baked],
                 allowance, segments is not None)
    parent = rig.parents[hips]
    basis = np.eye(3) if parent < 0 else rig.reference[parent, :3, :3]
    local_up = np.linalg.solve(basis, [0., 1., 0.])
    translations = {**translations, hips: translations[hips] + lift[:, None] * local_up}
    expected = _worlds(rig, translations, rotations, sparse.eye(len(keys), format='csr'))
    report = dict(floor_y_m=0., margin_m=MARGIN, maximum_lift_m=float(lift.max()),
                  maximum_lowering_m=float(max(0., -lift.min())),
                  maximum_pose_retime_s=retime, vertices=mesh.skin.shape[0])
    if contact is not None:
        report['foot_contact'] = contact
    return expected, translations, rotations, mesh, report


def verify_floor(mesh, rig, sampler, times, *, fps=FPS):
    """Measure the GLB decoded from disk, including motion between stored keys."""
    if any(mode != 'LINEAR' for _, _, _, _, mode in sampler.channels):
        raise ValueError('Unexpected interpolation in the exported motion')
    samples = np.linspace(0., float(times[-1]), (len(times)-1) * (HZ // fps) + 1)
    tracks = {path: {node: values for node, kind, _, values, _ in sampler.channels if kind == path}
              for path in ('translation', 'rotation')}
    poses = _worlds(rig, tracks['translation'], _rotations(tracks['rotation'], times, samples),
                    _blend(times, samples))
    lowest, _ = mesh.measure(poses)
    if lowest.min() < 0.:
        raise ValueError('The exported character still crosses the floor')
    return dict(sample_hz=HZ, samples=len(samples), minimum_y_m=float(lowest.min()))
