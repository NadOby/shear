"""Model policy and evidence for the local SHEAR launcher."""
import json, re, subprocess, sys
from pathlib import Path
from datetime import datetime
from itertools import islice
from paths import DATA as ROOT
def policy():
    repo = ROOT.parents[1]
    relative = ".agents/skills/shear-operate/roles.json"
    source = repo / relative
    if source.is_file():
        roles = json.loads(source.read_text())
    else:
        # Active task branches may predate the first tracked policy.
        roles = json.loads(subprocess.check_output(
            ["git", "show", "origin/main:" + relative], cwd=repo, text=True))
    bindings = json.loads((repo / ".shear-dev/models.json").read_text())
    models = {}
    for role in ("routine", "complex", "select", "review", "design", "publish"):
        model = bindings[roles[role]]
        if not isinstance(model, str) or not model.strip():
            raise ValueError(f"Missing model for {role}")
        models[role] = model.strip()
    return roles, models


TIERS, MODELS = {}, {}

def configure():
    roles, models = policy()
    TIERS.update(roles)
    MODELS.update(models)

def role_for(mode,item):
    if mode=='select': return 'select'
    role=item.get('effort','complex')
    if role not in ('routine','complex'): raise ValueError('invalid implementation tier')
    return role

def reported(path):
    if not path.exists(): return None,None
    with path.open(errors='replace') as f:
        header=[]
        for line in islice(f,256):
            if line.strip()=='user': break
            if line.startswith('model: '): header.append(line.split(': ',1)[1].strip())
        f.seek(max(0,path.stat().st_size-2048))
        tail=f.read()
    count=re.search(r'^tokens used\n([0-9,]+)$',tail,re.M)
    return (header[0] if len(header)==1 else None,
            int(count[1].replace(',','')) if count else None)

def record(base,role,issue,reason):
    data={'run':base.name,'issue':issue,'role':role,'requested':MODELS[role],'tier':TIERS[role],
          'reason':reason,'head':subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip()}
    (ROOT/'audit'/base.name).with_suffix('.json').write_text(json.dumps(data)+'\n')
    return data

def verify(base,rc):
    path=ROOT/'audit'/(base.name+'.json')
    data=json.loads(path.read_text())
    actual,tokens=reported(base.with_suffix('.log'))
    result=base.with_suffix('.md')
    data.update(reported=actual,tokens=tokens,exit=rc,output=result.is_file() and bool(result.read_text().strip()))
    tmp=path.with_suffix('.tmp')
    tmp.write_text(json.dumps(data)+'\n')
    tmp.replace(path)
    return actual==data['requested'] and rc==0 and data['output']

def summary(n):
    rows=[]
    for p in sorted((ROOT/'audit').glob('*.json'))[-n:]:
        d=json.loads(p.read_text())
        model,tokens=reported(p.parent.parent/(p.stem+'.log'))
        if model is None: status='UNKNOWN'
        elif model!=d['requested'] or d.get('reported',model)!=model: status='MISMATCH'
        elif 'exit' not in d: status='UNFINISHED'
        elif d['exit'] or not d.get('output'): status='FAILED'
        else: status='MATCH'
        print(f"{d['run']} #{d['issue']} {d['role']} {d['requested']} -> {model or '?'} {status} tokens={tokens or '?'}")
        rows.append(status)
    if not rows: print('No audited launches yet.')
    return not rows or any(s!='MATCH' for s in rows)

def helper(role,issue,prompt):
    if role not in ('review','design','routine'): raise ValueError('unsupported helper')
    base=ROOT/(datetime.now().strftime('%Y%m%d-%H%M%S-%f')+'-'+role)
    meta=record(base,role,int(issue),'fresh read-only helper')
    command=['codex','exec','--ephemeral','--sandbox','read-only','--model',meta['requested'],'-o',str(base.with_suffix('.md')),
             'Read-only '+role+' for SHEAR issue #'+issue+' at '+meta['head']+'. Do not delegate. '+prompt]
    with base.with_suffix('.log').open('w') as log:
        rc=subprocess.run(command,stdout=log,stderr=subprocess.STDOUT,stdin=subprocess.DEVNULL).returncode
    ok=verify(base,rc)
    print('Evidence:',base.name)
    if not ok or rc: sys.exit(rc or 1)
    print(base.with_suffix('.md').read_text())

if __name__=='__main__':
    args=sys.argv[1:]
    if args[0] != 'report': configure()
    if args[0]=='report': sys.exit(summary(int(args[1]) if len(args)>1 else 12))
    elif args[0]=='start':
        item=json.load(sys.stdin).get('current',{}) if args[2]=='work' else {}
        role=role_for(args[2],item)
        print(record(Path(args[1]),role,item.get('number','-'),item.get('reason','selection or legacy scope'))['requested'])
    elif args[0]=='finish': sys.exit(not verify(Path(args[1]),int(args[2])))
    else: helper(*args)
