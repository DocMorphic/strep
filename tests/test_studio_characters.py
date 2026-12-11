import copy
import json
import sys
import threading
import shutil
import zipfile
from pathlib import Path
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import studio_characters as chars
from action_studio_server import allowed_file,Handler
from strep import ROOT,read,save,sha256


def test_catalog_upload_profiles_and_attachments_ship_with_studio():
    catalog = read(ROOT / 'assets/characters/catalog.json')
    for entry in catalog['characters'] + catalog['upload_profiles']:
        for path in [entry['profile'], *entry['attachments'].values()]:
            assert (ROOT / path).is_file(), path


@pytest.fixture
def store(tmp_path,monkeypatch):
    monkeypatch.setattr(chars,'ASSETS',tmp_path/'characters')
    monkeypatch.setattr(chars,'JOBS',tmp_path/'jobs')
    return (ROOT/'assets/characters/cesium-man/CesiumMan.glb').read_bytes()


def test_local_import_preserves_bytes_and_recognizes_only_exact_fixture(store):
    asset=chars.import_bytes(store,'../../CesiumMan.glb')
    assert asset['name']=='CesiumMan.glb' and asset['recognized_fixture']
    assert sha256(chars.ASSETS/asset['id']/'character.glb')==asset['id']
    assert len(asset['profile']['mapping'])==19
    assert asset['profile']['axis_alignment_xyzw']['LeftFoot']==[0,0,0,1]
    assert chars.import_bytes(store,'renamed.glb')['name']=='CesiumMan.glb'
    assert len(chars.list_assets())==1


def test_unreal_style_mapping_suggestions_remain_unambiguous():
    names=['pelvis','spine_02','spine_03','neck_01','Head','upperarm_l','lowerarm_l','hand_l',
        'upperarm_r','lowerarm_r','hand_r','thigh_l','calf_l','foot_l','ball_l','thigh_r','calf_r','foot_r','ball_r']
    inventory=dict(nodes=[dict(index=i,name=name,skin_joint=True) for i,name in enumerate(names)])
    mapping=chars.suggest_mapping(inventory)
    assert len(mapping)==19 and mapping['Chest']==2 and mapping['LeftToeBase']==14
    inventory['nodes'].append(dict(index=19,name='spine_02',skin_joint=True))
    assert 'Spine2' not in chars.suggest_mapping(inventory)


@pytest.mark.parametrize('namespace', ['', 'mixamorig:', 'mixamorig'])
def test_suggests_unambiguous_mixamo_leg_and_spine_chains(namespace):
    names = ['Hips','Spine','Spine1','Spine2','Neck','Head',
             'LeftUpLeg','LeftLeg','LeftFoot','RightUpLeg','RightLeg','RightFoot']
    parents = [-1,0,1,2,3,4,0,6,7,0,9,10]
    nodes = [dict(index=i, name=namespace+name, parent=parents[i], skin_joint=True)
             for i, name in enumerate(names)]
    mapping = chars.suggest_mapping(dict(nodes=nodes))
    assert [mapping[role] for role in ('Spine2','Chest','LeftLeg','LeftShin','RightLeg','RightShin')] == [2,3,6,7,9,10]
    # Duplicate or disconnected names cannot establish the convention.
    nodes.append(dict(index=12, name=namespace+'Spine2', parent=2, skin_joint=True))
    nodes[7]['parent'] = 0
    unresolved = chars.suggest_mapping(dict(nodes=nodes))
    assert not {'LeftLeg','LeftShin','Spine2','Chest'}.intersection(unresolved)
    assert unresolved['RightLeg'] == 9


def test_kaykit_upload_profile_and_attribution_are_available_without_the_mesh():
    digest = '6ffc003f895bed0b074791e0e490846210a2e2f8fc7da300aba53cc185f95968'
    fixture = chars.bundled_fixture(digest)
    assert fixture['sha256'] == digest
    profile = read(ROOT / fixture['profile'])
    assert profile['character_sha256'] == digest and len(profile['mapping']) == 18
    assert profile['mapping']['LeftShin'] == 'lowerleg.l' and 'Neck1' not in profile['mapping']
    for path in fixture['attachments'].values():
        assert (ROOT / path).is_file()
    assert read(ROOT / fixture['attachments']['provenance.json'])['sha256'] == digest


def test_catalog_upload_needs_no_duplicate_payload_and_can_retry(tmp_path, monkeypatch):
    from test_native_rig_transfer import fixture
    glb, profile = fixture(tmp_path / 'fixture', 'user')
    root = tmp_path / 'checkout'
    char_dir = root / 'assets/characters'
    char_dir.mkdir(parents=True)
    (root / 'scripts').mkdir()
    shutil.copyfile(ROOT / 'scripts/rig_asset.py', root / 'scripts/rig_asset.py')
    shutil.copyfile(profile, char_dir / 'profile.json')
    save(char_dir / 'catalog.json', dict(characters=[dict(
        file='assets/characters/fixture.glb', sha256=sha256(glb),
        profile='assets/characters/profile.json', license_metadata='test asset',
        attachments={'LICENSE.md': 'assets/characters/LICENSE.md'})]))
    monkeypatch.setattr(chars, 'ROOT', root)
    monkeypatch.setattr(chars, 'ASSETS', root / 'reports/characters')
    with pytest.raises(FileNotFoundError):
        chars.import_bytes(glb.read_bytes(), 'character.glb')
    assert not list(chars.ASSETS.iterdir())
    (char_dir / 'LICENSE.md').write_text('test attribution')
    (char_dir / 'fixture.glb').write_bytes(b'changed')
    with pytest.raises(ValueError, match='Bundled fixture changed'):
        chars.import_bytes(glb.read_bytes(), 'character.glb')
    (char_dir / 'fixture.glb').unlink()
    result = chars.import_bytes(glb.read_bytes(), 'character.glb')
    assert result['recognized_fixture'] and result['id'] == sha256(glb)
    assert (chars.ASSETS / result['id'] / 'LICENSE.md').read_text() == 'test attribution'

    folder = chars.asset_folder(result['id'])
    # Renew a previous release's incomplete automatic draft by reuploading.
    save(folder / 'asset.json', dict(read(folder / 'asset.json'), recognized_fixture=False))
    save(folder / 'draft-profile.json', dict(result['profile'], mapping={}))
    refreshed = chars.import_bytes(glb.read_bytes(), 'reimport.glb')
    assert refreshed['profile_id'] is None
    assert refreshed['profile']['mapping'] == result['profile']['mapping']
    assert sha256(folder / 'character.glb') == result['id']

    # An explicitly saved calibration still takes priority over that draft.
    custom = dict(result['profile'], world_offset_m=[0,.1,0])
    saved = chars.save_profile(dict(asset_id=result['id'], profile=custom))
    save(folder / 'asset.json', dict(read(folder / 'asset.json'), recognized_fixture=False))
    save(folder / 'draft-profile.json', dict(result['profile'], mapping={}))
    refreshed = chars.import_bytes(glb.read_bytes(), 'reimport.glb')
    assert refreshed['recognized_fixture'] and refreshed['profile_id'] == saved['profile_id']
    assert refreshed['profile']['world_offset_m'] == [0,.1,0]
    assert read(folder / 'draft-profile.json')['mapping'] == result['profile']['mapping']


def test_profiles_are_immutable_and_hash_bound(store):
    asset=chars.import_bytes(store,'character.glb');profile=asset['profile']
    first=chars.save_profile(dict(asset_id=asset['id'],profile=profile))
    changed=copy.deepcopy(profile);changed['world_offset_m']=[0,.1,0]
    second=chars.save_profile(dict(asset_id=asset['id'],profile=changed))
    assert first['profile_id']!=second['profile_id']
    assert read(chars.profile_path(asset['id'],first['profile_id']))['world_offset_m']==[0,0,0]
    assert chars.details(asset['id'])['profile_id']==second['profile_id']
    bad=copy.deepcopy(profile);bad['character_sha256']='0'*64
    with pytest.raises(ValueError,match='checksum'):chars.save_profile(dict(asset_id=asset['id'],profile=bad))
    bad=copy.deepcopy(profile);bad['mapping']['LeftHand']=bad['mapping']['RightHand']
    with pytest.raises(ValueError,match='distinct'):chars.save_profile(dict(asset_id=asset['id'],profile=bad))


@pytest.mark.parametrize('value',['../x','a'*63,'A'*64,None])
def test_character_identifiers_cannot_escape_storage(store,value):
    with pytest.raises(ValueError):chars.asset_folder(value)


def test_invalid_upload_does_not_leave_partial_character(store,monkeypatch):
    with pytest.raises(ValueError):chars.import_bytes(b'not glb','character.glb')
    assert chars.list_assets()==[]
    assert not list(chars.ASSETS.glob('_incoming*'))
    monkeypatch.setattr(chars,'MAX_UPLOAD',16)
    with pytest.raises(ValueError,match='32 MiB'):chars.import_bytes(store,'big.glb')


@pytest.fixture
def imported_rig_without_toes(tmp_path, monkeypatch):
    from test_native_rig_transfer import fixture
    character, profile_path = fixture(tmp_path / 'fixture', 'Studio')
    monkeypatch.setattr(chars, 'ASSETS', tmp_path / 'characters')
    asset = chars.import_bytes(character.read_bytes(), character.name)
    profile = read(profile_path)
    for role in ('LeftToeBase', 'RightToeBase'):
        del profile['mapping'][role]
    saved = chars.save_profile(dict(asset_id=asset['id'], profile=profile))
    return dict(asset_id=asset['id'], profile_id=saved['profile_id'])


def test_rig_job_pins_source_and_rejects_path_or_profile_mismatch(tmp_path,monkeypatch,imported_rig_without_toes):
    import numpy as np
    import action_studio_server
    monkeypatch.setattr(action_studio_server,'ROOT',tmp_path)
    motion=tmp_path/'reports/action-jobs/test/takes/example/motion.npz'
    motion.parent.mkdir(parents=True)
    rotations=np.broadcast_to(np.eye(3),(2,77,3,3))
    np.savez_compressed(motion,root_positions=np.zeros((2,3)),posed_joints=np.zeros((2,77,3)),
        local_rot_mats=rotations,global_rot_mats=rotations,foot_contacts=np.zeros((2,4),dtype=bool))
    payload=dict(**imported_rig_without_toes,kind='transfer',motion_url='/files/action-jobs/test/takes/example/motion.npz')
    request,source,profile=chars.validate_job(payload,allowed_file)
    assert source==motion and request['source_motion_sha256']==sha256(motion)
    assert sha256(profile)==payload['profile_id']
    for url in ['/files/rig-jobs/../../models/motion.npz','http://example.com/motion.npz','/files/action-jobs/absent/motion.npz']:
        with pytest.raises(ValueError):chars.validate_job({**payload,'motion_url':url},allowed_file)
    with pytest.raises(ValueError):chars.validate_job({**payload,'kind':'neutral'},allowed_file)
    with pytest.raises(ValueError):chars.validate_job({**payload,'profile_id':'0'*64},allowed_file)


def test_character_files_are_served_only_inside_allowed_roots():
    assert allowed_file('/files/character-assets/'+'a'*64+'/character.glb')
    assert allowed_file('/files/rig-jobs/example/transfer/character.glb')
    assert allowed_file('/files/character-assets/../../models/private.json') is None
    assert allowed_file('/files/rig-jobs/example/supervisor.log') is None


def test_native_clip_without_optional_toes_keeps_usable_export(tmp_path,monkeypatch,imported_rig_without_toes):
    import action_worker_lock
    from rig_studio_job import run
    from target_rig_contact import draft, SoleDraftUnsupported
    monkeypatch.setattr(action_worker_lock,'ROOT',tmp_path)
    request,motion,profile=chars.validate_job(dict(**imported_rig_without_toes,kind='rough_import',animation_index=0),allowed_file)
    folder=tmp_path/'job'
    chars.prepare_job(request,motion,profile,folder)
    run(folder)
    transfer=folder/'transfer'
    assert 'toe-base' in read(transfer/'ground-audit.json')['sole_draft_error']
    with pytest.raises(SoleDraftUnsupported,match='no source contact predictions'):
        draft(transfer,folder/'contact-spec.json')
    assert read(folder/'pipeline.json')['status']=='complete'
    result=read(folder/'result.json')
    assert sha256(transfer/'character.glb')==result['variants']['transfer']['sha256']
    assert sha256(folder/'source/character.glb')==request['asset_id']
    with zipfile.ZipFile(folder/'character-animation.zip') as archive:
        assert archive.read('transfer/character.glb')==(transfer/'character.glb').read_bytes()
        assert archive.read('source/character.glb')==(folder/'source/character.glb').read_bytes()


def test_optional_contact_draft_failure_keeps_valid_transfer(tmp_path,monkeypatch):
    """A rig without optional toe mappings can transfer, even with cleanup on."""
    pytest.importorskip('torch',reason='SOMA77 integration requires the Kimodo/PyTorch environment')
    pytest.importorskip('kimodo.skeleton',reason='SOMA77 integration requires the Kimodo checkout')
    character=ROOT/'assets/characters/cesium-man/CesiumMan.glb'
    if not character.is_file() or not (ROOT/'vendor/kimodo/LICENSE').is_file():
        pytest.skip('SOMA77 integration requires the downloaded CesiumMan GLB and Kimodo checkout')
    from rig_studio_job import neutral,run
    import action_worker_lock
    # Exercise the real lock in isolated test storage, never contend with a
    # user's long-running Studio job or overwrite its lock file.
    monkeypatch.setattr(action_worker_lock,'ROOT',tmp_path)
    folder=tmp_path/'job';source=folder/'source';source.mkdir(parents=True)
    shutil.copyfile(character,source/'character.glb')
    profile=read(character.parent/'rig-profile-v2.json')
    for role in ('LeftToeBase','RightToeBase'):
        profile['mapping'].pop(role)
        profile['axis_alignment_xyzw'].pop(role,None)
    save(source/'rig-profile.json',profile)
    neutral(source/'motion.npz')
    save(folder/'request.json',dict(kind='transfer',asset_id=sha256(character),
        profile_id=sha256(source/'rig-profile.json'),source_motion_sha256=sha256(source/'motion.npz'),
        label='Optional toe mapping regression',correct_contacts=True))
    run(folder)
    result=read(folder/'result.json')
    assert read(folder/'pipeline.json')['status']=='complete'
    assert result['correction_status']=='unsupported'
    assert set(result['variants'])=={'transfer'}
    assert result['variants']['transfer']['root_track'].endswith('/transfer/root-motion.json')
    assert 'toe-base' in result['note']
    with zipfile.ZipFile(folder/'character-animation.zip') as archive:
        assert archive.read('transfer/character.glb')==(folder/'transfer/character.glb').read_bytes()
        assert 'correction-unavailable.json' in archive.namelist()


def test_ground_inspection_is_attached_only_to_matching_export(store):
    folder=chars.JOBS/'fixture';(folder/'transfer').mkdir(parents=True)
    save(folder/'request.json',dict(label='Test',asset_id='a'*64,kind='transfer'))
    save(folder/'pipeline.json',dict(status='complete'))
    result=dict(variants=dict(transfer=dict(sha256='b'*64)))
    save(folder/'result.json',result)
    save(folder/'transfer/ground-audit.json',dict(glb_sha256='b'*64,worst_floor=dict(depth_m=.04,frame=9),
        foot_envelope_support=[dict(hover_max_m=.1,worst_hover_frame=7)],sole_draft_error=None))
    inspection=chars.jobs()[0]['result']['variants']['transfer']['ground_inspection']
    assert inspection['worst_floor_frame']==9 and inspection['worst_hover_frame']==7
    result['variants']['transfer']['sha256']='c'*64;save(folder/'result.json',result)
    assert 'ground_inspection' not in chars.jobs()[0]['result']['variants']['transfer']


def test_http_import_checks_origin_and_rejects_invalid_glb(store):
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler);host=f'127.0.0.1:{server.server_port}'
    server.allowed_hosts={host};server.worker=None;server.job_lock=threading.Lock()
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    try:
        client=HTTPConnection(host)
        client.request('POST','/api/characters/import',body=store,headers={'Content-Type':'application/octet-stream','Origin':'https://example.com'})
        response=client.getresponse();assert response.status==403;response.read();client.close()
        client=HTTPConnection(host)
        client.request('POST','/api/characters/import',body=b'bad',headers={'Content-Type':'application/octet-stream','Origin':'http://'+host})
        response=client.getresponse();assert response.status==400;response.read();client.close()
        client=HTTPConnection(host)
        client.request('POST','/api/characters/import',body=store,headers={'Content-Type':'application/octet-stream','Origin':'http://'+host,'X-Filename':'uploaded.glb'})
        response=client.getresponse();assert response.status==201
        body=json.loads(response.read());assert body['name']=='uploaded.glb'
        client.close()
    finally:
        server.shutdown();server.server_close();thread.join()
