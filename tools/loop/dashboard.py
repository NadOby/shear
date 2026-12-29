"""Read-only SHEAR console. All data comes from local files and the user service."""
import curses as c
import json
import re
import subprocess
import sys
import time
from pathlib import Path
from textwrap import wrap

import sessions
from paths import DATA as D
TABS = ['Live', 'Models', 'Timeline', 'Help']
HELP = """SHEAR   /   Operator guide

1 Live     Scheduler, process tree, current objective and following log
2 Models   Last 100 launches, newest first. Select a row to inspect evidence.
3 Timeline Scheduler transitions, newest first. Select to read the full reason.
4 or ?     This guide

← → or 1–4   Switch views
Tab          Cycle Claude, worker, test and milestone logs on Live
j k          Scroll the Live sidebar or select a history row
↑ ↓ PgUp PgDn   Scroll log or history
Enter        Open selected run's log or transition details
o            Open selected worker's final answer
/            Filter history by ticket, model, phase or text. Enter applies.
Space        Freeze or resume the displayed log only
End          Follow live output or jump to last history row
Home         Start of buffered log or newest history row
r            Refresh now
Esc          Clear filter, close detail or return to Live
q            Quit

Match means the launch evidence agrees with the request. It says nothing about test or review acceptance. Open means no recorded exit. Claude running refers to Claude Code, not the scheduler. The scheduler state follows it. Token totals exclude missing counts and cached input. Context is the largest single request. Claude rows come from its own transcripts. A main session is split by issue branch and stays Open while recently written. Claude logs show replies and tool summaries, which can include part of a command. Log views show the last 64 KiB. No key changes scheduler state."""
def tail(path, size=65536):
    try:
        with path.open('rb') as f:
            f.seek(max(0,path.stat().st_size-size))
            raw=f.read(size).decode(errors='replace')
        return ''.join(ch for ch in raw if ch.isprintable() or ch=='\n')
    except OSError:
        return ''

def decode(raw):
    try:
        obj=json.loads(raw)
        return obj if isinstance(obj,dict) else {}
    except ValueError:
        return {}

def command(*args):
    try:
        r=subprocess.run(args,capture_output=True,text=True,timeout=1,errors='replace')
        return r.stdout.strip()
    except (OSError,subprocess.TimeoutExpired):
        return ''

def age(seconds):
    n=max(0,int(seconds))
    if n<60: return f'{n}s'
    if n<3600: return f'{n//60}m {n%60:02}s'
    return f'{n//3600}h {n//60%60:02}m'

def clock(t):
    return time.strftime('%H:%M:%S',time.localtime(t))

def launches(limit=100):
    from routing import reported
    rows=[]
    for p in sorted((D/'audit').glob('*.json'),reverse=True)[:limit]:
        d=decode(tail(p))
        if not d or d.get('run')!=p.stem: continue
        try: actual,count=reported(D/(p.stem+'.log'))
        except OSError: actual=count=None
        if not actual: result='Unknown'
        elif actual!=d.get('requested') or d.get('reported',actual)!=actual: result='Mismatch'
        elif 'exit' not in d: result='Open'
        elif d['exit'] or not d.get('output'): result='Failed'
        else: result='Match'
        d.update(result=result,actual=actual or '—',count=int(count) if count else None)
        rows.append(d)
    rows+=sessions.launches()
    return sorted(rows,key=lambda d:d['run'],reverse=True)[:limit]

def short(model):
    return model.removeprefix('claude-')

def model_line(d,w):
    run=d['run']
    date=f'{run[4:6]}/{run[6:8]} {run[9:11]}:{run[11:13]}'
    tokens=f"{d['count']:,}" if d['count'] is not None else '—'
    role=d['role']
    model=short(d['actual'])
    if w<69:
        name=model.split('-')[0 if model!=d['actual'] else -1]
        return f"{date[-5:]} #{d['issue']:<4} {name:7} {d['result']:8} {tokens:>9}"
    line=f"{date}  #{d['issue']:<4}  {role:8}  {model:15} {d['result']:8} {tokens:>10}"
    if w>=88: line+=f"   {short(d['requested']):15}"
    if w>=100: line+=f"{str(d['context']//1000)+'k' if d.get('context') else '—':>7}  {d.get('effort') or ''}"
    return line.rstrip()

def totals(rows):
    known=[d['count'] for d in rows if d['count'] is not None]
    return f'{len(rows)} launches   {sum(known):,} tokens reported by {len(known)}   '+str(sum(d['result'] in ('Mismatch','Failed','Unknown') for d in rows))+' alerts'

def table(w):
    if w<69: return 'TIME  ISSUE MODEL   AUDIT       TOKENS'
    return 'DATE  TIME   ISSUE  ROLE      REPORTED        AUDIT        TOKENS'+('   REQUESTED      ' if w>=88 else '')+('CONTEXT  EFFORT' if w>=100 else '')

def processes(pid):
    children={}
    entries={}
    for raw in command('ps','-eo','pid=,ppid=,etime=,pcpu=,comm=').splitlines():
        fields=raw.split(None,4)
        if len(fields)!=5: continue
        num,parent,elapsed,cpu,name=fields
        children.setdefault(parent,[]).append(num)
        entries[num]=(elapsed,cpu,name)
    def walk(num,depth):
        if num not in entries: return
        elapsed,cpu,name=entries[num]
        yield f"{num:>7} {elapsed:>8} {cpu:>5} "+' '*min(depth,6)+name
        for child in children.get(num,[]): yield from walk(child,depth+1)
    return ['    PID  ELAPSED  CPU% COMMAND',*list(walk(str(pid),0))[:35]]

def snapshot():
    s=decode(tail(D/'state.json'))
    props=command('systemctl','--user','show','shear-development.service','-p','MainPID','-p','ActiveState','-p','Result')
    info=dict(line.split('=',1) for line in props.splitlines() if '=' in line)
    pid=int(info.get('MainPID','0') or 0)
    timer=command('systemctl','--user','show','shear-development.timer','-p','ActiveState','-p','NextElapseUSecMonotonic')
    paused=(D/'paused').exists()
    retry=tail(D/'retry-after').strip()
    wait=int(retry) if retry.isdigit() else 0
    now=time.time()
    active='ActiveState=active' in timer
    state='Running' if pid else 'Failed' if info.get('ActiveState')=='failed' else 'Idle' if info else 'Service unknown'
    if paused: state+=' · paused'
    phase=s.get('phase','waiting').replace('_',' ').title()
    if paused: nxt='Paused · check blocker below'
    elif not info: nxt='User service unavailable'
    elif not active: nxt='Timer inactive or unavailable'
    elif wait>now: nxt=f'Eligible {clock(wait)} · in {age(wait-now)}'
    elif pid: nxt='Next tick after this run finishes'
    else: nxt='Waiting for scheduler timer'
    working=[d for d in sessions.launches() if d['working']]
    title=f"{state}  /  #{s.get('issue','–')}  {phase}"
    if working:
        names=list(dict.fromkeys(f"#{d['issue']} {d['role']}" for d in working))
        title='Claude running  /  '+', '.join(names[:3])+(f' +{len(names)-3}' if len(names)>3 else '')+f"  ·  scheduler {state.lower()} #{s.get('issue','–')} {phase.lower()}"
    elif s.get('updated'): title+='  ·  '+age(now-s['updated'])+' since update'
    side=['NEXT',nxt,'', 'SCHEDULER',s.get('detail','Waiting for first transition')]
    if s.get('pending'): side.append('Queued role · '+s['pending']['role'])
    if working: side+=['','CLAUDE',*(f"#{d['issue']} {d['role']} · {short(d['actual'])} · {d['reason']}" for d in working)]
    if pid:
        side+=['','PROCESSES',*processes(pid)]
    side+=['','WORKER NOTES',*tail(D.parent/'STATUS.md').splitlines()]
    return title,side

def matches_query(d,query):
    return query.lower().lstrip('#') in json.dumps({k:v for k,v in d.items() if k!='log'}).lower()

def newest(pattern):
    try: return max(D.parent.glob(pattern),key=lambda p:p.stat().st_mtime,default=None)
    except OSError: return None

def lines(data,width):
    return [part for line in data for part in (wrap(line[:4096],max(1,width)) or [''])]

def paint(win,y,x,w,text,style=0):
    try: win.addnstr(y,x,text,max(0,w),style)
    except c.error: pass

def monitor(win,tab):
    try: c.curs_set(0)
    except c.error: pass
    win.timeout(500)
    win.keypad(True)
    colors=[0]*5
    if c.has_colors():
        try:
            c.use_default_colors()
            for i,fg in enumerate((c.COLOR_CYAN,c.COLOR_GREEN,c.COLOR_YELLOW,c.COLOR_RED),1):
                c.init_pair(i,fg,-1)
                colors[i]=c.color_pair(i)
        except c.error: pass
    _,accent,good,warn,bad=colors
    bold=c.A_BOLD
    pos=offset=sidepos=source=0
    query=''
    typing=False
    detail=frozen=None
    refresh=0
    rows=[]
    title='Loading'
    while True:
        if time.monotonic()>=refresh:
            anchor=rows[pos] if refresh and tab in (1,2) and pos and pos<len(rows) else None
            title,side=snapshot()
            if tab==1: records=launches()
            elif tab==2: records=[d for raw in reversed(tail(D/'transitions.jsonl',262144).splitlines()) if (d:=decode(raw)) and 'updated' in d]
            else: records=[]
            if tab==0:
                path=[sessions.newest(),newest('loop/2*.log'),newest('gh*/*.log'),D.parent/'ticket-progress.md'][source]
                if path is not None:
                    try: side[0:0]=['LAST WRITE · '+age(time.time()-path.stat().st_mtime)+' ago']
                    except OSError: pass
                latest=launches(1)
                if latest:
                    a=latest[0]
                    side[0:0]=[f"Latest · {a['role']} / {a['actual']} / {a['result']}"]
            if anchor:
                matches=[d for d in records if matches_query(d,query)]
                pos=next((i for i,d in enumerate(matches) if d==anchor or (tab==1 and d['run']==anchor['run'])),pos)
            refresh=time.monotonic()+3
        h,w=win.getmaxyx()
        win.erase()
        rows=[d for d in records if matches_query(d,query)]
        pos=min(pos,max(0,len(rows)-1))
        page=max(1,h-6)
        islog=tab==0 or detail is not None
        footer='← → views   ? help   q quit'
        if w<40 or h<10:
            paint(win,0,0,w,'Need 40 × 10   q quit')
        else:
            x=0
            for i,name in enumerate(TABS):
                label=f' {i+1} {name} '
                paint(win,0,x,w-x,label,bold|(c.A_REVERSE if tab==i else accent))
                x+=len(label)
            if w>x+10: paint(win,0,w-9,9,clock(time.time()),accent)
            paint(win,1,0,w,title,bold|(good if title.startswith('Claude') and 'failed' not in title else bad if 'paused' in title or 'ailed' in title else good if title.startswith('Running') else warn))
            if islog:
                x,y=0,2
                if detail is None:
                    left=min(58,w*2//5) if w>=96 else w
                    bottom=h-1 if w>=96 else min(10,h//2)
                    sidebar=lines(side,left-2)
                    sidepos=min(sidepos,max(0,len(sidebar)-bottom+2))
                    for i,line in enumerate(sidebar[sidepos:sidepos+bottom-2],2):
                        paint(win,i,0,left-1,line,accent|bold if line.isupper() else 0)
                    if w>=96:
                        win.vline(2,left-1,c.ACS_VLINE,h-3)
                        x=left+1
                    else: y=bottom
                target=detail if detail is not None else path
                if frozen is None:
                    label=str(target.name) if isinstance(target,Path) else 'Transition' if target else 'Waiting for log'
                    data=(sessions.render(target) if target.suffix=='.jsonl' else tail(target)) if isinstance(target,Path) else target or ''
                else: label,data=frozen
                width=w-x-1
                page=h-y-2
                buf=lines(data.splitlines(),width)
                offset=min(offset,max(0,len(buf)-page))
                end=len(buf)-offset
                paint(win,y,x,width,((' HOLD ' if frozen else ' LIVE ')+label+f'  ↑{offset}').ljust(width),c.A_REVERSE)
                for i,line in enumerate(buf[max(0,end-page):end],y+1):
                    paint(win,i,x,width,line,bad if re.search(r'^(ERROR|FAIL|Traceback)',line) else good if line.startswith(('PASS','OK')) else 0)
                footer=('Esc back' if detail else 'Tab log   j/k sidebar')+'   ↑↓ scroll   Space hold   End follow   ? help   q quit'
            elif tab==3:
                guide=lines(HELP.splitlines(),w-2)
                pos_help=min(offset,max(0,len(guide)-h+4))
                offset=pos_help
                for i,line in enumerate(guide[pos_help:pos_help+h-4],3): paint(win,i,1,w-2,line)
            else:
                paint(win,2,0,w,('/'+query+'  ' if query else '')+(totals(rows) if tab==1 else f'{len(rows)} transitions · newest first'),accent)
                paint(win,3,0,w,table(w) if tab==1 else 'TIME      ISSUE   STATE       REASON',bold)
                page=max(1,h-9) if h>=15 else h-5
                start=max(0,pos-page+1)
                for j,d in enumerate(rows[start:start+page],start):
                    line=model_line(d,w) if tab==1 else f"{clock(d['updated'])}  #{d.get('issue','-'):<5}  {d['phase']:11} {d.get('detail','')}"
                    style={'Match':good,'Open':warn,'Failed':bad,'Mismatch':bad,'Unknown':warn,'blocked':bad,'backoff':warn}.get(d.get('result',d.get('phase')),0)
                    paint(win,4+j-start,0,w,line.ljust(w),style|(c.A_REVERSE if j==pos else 0))
                if not rows: paint(win,4,0,w,'No matching records')
                elif h>=15:
                    d=rows[pos]
                    caption=f"{d.get('run','—')}  ·  {d.get('head','')[:10]}  ·  "+('requested '+d['requested'] if tab==1 else time.strftime('%F',time.localtime(d['updated'])))
                    paint(win,h-5,0,w,caption,accent)
                    for i,line in enumerate(lines([d.get('reason') or d.get('detail','')],w-1)[:3],h-4): paint(win,i,0,w,line)
                footer='↑↓ select   / filter   Enter inspect   '+('o answer   ' if tab==1 else '')+'Esc back   ? help   q quit'
            paint(win,h-1,0,w-1,('Filter: '+query+'_' if typing else footer).ljust(w),c.A_REVERSE)
        win.refresh()
        k=win.getch()
        if k<0 or k==c.KEY_RESIZE: continue
        if typing:
            if k in (10,13,27): typing=False
            elif k in (127,8,c.KEY_BACKSPACE): query=query[:-1]
            elif 32<=k<127: query+=chr(k)
            pos=0
            continue
        if k==ord('q'): return
        if w<40 or h<10: continue
        if k==27 and detail is not None: detail=frozen=None; offset=0
        elif k==27 and query: query=''; pos=0
        elif k in (c.KEY_RIGHT,c.KEY_LEFT,49,50,51,52,63,27):
            tab=(tab+(1 if k==c.KEY_RIGHT else -1))%4 if k in (c.KEY_RIGHT,c.KEY_LEFT) else 3 if k==63 else 0 if k==27 else k-49
            pos=offset=refresh=0
            detail=frozen=None
            query=''
        elif k==ord('r'): refresh=0
        elif k==9 and tab==0:
            source=(source+1)%4
            frozen=None
            offset=refresh=0
        elif k in (106,107) and tab==0: sidepos=max(0,sidepos+(1 if k==106 else -1))
        elif islog and k in (32,c.KEY_END):
            frozen=None if frozen or k==c.KEY_END else (label,data)
            offset=0
        elif k in (c.KEY_UP,c.KEY_DOWN,106,107,c.KEY_PPAGE,c.KEY_NPAGE,c.KEY_HOME,c.KEY_END):
            delta={c.KEY_UP:-1,107:-1,c.KEY_DOWN:1,106:1,c.KEY_PPAGE:-page,c.KEY_NPAGE:page,c.KEY_HOME:-100000,c.KEY_END:100000}[k]
            if islog: frozen=(label,data); offset=max(0,offset-delta)
            elif tab==3: offset=max(0,offset+delta)
            else: pos=max(0,min(len(rows)-1,pos+delta))
        elif tab in (1,2) and detail is None:
            if k==47: typing=True
            elif rows and k in (10,13,c.KEY_ENTER,111):
                d=rows[pos]
                if tab==2: detail=json.dumps(d,indent=2)
                elif 'log' in d: detail=(sessions.answer(Path(d['log'])) or 'No answer yet') if k==111 else Path(d['log'])
                else: detail=D/(d['run']+('.md' if k==111 else '.log'))
                offset=0
