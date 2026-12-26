"""One-axis strike recoil for an offline animation experiment.

Use a separate signed force trace for each limb. The rig-specific mapping
from displacement to joint poses and the contact simulator are external.
"""

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Response:
    """Effective animation parameters for an underdamped spring."""

    mass_kg: float
    natural_rad_s: float
    decay_per_s: float

    def displacement(self, force_n, hz=720.0, tail_s=0.26):
        """Return metres to subtract along the strike axis on the input clock.

        The input is the component of force applied to the target along
        that axis in newtons. A positive sample resists forward travel.
        Start at rest, truncate each impulse at tail_s, and keep the input
        length. Include trailing zero force samples to observe recovery.
        """
        force = np.asarray(force_n, dtype=float)
        if force.ndim != 1 or not force.size or not np.isfinite(force).all():
            raise ValueError("Expected one finite, nonempty force trace")
        mass, w, decay = self.mass_kg, self.natural_rad_s, self.decay_per_s
        if not np.isfinite([mass, w, decay, hz, tail_s]).all() or not (
            mass > 0 and 0 < decay < w and hz > 0 and tail_s > 0
        ):
            raise ValueError(
                "Require positive parameters and decay below natural frequency"
            )
        damped = np.sqrt((w - decay) * (w + decay))
        t = np.arange(min(force.size, np.ceil(hz * tail_s))) / hz
        kernel = np.exp(-decay * t) * np.sin(damped * t) / (mass * damped)
        return np.convolve(force, kernel)[: force.size] / hz


JAB = Response(24, 52, 21)
CROSS = Response(27, 42, 20)
HEEL = Response(29, 37, 18)


def fit_recoil(
    contact_forces,
    responses,
    key_count,
    *,
    fps=60,
    substeps=12,
    tolerance_m=0.00005,
    max_steps=12,
):
    """Fit key displacements against a caller's moving target simulation.

    contact_forces takes (limbs, key_count) offsets in metres, reapplies them
    to the same unloaded pose sequence and simulates from the initial state.
    It returns signed forces (limbs, (key_count - 1) * substeps + 1), including
    both endpoints. Return the last *evaluated* offsets if the largest absolute
    change meets tolerance. Fail explicitly on an unstable fit.
    """
    counts = (key_count, substeps, max_steps)
    if not all(isinstance(value, (int, np.integer)) for value in counts):
        raise ValueError("Require whole key, substep and iteration counts")
    if not np.isfinite(fps) or fps <= 0:
        raise ValueError("Require a positive finite key rate")
    if len(responses) == 0 or key_count < 2 or substeps < 1 or max_steps < 1:
        raise ValueError("Require limbs, at least two keys, substeps and iterations")
    if not np.isfinite(tolerance_m) or tolerance_m <= 0:
        raise ValueError("Require positive finite tolerance")
    offsets = np.zeros((len(responses), key_count))
    shape = (len(responses), (key_count - 1) * substeps + 1)
    for _ in range(max_steps):
        force = np.asarray(contact_forces(offsets.copy()), dtype=float)
        if force.shape != shape:
            raise ValueError(f"Expected forces with shape {shape}, got {force.shape}")
        updated = np.stack(
            [
                model.displacement(trace, fps * substeps)[::substeps]
                for model, trace in zip(responses, force)
            ]
        )
        delta = updated - offsets
        error = np.abs(delta).max()
        if error < tolerance_m:
            return offsets
        offsets += 0.68 * delta
    raise RuntimeError(
        f"Recoil fit failed after {max_steps} steps (residual {error:.6g} m)"
    )
