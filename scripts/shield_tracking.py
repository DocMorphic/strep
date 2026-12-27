"""Estimate a moving shield's rigid pose from six labeled markers."""

import numpy as np


def _corner_axes(points):
    """Use the mean horizontal edge and the upward part of the mean side."""
    top_right, top_left, _, bottom_left, bottom_right, _ = points.swapaxes(0, 1)
    right = (top_right - top_left) + (bottom_right - bottom_left)
    up = (top_right - bottom_right) + (top_left - bottom_left)
    normal = np.cross(right, up)
    area = np.linalg.norm(normal, axis=1)
    width = np.linalg.norm(right, axis=1)
    height = np.linalg.norm(up, axis=1)
    bad = area <= 1e-8 * np.maximum(width, height) ** 2
    if bad.any():
        raise ValueError(f"Degenerate shield corners at frame {np.flatnonzero(bad)[0]}")
    x = right / width[:, None]
    z = normal / area[:, None]
    return np.stack((x, np.cross(z, x), z), axis=2)


def recover_shield(markers, *, template=None):
    """Return centroids, local-to-world rotations, a shared template and RMS errors.

    Supply (T, 6, 3) positions in metres, ordered top right, top left, middle
    left, bottom left, bottom right, middle right. Right is local +X, up +Y
    and into the prop +Z. Rotation columns are these axes in project space.
    Reconstruct a frame with template @ rotations[t].T + centers[t].
    Errors are per-frame RMS distances in metres over the six markers.

    By default the clip median calibrates a rigid shape with off-plane offsets.
    Pass a previous (6, 3) template to keep the calibration fixed across clips.
    Each pose then fits all six points independently with a proper rotation.
    No temporal smoothing, frame removal or missing-marker interpolation.
    """
    points = np.asarray(markers, dtype=float)
    if points.ndim != 3 or points.shape[1:] != (6, 3) or len(points) == 0:
        raise ValueError("Expected a nonempty (T, 6, 3) array")
    if not np.isfinite(points).all():
        raise ValueError("Marker positions must be finite")

    centers = points.mean(axis=1)
    centered = points - centers[:, None]
    axes = _corner_axes(centered)
    if template is None:
        local = centered @ axes
        template = np.median(local, axis=0)
        template -= template.mean(axis=0)
        # Restore the corner axes after the coordinate-wise median.
        template = template @ _corner_axes(template[None])[0]
    else:
        template = np.asarray(template, dtype=float)
        if template.shape != (6, 3) or not np.isfinite(template).all():
            raise ValueError("Expected a finite (6, 3) calibration")
        _corner_axes(template[None])
        template = template - template.mean(axis=0)

    covariance = centered.swapaxes(1, 2) @ template
    u, singular, vt = np.linalg.svd(covariance)
    # A planar shield only requires two independent directions.
    bad = singular[:, 1] <= 1e-12 * singular[:, 0]
    if bad.any():
        raise ValueError(f"Degenerate shield fit at frame {np.flatnonzero(bad)[0]}")
    u[np.linalg.det(u @ vt) < 0, :, -1] *= -1
    rotations = u @ vt
    errors = centered - template @ rotations.swapaxes(1, 2)
    rms_m = np.sqrt(np.mean(np.sum(errors**2, axis=2), axis=1))
    return centers, rotations, template, rms_m
