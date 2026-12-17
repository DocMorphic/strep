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
