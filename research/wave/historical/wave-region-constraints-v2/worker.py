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
    from scipy.optimize import minimize
    from threadpoolctl import threadpool_limits
    from rig_asset import RigAsset
    from native_support_clock import NativeSupportSampler
    from native_support_skin import NativeSupportSkin
    from native_partitioned_affine_pose import PartitionedAffineKeyPose
    from native_key_pose_map import KeyPoseMap
    from native_key_contact_initializer import encode
    from native_scene_geometry import faces_for
    from native_self_surface import audit
    from native_partner_surface_rows import separation_axis
    from native_surface_locations import locate
    from native_region_support_gap import pair_hinge_objective, region_support_gap
    from native_correction_curve import CorrectionCurve
    rig=RigAsset.load(request['source']);original=RigAsset.load(request['original'])
    reader=NativeSupportSampler(rig.document,rig.binary,0);original_reader=NativeSupportSampler(original.document,original.binary,0)
    actor=dict(rig=rig,sampler=reader,skin=NativeSupportSkin(rig),animation_index=0,placement=(np.zeros(3),np.eye(3)))
    nodes=request['nodes'];caps=request['residual_caps_degrees'];keys=request['keys'];time=request['time_s']
    channels=[next(c for c in reader.channels if c[:2]==(n,'rotation')) for n in nodes]
    originals=[next(c for c in original_reader.channels if c[:2]==(n,'rotation')) for n in nodes]
    clock=channels[0][2].astype(float);seed=np.zeros((len(clock),len(nodes),3));pairs=[(k,n) for k in keys for n in nodes]
    model=PartitionedAffineKeyPose(actor,time,nodes,caps);mapper=KeyPoseMap(model,time,seed,pairs)
    faces,_=faces_for(rig);reference=rig.vertices(rig.reference)
    weights=np.zeros((len(reference),len(rig.joints)));offset=0
    for part in rig.primitives:
        for col in range(part['joints'].shape[1]):np.add.at(weights,(np.arange(len(part['positions']))+offset,part['joints'][:,col]),part['weights'][:,col])
        offset+=len(part['positions'])
    dominant=np.asarray(rig.joints)[weights[faces].sum(axis=1).argmax(axis=1)]
    def common(a,b):
        seen=set()
        while a>=0:seen.add(a);a=rig.parents[a]
        while b not in seen:b=rig.parents[b]
        return b
    def proper(a):return {(r['left_triangle'],r['right_triangle']) for r in a['records'] if r['kind']=='proper_crossing'}
    def check(x):
        full=mapper.controls(x,quantized=True);w,v,_,_=model.evaluate_columns(full,[])
        assert np.abs(v-rig.vertices(w)).max()<1e-12
        return w,v,audit(v,faces,tolerance_m=1e-8)
    neighborhood=np.arange(keys[0]-1,keys[-1]+2);native_times=clock[neighborhood]
    baseq=np.stack([c[3][neighborhood] for c in channels],axis=1)
    originalq=np.stack([c[3][neighborhood] for c in originals],axis=1)
    original_inverse=Rotation.from_quat(originalq.reshape(-1,4)).inv()
    reserve=1-request['fitting_reserve_fraction'];globalcaps=np.array(request['global_caps_degrees'])
    def native_bound_values(x,fit=False):
        q=baseq.copy();vectors=x.reshape(len(keys),3,3)
        for j,key in enumerate(keys):
            row=int(np.flatnonzero(neighborhood==key)[0])
            q[row]=(Rotation.from_quat(baseq[row])*Rotation.from_rotvec(vectors[j]*np.deg2rad(caps)[:,None])).as_quat()
        total=original_inverse*Rotation.from_quat(q.reshape(-1,4))
        angles=np.rad2deg(total.magnitude()).reshape(len(neighborhood),3)
        rotations=total.as_quat().reshape(len(neighborhood),3,4)
        rates=np.array([np.rad2deg((Rotation.from_quat(rotations[j]).inv()*Rotation.from_quat(rotations[j+1])).magnitude())/(native_times[j+1]-native_times[j]) for j in range(len(neighborhood)-1)])
        margin=reserve if fit else 1.
        global_limits=np.tile(globalcaps,(len(neighborhood),1))
        if fit:global_limits[1:-1]*=reserve
        return np.r_[1-np.sum(vectors.reshape(-1,3)**2,axis=1)/margin**2,
            (1-(angles/global_limits)**2).ravel(),
            (1-(rates/(request['maximum_correction_rate_degrees_s']*margin))**2).ravel()]
    with np.load(request['dense_observations'],allow_pickle=False) as z:dense_clock=z['observations'][:,0].copy()
    original_full=np.stack([c[3] for c in originals],axis=1)
    base_full=np.stack([c[3] for c in channels],axis=1)
    curve=CorrectionCurve(clock,original_full,dense_clock)
    def curve_values(z,fit=False,quantized=False):
        q=base_full.copy();vectors=z.reshape(len(keys),len(nodes),3)
        q[keys]=(Rotation.from_quat(base_full[keys].reshape(-1,4))*Rotation.from_rotvec((vectors*np.deg2rad(caps)[None,:,None]).reshape(-1,3))).as_quat().reshape(len(keys),len(nodes),4)
        if quantized:q=q.astype(np.float32).astype(float)
        return curve.evaluate(q,globalcaps,[request['maximum_correction_rate_degrees_s']*(reserve if fit else 1.)]*len(nodes))
    def bound_values(z,fit=False):
        sampled=curve_values(z,fit)
        return np.r_[native_bound_values(z,fit),sampled['angular_rows'].ravel(),sampled['speed_rows'].ravel()]
    x=np.zeros(mapper.size);current=check(x);original_surface=audit(original.vertices(original_reader.sample(time)),faces,tolerance_m=1e-8)
    original_pairs=proper(original_surface);known=proper(current[2]);save(OUT/'baseline-surface.json',current[2]);save(OUT/'original-surface.json',original_surface)
    assert len(known)==35 and np.all(bound_values(x)>=0)
    hand_faces=np.flatnonzero(dominant==request['hand_node']);head_faces=np.flatnonzero(dominant==request['head_node'])
    hand_ids=np.unique(faces[hand_faces]);head_ids=np.unique(faces[head_faces])
    assert len(hand_ids)>0 and len(head_ids)>0
    assert all({int(dominant[a]),int(dominant[b])}=={request['hand_node'],request['head_node']} for a,b in known)
    head_affected=np.any(model.affected[actor['skin'].nodes[head_ids]] & (actor['skin'].weights[head_ids]>0),axis=1)
    workspace=len(hand_ids)*len(head_ids)*mapper.size*8*4
    tri=current[1][faces[head_faces]];directions=np.cross(tri[:,1]-tri[:,0],tri[:,2]-tri[:,0])
    directions=directions[np.linalg.norm(directions,axis=1)>1e-12]
    directions/=np.linalg.norm(directions,axis=1)[:,None]
    radial=current[1][hand_ids].mean(axis=0)-current[1][head_ids].mean(axis=0);radial/=np.linalg.norm(radial)
    directions=np.concatenate([directions,-directions,radial[None],-radial[None]])
    gaps=(current[1][hand_ids]@directions.T).min(axis=0)-(current[1][head_ids]@directions.T).max(axis=0)
    chosen=int(np.argmax(gaps));plane_normal=directions[chosen];head_witness=int(head_ids[np.argmax(current[1][head_ids]@plane_normal)])
    plane=dict(hand_face_ids=hand_faces.tolist(),head_face_ids=head_faces.tolist(),hand_vertices=hand_ids.tolist(),
        head_vertices=head_ids.tolist(),head_witness_vertex=head_witness,normal_world=plane_normal.tolist(),
        candidate_directions=len(directions),chosen_direction=chosen,source_gap_m=float(gaps[chosen]),
        required_translation_along_normal_m=max(0.,request['plane_clearance_m']-float(gaps[chosen])),
        clearance_m=request['plane_clearance_m'],head_region_unaffected=not bool(head_affected.any()),
        head_vertices_affected_by_arm=int(head_affected.sum()),projection_rows=len(hand_ids)*len(head_ids),
        expanded_projection_workspace_bytes=workspace,expanded_jacobian_not_allocated=True,both_region_derivatives_included=True,
        scope='Conservative projection separation for complete dominant-node face groups at this time only; full mesh audit remains authoritative.')
    save(OUT/'plane.json',plane)
    guide=pair_hinge_objective(current[1][head_ids],current[1][hand_ids],plane_normal,clearance_m=request['plane_clearance_m'],maximum_working_bytes=request['maximum_projection_workspace_bytes'])
    hp=current[1][head_ids]@plane_normal;ap=current[1][hand_ids]@plane_normal
    bad=np.minimum((ap[None,:]-hp[:,None]-request['plane_clearance_m'])/.01,0.)
    np.testing.assert_allclose(guide['loss'],bad.ravel()@bad.ravel(),rtol=1e-12,atol=1e-8)
    np.testing.assert_allclose(guide['left_gradient'],(-2*bad.sum(axis=1)/.01)[:,None]*plane_normal,rtol=1e-12,atol=1e-8)
    np.testing.assert_allclose(guide['right_gradient'],(2*bad.sum(axis=0)/.01)[:,None]*plane_normal,rtol=1e-12,atol=1e-8)
    save(OUT/'objective-verification.json',dict(status='verified',initial_loss=guide['loss'],report=guide['report'],
        shared_region_vertices=np.intersect1d(head_ids,hand_ids).tolist(),expanded_scalar_comparison=True,
        expanded_pair_control_jacobian_allocated=False))
    fixed_rows=3*len(keys)+np.array([0,1,2,3*(len(neighborhood)-1),3*(len(neighborhood)-1)+1,3*(len(neighborhood)-1)+2]);actual=bound_values(x)
    legacy_fixed=1-(1-actual[fixed_rows])/reserve**2
    perturbed=bound_values(np.sin(np.arange(len(x)))*.1)
    assert np.array_equal(actual[fixed_rows],perturbed[fixed_rows])
    save(OUT/'reserve-diagnostic.json',dict(fixed_rows=fixed_rows.tolist(),
        original_limit_gaps=actual[fixed_rows].tolist(),legacy_fitting_gaps=legacy_fixed.tolist(),
        falsely_infeasible_fixed_rows=fixed_rows[legacy_fixed<0].tolist(),
        revised_fitting_gaps=bound_values(x,True)[fixed_rows].tolist(),
        fixed_rows_unchanged_by_probe=True,source_values_dtype=str(baseq.dtype),
        acceptance_caps_unchanged=True,scope='Reserve applies only to editable native-key angular rows; fixed neighbors retain exact original acceptance caps.'))
    temporal=[];plane_reports=[]
    with threadpool_limits(limits=1):
        for stamp in request['geometry_times']:
            temporal_model=PartitionedAffineKeyPose(actor,stamp,nodes,caps)
            temporal_map=KeyPoseMap(temporal_model,stamp,seed,pairs)
            w,v,_,_=temporal_model.evaluate_columns(temporal_map.controls(x,quantized=True),[])
            tri=v[faces[head_faces]];directions=np.cross(tri[:,1]-tri[:,0],tri[:,2]-tri[:,0])
            directions=directions[np.linalg.norm(directions,axis=1)>1e-12]
            directions/=np.linalg.norm(directions,axis=1)[:,None]
            radial=v[hand_ids].mean(axis=0)-v[head_ids].mean(axis=0);radial/=np.linalg.norm(radial)
            directions=np.concatenate([directions,-directions,radial[None],-radial[None]])
            gaps=(v[hand_ids]@directions.T).min(axis=0)-(v[head_ids]@directions.T).max(axis=0)
            chosen=int(np.argmax(gaps));normal=directions[chosen]
            temporal.append((temporal_model,temporal_map,normal))
            plane_reports.append(dict(time_s=stamp,normal=normal.tolist(),initial_gap_m=float(gaps[chosen])))
        save(OUT/'temporal-planes.json',dict(planes=plane_reports,curve=curve.report,
            head_vertices=len(head_ids),hand_vertices=len(hand_ids),pairs_per_time=len(head_ids)*len(hand_ids)))
    with np.load(request['warm_start'],allow_pickle=False) as z:warm=z['values'].copy()
    assert warm.shape==x.shape
    warm=(warm.reshape(len(keys),len(nodes),3)*np.asarray(request['warm_start_caps_degrees'])[None,:,None]/np.asarray(caps)[None,:,None]).ravel()
    with np.load(request['warm_start'],allow_pickle=False) as z:
        expected_world=z['world'].copy();expected_vertices=z['vertices'].copy()
        expected_vectors=z['values'].reshape(len(keys),len(nodes),3)*np.asarray(request['warm_start_caps_degrees'])[None,:,None]
    np.testing.assert_allclose(warm.reshape(len(keys),len(nodes),3)*np.asarray(caps)[None,:,None],expected_vectors,rtol=0,atol=1e-14)
    warm_world,warm_vertices,warm_surface=check(warm)
    warm_pose_error=float(np.abs(warm_world-expected_world).max());warm_skin_error=float(np.linalg.norm(warm_vertices-expected_vertices,axis=1).max())
    assert warm_pose_error<=1e-12 and warm_skin_error<=1e-12 and len(proper(warm_surface))==0
    save(OUT/'warm-start-verification.json',dict(all_native_rotvecs_preserved=True,maximum_pose_error=warm_pose_error,
        maximum_skin_error_m=warm_skin_error,proper_crossings=len(proper(warm_surface)),original_caps_rebased=False))

    print('Prepared',len(temporal),'complete-region times and',len(dense_clock),'curve samples.',flush=True)
    trials=[];files={}
    with threadpool_limits(limits=1):
        for iteration in range(request['rounds']):
            if not proper(current[2]):break
            folder=OUT/f'round-{iteration:02}';folder.mkdir();left=[];right=[];normals=[];cuts=[]
            cuts=[plane]
            left=hand_ids.tolist();right=head_ids.tolist();normals=[plane_normal]
            cached=None;state=None;calls=0
            def pose(z):
                global cached,state,calls
                if cached is None or not np.array_equal(cached,z):
                    loss=1e-4*z@z;gradient=2e-4*z.copy();floors=[];floor_jac=[];gaps=[];gap_jac=[]
                    for temporal_model,temporal_map,normal in temporal:
                        full,mapping=temporal_map.evaluate(z);w,v,j,_=temporal_model.evaluate(full)
                        guide=pair_hinge_objective(v[head_ids],v[hand_ids],normal,clearance_m=request['plane_clearance_m'],maximum_working_bytes=request['maximum_projection_workspace_bytes'])
                        local_gradient=np.einsum('vi,vij->j',guide['left_gradient'],j[head_ids])+np.einsum('vi,vij->j',guide['right_gradient'],j[hand_ids])
                        loss+=guide['loss']/len(temporal);gradient+=local_gradient@mapping/len(temporal)
                        low=int(v[:,1].argmin());floors.append((v[low,1]+request['floor_limit_m'])/.01);floor_jac.append(j[low,1]@mapping/.01)
                        separation=region_support_gap(v[head_ids],v[hand_ids],normal,temperature_m=request['separation_temperature_m'])
                        gap_gradient=np.einsum('vi,vij->j',separation['left_gradient'],j[head_ids])+np.einsum('vi,vij->j',separation['right_gradient'],j[hand_ids])
                        gaps.append((separation['smooth_gap_m']-request['plane_clearance_m'])/.01)
                        gap_jac.append(gap_gradient@mapping/.01)
                    state=(float(loss),gradient,np.r_[floors,gaps],np.vstack([floor_jac,gap_jac]));cached=z.copy();calls+=1
                    if calls%20==0:print('objective evaluations',calls,'loss',float(loss),flush=True)
                return state
            def objective(z):return pose(z)[:2]
            def constraints(z):return np.r_[pose(z)[2],bound_values(z,True)]
            def jacobian(z):
                out=np.empty((2*len(temporal)+len(bound_values(z)),len(z)));out[:2*len(temporal)]=pose(z)[3];h=1e-6
                for col in range(len(z)):
                    delta=np.zeros(len(z));delta[col]=h
                    out[2*len(temporal):,col]=(bound_values(z+delta,True)-bound_values(z-delta,True))/(2*h)
                return out
            # Check the complete temporal floor/separation Jacobian before optimization.
            preflight=pose(warm);gap_rows=preflight[2][len(temporal):].copy();errors=[]
            for frequency in (1.,2.,3.):
                direction=np.sin(np.arange(len(warm))*frequency+.4);direction/=np.linalg.norm(direction)
                h=1e-6
                numerical=(pose(warm+h*direction)[2]-pose(warm-h*direction)[2])/(2*h)
                analytic=preflight[3]@direction
                errors.append(float(np.abs(numerical-analytic).max()))
            assert max(errors)<1e-5,errors
            save(OUT/'separation-preflight.json',dict(geometry_times=len(temporal),
                warm_start_minimum_smooth_gap_m=float(gap_rows.min()*.01+request['plane_clearance_m']),
                warm_start_failed_separation_rows=int(np.sum(gap_rows<0)),
                maximum_scaled_directional_derivative_error=max(errors),
                all_vertices_included=True,both_region_derivatives_included=True,
                geometry_acceptance_unchanged=True,quality_approved=False))
            checkpoint_number=0
            def checkpoint(z):
                global checkpoint_number
                checkpoint_number+=1
                if checkpoint_number==1 or checkpoint_number%10==0:
                    np.savez_compressed(folder/f'iterate-{checkpoint_number:04}.npz',values=z,bounds=bound_values(z))
                    print('solver iteration',checkpoint_number,'checkpoint retained',flush=True)
            solved=minimize(lambda z:objective(z)[0],warm if iteration==0 else x,jac=lambda z:objective(z)[1],method='SLSQP',
                bounds=[(-reserve,reserve)]*len(x),constraints={'type':'ineq','fun':constraints,'jac':jacobian},
                callback=checkpoint,options={'maxiter':request['solver_iterations'],'ftol':1e-10})
            candidate=check(solved.x);saved_curve=curve_values(solved.x,quantized=True)
            bounded=bool(np.all(bound_values(solved.x)>=0) and np.all(saved_curve['angular_rows']>=0) and np.all(saved_curve['speed_rows']>=0) and np.all(pose(solved.x)[2]>=0))
            rank=lambda a:(len(proper(a[2])),len(proper(a[2])-original_pairs))
            selected=bounded and rank(candidate)<rank(current)
            np.savez_compressed(folder/'proposal.npz',values=solved.x,world=candidate[0],vertices=candidate[1],bounds=bound_values(solved.x))
            save(folder/'surface.json',candidate[2]);save(folder/'cuts.json',dict(regions=cuts,rows=len(hand_ids)*len(head_ids),target_m=request['plane_clearance_m']))
            row=dict(iteration=iteration,iterations=int(solved.nit),solver_success=bool(solved.success),message=str(solved.message),
                proper_crossings=len(proper(candidate[2])),new_pairs=len(proper(candidate[2])-original_pairs),bounds_pass=bounded,selected=selected,
                minimum_plane_gap_m=float((candidate[1][hand_ids]@plane_normal).min()-(candidate[1][head_ids]@plane_normal).max()))
            row.update(maximum_serialized_dense_rate_degrees_s=float(saved_curve['rates_degrees_s'].max()),all_temporal_floor_rows_pass=bool(np.all(pose(solved.x)[2][:len(temporal)]>=0)),all_temporal_separation_rows_pass=bool(np.all(pose(solved.x)[2][len(temporal):]>=0)),minimum_temporal_smooth_gap_m=float(pose(solved.x)[2][len(temporal):].min()*.01+request['plane_clearance_m']),objective_evaluations=calls)
            save(folder/'result.json',row);trials.append(row)
            for p in folder.iterdir():files[p.relative_to(OUT).as_posix()]=sha256(p)
            known.update(proper(candidate[2]))
            if selected:x=solved.x.copy();current=candidate
            print('round',iteration,'crossings',row['proper_crossings'],'bounds',bounded,'selected',selected,flush=True)
        if not np.any(x):
            verify();save(OUT/'result.json',dict(status='complete_no_improvement',trials=trials,files_sha256=files,
                plane_sha256=sha256(OUT/'plane.json'),candidate_exported=False,baseline_selected=True,
                source_sha256=request['source_sha256'],original_sha256=request['original_sha256'],
                quality_approved=False,release_approved=False))
            print('No bounded improving proposal; no duplicate unchanged clip or interval audit emitted.',flush=True)
            sys.exit(0)
        controls=seed.copy()
        for (key,node),value in zip(pairs,x.reshape(-1,3)):controls[key,nodes.index(node)]=value
        animation=encode(rig,0,nodes,channels,controls,caps,OUT/'candidate.glb')
        np.savez_compressed(OUT/'selected.npz',values=x,controls=controls,world=current[0],vertices=current[1]);save(OUT/'selected-surface.json',current[2])
        decoded=RigAsset.load(OUT/'candidate.glb');after=NativeSupportSampler(decoded.document,decoded.binary,animation)
        assert decoded.document['animations'][:-1]==rig.document['animations']
        assert decoded.binary[:len(rig.binary)]==rig.binary
        for a,b in zip(reader.channels,after.channels):
            assert a[:2]==b[:2] and np.array_equal(a[2],b[2])
            if a[:2] not in [(n,'rotation') for n in nodes]:assert np.array_equal(a[3],b[3])
            else:
                keep=np.ones(len(a[2]),bool);keep[keys]=False;assert np.array_equal(a[3][keep],b[3][keep])
        geometry_times={time};dense_times={time}
        for a,b in zip(native_times[:-1],native_times[1:]):
            geometry_times.update(map(float,np.linspace(a,b,5)));dense_times.update(map(float,np.linspace(a,b,9)))
            dense_times.update(i/960 for i in range(int(np.ceil(a*960)),int(np.floor(b*960))+1))
        geometry=[]
        for i,stamp in enumerate(sorted(geometry_times)):
            before=audit(rig.vertices(reader.sample(stamp)),faces,tolerance_m=1e-8)
            actual=audit(decoded.vertices(after.sample(stamp)),faces,tolerance_m=1e-8)
            save(OUT/f'before-{i:02}.json',before);save(OUT/f'after-{i:02}.json',actual)
            geometry.append(dict(index=i,time_s=stamp,before_crossings=len(proper(before)),after_crossings=len(proper(actual)),
                introduced_pairs=len(proper(actual)-proper(before)),before_sha256=sha256(OUT/f'before-{i:02}.json'),after_sha256=sha256(OUT/f'after-{i:02}.json')))
        observations=[];previous=None;maximum_rate=0.;maximum_error=0.
        final_channels=[next(c for c in after.channels if c[:2]==(n,'rotation')) for n in nodes]
        for stamp in sorted(dense_times):
            full=KeyPoseMap(PartitionedAffineKeyPose(actor,stamp,nodes,caps),stamp,seed,pairs).controls(x,quantized=True)
            pose=PartitionedAffineKeyPose(actor,stamp,nodes,caps);w,v,_,_=pose.evaluate_columns(full,[])
            actual=after.sample(stamp);vertices=decoded.vertices(actual);error=float(np.linalg.norm(vertices-v,axis=1).max());maximum_error=max(maximum_error,error)
            beforeq=np.array([original_reader.value('rotation',*c[2:],stamp) for c in originals])
            afterq=np.array([after.value('rotation',*c[2:],stamp) for c in final_channels])
            correction=Rotation.from_quat(beforeq).inv()*Rotation.from_quat(afterq);angles=np.rad2deg(correction.magnitude());rate=0.
            if previous is not None:rate=float(np.rad2deg((previous[1].inv()*correction).magnitude()).max())/(stamp-previous[0]);maximum_rate=max(maximum_rate,rate)
            previous=(stamp,correction);observations.append([stamp,max(0.,-float(vertices[:,1].min())),error,rate,*angles.tolist()])
        observations=np.array(observations);np.savez_compressed(OUT/'observations.npz',observations=observations)
        save(OUT/'locations.json',locate(decoded,after.sample(time),current[2]))
        verify();save(OUT/'result.json',dict(status='complete',animation_index=animation,source_sha256=request['source_sha256'],original_sha256=request['original_sha256'],
            candidate_sha256=sha256(OUT/'candidate.glb'),files_sha256=files,trials=trials,selected_values=x.tolist(),
            target_crossings_before=35,target_crossings_after=len(proper(current[2])),geometry=geometry,
            dense_samples=len(observations),maximum_floor_depth_m=float(observations[:,1].max()),maximum_prediction_skin_error_m=maximum_error,
            maximum_rotation_degrees=observations[:,4:].max(axis=0).tolist(),maximum_correction_rate_degrees_s=maximum_rate,
            floor_pass=bool(np.all(observations[:,1]<=request['floor_limit_m'])),
            global_rotation_caps_pass=bool(np.all(observations[:,4:]<=globalcaps)),
            correction_rate_pass=bool(maximum_rate<=request['maximum_correction_rate_degrees_s']),
            prediction_pass=bool(maximum_error<=1e-12),
            all_affected_geometry_clear=all(r['after_crossings']==0 for r in geometry),
            no_introduced_affected_pairs=all(r['introduced_pairs']==0 for r in geometry),
            observations_sha256=sha256(OUT/'observations.npz'),original_caps_rebased=False,
            full_clip_repaired=False,engine_verified=False,quality_approved=False,release_approved=False))
        print('Native-key candidate and complete affected-interval observations saved.',flush=True)
