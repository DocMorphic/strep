"""Generate motion on the local CPU for Studio's uploaded-character editor."""
import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from strep import ROOT, read, save


STATIC = {
    '/animate': 'character-motion.html',
    '/character-motion.css': 'character-motion.css',
    '/character-motion.mjs': 'character-motion.mjs',
    '/character-motion-preview.mjs': 'character-motion-preview.mjs',
    '/godot_prompt_animation.cfg': 'godot_prompt_animation.cfg',
    '/character-image-rig.mjs': 'character-image-rig.mjs',
    '/character-image-export.mjs': 'character-image-export.mjs',
}
OUTPUTS = ROOT / 'reports' / 'prompt-character-clips'


def studio_file(path):
    if path in STATIC:
        return ROOT / 'scripts' / STATIC[path]
    match = re.fullmatch(r'/files/prompt-character-clips/([0-9a-f]{32})/character\.glb', path)
    if match:
        return OUTPUTS / match[1] / 'character.glb'
    return None


def generate_character_motion(payload):
    from action_worker_lock import worker_lock
    from sprong_motion import generate
    from studio_characters import asset_folder, profile_path

    if not isinstance(payload, dict) or payload.get('kind') not in ('image', 'rig'):
        raise ValueError('Choose a PNG character or a mapped GLB rig.')
    rig = payload['kind'] == 'rig'
    timed = 'segments' in payload
    fields = {'kind', 'seed'}
    fields.update(('segments',) if timed else ('prompt', 'seconds'))
    if rig:
        fields.update(('asset_id', 'profile_id'))
    if set(payload) != fields:
        raise ValueError('Invalid character motion request.')
    if rig:
        character = asset_folder(payload['asset_id']) / 'character.glb'
        profile = read(profile_path(payload['asset_id'], payload['profile_id']))

    with worker_lock():
        if timed:
            from segmented_motion import generate as generate_segments
            motion = generate_segments(payload['segments'], payload['seed'])
        else:
            motion = generate(payload['prompt'], payload['seconds'], payload['seed'])
        response = dict(fps=motion['fps'], frames=len(motion['root_positions']),
                        backend=motion['backend'], seed=motion['seed'])
        if timed:
            response['segments'] = motion['segments']
        if not rig:
            return dict(response, joint_names=motion['joint_names'],
                        joint_positions=motion['joint_positions'].tolist())
        from prompt_rig_export import export_motion
        OUTPUTS.mkdir(parents=True, exist_ok=True)
        clip_id = uuid4().hex
        with TemporaryDirectory(dir=OUTPUTS) as tmp:
            staging = Path(tmp) / 'clip'
            staging.mkdir()
            report = export_motion(character, profile, motion, staging / 'character.glb')
            save(staging / 'receipt.json', dict(request=payload, export=report,
                 model_sha256=motion['model_sha256'], runtime_revision=motion['runtime_revision'],
                 binary_sha256=motion['binary_sha256']))
            staging.rename(OUTPUTS / clip_id)
        return dict(response, animation_index=report['animation_index'], floor=report['floor'],
                    url=f'/files/prompt-character-clips/{clip_id}/character.glb')


def handle_generation(handler):
    from studio_prop_routes import _body
    host = handler.headers.get('Host')
    if host not in handler.server.allowed_hosts or handler.headers.get('Origin') != f'http://{host}':
        return handler.respond(403, {'error': 'Submit from the local Studio page.'})
    if handler.headers.get('Content-Type') != 'application/json':
        return handler.respond(415, {'error': 'Expected a JSON request.'})
    try:
        # JSON may encode each non-ASCII prompt character as a six-byte escape.
        result = generate_character_motion(json.loads(_body(handler, 32768)))
    except (ValueError, KeyError, TypeError) as error:
        return handler.respond(400, {'error': str(error)})
    except RuntimeError as error:
        status = 409 if str(error) == 'Another local action job is running' else 503
        return handler.respond(status, {'error': str(error)})
    except OSError as error:
        return handler.respond(500, {'error': f'Local character generation failed: {error}'})
    return handler.respond(200, result)
