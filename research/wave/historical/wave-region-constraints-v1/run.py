from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[2];OUT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'scripts'))
from strep import read,save,sha256
from run_guarded_job import run
from resource_admission import ResourcePolicy
from audit_guarded_job import audit
prior=ROOT/'reports/wave-region-curve-v2';replay=ROOT/'reports/wave-region-curve-replay-v4'
assert read(prior/'guard/pipeline.json')['status']=='complete'
assert read(replay/'guard/pipeline.json')['status']=='complete' and read(replay/'result.json')['status']=='verified'
old=read(prior/'request.json');result=read(prior/'result.json')
assert result['correction_rate_pass'] and result['target_crossings_after']==0
request={k:v for k,v in old.items() if k!='inputs'}
request.update(warm_start_caps_degrees=old['residual_caps_degrees'],
    warm_start=str(prior/'selected.npz'),separation_temperature_m=1e-5,
    scope='Add complete moving-region smooth-gap inequalities at all46geometry times, retaining3mm guidance clearance, all137475pairs pertime in objective, existing5/5/10deg residual proposal caps, true-original25deg limits,40deg_s speed and5mm floor. Warm start from verified v2, same immutable input/reference. All geometry flags remain authoritative; finite solver failure is not infeasibility proof.')

files=[Path(old['source']),Path(old['original']),Path(old['dense_observations']),prior/'request.json',prior/'result.json',prior/'selected.npz',
    replay/'request.json',replay/'result.json',*ROOT.glob('scripts/*.py'),*OUT.glob('*.py')]
assert not (OUT/'request.json').exists()
request['inputs']={str(p):sha256(p) for p in files};save(OUT/'request.json',request)
outcome=run(OUT/'worker.py',OUT/'guard',ResourcePolicy(expected_rss_bytes=512*1024**2,max_tree_rss_bytes=1024*1024**2,
    max_seconds=1800,stable_seconds=10,admission_seconds=60),worker_args=[sha256(OUT/'request.json')])
save(OUT/'resource-replay.json',audit(OUT/'guard'));assert outcome['status']=='complete',outcome
