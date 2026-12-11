"""Opt-in CPU text-to-motion backend for humanoids. Set up once with
python3 scripts/sprong_motion.py setup (Git, curl and a C11 compiler required).
Generation runs offline using Seger Endendijk's Apache-2.0 SprongMotion-14M.
"""
from functools import lru_cache
import json
from pathlib import Path
import platform
import shutil
import subprocess
import tempfile

from strep import ROOT, sha256


RUNTIME_REVISION = 'e11fe9ae04cefdf964345670eea0427e4d0049a3'
MODEL_REVISION = 'f1c84bf0819fc408fd27187c3ecfd323e3e9412c'
MODEL_SHA256 = '68fbd311a0d7d75f60508b35254171583c85880e7e124140457b57ac84c5de9d'
MODEL_FILENAME = 'SprongMotion-14M-v1.0-Q8_0.gguf'
RUNTIME_URL = 'https://github.com/SegerEnd/sprongmotion-runtime.git'
MODEL_URL = f'https://huggingface.co/SegerEnd/SprongMotion-14M/resolve/{MODEL_REVISION}'
BRIDGE = Path(__file__).with_name('sprong_motion_bridge.c')
NOT_INSTALLED = 'SprongMotion is not installed. Run python3 scripts/sprong_motion.py setup.'


@lru_cache(maxsize=1)
def _installation():
    name = f'{platform.system()}-{platform.machine()}-{RUNTIME_REVISION[:8]}-{MODEL_REVISION[:8]}-{sha256(BRIDGE)[:12]}'
    return ROOT / '.local' / 'sprong-motion' / name


def is_installed():
    directory = _installation()
    return all((directory / f).is_file() for f in ('generate', MODEL_FILENAME, 'binary.sha256'))


def _verify(directory):
    if sha256(directory / MODEL_FILENAME) != MODEL_SHA256:
        raise RuntimeError('SprongMotion model checksum mismatch.')
    binary_sha256 = sha256(directory / 'generate')
    if binary_sha256 != (directory / 'binary.sha256').read_text().strip():
        raise RuntimeError('SprongMotion executable checksum mismatch.')
    return binary_sha256


def setup():
    """Fetch immutable sources and weights. Publish just the verified build and licenses."""
    directory = _installation()
    if is_installed():
        _verify(directory)
        return directory
    if platform.system() not in ('Darwin', 'Linux'):
        raise RuntimeError('The SprongMotion installer requires a macOS or Linux C11 build environment.')
    directory.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=directory.parent) as temp:
        staging = Path(temp)
        source = staging / 'runtime'
        payload = staging / 'install'
        payload.mkdir()
        subprocess.run(['git', 'clone', '--quiet', '--single-branch', '--depth=1', '--branch', 'v1.1.0',
                        RUNTIME_URL, str(source)], check=True)
        revision = subprocess.check_output(['git', '-C', str(source), 'rev-parse', 'HEAD'], text=True).strip()
        if revision != RUNTIME_REVISION:
            raise RuntimeError('Unexpected SprongMotion source revision.')
        subprocess.run(['cc', '-std=c11', '-O2', '-ffp-contract=off', '-pthread', '-I', str(source/'include'),
                        str(BRIDGE), *sorted((source/'src').glob('*.c')), '-lm', '-o', str(payload/'generate')],
                       check=True)
        for name in ('LICENSE', 'NOTICE'):
            shutil.copyfile(source / name, payload / f'runtime-{name}')
        for name in (MODEL_FILENAME, 'LICENSE', 'NOTICE'):
            dest = payload / (name if name == MODEL_FILENAME else f'model-{name}')
            if name == MODEL_FILENAME:
                # A bridge upgrade can reuse the previously downloaded, pinned weights.
                prior = next((p for p in directory.parent.glob('*/' + name)
                              if p.is_file() and sha256(p) == MODEL_SHA256), None)
                if prior is not None:
                    shutil.copyfile(prior, dest)
                    continue
            subprocess.run(['curl', '--fail', '--location', '--silent', '--show-error', '--retry', '2',
                            '--max-time', '180', '--output', str(dest), f'{MODEL_URL}/{name}'], check=True)
        (payload/'binary.sha256').write_text(sha256(payload/'generate') + '\n')
        _verify(payload)
        # Another setup can finish first. Its complete result must verify too.
        try:
            payload.rename(directory)
        except OSError:
            if not is_installed():
                raise
            _verify(directory)
    return directory


def validate_request(prompt, seconds, seed):
    if (not isinstance(prompt, str) or not prompt.strip() or '\x00' in prompt
            or len(prompt.encode('utf-8')) > 512):
        raise ValueError('Enter an animation prompt of at most 512 UTF-8 bytes.')
    if type(seconds) not in (int, float) or not 0.5 <= seconds <= 10:
        raise ValueError('SprongMotion duration must be from 0.5 to 10 seconds.')
    if type(seed) is not int or not 0 <= seed <= 2**31 - 1:
        raise ValueError('SprongMotion seed must be an integer from 0 to 2147483647.')


def _decode(payload):
    import numpy as np
    frames = payload['frames']
    names = payload['joint_names']
    parents = payload['parents']
    if (type(frames) is not int or not 10 <= frames <= 200 or payload['fps'] != 20
            or len(names) != 22 or any(not isinstance(n, str) or not n for n in names)
            or len(set(names)) != 22 or len(parents) != 22 or parents[0] != -1
            or any(type(p) is not int or not 0 <= p < j for j, p in enumerate(parents[1:], 1))):
        raise ValueError('Invalid generated skeleton or frame clock.')
    result = dict(fps=20, joint_names=names, parents=np.asarray(parents, dtype=int))
    shapes = dict(rest_offsets=(22, 3), root_positions=(frames, 3), joint_positions=(frames, 22, 3),
                  local_rotations=(frames, 22, 4))
    for key, shape in shapes.items():
        values = np.asarray(payload[key], dtype=np.float32).reshape(shape)
        if not np.all(np.isfinite(values)):
            raise ValueError(f'Non-finite generated {key}.')
        result[key] = values
    if not np.allclose(np.linalg.norm(result['local_rotations'], axis=-1), 1.0, atol=1e-4, rtol=0):
        raise ValueError('Generated joint rotations must be unit quaternions.')
    return result


def run_bridge(arguments, prompt, seed):
    """Run the verified native decoder and retain the actual model and build identities."""
    if not is_installed():
        raise RuntimeError(NOT_INSTALLED)
    directory = _installation()
    binary_sha256 = _verify(directory)
    try:
        job = subprocess.run([str(directory/'generate'), str(directory/MODEL_FILENAME), *arguments],
                             capture_output=True, timeout=60, check=False)
    except subprocess.TimeoutExpired as error:
        raise RuntimeError('SprongMotion exceeded its 60-second generation limit.') from error
    if job.returncode:
        raise RuntimeError(f'SprongMotion generation failed: {job.stderr.decode("utf-8", "replace").strip()}')
    payload = json.loads(job.stdout)
    clip = _decode(payload)
    if 'block_start_frames' in payload:
        clip['block_start_frames'] = payload['block_start_frames']
    return dict(**clip, prompt=prompt, seed=seed, backend='SprongMotion-14M', model_revision=MODEL_REVISION,
                model_sha256=MODEL_SHA256, runtime_revision=RUNTIME_REVISION, binary_sha256=binary_sha256)


def generate(prompt, seconds=3.0, seed=7):
    """Return one offline generated clip. Positions and offsets are metres (Y up,
    +Z forward), rotations are parent-local XYZW, and frame times are index/fps.
    """
    validate_request(prompt, seconds, seed)
    return run_bridge([prompt, str(seconds), str(seed)], prompt, seed)


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['setup'])
    parser.parse_args()
    print(setup())
