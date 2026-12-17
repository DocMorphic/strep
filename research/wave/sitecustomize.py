"""Fresh-replay guard: deny network and fallback reads from the old checkout."""
import json
import os
from pathlib import Path
import sys

if os.environ.get('STREP_ACCESS_POLICY'):
    policy=json.loads(Path(os.environ['STREP_ACCESS_POLICY']).read_text())
    normalize=lambda p:os.path.normcase(os.path.abspath(p)).replace('\\','/').lower()
    allowed=[normalize(p) for p in policy['allowed_roots']]
    forbidden=[normalize(p) for p in policy['forbidden_roots']]
    log=open(os.environ['STREP_ACCESS_LOG'],'a',encoding='utf-8')
    def inside(path,root):return path==root or path.startswith(root+'/')
    def hook(event,args):
        if event=='socket.connect':raise RuntimeError('Network access forbidden during isolated wave replay')
        if event!='open' or not isinstance(args[0],(str,bytes,os.PathLike)):return
        path=normalize(os.fsdecode(args[0]))
        denied=any(inside(path,r) for r in forbidden) and not any(inside(path,r) for r in allowed)
        log.write(json.dumps(dict(pid=os.getpid(),path=path,denied=denied))+'\n');log.flush()
        if denied:raise RuntimeError('Original checkout access forbidden: '+path)
    sys.addaudithook(hook)
