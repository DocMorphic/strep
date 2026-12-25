"""One offline, constraint-only Kimodo inference in the isolated Apple Silicon environment."""

import hashlib
import os
import sys
from pathlib import Path

INSTALL = Path(__file__).resolve().parents[1] / '.local' / 'realism'
SOURCE = INSTALL / 'kimodo'
MODEL = 'Kimodo-SOMA-RP-v1.2'
SOURCE_REVISION = 'e1c219c99b4b94ba48be1fb6a1cbc64ecee4c954'
MODEL_REVISION = '0e3c89024d896064b6851201373f7834784a386b'
SOURCE_DIGEST = '86e0b422b922dd6ffa46166ea0e10a68bbdb902862fade7a95cf04db2f583f6d'
CHECKSUMS = {
    'config.yaml': '82f1e9f44d0df517d8ebde03d2e9396fd0bf372360714757901c1d97a2626599',
    'stats/motion/body/mean.npy': 'd42f35f8bb7ef52fdec66ae29c5cf590bd038f4f1aabd2d560d1d0f78663ed6f',
    'stats/motion/body/std.npy': '965bbad497726ef4e6c46b519827e2cbcb29f974214b25718d20a725b82279ed',
    'stats/motion/global_root/mean.npy': '6c110980f9a0386e57a8c186f8eac7f55dc05bade92f44c4b391450ada598da1',
    'stats/motion/global_root/std.npy': 'fb15aeed7143f5f0754611f0acf5fa5f55d1f6492a49c23e490fc62f7bf11fb0',
    'stats/motion/local_root/mean.npy': '4c36e8e33d6d51e6c8206ac796a52b7b3a4da7f0dc49ebdbb4f130178e3e9d31',
    'stats/motion/local_root/std.npy': '5f57b41f51ced7832cffa81702f6e04d8694e16475c184baec6c8be0e98c8dba',
    'model.safetensors': 'fdcef624140a12c0a4840192ce0b75cafb4e73228a893da3864b4a990d3e919e',
}


def verify_installation():
    """Check all upstream Python modules, SOMA assets and model inputs before loading any of them."""
    package = SOURCE / 'kimodo'
    files = list(package.rglob('*.py'))
    files.extend(f for f in package.glob('assets/skeletons/somaskel*/**/*') if f.is_file())
    digest = hashlib.sha256()
    for path in sorted(files):
        digest.update(path.relative_to(SOURCE).as_posix().encode() + b'\0')
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    if digest.hexdigest() != SOURCE_DIGEST:
        raise RuntimeError(f'Kimodo source or SOMA assets differ from {SOURCE_REVISION}.')
    for name, expected in CHECKSUMS.items():
        with (INSTALL / MODEL / name).open('rb') as handle:
            actual = hashlib.file_digest(handle, 'sha256').hexdigest()
        if actual != expected:
            raise RuntimeError(f'{MODEL} file {name} differs from {MODEL_REVISION}.')


def read_guide(path):
    import numpy as np

    with np.load(path, allow_pickle=False) as guide:
        names, rotations, hips, frames = (
            guide[key] for key in ('names', 'delta', 'hips', 'frames')
        )
    if (
        names.ndim != 1
        or names.dtype.kind != 'U'
        or 'Hips' not in names
        or len(set(names)) != len(names)
        or hips.ndim != 2
        or hips.shape[1] != 3
        or not 2 <= len(hips) <= 301
        or rotations.shape != (len(hips), len(names), 3, 3)
        or not np.isfinite(hips).all()
        or not np.isfinite(rotations).all()
        or frames.ndim != 1
        or frames.dtype.kind not in 'iu'
        or not len(frames)
        or frames[0] < 0
        or frames[-1] >= len(hips)
        or np.any(frames[1:] <= frames[:-1])
    ):
        raise ValueError('Invalid 30 Hz Kimodo guide or constraint frames.')
    delta = dict(zip(names, rotations.astype(np.float32).swapaxes(0, 1)))
    return delta, hips.astype(np.float32), frames.astype(np.int64)


def refine(delta, hips, frames):
    import kimodo
    import numpy as np
    import torch
    from kimodo.constraints import FullBodyConstraintSet
    from kimodo.skeleton.kinematics import joints_from_global_rots
    from scipy.ndimage import gaussian_filter1d

    class NoText(torch.nn.Module):
        def forward(self, prompts):
            if any(prompts):
                raise ValueError('This worker only accepts body constraints.')
            return torch.zeros(len(prompts), 1, 4096), [0] * len(prompts)

    if not torch.backends.mps.is_available():
        raise RuntimeError('Kimodo refinement requires PyTorch with Apple MPS available.')
    model = kimodo.load_model(MODEL, device='cpu', text_encoder=NoText())
    model.float().to('mps')
    model.device = 'mps'
    with torch.inference_mode():
        skeleton = model.skeleton
        names = skeleton.bone_order_names
        # Unmapped SOMA joints follow their parent's change from the neutral pose.
        for name, parent in zip(names, skeleton.joint_parents.tolist()):
            if name not in delta:
                delta[name] = delta[names[parent]]
        rotations = torch.tensor(np.stack([delta[name] for name in names], axis=1), device='mps')
        # Account for the mannequin-to-SOMA pelvis pivot in the moving hip frame.
        hips += delta['Hips'] @ np.array([0.0, 0.076, -0.023])
        hips[:, 2] = gaussian_filter1d(hips[:, 2], 1.7, mode='nearest')
        hips[:, 2] -= hips[0, 2]
        joints = joints_from_global_rots(rotations, torch.tensor(hips, device='mps'), skeleton)
        keys = FullBodyConstraintSet(
            skeleton, torch.tensor(frames, device='mps'), joints, rotations, to_crop=True
        )
        torch.manual_seed(26)
        motion = model(
            '',
            len(hips),
            30,
            constraint_lst=[keys],
            cfg_type='regular',
            cfg_weight=1.7,
            return_numpy=True,
            progress_bar=lambda steps: steps,
        )
        output = model.output_skeleton
        return {
            'names': output.bone_order_names,
            'neutral': output.neutral_joints.cpu().numpy(),
            'global_rot_mats': motion['global_rot_mats'],
            'root_positions': motion['root_positions'],
        }


def main(source, destination):
    import numpy as np

    os.environ.update(
        CHECKPOINT_DIR=str(INSTALL), HF_HUB_OFFLINE='1', PYTORCH_ENABLE_MPS_FALLBACK='1'
    )
    guide = read_guide(source)
    verify_installation()
    sys.path.insert(0, str(SOURCE))
    result = refine(*guide)
    with destination.open('xb') as handle:
        np.savez(handle, **result)


if __name__ == '__main__':
    if sys.argv[1:] == ['--verify']:
        verify_installation()
        print(f'Verified {MODEL} and the Kimodo source files.')
    elif len(sys.argv) == 3:
        main(Path(sys.argv[1]), Path(sys.argv[2]))
    else:
        raise SystemExit('Usage: kimodo_worker.py --verify | INPUT.npz OUTPUT.npz')
