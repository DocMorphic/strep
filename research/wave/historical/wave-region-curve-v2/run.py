from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[2];OUT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'scripts'))
from strep import read,save,sha256
from run_guarded_job import run
from resource_admission import ResourcePolicy
from audit_guarded_job import audit
prior=ROOT/'reports/wave-region-curve-v1';replay=ROOT/'reports/wave-region-curve-replay-v3'
assert read(prior/'guard/pipeline.json')['status']=='complete'
assert read(replay/'guard/pipeline.json')['status']=='complete' and read(replay/'result.json')['status']=='verified'
old=read(prior/'request.json');result=read(prior/'result.json')
assert result['correction_rate_pass'] and result['target_crossings_after']==6
request={k:v for k,v in old.items() if k!='inputs'}
request.update(residual_caps_degrees=[5.,5.,10.],warm_start_caps_degrees=old['residual_caps_degrees'],
    warm_start=str(prior/'selected.npz'),
    scope='Increase only the wrist residual proposal radius from5to10deg after all three five-degree balls bind in v1. Preserve total25deg true-original caps,40deg_s correction speed,5mm floor,46geometry times and439dense times. Right-arm nodes14-16 keys51..60 only; current failed clip is an initial search point, not a new source. No quality approval from residual expansion.')
files=[Path(old['source']),Path(old['original']),Path(old['dense_observations']),prior/'request.json',prior/'result.json',prior/'selected.npz',
    replay/'request.json',replay/'result.json',*ROOT.glob('scripts/*.py'),*OUT.glob('*.py')]
assert not (OUT/'request.json').exists()
request['inputs']={str(p):sha256(p) for p in files};save(OUT/'request.json',request)
outcome=run(OUT/'worker.py',OUT/'guard',ResourcePolicy(expected_rss_bytes=512*1024**2,max_tree_rss_bytes=1024*1024**2,
    max_seconds=1800,stable_seconds=10,admission_seconds=60),worker_args=[sha256(OUT/'request.json')])
save(OUT/'resource-replay.json',audit(OUT/'guard'));assert outcome['status']=='complete',outcome
