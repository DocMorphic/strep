"""Refine the timed mannequin preset using sparse full-body constraints on Apple Silicon."""

import itertools
import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from kimodo_worker import CHECKSUMS, INSTALL, MODEL, SOURCE

BACKEND = 'kimodo-soma-rp-v1.2-guided'
PYTHON = INSTALL / 'py/bin/python'
WORKER = Path(__file__).resolve().with_name('kimodo_worker.py')


def available():
    """Cheap Studio capability check. Only the isolated worker imports torch."""
    try:
        return (
            os.access(PYTHON, os.X_OK)
            and (SOURCE / 'kimodo/__init__.py').is_file()
            and all((INSTALL / MODEL / name).is_file() for name in CHECKSUMS)
            and (INSTALL / MODEL / 'model.safetensors').stat().st_size == 1133177724
        )
    except OSError:
        return False


def export_refined_run_roll(character_path, profile, durations, output_glb):
    from athletic_motion import export_run_roll

    return export_run_roll(character_path, profile, durations, output_glb, refine=True)


def constraint_frames(plan):
    """Anchor the last stride, palm plant, inversion, landing and recovery at 30 Hz."""
    run, land, end = [segment['end_frame'] // 2 for segment in plan]
    frames = {0, run - 1, land, end, *range(run - 10, 4, -10)}
    frames.update(run + round(k * (land - run) / 45) for k in (6, 12, 18, 24, 29, 35, 41))
    frames.update(land + round(k * (end - land) / 45) for k in (9, 21))
    # Prevent the model adding a new action in a long, slow rise.
    anchors = sorted(frames)
    for start, stop in itertools.pairwise(anchors):
        intervals = (stop - start + 23) // 24
        frames.update(start + round((stop - start) * i / intervals) for i in range(1, intervals))
    return sorted(frames)


def generate(rig, mapping, plan, expected):
    """Send only numeric poses and semantic joint names to the local worker."""
    return generate_from_poses(rig, mapping, expected[::2], constraint_frames(plan))


def generate_from_poses(rig, mapping, world, frames):
    """Guide the worker at selected keys of a 30 Hz pose sequence."""
    import numpy as np

    if not available():
        raise RuntimeError('Install the local NVIDIA Kimodo worker or uncheck refinement.')
    nodes = list(mapping.values())
    delta = world[:, nodes, :3, :3] @ rig.reference[nodes, :3, :3].swapaxes(-1, -2)
    with TemporaryDirectory(dir=INSTALL) as temp:
        guide = Path(temp) / 'guide.npz'
        output = Path(temp) / 'motion.npz'
        np.savez(
            guide,
            names=list(mapping),
            delta=delta,
            hips=world[:, mapping['Hips'], :3, 3],
            frames=frames,
        )
        try:
            subprocess.run(
                [PYTHON, '-I', WORKER, guide, output],
                cwd=INSTALL,
                check=True,
                timeout=180,
                stdin=subprocess.DEVNULL,
                env=dict(os.environ, OMP_NUM_THREADS='5', OPENBLAS_NUM_THREADS='1'),
            )
            with np.load(output, allow_pickle=False) as data:
                learned = dict(data)
            _validate(learned, len(world), mapping)
        except (OSError, KeyError, ValueError, subprocess.SubprocessError) as error:
            raise RuntimeError(
                'Local NVIDIA Kimodo refinement failed. Check the Studio log or uncheck refinement.'
            ) from error
    return learned


def _validate(learned, count, mapping):
    import numpy as np

    names = learned['names']
    if (
        names.ndim != 1
        or names.dtype.kind != 'U'
        or len(names) != len(set(names))
        or set(mapping).difference(names)
    ):
        raise ValueError('Missing or duplicated SOMA joints')
    for field, shape in [
        ('neutral', (len(names), 3)),
        ('global_rot_mats', (count, len(names), 3, 3)),
        ('root_positions', (count, 3)),
    ]:
        array = learned[field]
        if array.shape != shape or not np.isfinite(array).all():
            raise ValueError(f'Invalid {field}')


def _blend_rotation(old, predicted, weight, limit):
    """Apply a bounded correction on the shortest rotation arc in world space."""
    import numpy as np
    from scipy.spatial.transform import Rotation

    relative = Rotation.from_matrix(predicted @ old.swapaxes(-1, -2)).as_rotvec()
    magnitude = np.linalg.norm(relative, axis=1)
    scale = weight * np.minimum(1, np.radians(limit) / np.maximum(magnitude, 1e-8))
    return Rotation.from_rotvec(relative * scale[:, None]).as_matrix() @ old


def _blend_motion(delta, phase, learned):
    import numpy as np
    from athletic_motion import turn
    from scipy.interpolate import CubicSpline, PchipInterpolator
    from scipy.ndimage import gaussian_filter1d

    def upsample(values):
        smooth = gaussian_filter1d(values.astype(float), 0.65, axis=0)
        return CubicSpline(np.arange(len(values)) * 2, smooth)(np.arange(len(phase)))

    def strength(values):
        return PchipInterpolator([0, 0.16, 0.27, 0.39, 0.49, 0.79, 1, 1.22, 1.57, 2], values)(phase)

    # Keep the guide's loaded palms, squat depth and planted feet. Give the
    # model more freedom in the run and in the head and shoulder follow-through.
    upper = strength([0.84, 0.68, 0.24, 0.14, 0.38, 0.50, 0.48, 0.62, 0.65, 0.52])
    lower = strength([0.55, 0.19, 0.14, 0.12, 0.19, 0.17, 0.04, 0.05, 0.04, 0.03])
    idx = {name: i for i, name in enumerate(learned['names'])}
    rest = learned['neutral']
    rotations = upsample(learned['global_rot_mats'])
    for name, old in delta.items():
        new = rotations[:, idx[name]]
        weight, limit = upper, 33
        if name.endswith(('Leg', 'Shin', 'Foot', 'ToeBase')):
            weight, limit = lower, 28
            if name.endswith(('Leg', 'Shin')):
                # Match the guide's axis convention before applying the
                # mannequin's own bind correction in athletic_motion.tracks.
                child = name[:-3] + 'Shin' if name.endswith('Leg') else name[:-4] + 'Foot'
                v = rest[idx[child]] - rest[idx[name]]
                new = new @ turn('x', np.degrees(np.arctan2(-v[2], -v[1])))
        elif name == 'Hips':
            weight, limit = lower, 25
        elif name in ('Spine2', 'Chest'):
            weight, limit = upper * 0.78, 23
        elif name in ('Head', 'Neck1'):
            limit = 20
        elif name.endswith('Hand'):
            weight, limit = upper * 0.84, 35
        delta[name] = _blend_rotation(old, new, weight, limit)
    return upsample(learned['root_positions'])[:, 0]


def _shape_pose(delta, phase, stride):
    """Fit the diagonal roll and keep the shins under the body through recovery."""
    import numpy as np
    from athletic_motion import smooth, turn
    from scipy.interpolate import PchipInterpolator
    from scipy.ndimage import gaussian_filter1d
    from scipy.spatial.transform import Rotation

    p = phase

    def hump(a, b, c, d):
        return smooth((p - a) / (b - a)) * (1 - smooth((p - c) / (d - c)))

    entry = 1 - smooth(p / 0.15)
    unload = hump(0.69, 0.94, 1.08, 1.58)
    squat = PchipInterpolator(
        [0, 0.72, 0.84, 0.91, 1, 1.12, 1.28, 1.48, 1.65, 2],
        [0, 0, 6, 15, 19, 19, 14, 4, 0, 0],
    )(p)
    tuck = hump(0.39, 0.52, 0.65, 0.82)
    diagonal = hump(0.18, 0.37, 0.45, 0.65)
    for role, d in list(delta.items()):
        sign = 1 if role.startswith('Left') else -1
        u = stride + (0 if sign == 1 else 0.5)
        fwd = 0.5 - 0.5 * np.cos((u + 0.14) * 2 * np.pi)
        if role.endswith(('Arm', 'Hand')):
            # Bring the forward wrist toward the sternum and let the elbow trail.
            reach = fwd**1.25 * entry
            if 'Fore' in role or 'Hand' in role:
                d = turn('y', -sign * 26 * reach) @ d
                d = (
                    turn(
                        'x',
                        -7 * (1 - fwd) * entry - 7 * sign * tuck + (12 + 7 * sign) * unload,
                    )
                    @ d
                )
                d = d @ turn('z', -sign * 4 * tuck)
            else:
                d = d @ turn(
                    'z',
                    -sign
                    * (7 * reach + 10 * hump(0.355, 0.48, 0.67, 0.84) + 5 * (1 - fwd) * entry),
                )
                d = (
                    turn(
                        'x',
                        4 * (1 - fwd) * entry - 8 * sign * tuck + (6 + 7 * sign) * unload,
                    )
                    @ d
                )
            sigma = 2.7 if role.endswith('Hand') else 2.25
            mix = hump(0.13, 0.21, 0.65, 0.92)
            clean = gaussian_filter1d(d, sigma, axis=0)
            d = Rotation.from_matrix(d + (clean - d) * mix[:, None, None]).as_matrix()
        elif role.endswith(('Leg', 'Shin', 'Foot', 'ToeBase')):
            # One knee leads over the shoulder and one heel arrives first.
            trail = hump(0.15, 0.31, 0.38, 0.56)
            split = sign * (5 * tuck + 10 * hump(0.58, 0.73, 0.77, 0.9))
            angle = split
            if role.endswith('Leg'):
                angle += sign * 6 * trail + 3 * unload + 2.4 * hump(0.52, 0.61, 0.72, 0.81)
                d = d @ turn('z', sign * 5 * hump(0.12, 0.21, 0.29, 0.36))
            else:
                angle += sign * 9 * trail
                if role.endswith('Shin'):
                    angle -= squat
                else:
                    angle += 10 * hump(0.74, 0.82, 0.83, 0.94)
            d = turn('x', angle) @ d
        else:
            if role in ('Chest', 'Spine2'):
                d = turn('y', diagonal * 12 - 6 * unload) @ turn('x', -6 * unload) @ d
            elif role in ('Head', 'Neck1'):
                d = turn('y', -23 * diagonal) @ d @ turn('z', 10 * diagonal)
        delta[role] = d


def apply_motion(rig, mapping, mesh, delta, phase, stride, nominal, learned):
    """Rebuild support after the learned motion changes the hand and foot paths."""
    import numpy as np
    from athletic_clearance import fit_hands
    from athletic_motion import STRIDE_SECONDS, smooth, support_path, tracks
    from motion_momentum import _mass_center
    from prompt_mesh_floor import _worlds
    from scipy import sparse
    from scipy.ndimage import gaussian_filter1d

    identity = sparse.eye(len(phase), format='csr')

    def posed():
        return _worlds(rig, *tracks(rig, mapping, delta, phase), identity)

    sway = _blend_motion(delta, phase, learned)
    _shape_pose(delta, phase, stride)
    fit_hands(rig, mapping, mesh, posed(), delta, phase, stride)
    world = posed()
    shift = support_path(mesh, world, phase, stride, mapping['Hips'])
    # Carry the guide's stride length into the roll. Integrate the new heel
    # motion through the landing so the feet stay put when the shins pivot.
    weight = smooth((phase[1:] - 0.59) / 0.12)
    speed = (1 - weight) * np.diff(nominal[:, 2]) + weight * np.diff(shift[:, 2])
    shift[:, 2] = np.r_[0, np.cumsum(speed)]
    center = _mass_center(world, mapping)[:, 2] + shift[:, 2]
    entry = smooth((stride * STRIDE_SECONDS + 0.20) / 0.16) * (1 - smooth((phase - 0.16) / 0.12))
    shift[:, 2] += entry * (gaussian_filter1d(center, 5) - center)
    shift[:, 0] = gaussian_filter1d(sway, 1.45) * (1 - smooth((phase - 0.54) / 0.23))
    shift[:, 0] -= np.linspace(shift[0, 0], 0, len(phase))
    return world, shift


def settle(delta, phase):
    """Ease sharp elbow corrections at palm contact and release."""
    from athletic_motion import smooth
    from scipy.ndimage import gaussian_filter1d
    from scipy.spatial.transform import Rotation

    weight = smooth((phase - 0.18) / 0.06) * (1 - smooth((phase - 0.46) / 0.09))
    for role, d in delta.items():
        if role.endswith('Arm'):
            filtered = gaussian_filter1d(d, 0.85, axis=0)
            delta[role] = Rotation.from_matrix(
                d + (filtered - d) * weight[:, None, None]
            ).as_matrix()
