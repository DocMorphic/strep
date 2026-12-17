from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[2];OUT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'scripts'))
from strep import read,save,sha256
from action_worker_lock import worker_lock
assert sha256(OUT/'request.json')==sys.argv[1];request=read(OUT/'request.json')
def verify():
    for p,h in request['inputs'].items():assert sha256(p)==h,p
with worker_lock():
    verify()
    import numpy as np
    from scipy.spatial.transform import Rotation
    from threadpoolctl import threadpool_limits
    from rig_asset import RigAsset
    from native_support_clock import NativeSupportSampler
    from native_key_contact_initializer import encode
    from native_scene_geometry import faces_for
    from native_self_surface import audit
    from native_region_support_gap import region_support_gap
    study=Path(request['study']);q=read(study/'request.json');r=read(study/'result.json')
    for p,h in r['files_sha256'].items():assert sha256(study/p)==h
    rig=RigAsset.load(q['source']);original=RigAsset.load(q['original'])
    source=NativeSupportSampler(rig.document,rig.binary,0);reference=NativeSupportSampler(original.document,original.binary,0)
    nodes=q['nodes'];keys=q['keys'];channels=[next(c for c in source.channels if c[:2]==(n,'rotation')) for n in nodes]
    original_channels=[next(c for c in reference.channels if c[:2]==(n,'rotation')) for n in nodes]
    clock=channels[0][2].astype(float);neighbors=np.arange(keys[0]-1,keys[-1]+2);faces,_=faces_for(rig)
    with np.load(q['dense_observations'],allow_pickle=False) as z:dense=z['observations'][:,0].copy()
    def proper(a):return {(x['left_triangle'],x['right_triangle']) for x in a['records'] if x['kind']=='proper_crossing'}
    trials=[]
    with threadpool_limits(limits=1):
        baseline=[]
        for i,t in enumerate(q['geometry_times']):
            a=audit(rig.vertices(source.sample(t)),faces,tolerance_m=1e-8);save(OUT/f'before-{i:02}.json',a);baseline.append(a)
        for row in r['trials']:
            folder=OUT/f"round-{row['iteration']:02}";folder.mkdir()
            with np.load(study/f"round-{row['iteration']:02}/proposal.npz",allow_pickle=False) as z:
                x=z['values'].copy();world=z['world'].copy();vertices=z['vertices'].copy()
            controls=np.zeros((len(clock),len(nodes),3));controls[keys]=x.reshape(len(keys),len(nodes),3)
            animation=encode(rig,0,nodes,channels,controls,q['residual_caps_degrees'],folder/'candidate.glb')
            candidate=RigAsset.load(folder/'candidate.glb');reader=NativeSupportSampler(candidate.document,candidate.binary,animation)
            after=[next(c for c in reader.channels if c[:2]==(n,'rotation')) for n in nodes]
            for a,b in zip(source.channels,reader.channels):
                assert a[:2]==b[:2] and np.array_equal(a[2],b[2])
                keep=np.ones(len(a[2]),bool)
                if a[:2] in [(n,'rotation') for n in nodes]:keep[keys]=False
                assert np.array_equal(a[3][keep],b[3][keep])
            actual=reader.sample(q['time_s']);skin=candidate.vertices(actual)
            assert np.abs(actual-world).max()<=1e-12 and np.linalg.norm(skin-vertices,axis=1).max()<=1e-12
            actual_surface=audit(skin,faces,tolerance_m=1e-8);expected_surface=read(study/f"round-{row['iteration']:02}/surface.json")
            save(folder/'target-surface.json',actual_surface)
            assert {k:v for k,v in actual_surface.items() if k!='records'}=={k:v for k,v in expected_surface.items() if k!='records'}
            assert len(actual_surface['records'])==len(expected_surface['records'])
            maximum_overlap_error=0.
            for a,b in zip(actual_surface['records'],expected_surface['records']):
                assert {k:v for k,v in a.items() if k!='overlap_length_m'}=={k:v for k,v in b.items() if k!='overlap_length_m'}
                if a['overlap_length_m'] is None or b['overlap_length_m'] is None:
                    assert a['overlap_length_m'] is None and b['overlap_length_m'] is None
                else:maximum_overlap_error=max(maximum_overlap_error,abs(a['overlap_length_m']-b['overlap_length_m']))
            assert maximum_overlap_error<=1e-12
            save(folder/'target-replay.json',dict(all_classifications_exact=True,maximum_overlap_length_error_m=maximum_overlap_error,
                geometric_classification_tolerance_m=1e-8,pose_skin_agreement_tolerance_m=1e-12))
            residual=[];native_angles=[];native_rates=[]
            for a,b,c in zip(channels,after,original_channels):
                residual.append(np.rad2deg((Rotation.from_quat(a[3][keys]).inv()*Rotation.from_quat(b[3][keys])).magnitude()))
                delta=Rotation.from_quat(c[3][neighbors]).inv()*Rotation.from_quat(b[3][neighbors])
                native_angles.append(np.rad2deg(delta.magnitude()))
                native_rates.append(np.rad2deg((delta[:-1].inv()*delta[1:]).magnitude())/np.diff(clock[neighbors]))
            samples=[];previous=None
            for t in dense:
                a=np.array([reference.value('rotation',*c[2:],float(t)) for c in original_channels])
                b=np.array([reader.value('rotation',*c[2:],float(t)) for c in after])
                delta=Rotation.from_quat(a).inv()*Rotation.from_quat(b)
                rate=0. if previous is None else float(np.rad2deg((previous[1].inv()*delta).magnitude()).max())/(t-previous[0])
                floor=max(0.,-float(candidate.vertices(reader.sample(float(t)))[:,1].min()))
                samples.append([t,floor,rate,*np.rad2deg(delta.magnitude()).tolist()]);previous=(t,delta)
            samples=np.array(samples);np.savez_compressed(folder/'observations.npz',observations=samples)
            geometry=[];floor_rows=[];gap_rows=[]
            regions=read(study/'plane.json');planes=read(study/'temporal-planes.json')['planes']
            for i,t in enumerate(q['geometry_times']):
                points=candidate.vertices(reader.sample(t));a=audit(points,faces,tolerance_m=1e-8)
                save(folder/f'after-{i:02}.json',a);floor_rows.append(max(0.,-float(points[:,1].min())))
                assert planes[i]['time_s']==t
                gap=region_support_gap(points[regions['head_vertices']],points[regions['hand_vertices']],
                    np.array(planes[i]['normal']),temperature_m=q['separation_temperature_m'])
                gap_rows.append(gap['smooth_gap_m'])
                geometry.append(dict(time_s=t,proper_crossings=len(proper(a)),introduced_pairs=len(proper(a)-proper(baseline[i]))))
                if row['selected'] and r['status']=='complete':
                    assert a==read(study/f'after-{i:02}.json')
                    assert baseline[i]==read(study/f'before-{i:02}.json')
            bounded=bool(np.all(np.array(residual)<=np.array(q['residual_caps_degrees'])[:,None])
                and np.all(np.array(native_angles)<=np.array(q['global_caps_degrees'])[:,None])
                and np.max(native_rates)<=q['maximum_correction_rate_degrees_s']
                and np.all(samples[:,3:]<=q['global_caps_degrees']) and samples[:,2].max()<=q['maximum_correction_rate_degrees_s']
                and max(floor_rows)<=q['floor_limit_m'] and min(gap_rows)>=q['plane_clearance_m'])
            assert bounded==row['bounds_pass']
            if row['selected'] and r['status']=='complete':assert sha256(folder/'candidate.glb')==r['candidate_sha256']
            report=dict(round=row['iteration'],serialized_bounds_pass=bounded,maximum_dense_rate_degrees_s=float(samples[:,2].max()),
                dense_floor_pass=bool(np.all(samples[:,1]<=q['floor_limit_m'])),geometry=geometry,
                unpermitted_channels_keys_unchanged=True,minimum_temporal_smooth_gap_m=float(min(gap_rows)),all_temporal_separation_rows_pass=bool(min(gap_rows)>=q['plane_clearance_m']),candidate_sha256=sha256(folder/'candidate.glb'))
            save(folder/'result.json',report);trials.append(report)
    verify();save(OUT/'result.json',dict(status='verified',trials=trials,source_result_sha256=sha256(study/'result.json'),
        quality_approved=False,release_approved=False))
    print('All temporal-region proposals independently serialized and audited.',flush=True)
