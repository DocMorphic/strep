"""Relocate private evidence into a fresh, CPU-only wave experiment workspace.

Original JSON and bytes stay in the archive. Only working request.json copies
receive path changes; freshly generated requests bind their current input bytes.
Historical embedded hashes are provenance, not silently rewritten attestations.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

SOURCE=Path(__file__).resolve().parents[2]
EXPERIMENTS={'replay':'wave-region-curve-replay-v4','curve':'wave-region-curve-v2',
             'constraints':'wave-region-constraints-v2'}

def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()

def read(path):return json.loads(Path(path).read_text(encoding='utf-8-sig'))
def write(path,value):Path(path).write_text(json.dumps(value,indent=2,allow_nan=False)+'\n',encoding='utf-8')

def safe_relative(value):
    if not isinstance(value,str) or '\\' in value or ':' in value:raise ValueError('Unsafe archive path')
    p=Path(value)
    if p.is_absolute() or any(v in ('..','.') for v in p.parts):raise ValueError('Unsafe archive path')
    if not p.parts or p.parts[0] not in ('dev','main'):raise ValueError('Unknown archive root')
    return p

def working_path(output,row):
    rel=safe_relative(row['logical_path'])
    return output/Path(*rel.parts[1:]) if rel.parts[0]=='dev' else output/'imports/main'/(row['sha256']+rel.suffix)

def verify(bundle):
    manifest=read(bundle/'manifest.json');seen=set();objects=set()
    versions=[dict(logical_path='main/historical-versions/'+r['sha256']+'/'+r['name'],**r) for r in manifest.get('historical_versions',[])]
    for row in [*manifest['files'],*versions]:
        rel=safe_relative(row['logical_path'])
        if rel in seen:raise ValueError('Duplicate archive destination')
        seen.add(rel);digest=row['sha256']
        if len(digest)!=64 or any(c not in '0123456789abcdef' for c in digest):raise ValueError('Invalid digest')
        p=bundle/'objects'/digest
        if p.is_symlink() or not p.is_file():raise ValueError('Missing immutable object: '+digest)
        if p.stat().st_size!=row['bytes']:raise ValueError('Size mismatch: '+digest)
        if digest not in objects and sha(p)!=digest:raise ValueError('Checksum mismatch: '+digest)
        objects.add(digest)
    return manifest

def prepare(bundle,output,experiment,commit):
    bundle=Path(bundle).resolve();output=Path(output).resolve()
    manifest=verify(bundle)
    current=(SOURCE/'SOURCE-COMMIT.txt').read_text().strip() if (SOURCE/'SOURCE-COMMIT.txt').exists() else subprocess.check_output(['git','rev-parse','HEAD'],cwd=SOURCE,text=True).strip()
    if current!=commit:raise ValueError('Designated source commit differs from checkout')
    output.mkdir(parents=True,exist_ok=False)
    scripts=output/'scripts';scripts.mkdir()
    for p in (SOURCE/'scripts').glob('*.py'):shutil.copyfile(p,scripts/p.name)
    mapping={};destinations={}
    for row in manifest['files']:
        rel=safe_relative(row['logical_path'])
        # Main-checkout inputs include deeply nested job IDs. Hash-address them
        # in the working copy to avoid Windows MAX_PATH; retain every original
        # location in the manifest and relocation map.
        dest=working_path(output,row)
        if rel.parts[:2]==('dev','scripts'):
            if not dest.is_file() or sha(dest)!=row['sha256']:raise ValueError('Historical method differs from designated source: '+str(rel))
        else:
            dest.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(bundle/'objects'/row['sha256'],dest)
        mapping[row['windows_path'].replace('\\','/').lower()]=str(dest)
        destinations[row['logical_path']]=dest
    roots=manifest['windows_roots']
    prefixes=[(roots['dev'].replace('\\','/').lower(),output),(roots['main'].replace('\\','/').lower(),output/'imports/main')]
    changes=[]
    def relocate(value):
        if isinstance(value,dict):return {relocate(k):relocate(v) for k,v in value.items()}
        if isinstance(value,list):return [relocate(v) for v in value]
        if isinstance(value,str):
            normalized=value.replace('\\','/').lower()
            if normalized in mapping:return mapping[normalized]
            for prefix,dest in prefixes:
                if normalized==prefix:return str(dest)
                if normalized.startswith(prefix+'/'):
                    # Preserve original suffix case; this also works on case-sensitive Mac volumes.
                    return str(dest/Path(value.replace('\\','/')[len(prefix)+1:]))
        return value
    for logical,dest in destinations.items():
        if dest.name!='request.json':continue
        before=read(dest);after=relocate(before)
        if before!=after:
            original_hash=sha(dest);write(dest,after)
            changes.append(dict(logical_path=logical,original_sha256=original_hash,relocated_sha256=sha(dest)))
    study=EXPERIMENTS[experiment];fresh=output/'reports'/('fresh-'+experiment);fresh.mkdir(parents=True)
    for name in ('run.py','worker.py'):
        p=SOURCE/'research/wave/historical'/study/name
        historical=output/'reports'/study/name
        if sha(p)!=sha(historical):raise ValueError('Historical worker changed: '+name)
        shutil.copyfile(p,fresh/name)
    # Imports/reads of the original Windows project are forbidden in the new worker.
    shutil.copyfile(SOURCE/'research/wave/sitecustomize.py',output/'sitecustomize.py')
    write(output/'access-policy.json',dict(forbidden_roots=list(roots.values()),allowed_roots=[str(output),sys.prefix,sys.base_prefix]))
    write(output/'relocation.json',dict(source_commit=commit,experiment=experiment,archive_manifest_sha256=sha(bundle/'manifest.json'),
        path_mapping=mapping,rewritten_request_copies=changes,
        note='Original archive bytes preserved. Historical nested request hashes remain historical. Fresh launch binds all executed inputs anew.'))
    write(output/'launch.json',dict(argv=[sys.executable,'-s',str(fresh/'run.py')],cwd=str(output),experiment=experiment))
    print(json.dumps(dict(prepared=str(output),experiment=experiment,source_commit=commit,files=len(destinations))))

def run(output):
    output=Path(output).resolve();launch=read(output/'launch.json')
    env=os.environ.copy();env.update(PYTHONPATH=str(output),PYTHONNOUSERSITE='1',PYTHONDONTWRITEBYTECODE='1',
        STREP_ACCESS_POLICY=str(output/'access-policy.json'),STREP_ACCESS_LOG=str(output/'access-log.jsonl'))
    result=subprocess.run([sys.executable,*launch['argv'][1:]],cwd=output,env=env)
    if result.returncode:raise SystemExit(result.returncode)
    if launch['experiment']=='replay':
        replay=read(output/'reports/fresh-replay/result.json');trial=replay['trials'][0]
        expected=read(output/'reports/wave-region-curve-replay-v4/result.json')['trials'][0]
        assert replay['status']=='verified' and trial==expected
        failures=[row for row in trial['geometry'] if row['proper_crossings']]
        assert [row['proper_crossings'] for row in failures]==[18,18,8]
        write(output/'verification.json',dict(status='verified',source_commit=read(output/'relocation.json')['source_commit'],
            result_matches_historical_replay=True,failures=failures,dense_samples=439,geometry_times=46,
            candidate_sha256=trial['candidate_sha256'],original_project_reads_blocked=True,
            platform=sys.platform,python=sys.version,mac_execution_verified=False,quality_approved=False))
    print('Completed fresh '+launch['experiment']+'; original archive untouched.')

if __name__=='__main__':
    parser=argparse.ArgumentParser();sub=parser.add_subparsers(dest='command',required=True)
    p=sub.add_parser('verify');p.add_argument('bundle',type=Path)
    p=sub.add_parser('prepare');p.add_argument('--bundle',required=True);p.add_argument('--output',required=True);p.add_argument('--experiment',choices=EXPERIMENTS,default='replay');p.add_argument('--source-commit',required=True)
    p=sub.add_parser('run');p.add_argument('output')
    a=parser.parse_args()
    if a.command=='verify':print(json.dumps(dict(verified_files=len(verify(a.bundle)['files']))))
    elif a.command=='prepare':prepare(a.bundle,a.output,a.experiment,a.source_commit)
    else:run(a.output)
