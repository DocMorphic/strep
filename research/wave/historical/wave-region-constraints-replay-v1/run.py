from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[2];OUT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'scripts'))
from strep import read,save,sha256
from run_guarded_job import run
from resource_admission import ResourcePolicy
from audit_guarded_job import audit
study=ROOT/'reports/wave-region-constraints-v2';q=read(study/'request.json');r=read(study/'result.json')
assert read(study/'guard/pipeline.json')['status']=='complete'
assert r['status'] in ('complete','complete_no_improvement')
files=[study/'request.json',study/'result.json',study/'temporal-planes.json',study/'plane.json',study/'separation-preflight.json',Path(q['source']),Path(q['original']),
    Path(q['dense_observations']),*(study/p for p in r['files_sha256']),*ROOT.glob('scripts/*.py'),*OUT.glob('*.py')]
if r['status']=='complete':files.extend([study/'candidate.glb',study/'observations.npz',*study.glob('before-*.json'),*study.glob('after-*.json')])
assert not (OUT/'request.json').exists()
save(OUT/'request.json',dict(study=str(study),inputs={str(p):sha256(p) for p in files},
    scope='Independently serialize every proposal and verify saved source-relative native/dense bounds with scalar native sampling; complete surfaces at all46times. No omitted candidate or quality approval.'))
outcome=run(OUT/'worker.py',OUT/'guard',ResourcePolicy(expected_rss_bytes=512*1024**2,max_tree_rss_bytes=1024*1024**2,
    max_seconds=900,stable_seconds=10,admission_seconds=60),worker_args=[sha256(OUT/'request.json')])
save(OUT/'resource-replay.json',audit(OUT/'guard'));assert outcome['status']=='complete',outcome
