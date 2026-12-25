"""Portable checks of the local Studio entry point without model downloads."""
import io
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import action_worker_lock
import sprong_motion
import studio_prompt_motion as studio


def image_request():
    return dict(kind='image', prompt='A slow sideways shuffle', seconds=1.5, seed=3)


def test_optional_mannequins_preserve_geometry_and_existing_profile(tmp_path, monkeypatch):
    import prompt_mannequins as examples
    import studio_characters as characters
    from rig_asset import RigAsset
    from strep import read, save, sha256
    from test_native_rig_transfer import fixture

    monkeypatch.setattr(characters, 'ASSETS', tmp_path / 'characters')
    monkeypatch.setattr(examples, 'INDEX', tmp_path / 'index.json')
    monkeypatch.setattr(examples, 'SOURCES', tmp_path)
    assert examples.available() == {}
    examples.INDEX.write_text('broken', encoding='utf-8')
    assert examples.available() == {}
    for body in examples.BODIES:
        stem = f'Superhero_{body.title()}_FullBody'
        path, profile = fixture(tmp_path, stem)
        rig = RigAsset.load(path)
        doc, binary = tmp_path / (stem + '.gltf'), tmp_path / (stem + '.bin')
        binary.write_bytes(rig.binary)
        rig.document['images'] = [dict(uri='not-needed.png')]
        rig.document['meshes'][0]['primitives'][0]['attributes']['COLOR_0'] = 0
        save(doc, rig.document)
        save(tmp_path / (stem + '.profile-v2.json'), read(profile))
        save(tmp_path / (stem + '.packing.json'), dict(resources={p.name: sha256(p) for p in (doc, binary)}))
    ids = examples.install(tmp_path)
    assert ids == examples.available() and ids['male'] != ids['female']
    for body, (path, profile) in examples.comparison_rigs().items():
        converted = RigAsset.load(path)
        original = RigAsset.load(tmp_path / f'Superhero_{body.title()}_FullBody.glb')
        assert converted.binary == original.binary
        assert converted.document['nodes'] == original.document['nodes']
        assert converted.document['skins'] == original.document['skins']
        assert 'images' not in converted.document
        assert converted.document['materials'][0]['name'] == 'Matte gray'
        assert 'COLOR_0' not in converted.document['meshes'][0]['primitives'][0]['attributes']
        assert characters.details(ids[body])['profile'] == profile
    selected, profile = examples.comparison_rigs()['female']
    profile['notes'] = 'Artist adjustment'
    characters.save_profile(dict(asset_id=ids['female'], profile=profile))
    assert examples.install(tmp_path) == ids
    assert characters.details(ids['female'])['profile']['notes'] == 'Artist adjustment'
    assert sha256(selected) == ids['female']
    (tmp_path / 'Superhero_Female_FullBody.bin').write_bytes(b'changed')
    with pytest.raises(ValueError, match='Unexpected Quaternius'):
        examples.install(tmp_path)
    assert examples.available() == ids


def handler(payload, origin='http://localhost:8768', content_type='application/json'):
    data = json.dumps(payload).encode()
    return SimpleNamespace(
        headers={'Host':'localhost:8768', 'Origin':origin, 'Content-Type':content_type, 'Content-Length':str(len(data))},
        server=SimpleNamespace(allowed_hosts={'localhost:8768'}), rfile=io.BytesIO(data),
        respond=lambda code, body: (code, body))


def test_image_route_passes_prompt_and_returns_model_frame_clock(tmp_path, monkeypatch):
    monkeypatch.setattr(action_worker_lock, 'ROOT', tmp_path)
    def generate(prompt, seconds, seed):
        assert (prompt, seconds, seed) == ('A slow sideways shuffle', 1.5, 3)
        return dict(fps=20, root_positions=np.zeros((30,3)), backend='test', seed=seed,
                    joint_names=['pelvis'], joint_positions=np.zeros((30,1,3)))
    monkeypatch.setattr(sprong_motion, 'generate', generate)
    code, body = studio.handle_generation(handler(image_request()))
    assert code == 200 and body['fps'] == 20 and body['frames'] == 30
    assert len(body['joint_positions']) == 30 and body['joint_names'] == ['pelvis']
    with action_worker_lock.worker_lock():
        assert studio.handle_generation(handler(image_request()))[0] == 409


@pytest.mark.parametrize('origin, content, status', [
    ('https://example.com','application/json',403), ('http://localhost:8768','text/plain',415)])
def test_generation_requires_studio_request(origin, content, status):
    assert studio.handle_generation(handler(image_request(), origin, content))[0] == status


def test_private_source_and_missing_rig_cannot_be_requested(monkeypatch, tmp_path):
    import studio_characters
    monkeypatch.setattr(studio_characters, 'ASSETS', tmp_path)
    body = dict(image_request(), kind='rig', asset_id='x'*64, profile_id='y'*64)
    assert studio.handle_generation(handler(body))[0] == 400
    assert studio.handle_generation(handler(dict(image_request(), source_path='example')))[0] == 400
    assert studio.studio_file('/animate').name == 'character-motion.html'
    config = studio.studio_file('/godot_prompt_animation.cfg').read_text(encoding='utf-8')
    assert 'animation/fps=20' in config and '"optimizer/enabled": false' in config
    assert studio.studio_file('/other.cfg') is None
    valid = '/files/prompt-character-clips/' + 'a'*32 + '/'
    assert studio.studio_file(valid+'character.glb') == studio.OUTPUTS / ('a'*32) / 'character.glb'
    assert studio.studio_file(valid+'receipt.json') is None


def test_timed_image_response_exposes_native_schedule_and_refuses_mixed_modes(tmp_path, monkeypatch):
    import segmented_motion
    monkeypatch.setattr(action_worker_lock, 'ROOT', tmp_path)
    segments = [dict(prompt='run', seconds=2), dict(prompt='roll', seconds=1)]
    plan = [dict(segments[0], start_frame=0, end_frame=40, seed=3),
            dict(segments[1], start_frame=40, end_frame=60, seed=4)]

    def generate(parts, seed):
        assert parts == segments and seed == 3
        return dict(fps=20, root_positions=np.zeros((60, 3)), backend='test', seed=seed,
                    segments=plan, joint_names=['pelvis'], joint_positions=np.zeros((60, 1, 3)))

    monkeypatch.setattr(segmented_motion, 'generate', generate)
    payload = dict(kind='image', seed=3, segments=segments)
    code, body = studio.handle_generation(handler(payload))
    assert code == 200 and body['segments'] == plan and body['frames'] == 60
    assert studio.handle_generation(handler(dict(payload, seconds=3)))[0] == 400
    assert studio.handle_generation(handler(dict(payload, prompt='run then roll')))[0] == 400


@pytest.fixture
def preset_request(tmp_path, monkeypatch):
    import prompt_mannequins as examples
    import studio_characters as characters

    monkeypatch.setattr(action_worker_lock, 'ROOT', tmp_path)
    monkeypatch.setattr(studio, 'OUTPUTS', tmp_path / 'clips')
    monkeypatch.setattr(characters, 'ASSETS', tmp_path / 'assets')
    monkeypatch.setattr(examples, 'INDEX', tmp_path / 'examples.json')
    digest = 'b' * 64
    folder = characters.ASSETS / digest
    folder.mkdir(parents=True)
    (folder / 'asset.json').write_text('{}')
    (folder / 'character.glb').write_bytes(b'character')
    examples.INDEX.write_text(json.dumps({'female': digest}))
    return dict(kind='rig', preset='run-roll-stand', asset_id=digest, durations=[2.5, 1.5, 1.5])


def test_preset_uses_installed_mannequin_without_model_or_saved_profile(preset_request, monkeypatch):
    import athletic_motion
    import prompt_mannequins as examples
    from studio_characters import asset_folder
    from strep import read

    payload = preset_request
    digest = payload['asset_id']
    folder = asset_folder(digest)
    report = dict(frames=330, fps=60, backend=athletic_motion.BACKEND, animation_index=0,
                  segments=athletic_motion.timeline(payload['durations']),
                  floor=dict(sample_hz=240), fidelity=dict(passed=True))

    def export(character, profile, durations, output):
        assert character == folder / 'character.glb'
        assert profile == examples.profile('female', digest)
        output.write_bytes(b'animated')
        assert athletic_motion.timeline(durations) == report['segments']
        return report

    monkeypatch.setattr(athletic_motion, 'export_run_roll', export)
    with action_worker_lock.worker_lock():
        assert studio.handle_generation(handler(payload))[0] == 409
    code, body = studio.handle_generation(handler(payload))
    assert code == 200
    clip = studio.studio_file(body.pop('url'))
    assert body == {key: value for key, value in report.items() if key != 'fidelity'}
    assert clip.read_bytes() == b'animated'
    assert read(clip.with_name('receipt.json')) == dict(request=payload, export=report)
    for update in (dict(kind='image'), dict(seed=5), dict(prompt='run'), dict(segments=[]), dict(durations=[]),
                   dict(profile_id=digest), dict(asset_id='a' * 64), dict(preset='unknown')):
        assert studio.handle_generation(handler(dict(payload, **update)))[0] == 400
    assert list(studio.OUTPUTS.iterdir()) == [clip.parent]


def test_kimodo_is_advertised_and_used_only_for_explicit_preset_requests(preset_request, monkeypatch):
    import action_studio_server
    import athletic_motion
    from strep import read

    payload = dict(preset_request, refine='kimodo')
    request = handler(None)
    request.path = '/api/character-motion'
    monkeypatch.setattr(sprong_motion, 'is_installed', lambda: False)
    monkeypatch.setattr(athletic_motion, 'export_run_roll', lambda *args: pytest.fail('Silent fallback'))

    def refine(character, profile, durations, output):
        assert profile['character_sha256'] == payload['asset_id']
        assert character.read_bytes() == b'character'
        assert durations == payload['durations']
        output.write_bytes(b'refined')
        return dict(frames=330, fps=60, backend='kimodo-soma-rp-v1.2-guided', animation_index=0,
                    segments=athletic_motion.timeline(durations), floor=dict(sample_hz=240))

    engine = SimpleNamespace(available=lambda: False, export_refined_run_roll=refine)
    monkeypatch.setitem(sys.modules, 'kimodo_refinement', engine)
    assert action_studio_server.Handler.do_GET(request)[1]['kimodo_refinement'] is False
    code, body = studio.handle_generation(handler(payload))
    assert code == 503 and 'Kimodo' in body['error']
    for mode in ('', None, True, 'other'):
        assert studio.handle_generation(handler(dict(payload, refine=mode)))[0] == 400
    assert studio.handle_generation(handler(dict(image_request(), refine='kimodo')))[0] == 400

    engine.available = lambda: True
    assert action_studio_server.Handler.do_GET(request) == (200, dict(
        installed=False, mannequins={'female': payload['asset_id']}, kimodo_refinement=True))
    code, body = studio.handle_generation(handler(payload))
    assert code == 200 and body['backend'] == 'kimodo-soma-rp-v1.2-guided'
    clip = studio.studio_file(body['url'])
    assert clip.read_bytes() == b'refined'
    assert read(clip.with_name('receipt.json'))['request'] == payload

    def failed(*args):
        raise RuntimeError('Refinement failed')

    engine.export_refined_run_roll = failed
    assert studio.handle_generation(handler(payload)) == (503, {'error': 'Refinement failed'})
    assert list(studio.OUTPUTS.iterdir()) == [clip.parent]


def _save_test_profile(profile):
    from studio_characters import asset_folder
    from strep import save, sha256
    folder = asset_folder(profile['character_sha256']) / 'profiles'
    folder.mkdir(exist_ok=True)
    path = folder / 'profile.json'
    save(path, profile)
    digest = sha256(path)
    path.rename(folder / (digest + '.json'))
    return digest


@pytest.fixture
def hybrid_request(preset_request, monkeypatch):
    import kimodo_refinement
    import prompt_mannequins
    digest = preset_request['asset_id']
    profile = prompt_mannequins.profile('female', digest)
    monkeypatch.setattr(sprong_motion, 'is_installed', lambda: True)
    monkeypatch.setattr(kimodo_refinement, 'available', lambda: True)
    return dict(kind='rig', seed=11, refine='hybrid', asset_id=digest, profile_id=_save_test_profile(profile))


@pytest.mark.parametrize('timed', [False, True])
def test_prompt_refinement_preserves_input_and_reports_export_clock(hybrid_request, timed, monkeypatch):
    import prompt_refinement
    import prompt_rig_export
    from strep import read
    parts = [dict(prompt='Turn left', seconds=1), dict(prompt='Wave twice', seconds=2)]
    fields = dict(segments=parts) if timed else dict(prompt='Wave twice', seconds=3)
    payload = dict(hybrid_request, **fields)

    def bridge(arguments, prompt, seed):
        assert prompt == ('Turn left → Wave twice' if timed else 'Wave twice') and seed == 11
        return dict(prompt=prompt, seed=seed, backend='SprongMotion-14M', fps=20, root_positions=np.zeros((60, 3)),
                    block_start_frames=[0, 20, 60], model_sha256='model', runtime_revision='runtime', binary_sha256='bin')

    def refine(character, profile, motion, output):
        assert motion['fps'] == 20 and motion['seed'] == 11
        assert profile['character_sha256'] == payload['asset_id']
        assert character.read_bytes() == b'character'
        report = dict(backend='sprong-kimodo-v1', treatment='Relaxed wave', fps=60, frames=180,
                      floor=dict(sample_hz=240), animation_index=0)
        if timed:
            assert motion['segments'][1]['start_frame'] == 20
            report['segments'] = [dict(p, start_frame=p['start_frame']*3, end_frame=p['end_frame']*3)
                                  for p in motion['segments']]
        output.write_bytes(b'hybrid')
        return report

    monkeypatch.setattr(sprong_motion, 'run_bridge', bridge)
    monkeypatch.setattr(prompt_refinement, 'export_refined_motion', refine)
    monkeypatch.setattr(prompt_rig_export, 'export_motion', lambda *args: pytest.fail('Silent fallback'))
    code, body = studio.handle_generation(handler(payload))
    assert code == 200 and body['backend'] == 'sprong-kimodo-v1' and body['treatment'] == 'Relaxed wave'
    assert (body['seed'], body['fps'], body['frames']) == (11, 60, 180)
    if timed:
        assert body['segments'][1] == dict(parts[1], start_frame=60, end_frame=180, seed=12)
    else:
        assert 'segments' not in body
    clip = studio.studio_file(body['url'])
    receipt = read(clip.with_name('receipt.json'))
    assert receipt['request'] == payload and receipt['model_sha256'] == 'model'
    assert clip.read_bytes() == b'hybrid'

    def fail(*args):
        raise RuntimeError('Refinement failed')

    monkeypatch.setattr(prompt_refinement, 'export_refined_motion', fail)
    assert studio.handle_generation(handler(payload)) == (503, {'error': 'Refinement failed'})
    assert list(studio.OUTPUTS.iterdir()) == [clip.parent]


def test_prompt_refinement_requires_calibrated_mannequin_and_both_models(hybrid_request, monkeypatch):
    import kimodo_refinement
    import prompt_mannequins
    payload = dict(hybrid_request, prompt='Take a step', seconds=2)
    profile = prompt_mannequins.profile('female', payload['asset_id'])
    profile['mapping']['LeftArm'] = 1
    custom = _save_test_profile(profile)
    monkeypatch.setattr(sprong_motion, 'run_bridge', lambda *args: pytest.fail('Unexpected generation'))
    for update in (dict(profile_id=custom), dict(kind='image'), dict(segments=[]), dict(prompt=''),
                   dict(seconds=-1), dict(seed=True), dict(refine='kimodo'), dict(refine=None)):
        assert studio.handle_generation(handler(dict(payload, **update)))[0] == 400
    assert studio.handle_generation(handler(dict(image_request(), refine='hybrid')))[0] == 400
    with monkeypatch.context() as patch:
        patch.setattr(prompt_mannequins, 'available', lambda: {})
        assert studio.handle_generation(handler(payload))[0] == 400
    for module, name in [(kimodo_refinement, 'available'), (sprong_motion, 'is_installed')]:
        with monkeypatch.context() as patch:
            patch.setattr(module, name, lambda: False)
            assert studio.handle_generation(handler(payload))[0] == 503
    assert not studio.OUTPUTS.exists()
