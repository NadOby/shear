"""Read Claude Code transcripts as launch records. Never writes."""
import json
import os
import re
import time
from datetime import datetime
from pathlib import Path

from paths import ROOT

ROLES = ('select', 'routine', 'complex', 'design', 'review', 'publish')
FRESH = 300  # A main session has no exit record. Treat recent writes as open.
LIVE = 1200  # An agent may wait this long on tests without writing.
SHOWN = 65536
FRESH_INPUT = ('input_tokens', 'cache_creation_input_tokens')
_parsed = {}
_rendered = {}


def project(root=ROOT):
    base = Path(os.environ.get('CLAUDE_CONFIG_DIR') or Path.home()/'.claude')
    return base/'projects'/re.sub(r'[^A-Za-z0-9]', '-', str(root))


def clean(text):
    return ''.join(ch for ch in text if ch.isprintable() or ch == '\n')


def stamp(iso):
    return datetime.fromisoformat(iso).astimezone().strftime('%Y%m%d-%H%M%S')


def name(value):
    """Model ID without a context-window suffix such as [1m]."""
    return clean(value).split('[')[0]


def reply(raw):
    """Validate one line. Return None for anything but an assistant reply."""
    try:
        d = json.loads(raw)
        if d['type'] != 'assistant':
            return None
        m = d['message']
        blocks = [b for b in m['content'] if isinstance(b, dict)]
        usage = {k: v for k, v in (m.get('usage') or {}).items() if type(v) is int}
        # Subagents can end with a tool call that carries the final report.
        reports = [b['input']['message'] for b in blocks
                   if b.get('type') == 'tool_use' and b.get('name') == 'SubagentHandback']
        return dict(
            id=str(m['id']), time=d['timestamp'], clock=stamp(d['timestamp']),
            model=name(m['model']), requested=name(d.get('requestedModel') or m['model']),
            effort=clean(str(d.get('effort') or '')), branch=str(d.get('gitBranch') or ''),
            done=m.get('stop_reason') == 'end_turn' or bool(reports), usage=usage,
            # Quota and API failures are recorded as synthetic replies.
            failed=bool(d.get('isApiErrorMessage')), synthetic=m['model'] == '<synthetic>',
            text=[clean(t) for t in [b.get('text') for b in blocks if b.get('type') == 'text']
                  + reports if isinstance(t, str) and t],
            tools=[brief(b) for b in blocks if b.get('type') == 'tool_use'])
    except (ValueError, KeyError, TypeError, AttributeError, OverflowError, RecursionError):
        return None


def brief(block):
    given = block.get('input')
    given = given if isinstance(given, dict) else {}
    detail = given.get('description') or given.get('file_path') or given.get('command') or ''
    return clean(f"> {block.get('name')}  "+str(detail).split('\n')[0][:200])


def replies(data):
    return [r for raw in data.splitlines() if b'"assistant"' in raw and (r := reply(raw))]


def parse(path):
    """Read complete lines appended since the last call. One entry per message."""
    info = path.stat()
    seen = _parsed.get(path)
    if not seen or info.st_size < seen['offset'] or info.st_ino != seen['inode']:
        seen = _parsed[path] = dict(offset=0, inode=info.st_ino, messages={},
                                    failed=False, first='')
    with path.open('rb') as f:
        f.seek(seen['offset'])
        data = f.read(info.st_size-seen['offset'])
    data = data[:data.rfind(b'\n')+1]
    seen['offset'] += len(data)
    for r in replies(data):
        seen['first'] = seen['first'] or r['time']
        seen['failed'] = r['failed']
        if r['synthetic']:
            continue
        # Blocks of one reply repeat its ID and usage. Keep the last, but any
        # block may have carried the final report.
        old = seen['messages'].get(r['id'], r)
        r.update(time=old['time'], done=r['done'] or old['done'])
        del r['text'], r['tools']
        seen['messages'][r['id']] = r
    return seen


def branch_issue(branch):
    match = re.match(r'(?:task/|gh-)(\d+)', branch)
    return match[1] if match else '-'


def used(m, *keys):
    return sum(m['usage'].get(k, 0) for k in keys)


def row(messages, path, failed, done, **fields):
    odd = next((m for m in messages if m['model'] != m['requested']), None)
    shown = odd or messages[-1]
    return dict(
        run=stamp(messages[0]['time'])+'-'+path.stem[-8:], requested=shown['requested'],
        actual=shown['model'], effort=shown['effort'], head='', log=str(path),
        count=sum(used(m, *FRESH_INPUT, 'output_tokens') for m in messages),
        cached=sum(used(m, 'cache_read_input_tokens') for m in messages),
        context=max(used(m, *FRESH_INPUT, 'cache_read_input_tokens') for m in messages),
        result='Mismatch' if odd else 'Failed' if failed else 'Match' if done else 'Open',
        **fields)


def failed_start(path, seen, **fields):
    """A launch that failed before any model replied."""
    return dict(run=stamp(seen['first'])+'-'+path.stem[-8:], requested='—', actual='—',
                effort='', head='', log=str(path), count=None, cached=None, context=None,
                result='Failed', working=False, **fields)


def main_rows(path):
    """Split a coordinating session by issue branch and model."""
    seen = parse(path)
    groups = {}
    if seen['failed'] and not seen['messages']:
        yield failed_start(path, seen, issue='-', role='main', reason='Coordinating session')
    for m in seen['messages'].values():
        groups.setdefault((branch_issue(m['branch']), m['model']), []).append(m)
    latest = max((ms[-1]['time'] for ms in groups.values()), default='')
    recent = time.time()-path.stat().st_mtime < FRESH
    for (issue, _), messages in groups.items():
        current = messages[-1]['time'] == latest
        yield row(messages, path, current and seen['failed'], not (current and recent),
                  issue=issue, role='main', reason='Coordinating session',
                  working=current and recent and not seen['failed'])


def agent_rows(path):
    seen = parse(path)
    messages = list(seen['messages'].values())
    try:
        meta = json.loads(path.with_suffix('.meta.json').read_text())
        reason = clean(str(meta.get('description') or '')).replace('\n', ' ')
        asked = name(str(meta.get('model') or ''))
    except (OSError, ValueError, AttributeError):
        reason = asked = ''
    named = re.match(r'GH-(\w+)\s+(\w+)', reason)
    fields = dict(reason=reason or 'Subagent',
                  issue=named[1] if named else branch_issue(messages[0]['branch'] if messages else ''),
                  role=named[2] if named and named[2] in ROLES else 'agent')
    if messages:
        done = messages[-1]['done']
        recent = time.time()-path.stat().st_mtime < LIVE
        d = row(messages, path, seen['failed'], done,
                working=recent and not done and not seen['failed'], **fields)
        # Claude Code can substitute a model. Replies then name the substitute
        # as requested, and only the launch metadata keeps the original.
        other = next((m for m in messages if asked not in m['model']), None)
        if asked != 'inherit' and other:
            d.update(requested=asked, actual=other['model'], result='Mismatch')
        yield d
    elif seen['failed']:
        yield failed_start(path, seen, **fields)


def launches(base=None):
    base = base or project()
    rows = []
    for pattern, reader in (('*.jsonl', main_rows), ('*/subagents/**/*.jsonl', agent_rows)):
        for path in base.glob(pattern):
            try:
                rows += reader(path)
            except OSError:
                continue
    return rows


def newest(base=None):
    paths = []
    for path in (base or project()).glob('**/*.jsonl'):
        try:
            paths.append((path.stat().st_mtime, path))
        except OSError:
            continue
    return max(paths, default=(0, None))[1]


def latest_replies(path, size=1 << 20):
    """Replies near the end. Look further back past oversized tool output."""
    try:
        total = path.stat().st_size
        with path.open('rb') as f:
            while True:
                f.seek(max(0, total-size))
                found = replies(f.read(size))
                if found or size >= total:
                    return found
                size *= 4
    except OSError:
        return []


def render(path):
    """Reply text and tool summaries. Omits prompts, thinking and tool output."""
    try:
        info = path.stat()
    except OSError:
        return ''
    key = (path, info.st_size, info.st_mtime_ns)
    if key not in _rendered:
        text = '\n'.join(f"{r['clock'][9:]} {part}"
                         for r in latest_replies(path) for part in r['text']+r['tools'])
        _rendered.clear()
        _rendered[key] = text[-SHOWN:]
    return _rendered[key]


def answer(path):
    """The final report, or the last reply that contains text."""
    return next((r['text'][-1] for r in reversed(latest_replies(path)) if r['text']), '')
