"""Serialized by run.sh's flock. Only verified workers can request a promotion."""
import json, re, subprocess, sys, time
from pathlib import Path

from paths import DATA as ROOT
LADDER = ('routine', 'complex', 'expert')
OPS = re.compile(r'quota|credits|rate.limit|usage.limit|permission|read.only|index\.lock|sandbox|CI.wait|CI pending|network|timed out|authentication|git (push|commit|add)', re.I)


def save(state, phase, detail='', wake=0):
    state.update(phase=phase, detail=detail[:350], wake=int(wake), updated=int(time.time()))
    raw = json.dumps(state) + '\n'
    tmp = ROOT/'state.tmp'
    tmp.write_text(raw)
    tmp.replace(ROOT/'state.json')
    with (ROOT/'transitions.jsonl').open('a') as history:
        history.write(raw)


def dispatch(s, item, head, base):
    issue = item.get('number', '-')
    if s.get('issue') != issue:
        s.clear()
        s.update(issue=issue, used=[])
    pending = s.get('pending')
    if pending and pending['head'] != head:
        del s['pending']
        pending = None
    role = pending['role'] if pending else base
    if pending and (role not in LADDER[1:] or LADDER.index(role) <= LADDER.index(base)):
        raise ValueError('invalid pending role')
    s.update(head=head, role=role)
    return role


def promote(s, brief, head):
    lines = brief.strip().splitlines()
    if len(lines)!=3 or not all(re.fullmatch(label+r' .{5,500}', line)
            for label,line in zip(('REPRO','TRIED','QUESTION'), lines)) or OPS.search(brief):
        return False
    index = LADDER.index(s['role']) + 1
    if index == len(LADDER) or LADDER[index] in s['used']:
        return False
    s['pending'] = dict(role=LADDER[index], head=head, source=s.get('model'), brief=brief.strip())
    return True


def main(args):
    path = ROOT/'state.json'
    s = json.loads(path.read_text()) if path.exists() else {}
    action, *rest = args
    if action == 'start':
        import routing
        routing.configure()
        log, mode = rest
        item = json.load(sys.stdin)['current'] if mode=='work' else {}
        head = subprocess.check_output(['git','rev-parse','HEAD'], text=True).strip()
        role = dispatch(s, item, head, routing.role_for(mode,item))
        routing.TIERS['expert'] = routing.TIERS['design']
        routing.MODELS['expert'] = routing.MODELS['design']
        pending = s.get('pending')
        reason = 'technical escalation from '+pending['source'] if pending else item.get('reason','scheduled')
        meta = routing.record(Path(log), role, s['issue'], reason)
        s.update(model=meta['requested'], run=meta['run'])
        save(s, 'select' if mode=='select' else 'implement', reason)
        print(s['model'])
        if pending:
            print('Bounded technical escalation. Resolve this blocker. Independent review still required.')
            print(pending['brief'])
    elif action == 'verified':
        if s.get('pending'):
            s['used'].append(s.pop('pending')['role'])
        save(s, 'validate')
    elif action == 'request':
        issue, head, output = rest
        if str(s['issue']) != issue or s['phase']!='validate' or not promote(s, Path(output).read_text().partition('\n')[2], head):
            sys.exit(1)
        s.pop('key',None)
        save(s, 'escalate', 'Next implementation role '+s['pending']['role'])
        print(s['detail'])
    elif action == 'incomplete':
        key = rest[0]
        count = s.get('count',0)+1 if s.get('key')==key else 1
        s.update(key=key,count=count)
        save(s, 'resume', f'Incomplete attempt {count}')
        print(count)
    elif action == 'show':
        if s:
            print(f"#{s.get('issue','-')} · {s['phase']} · {s.get('role','')} {s.get('model','')} · {s['detail']}")
            if s['wake']:
                print('Retry', time.strftime('%F %T', time.localtime(s['wake'])))
    else:
        if action in ('review','design','routine','ci_wait','complete'):
            s.pop('key',None)
        save(s, action, *rest)


if __name__ == '__main__':
    main(sys.argv[1:])
