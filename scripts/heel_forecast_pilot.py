"""One experimental 60 Hz heel timing proxy. See docs/spar-pilot.md.

All positions use world metres with Y up. Forecasting only reads a prefix.
The offline scorer alone can see the rest of the trajectory.
"""

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Observation:
    frame: int
    side: int
    features: np.ndarray


@dataclass(frozen=True)
class Model:
    center: np.ndarray
    scale: np.ndarray
    intercept: float
    slopes: np.ndarray
    median: float

    def predict(self, observation: Observation) -> dict[str, float]:
        """Return three lead times in seconds, bounded by the scoring horizon."""
        x = observation.features
        distance, speed, closing, _ = x
        estimates = {
            "training_median": self.median,
            "constant_velocity": distance * closing / max(1e-12, speed**2),
            "ridge": self.intercept + ((x - self.center) / self.scale) @ self.slopes,
        }
        return {key: float(np.clip(value, 0, 1)) for key, value in estimates.items()}


def observe(heels, knees, target) -> Observation | None:
    """Return one observation on the first 18 cm rise. Markers are [time, L/R, xyz].

    Use the larger lift when both heels trigger together, left on a tie.
    Abstain if fewer than four frames precede and include that instant.
    """
    goal = np.asarray(target, dtype=float)
    if goal.shape != (3,) or not np.isfinite(goal).all():
        raise ValueError("Expected one finite 3D target")
    previous = []
    for frame, (heel, knee) in enumerate(zip(heels, knees, strict=True)):
        pose = np.asarray([heel, knee], dtype=float)
        if pose.shape != (2, 2, 3) or not np.isfinite(pose).all():
            raise ValueError("Expected two finite 3D heels and knees per frame")
        if frame == 0:
            initial = pose[:, :, 1].copy()
        previous.append(pose[0])
        if len(previous) > 4:
            previous.pop(0)
        lift = pose[0, :, 1] - initial[0]
        if lift.max() < 0.18:
            continue
        if frame < 3:
            return None
        side = int(lift.argmax())
        # Slope of a least-squares line through four equally spaced positions.
        velocity = 60 * ((np.arange(4) - 1.5) @ np.asarray(previous)[:, side]) / 5
        delta = goal - pose[0, side]
        distance = np.linalg.norm(delta)
        x = np.array([
            distance,
            np.linalg.norm(velocity),
            delta @ velocity / max(1e-12, distance),
            pose[1, side, 1] - initial[1, side],
        ])
        return Observation(frame, side, x)
    return None


def label(heels, target, observation: Observation) -> tuple[float, float, bool]:
    """Offline lead in seconds, distance in metres and a boundary flag."""
    start = observation.frame
    path = np.asarray(heels[start : start + 61], dtype=float)
    goal = np.asarray(target, dtype=float)
    if path.ndim != 3 or path.shape[1:] != (2, 3) or not len(path) or goal.shape != (3,):
        raise ValueError("Expected a nonempty heel trajectory and a 3D target")
    d = np.linalg.norm(path[:, observation.side] - goal, axis=1)
    if not np.isfinite(d).all():
        raise ValueError("Invalid distance")
    first = int(d.argmin())
    return first / 60, float(d[first]), first in (0, len(d) - 1)


def fit(observations, seconds) -> Model:
    """Fit once on training examples only. Use population SD and penalty four."""
    x = np.asarray([item.features for item in observations], dtype=float)
    y = np.asarray(seconds, dtype=float)
    if x.shape != (len(x), 4) or y.shape != (len(x),) or len(x) < 2:
        raise ValueError("Expected matching observations and lead times")
    if not np.isfinite(x).all() or not np.all((0 <= y) & (y <= 1)):
        raise ValueError("Expected finite features and leads in [0, 1]")
    center = x.mean(axis=0)
    scale = x.std(axis=0)
    if (scale == 0).any():
        raise ValueError("Each predictor must vary in training")
    z = (x - center) / scale
    slopes = np.linalg.solve(z.T @ z + 4 * np.eye(4), z.T @ (y - y.mean()))
    return Model(center, scale, float(y.mean()), slopes, float(np.median(y)))
