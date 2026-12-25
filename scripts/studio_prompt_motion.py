"""Generate motion locally for Studio's uploaded-character editor."""
import json
import re
from functools import partial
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


def _publish_clip(payload, export, **source):
    OUTPUTS.mkdir(parents=True, exist_ok=True)
    clip_id = uuid4().hex
    with TemporaryDirectory(dir=OUTPUTS) as tmp:
        staging = Path(tmp) / 'clip'
        staging.mkdir()
        report = export(staging / 'character.glb')
        save(staging / 'receipt.json', dict(request=payload, export=report, **source))
        staging.rename(OUTPUTS / clip_id)
    return report, f'/files/prompt-character-clips/{clip_id}/character.glb'


def _mannequin_profile(asset_id):
    from prompt_mannequins import available, profile

    for body, digest in available().items():
        if digest == asset_id:
            return profile(body, asset_id)
    raise ValueError('Select an installed gray mannequin to use this option.')


def _run_roll_preset(payload):
    """Use only the calibrated mannequin mapping, without changing the artist's saved profile."""
    from action_worker_lock import worker_lock
    from studio_characters import asset_folder

    fields = {'kind', 'preset', 'asset_id', 'durations'}
    if 'refine' in payload:
        if payload['refine'] != 'kimodo':
            raise ValueError('Unknown motion refinement.')
        fields.add('refine')
    if payload.get('kind') != 'rig' or payload['preset'] != 'run-roll-stand' or set(payload) != fields:
        raise ValueError('Invalid run, roll and stand preset request.')
    asset_id = payload['asset_id']
    profile = _mannequin_profile(asset_id)
    if 'refine' in payload:
        from kimodo_refinement import available as kimodo_available, export_refined_run_roll as export_run_roll
        if not kimodo_available():
            raise RuntimeError('NVIDIA Kimodo is unavailable. Uncheck refinement to use the fast preset.')
    else:
        from athletic_motion import export_run_roll
    character = asset_folder(asset_id) / 'character.glb'
    export = partial(export_run_roll, character, profile, payload['durations'])
    with worker_lock():
        report, url = _publish_clip(payload, export)
    fields = ('fps', 'frames', 'backend', 'segments', 'animation_index', 'floor')
    return {'url': url, **{key: report[key] for key in fields}}


def generate_character_motion(payload):
    from action_worker_lock import worker_lock
    from studio_characters import asset_folder, profile_path

    if not isinstance(payload, dict) or payload.get('kind') not in ('image', 'rig'):
        raise ValueError('Choose a PNG character or a mapped GLB rig.')
    if 'preset' in payload:
        return _run_roll_preset(payload)
    rig = payload['kind'] == 'rig'
    timed = 'segments' in payload
    hybrid = rig and payload.get('refine') == 'hybrid'
    fields = {'kind', 'seed'}
    fields.update(('segments',) if timed else ('prompt', 'seconds'))
    if rig:
        fields.update(('asset_id', 'profile_id'))
    if hybrid:
        fields.add('refine')
    if set(payload) != fields:
        raise ValueError('Invalid character motion request.')
    if rig:
        character = asset_folder(payload['asset_id']) / 'character.glb'
        profile = read(profile_path(payload['asset_id'], payload['profile_id']))
    if hybrid:
        from kimodo_refinement import available
        from sprong_motion import is_installed
        if profile != _mannequin_profile(payload['asset_id']):
            raise ValueError('Restore the default mannequin mapping or uncheck refinement.')
        if not is_installed() or not available():
            raise RuntimeError('Prompt refinement needs both SprongMotion and NVIDIA Kimodo installed locally.')

    with worker_lock():
        if timed:
            from segmented_motion import generate as generate_segments
            motion = generate_segments(payload['segments'], payload['seed'])
        else:
            from sprong_motion import generate
            motion = generate(payload['prompt'], payload['seconds'], payload['seed'])
        response = dict(fps=motion['fps'], frames=len(motion['root_positions']),
                        backend=motion['backend'], seed=motion['seed'])
        if timed:
            response['segments'] = motion['segments']
        if not rig:
            return dict(response, joint_names=motion['joint_names'],
                        joint_positions=motion['joint_positions'].tolist())
        if hybrid:
            from prompt_refinement import export_refined_motion as export_motion
        else:
            from prompt_rig_export import export_motion
        report, url = _publish_clip(payload, partial(export_motion, character, profile, motion),
                                    model_sha256=motion['model_sha256'], runtime_revision=motion['runtime_revision'],
                                    binary_sha256=motion['binary_sha256'])
        if hybrid:
            # The resulting clip and its segment boundaries use the refined frame clock.
            response.update({key: report[key] for key in ('backend', 'fps', 'frames', 'treatment')})
            if timed:
                response['segments'] = report['segments']
        return dict(response, animation_index=report['animation_index'], floor=report['floor'], url=url)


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
