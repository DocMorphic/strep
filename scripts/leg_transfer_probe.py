"""Compare aligned hip, knee and ankle joint centers after retargeting."""

import numpy as np


def _measure(track, fps):
    hip, knee, ankle = np.moveaxis(track, 1, 0)
    thigh, shin = knee - hip, ankle - knee
    lengths = np.linalg.norm(np.stack([thigh, shin]), axis=-1)
    if np.any(lengths < 1e-6):
        raise ValueError("Degenerate leg segment")
    # The angle of an extended knee is zero. atan2 stays stable near zero.
    bend = np.degrees(
        np.arctan2(
            np.linalg.norm(np.cross(thigh, shin), axis=-1),
            np.sum(thigh * shin, axis=-1),
        )
    )
    out = {}
    for name, joint in (("knee", knee), ("ankle", ankle)):
        acc = np.linalg.norm(np.diff(joint, n=2, axis=0), axis=-1) * fps**2
        out[name] = {"peak_m_s2": float(acc.max()), "frame": int(acc.argmax()) + 1}
    return bend, out


def compare_leg(reference, transferred, fps):
    """Report bend errors in degrees and world acceleration peaks on each rig.

    Supply two equal arrays of shape (frames, 3, 3) with hip, knee and ankle
    positions in metres, sampled at the same constant rate and phase. A positive
    signed error denotes extra flexion on the transferred leg. No realignment,
    filtering or scale adjustment is done here. Peaks are sensitive to noise.
    """
    source, result = (np.asarray(x, dtype=float) for x in (reference, transferred))
    if (
        source.shape != result.shape
        or source.ndim != 3
        or source.shape[1:] != (3, 3)
        or len(source) < 3
    ):
        raise ValueError(
            "Expected aligned (frames, 3, 3) tracks with at least three frames"
        )
    if not np.isfinite(source).all() or not np.isfinite(result).all():
        raise ValueError("Require finite joint coordinates")
    if not np.isscalar(fps) or not np.isfinite(fps) or fps <= 0:
        raise ValueError("Require a finite positive frame rate")
    src, ref_peaks = _measure(source, fps)
    dst, peaks = _measure(result, fps)
    error = dst - src
    i = int(np.argmax(np.abs(error)))
    return {
        "mean_error_deg": float(error.mean()),
        "mean_abs_error_deg": float(np.abs(error).mean()),
        "worst_frame": i,
        "worst_error_deg": float(error[i]),
        "reference_peaks": ref_peaks,
        "transferred_peaks": peaks,
    }
