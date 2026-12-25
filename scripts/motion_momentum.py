"""Small world-space hip corrections for the +Z run, roll and rise preset."""

import clarabel
import numpy as np
from scipy import sparse


def _mass_center(world, mapping):
    """Estimate body motion from segment positions and approximate mass fractions."""

    def joint(name):
        return world[:, mapping[name], :3, 3]

    # Trunk and head account for 58%, each leg 16% and each arm 5%.
    center = 0.50 * (0.53 * joint('Hips') + 0.47 * joint('Neck1')) + 0.08 * joint('Head')
    for side in ('Left', 'Right'):
        for start, end, mass, fraction in (
            ('Leg', 'Shin', 0.100, 0.43),
            ('Shin', 'Foot', 0.046, 0.43),
            ('Foot', 'ToeBase', 0.014, 0.50),
            ('Arm', 'ForeArm', 0.028, 0.44),
            ('ForeArm', 'Hand', 0.016, 0.43),
        ):
            center += mass * ((1 - fraction) * joint(side + start) + fraction * joint(side + end))
        center += 0.006 * joint(side + 'Hand')
    return center


def _midpoints(x):
    return 0.5 * (x[:-1] + x[1:])


def _solve(
    origin, rate, position, velocity, acceleration, jerk, lower, upper, gravity=None, speed_limit=None
):
    """Minimize offset and added speed, plus acceleration error and jerk of the corrected path.

    Each cost scale is in physical units. A smaller scale increases the penalty.
    Differences of odd order fall halfway between keys.
    """
    identity = sparse.eye(len(origin), format='csc')
    d1 = (identity[1:] - identity[:-1]) * rate
    d2 = (d1[1:] - d1[:-1]) * rate
    d3 = (d2[1:] - d2[:-1]) * rate
    accel = sparse.diags(1 / acceleration[1:-1]) @ d2
    change = sparse.diags(1 / _midpoints(jerk[1:-1])) @ d3
    smooth = accel.T @ accel + change.T @ change
    preserve = sparse.diags(1 / position**2) + d1.T @ sparse.diags(1 / _midpoints(velocity) ** 2) @ d1
    quadratic = sparse.triu(preserve + smooth, format='csc')
    linear = smooth @ (origin - origin[0])
    if gravity is not None:
        linear += accel.T @ (gravity[1:-1] / acceleration[1:-1])

    rows, limits = [identity, -identity], [upper, -lower]
    if speed_limit is not None:
        rows.extend((d1, -d1))
        limits.extend((speed_limit, speed_limit))
    bounds = np.concatenate(limits)
    settings = clarabel.DefaultSettings()
    settings.verbose = False
    result = clarabel.DefaultSolver(
        quadratic,
        linear,
        sparse.vstack(rows, format='csc'),
        bounds,
        [clarabel.NonnegativeConeT(len(bounds))],
        settings,
    ).solve()
    if result.status not in (clarabel.SolverStatus.Solved, clarabel.SolverStatus.AlmostSolved):
        raise RuntimeError(f'Hip trajectory solve failed with {result.status}')
    return np.clip(result.x, lower, upper)


def _smoothstep(x):
    u = np.clip(x, 0.0, 1.0)
    return u * u * (3 - 2 * u)


def momentum_delta(world, mapping, durations):
    """Return one XYZ offset in metres per key, including both fixed endpoints.

    Input matrices already include root motion, with the floor at Y=0. Durations
    are run, roll and rise in seconds. Apply before the final dense floor check.
    """
    world = np.asarray(world, dtype=float)
    seconds = np.asarray(durations, dtype=float)
    if seconds.shape != (3,) or not np.isfinite(seconds).all() or np.any(seconds <= 0):
        raise ValueError('Expected three positive finite durations')
    if world.ndim != 4 or world.shape[2:] != (4, 4) or len(world) < 4 or not np.isfinite(world).all():
        raise ValueError('Expected at least four finite frames of world matrices')

    rate = (len(world) - 1) / seconds.sum()
    time = np.arange(len(world)) / rate
    run_end, roll_duration, _ = seconds
    phase = (time - run_end) / roll_duration
    center = _mass_center(world, mapping)

    def window(start, end, blend):
        return _smoothstep((phase - start) / blend) * (1 - _smoothstep((phase - end) / blend))

    # Ease the correction budgets around the two transitions and the palm plant.
    roll = window(-0.075, 0.94, 0.13)
    transition = window(-0.065, 0.205, 0.055) + window(0.76, 0.97, 0.075)
    palms = window(0.23, 0.36, 0.065)
    tuck = roll * (1 - palms) * (1 - transition)

    # In flight favor constant horizontal velocity and downward acceleration.
    # Ankle and toe heights fade these targets out before the last foot strike.
    feet = [mapping[s + j] for s in ('Left', 'Right') for j in ('Foot', 'ToeBase')]
    low = world[:, feet, 1, 3].min(axis=1)
    flight = _smoothstep((low - 0.085) / 0.04) * _smoothstep((run_end - time - 0.075) / 0.06)
    swing = _smoothstep((low - 0.045) / 0.038) * _smoothstep((run_end - time) / 0.12)

    # Cap the change in forward speed during support to limit added foot slide.
    airborne = (low > 0.068) & (time < run_end - 0.07)
    cap = 0.02 + 0.08 * window(-0.08, 0.16, 0.08) + 0.055 * window(0.74, 0.96, 0.08) + 0.025 * roll
    cap = np.where(airborne[:-1] | airborne[1:], 0.50, _midpoints(cap))
    travel = 0.009 + 0.018 * roll
    lift = 0.0008 + 0.003 * (time < run_end) + 0.005 * roll + 0.009 * window(0.175, 0.36, 0.065)
    travel[[0, -1]] = lift[[0, -1]] = 0.0
    delta = np.zeros_like(center)
    delta[:, 2] = _solve(
        center[:, 2],
        rate,
        position=0.005 + 0.017 * roll + 0.005 * transition,
        velocity=0.008 + 0.041 * transition + 0.18 * swing + 0.02 * tuck + 0.007 * palms,
        acceleration=8.0 - 7.65 * flight,
        jerk=130.0 - 75 * transition + 220 * swing,
        lower=-travel,
        upper=travel,
        speed_limit=cap,
    )
    # A nonnegative correction preserves existing ground clearance.
    delta[:, 1] = _solve(
        center[:, 1],
        rate,
        position=0.004 + 0.009 * roll,
        velocity=0.14 + 0.25 * roll,
        acceleration=8.0 - 7.4 * flight,
        jerk=130.0 - 45 * roll + 100 * flight,
        lower=np.zeros(len(world)),
        upper=lift,
        gravity=9.81 * flight,
    )
    return delta
