"""Collect immutable local wave evidence; never upload it or copy a model cache."""
import argparse
from collections import deque
import hashlib
import json
from pathlib import Path
import re
import shutil

STUDIES = ('wave-region-curve-v2', 'wave-region-curve-replay-v4',
           'wave-region-constraints-v1', 'wave-region-constraints-v2')
ABSOLUTE = re.compile(r'^[A-Za-z]:[\\/]')
SHA = re.compile(r'^[a-f0-9]{64}$')
DENIED = re.compile(r'(^|[/\\])(?:\.env(?:\..*)?|token|stored_tokens|.*answer.?key.*|.*condition.?key.*|.*private.?key.*|\.git|\.venv|__pycache__)([/\\]|$)', re.I)

def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda:f.read(1024*1024), b''): h.update(block)
    return h.hexdigest()

def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))

def write(path, value):
    Path(path).write_text(json.dumps(value, indent=2, allow_nan=False)+'\n', encoding='utf-8')

def collect(main, dev, output, extras=()):
    main=Path(main).resolve();dev=Path(dev).resolve();output=Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    queue=deque();seen={};rows=[];missing=[];excluded=[];directories=[];mismatches=[]
    objects=output/'objects';objects.mkdir()
    def enqueue(p, reason, expected=None):
        p=Path(p)
        if DENIED.search(str(p)) or p.suffix.lower() in ('.safetensors','.pt','.pth','.ckpt','.exe','.dll','.pyc') or '.cache' in p.parts:
            excluded.append(dict(path=str(p),reason=reason));return
        if not p.is_relative_to(main):
            excluded.append(dict(path=str(p),reason='outside project: '+reason));return
        if p.is_file():
            queue.append((p,reason,expected))
        elif p.is_dir():directories.append(str(p))
        else:missing.append(dict(path=str(p),reason=reason))
    for study in STUDIES:
        for p in (dev/'reports'/study).rglob('*'):
            if p.is_file():enqueue(p,'complete requested study')
    # These are literal preconditions in the historical curve launcher,
    # not explicit request.json input bindings.
    for study in ('wave-region-curve-v1','wave-region-curve-replay-v3'):
        for p in (dev/'reports'/study/'guard').rglob('*'):
            if p.is_file():enqueue(p,'literal launcher prerequisite')
        enqueue(dev/'reports'/study/'resource-replay.json','prerequisite guard replay')
    for p in extras:enqueue(Path(p),'explicit provenance/input')
    while queue:
        p,reason,expected=queue.popleft();key=str(p).lower()
        if key in seen:
            if expected and expected!=seen[key]:mismatches.append(dict(path=str(p),expected=expected,actual=seen[key]))
            continue
        digest=sha(p)
        seen[key]=digest
        if expected and expected!=digest:mismatches.append(dict(path=str(p),expected=expected,actual=digest))
        relative=('dev/'+p.relative_to(dev).as_posix()) if p.is_relative_to(dev) else 'main/'+p.relative_to(main).as_posix()
        destination=objects/digest
        if not destination.exists():shutil.copyfile(p,destination)
        rows.append(dict(windows_path=str(p),logical_path=relative,sha256=digest,bytes=p.stat().st_size,reason=reason))
        if p.suffix.lower()!='.json':continue
        data=read(p)
        def walk(v):
            if isinstance(v,dict):
                for k,value in v.items():
                    if ABSOLUTE.match(k):enqueue(Path(k),'JSON binding in '+str(p),value if isinstance(value,str) and SHA.fullmatch(value) else None)
                    elif isinstance(value,str) and SHA.fullmatch(value) and '/' in k:
                        local=p.parent/k
                        if local.is_file():enqueue(local,'relative hash binding in '+str(p),value)
                    walk(value)
            elif isinstance(v,list):
                for value in v:walk(value)
            elif isinstance(v,str) and ABSOLUTE.match(v):enqueue(Path(v),'JSON reference in '+str(p))
        walk(data)
    rows.sort(key=lambda r:r['logical_path'])
    launches=[]
    for study in STUDIES:
        base=dev/'reports'/study;request_digest=sha(base/'request.json');args=[request_digest]
        protocol=read(base/'guard/protocol.json')
        assert hashlib.sha256(json.dumps(args,ensure_ascii=False).encode()).hexdigest()==protocol['worker_args_sha256']
        launches.append(dict(study=study,cwd=str(dev),shell_command=f'uv run --offline --no-project --python 3.10 --with-requirements requirements-ci.txt python reports/{study}/run.py',
            worker_argv=['<sys.executable selected by uv>','-u',str(base/'worker.py'),request_digest],
            literal_worker_arguments=args,worker_arguments_hash_verified=True,
            interpreter_executable_path='Not recorded in historical protocol; do not infer a literal executable path.',
            policy=protocol['policy']))
    write(output/'manifest.json',dict(schema='strep-private-wave-v1',files=rows,studies=list(STUDIES),
        windows_roots=dict(dev=str(dev),main=str(main)),missing=missing,excluded=excluded,
        directory_references=sorted(set(directories)),historical_hash_mismatches=mismatches))
    write(output/'launches.json',launches)
    print(json.dumps(dict(files=len(rows),unique_objects=len(list(objects.iterdir())),
        bytes=sum(p.stat().st_size for p in objects.iterdir()),missing=len(missing),excluded=len(excluded),historical_hash_mismatches=len(mismatches))))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--main',required=True);p.add_argument('--dev',required=True);p.add_argument('--output',required=True);p.add_argument('--extra',action='append',default=[])
    a=p.parse_args();collect(a.main,a.dev,a.output,a.extra)
