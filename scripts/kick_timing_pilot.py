"""Experimental, opt-in timing recovery for one isolated kick on a uniform grid.

Fit from clean performances. The fitted model is independent of the motion generator.
Apply one shared time map to every animated channel. No changes to Studio defaults.
"""

from dataclasses import dataclass

import numpy as np
from scipy.interpolate import PchipInterpolator
from scipy.ndimage import gaussian_filter1d

BINS = 64


def _length(x):
    return np.linalg.norm(x, axis=-1)


@dataclass(frozen=True)
class PathSamples:
    points: np.ndarray
    times: np.ndarray
    distance: float


def sample_path(joints, times):
    """Use metres and Z up. Order pelvis, L/R shoulders, L/R knees, L/R heels.

    Resample at equal distances through the seven-joint pose trajectory.
    Return None on inactive clips, truncated lifts and unresolvable holds.
    """
    q = np.asarray(joints, dtype=float)
    t = np.asarray(times, dtype=float)
    if t.ndim != 1 or t.size < 3 or q.shape != (t.size, 7, 3):
        raise ValueError("Expected at least three frames with seven 3D markers each")
    if not np.isfinite(t).all() or not np.isfinite(q).all() or np.any(np.diff(t) <= 0):
        raise ValueError("Require finite samples and strictly increasing seconds")
    leg = np.median(_length(q[:, 3:5] - q[:, 5:]))
    if leg < 1e-6:
        raise ValueError("Degenerate leg geometry")
    q = q * (0.465 / leg)
    q[:, :, 2] -= np.min(q[:, 5:, 2])
    z = q[:, 5:, 2]
    h = np.max(z - z.min(axis=0), axis=-1)
    threshold = 0.16
    active = np.flatnonzero(h >= threshold)
    if len(active) < 4 or active[0] == 0 or active[-1] == len(t) - 1:
        return None
    a, b = active[[0, -1]]
    # Avoid duplicating an endpoint if the foot is exactly at threshold.
    start = a - 1 + (threshold - h[a - 1]) / (h[a] - h[a - 1])
    end = b + (h[b] - threshold) / (h[b] - h[b + 1])
    inside = np.arange(a, b + 1)
    positions = np.r_[start, inside[(inside > start) & (inside < end)], end]
    indices = np.arange(len(t))
    ts = np.interp(positions, indices, t)
    p = np.column_stack(
        [np.interp(positions, indices, x) for x in q.reshape(len(t), -1).T]
    )
    steps = _length(np.diff(p, axis=0)) / np.sqrt(7)
    if np.any(steps < 1e-8) or steps.sum() < 0.2:
        return None
    arc = np.r_[0, steps.cumsum()]
    grid = np.linspace(0, arc[-1], BINS + 1)
    samples = np.column_stack([np.interp(grid, arc, x) for x in p.T])
    return PathSamples(
        samples.reshape(BINS + 1, 7, 3), np.interp(grid, arc, ts), arc[-1]
    )


def features(path):
    """Compute geometry without exposing the original time intervals to the fit."""
    ds = path.distance / BINS
    tangent = np.diff(path.points, axis=0) / ds
    mid = (path.points[:-1] + path.points[1:]) / 2
    i = np.arange(BINS)
    higher = mid[:, 5:, 2].argmax(axis=1)
    foot = mid[i, 5 + higher]
    support = mid[i, 6 - higher]
    knee = mid[i, 3 + higher]
    pelvis = mid[:, 0]
    shoulders = mid[:, 1:3].mean(axis=1)
    direction = tangent[i, 5 + higher]

    def log_curvature(width):
        smooth = gaussian_filter1d(tangent, width, axis=0, mode="nearest")
        change = np.gradient(smooth, axis=0) / ds
        return np.log(np.sqrt(np.mean(_length(change) ** 2, axis=1)) + 0.2)

    local = log_curvature(1.2)
    return np.column_stack(
        [
            local,
            log_curvature(3.2),
            foot[:, 2],
            support[:, 2],
            _length(pelvis - foot),
            _length(shoulders - pelvis),
            knee[:, 2] - pelvis[:, 2],
            _length(direction),
            _length(tangent[:, 0]),
            direction[:, 2],
            _length(tangent[i, 3 + higher]),
            _length(tangent[:, 1] - tangent[:, 2]),
            _length(tangent[i, 6 - higher]),
            local * foot[:, 2],
            local * direction[:, 2],
        ]
    )


@dataclass(frozen=True)
class TimingModel:
    mean: np.ndarray
    scale: np.ndarray
    coefficients: np.ndarray
    intercept: float
    lower: float
    upper: float

    def predict(self, path):
        """Estimate timestamps while retaining the observed start and end."""
        x = (features(path) - self.mean) / self.scale
        log_speed = np.clip(
            x @ self.coefficients + self.intercept, self.lower, self.upper
        )
        dt = gaussian_filter1d(
            path.distance / BINS / np.exp(log_speed), 1.3, mode="nearest"
        )
        clock = np.r_[0, np.cumsum(dt)]
        return path.times[0] + clock * ((path.times[-1] - path.times[0]) / clock[-1])


def fit(examples):
    """Fit a ridge model of log path speed. Only pass training paths here."""
    paths = list(examples)
    if not paths or any(p is None for p in paths):
        raise ValueError("Fitting requires complete motion paths")
    x = np.vstack([features(p) for p in paths])
    y = np.concatenate([np.log(p.distance / BINS / np.diff(p.times)) for p in paths])
    mean = x.mean(axis=0)
    scale = x.std(axis=0).clip(1e-6)
    z = (x - mean) / scale
    penalty = 0.10 * len(z) * np.eye(z.shape[1])
    coefficients = np.linalg.solve(z.T @ z + penalty, z.T @ (y - y.mean()))
    return TimingModel(mean, scale, coefficients, y.mean(), y.min(), y.max())


def _bounded(t, proposal, start, end, strength):
    # Smooth corrections in log time, taper at edges and preserve the original duration.
    dt = np.diff(t)
    changes = np.log(np.diff(proposal) / dt)
    changes = gaussian_filter1d(changes, 0.025 / np.median(dt), mode="nearest")
    edge = np.minimum(t[:-1] - start, end - t[1:])
    fade = np.sin(np.clip(edge / 0.080, 0.0, 1.0) * (np.pi / 2)) ** 2
    if not fade.any():
        return t.copy()

    def scaled(offset):
        log_ratio = np.clip(fade * (changes + offset), -np.log(2.0), np.log(2.0))
        return dt * np.exp(log_ratio * strength)

    # A shared bias preserves total time even if some intervals hit their caps.
    lo, hi = -changes.max(), -changes.min()
    for _ in range(60):
        mid = (lo + hi) / 2
        if scaled(mid).sum() < dt.sum():
            lo = mid
        else:
            hi = mid
    result = t[0] + np.r_[0, np.cumsum(scaled((lo + hi) / 2))]
    fixed = (t <= start) | (t >= end)
    result[fixed] = t[fixed]
    return result


def preview(joints, times, model, *, strength=1.0):
    """Return retimed key seconds, preserving pose order, duration and a 0.5–2× rate.

    Intended for an explicitly selected kick with a known timing problem. Clean
    performances can get worse. The lift detector also triggers on other actions.
    """
    if not np.isscalar(strength) or not 0 <= strength <= 1:
        raise ValueError("Expected strength in [0, 1]")
    t = np.asarray(times, dtype=float)
    path = sample_path(joints, t)
    if path is None or strength == 0:
        return t.copy()
    dt = np.diff(t)
    if not np.allclose(dt, dt.mean(), rtol=1e-4, atol=1e-8):
        raise ValueError("Resample to a uniform time grid for preview")
    start, end = path.times[[0, -1]]
    between = (t > start) & (t < end)
    proposal = t.copy()
    proposal[between] = PchipInterpolator(path.times, model.predict(path))(t[between])
    result = _bounded(t, proposal, start, end, strength)
    ratio = np.diff(result) / dt
    if not np.all((ratio >= 0.5 - 1e-8) & (ratio <= 2 + 1e-8)):
        raise ValueError("Invalid preview clock")
    return result
