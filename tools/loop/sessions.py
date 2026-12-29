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
_parsed = {}


def project(root=ROOT):
    base = Path(os.environ.get('CLAUDE_CONFIG_DIR') or Path.home()/'.claude')
    return base/'projects'/re.sub(r'[^A-Za-z0-9]', '-', str(root))


def objects(lines):
    for raw in lines:
        try:
            d = json.loads(raw)
        except ValueError:
            continue
        if isinstance(d, dict):
            yield d


def parse(path):
    """Read complete lines appended since the last call. One entry per message."""
    size = path.stat().st_size
    seen = _parsed.get(path)
    if not seen or size < seen['offset']:
        seen = _parsed[path] = {'offset': 0, 'messages': {}, 'failed': False}
    with path.open('rb') as f:
        f.seek(seen['offset'])
        data = f.read(size-seen['offset'])
    data = data[:data.rfind(b'\n')+1]
    seen['offset'] += len(data)
    for d in objects(raw for raw in data.splitlines() if b'"assistant"' in raw):
        m = d.get('message')
        if d.get('type') != 'assistant' or not isinstance(m, dict):
            continue
        # Claude Code records quota and API failures as synthetic replies.
        seen['failed'] = bool(d.get('isApiErrorMessage'))
        if m.get('model') == '<synthetic>' or not m.get('id'):
            continue
        # Content blocks of one reply repeat its ID and usage. Keep the last.
        first = seen['messages'].get(m['id'], d)
        seen['messages'][m['id']] = dict(
            time=first.get('time') or d.get('timestamp', ''), model=m.get('model'),
            requested=d.get('requestedModel') or m.get('model'),
            effort=d.get('effort'), branch=d.get('gitBranch') or '',
            stop=m.get('stop_reason'), usage=m.get('usage') or {})
    return seen


def stamp(iso):
    return datetime.fromisoformat(iso).astimezone().strftime('%Y%m%d-%H%M%S')


def branch_issue(branch):
    match = re.match(r'(?:task/|gh-)(\d+)', branch)
    return match[1] if match else '-'


def row(messages, path, **fields):
    def used(m, *keys):
        return sum(m['usage'].get(k) or 0 for k in keys)
    fresh = ('input_tokens', 'cache_creation_input_tokens')
    last = messages[-1]
    return dict(
        run=stamp(messages[0]['time'])+'-'+path.stem[-8:], requested=last['requested'],
        actual=last['model'], effort=last['effort'], head='', log=str(path),
        count=sum(used(m, *fresh, 'output_tokens') for m in messages),
        cached=sum(used(m, 'cache_read_input_tokens') for m in messages),
        context=max(used(m, *fresh, 'cache_read_input_tokens') for m in messages),
        **fields)


def verdict(d, failed, done):
    if d['actual'] != d['requested']:
        return 'Mismatch'
    return 'Failed' if failed else 'Match' if done else 'Open'


def main_rows(path):
    """Split a coordinating session by issue branch and model."""
    seen = parse(path)
    groups = {}
    for m in seen['messages'].values():
        groups.setdefault((branch_issue(m['branch']), m['model']), []).append(m)
    latest = max((ms[-1]['time'] for ms in groups.values()), default='')
    recent = time.time()-path.stat().st_mtime < FRESH
    for (issue, _), messages in groups.items():
        current = messages[-1]['time'] == latest
        d = row(messages, path, issue=issue, role='main', reason='Coordinating session')
        d['result'] = verdict(d, current and seen['failed'], not (current and recent))
        yield d


def agent_rows(path):
    seen = parse(path)
    messages = list(seen['messages'].values())
    if not messages:
        return
    try:
        meta = json.loads(path.with_suffix('.meta.json').read_text())
        reason = str(meta.get('description') or '')
    except (OSError, ValueError, AttributeError):
        reason = ''
    named = re.match(r'GH-(\w+)\s+(\w+)', reason)
    d = row(messages, path, reason=reason or 'Subagent',
            issue=named[1] if named else branch_issue(messages[0]['branch']),
            role=named[2] if named and named[2] in ROLES else 'agent')
    d['result'] = verdict(d, seen['failed'], messages[-1]['stop'] == 'end_turn')
    yield d


def launches(base=None):
    base = base or project()
    rows = []
    for pattern, reader in (('*.jsonl', main_rows), ('*/subagents/**/*.jsonl', agent_rows)):
        for path in base.glob(pattern):
            try:
                rows += reader(path)
            except (OSError, ValueError, TypeError, AttributeError):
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


def brief(block):
    given = block.get('input') or {}
    detail = given.get('description') or given.get('file_path') or given.get('command') or ''
    return f"> {block.get('name')}  "+str(detail).split('\n')[0][:200]


def render(path, size=1 << 20):
    """Readable replies and tool names. Omits prompts, thinking and tool output."""
    try:
        with path.open('rb') as f:
            f.seek(max(0, path.stat().st_size-size))
            lines = f.read(size).splitlines()
    except OSError:
        return ''
    out = []
    for d in objects(raw for raw in lines if b'"assistant"' in raw):
        m = d.get('message')
        if d.get('type') != 'assistant' or not isinstance(m, dict):
            continue
        for block in m.get('content') or []:
            if not isinstance(block, dict):
                continue
            text = block.get('text') if block.get('type') == 'text' else \
                brief(block) if block.get('type') == 'tool_use' else None
            if text:
                out.append(f"{stamp(d['timestamp'])[9:]} {text}")
    return ''.join(ch for ch in '\n'.join(out) if ch.isprintable() or ch == '\n')


def answer(path):
    """The last reply that contains text."""
    parts = re.split(r'\n(?=\d{6} )', render(path))
    return next((p[7:] for p in reversed(parts) if not p[7:].startswith('> ')), '')
