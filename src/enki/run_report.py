#!/usr/bin/env python3
"""Local command journal, Codex metadata adapter and offline report CLI."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import html
import json
import math
import os
from pathlib import Path
import re
import stat
import subprocess
import tempfile
import uuid

TOKEN_KEYS = ('input_tokens', 'cached_input_tokens', 'output_tokens',
              'reasoning_output_tokens', 'total_tokens')
STATUSES = ('completed', 'failed', 'paused', 'interrupted')
GIT_OID = re.compile(r'[a-f0-9]{40}(?:[a-f0-9]{24})?')


def application_git(worktree, *args, data=None, stream=None, env=None):
    result = subprocess.run(
        ["git", "-C", str(worktree), *args], input=data, stdin=stream, capture_output=True, env=env, check=False,
    )
    if result.returncode:
        raise ValueError(result.stderr.decode(errors="replace").strip() or f"Git {args[0]} failed.")
    return result.stdout


def application_attributes(root, relative):
    path = root / relative
    parent = root
    for part in Path(relative).parts[:-1]:
        parent /= part
        try:
            mode = parent.lstat().st_mode
        except FileNotFoundError:
            return None
        if stat.S_ISREG(mode):
            return None
        if not stat.S_ISDIR(mode):
            raise ValueError(f"Unsafe project candidate ancestor: {parent}")
    try:
        return path.lstat()
    except FileNotFoundError:
        return None


def application_snapshot(worktree, *, write_objects=False, baseline=None):
    paths = application_git(worktree, "ls-files", "-z", "--cached", "--others", "--exclude-standard")
    staged = application_git(worktree, "ls-files", "-z", "--stage")
    gitlinks = {}
    for entry in staged.split(b"\0"):
        if entry.startswith(b"160000 "):
            header, raw = entry.split(b"\t", 1)
            _, oid, stage = header.split()
            if stage != b"0":
                raise ValueError(f"Unmerged submodule: {os.fsdecode(raw)}")
            gitlinks[raw] = oid.decode()
    records, objects = {}, {}
    for raw_path in set(paths.split(b"\0")) - {b""}:
        relative = os.fsdecode(raw_path)
        path_key = raw_path.hex()
        if Path(relative).parts[0] == ".enki":
            continue
        path = worktree / relative
        attributes = application_attributes(worktree, relative)
        if attributes is None:
            continue
        if stat.S_ISDIR(attributes.st_mode):
            if raw_path in gitlinks:
                # A tracked Git submodule may be present but uninitialized.
                git_dir = path / ".git"
                revision = application_git(path, "rev-parse", "HEAD").decode().strip() if git_dir.exists() else gitlinks[raw_path]
                records[path_key] = ["160000", revision]
            continue
        if stat.S_ISLNK(attributes.st_mode):
            target = os.fsencode(os.readlink(path))
            records[path_key] = ["120000", hashlib.sha256(target).hexdigest()]
            if write_objects and records[path_key] != baseline.get(path_key):
                objects[path_key] = application_git(worktree, "hash-object", "-w", "--stdin", data=target).decode().strip()
        elif stat.S_ISREG(attributes.st_mode):
            mode = "100755" if attributes.st_mode & stat.S_IXUSR else "100644"
            with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
                opened = os.fstat(stream.fileno())
                if (opened.st_dev, opened.st_ino, opened.st_mode) != (
                    attributes.st_dev, attributes.st_ino, attributes.st_mode
                ):
                    raise ValueError(f"Candidate path changed while opening: {relative}")
                records[path_key] = [mode, hashlib.file_digest(stream, "sha256").hexdigest()]
                if write_objects and records[path_key] != baseline.get(path_key):
                    stream.seek(0)
                    # Freeze changed bytes before Git consumes the stream.
                    with tempfile.TemporaryFile() as contents:
                        digest = hashlib.sha256()
                        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                            digest.update(chunk)
                            contents.write(chunk)
                        if digest.hexdigest() != records[path_key][1]:
                            raise ValueError(f"Candidate file changed while reading: {relative}")
                        contents.seek(0)
                        objects[path_key] = application_git(
                            worktree, "hash-object", "-w", "--stdin", stream=contents
                        ).decode().strip()
        else:
            raise ValueError(f"Unsupported candidate path: {relative}")
    return records, objects


def application_candidate_tree(worktree, baseline, base):
    if application_git(worktree, "rev-parse", "HEAD").decode().strip() != base:
        raise ValueError("The worker HEAD changed from its authorized base.")
    files, objects = application_snapshot(worktree, write_objects=True, baseline=baseline)
    delta = [name for name in sorted(files.keys() | baseline.keys()) if files.get(name) != baseline.get(name)]
    if any((files.get(name) or [""])[0] == "160000" or (baseline.get(name) or [""])[0] == "160000"
           for name in delta):
        raise ValueError("The worktree changed a submodule.")
    with tempfile.TemporaryDirectory(prefix="enki-project-index-") as directory:
        env = {**os.environ, "GIT_INDEX_FILE": str(Path(directory) / "index")}
        application_git(worktree, "read-tree", base, env=env)
        if delta:
            # Removals precede additions so file-to-directory changes also replay.
            names = [name for name in delta if name not in files]
            names.extend(name for name in delta if name in files)
            rows = []
            for name in names:
                mode, oid = (files[name][0], objects[name]) if name in files else ("0", "0" * len(base))
                rows.append(f"{mode} {oid}\t".encode() + bytes.fromhex(name) + b"\0")
            application_git(worktree, "update-index", "-z", "--index-info", data=b"".join(rows), env=env)
        tree = application_git(worktree, "write-tree", env=env).decode().strip()
    return tree


def application_attestation(state):
    root = safe_path(state['root'])
    if not (root / '.git').exists():
        return None
    git_dir = Path(application_git(root, 'rev-parse', '--absolute-git-dir').decode().strip()).resolve()
    common = Path(application_git(root, 'rev-parse', '--path-format=absolute', '--git-common-dir').decode().strip()).resolve()
    binding_path = safe_path(common / 'enki-beads-orca.json')
    if not binding_path.is_file():
        return None
    binding_state = read_json(binding_path)
    binding = binding_state.get('binding')
    attempt = binding_state.get('attempt')
    if not isinstance(binding, dict) or not binding.get('coordinator'):
        return None
    if not isinstance(attempt, dict) or not attempt.get('goal'):
        return None
    if attempt.get('worktree_path') != str(root):
        return None
    if state.get('runtime') != binding.get('runtime', 'codex'):
        return None
    if (state.get('command') != 'code' or state.get('status') != 'completed'
            or attempt.get('phase') != 'running'
            or attempt.get('run_id') not in (None, state['run_id'])):
        raise ValueError('The completed report does not match the managed worker attempt')
    primary = root
    if git_dir != common:
        marker = safe_path(git_dir / 'enki-worktree.json')
        if not marker.is_file():
            raise ValueError('The managed worker worktree binding is unavailable')
        identity = read_json(marker)
        if not isinstance(identity, dict) or set(identity) != {'primary'}:
            raise ValueError('The managed worker worktree binding is invalid')
        primary = safe_path(identity['primary'])
        primary_common = Path(application_git(primary, 'rev-parse', '--path-format=absolute', '--git-common-dir').decode().strip()).resolve()
        if primary_common != common or str(primary) != binding.get('root'):
            raise ValueError('The managed worker task store belongs to another repository')
    ident = attempt.get('task_id')
    if not isinstance(ident, str) or not re.fullmatch(r'T-[0-9]{3,}', ident):
        raise ValueError('The managed attempt has no saved task ID')
    task_path = safe_path(primary / 'docs' / 'llm' / 'tasks' / f'{ident}.json')
    task = read_json(task_path)
    history = task.get('history')
    if (task.get('status') not in ('in_progress', 'done') or not isinstance(history, list) or not history
            or history[-1].get('run_id') != state['run_id']
            or (task.get('status') == 'done' and not task.get('verification'))):
        raise ValueError('The completed report does not match the saved task run')
    baseline, base = attempt.get('candidate_baseline'), attempt.get('base_revision')
    if not isinstance(baseline, dict) or not isinstance(base, str) or not GIT_OID.fullmatch(base):
        raise ValueError('The managed attempt has no verified candidate baseline')
    tree = application_candidate_tree(root, baseline, base)
    return {'goal': attempt['goal'], 'task': attempt.get('project_key'),
            'card': attempt.get('issue_id'), 'base': base, 'tree': tree}


def now():
    return datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')


def timestamp(value):
    if not isinstance(value, str) or not value.endswith(('Z', '+00:00')):
        raise ValueError('Expected UTC RFC3339 timestamp')
    parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if parsed.tzinfo is None:
        raise ValueError('Timestamp needs timezone')
    return parsed


def safe_path(value):
    path = Path(os.path.abspath(value))
    for component in (path, *path.parents):
        if component.is_symlink():
            raise ValueError(f'Symlink is not permitted: {component}')
        if component != path and component.exists() and not component.is_dir():
            raise ValueError(f'Unsafe ancestor: {component}')
    return path


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)


def atomic(path, content):
    safe_path(path)
    fd, temporary = tempfile.mkstemp(prefix='.report-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def read_json(path):
    return json.loads(safe_path(path).read_text(encoding='utf-8'))


def text(value):
    if not isinstance(value, str) or not value:
        raise ValueError('Expected a nonempty string')
    return value


class EventIndex:
    def __init__(self):
        self.ids = set()
        self.invocations = {}
        self.completed = set()
        self.active_paths = set()

    def add(self, event, *, receipt=False):
        event = normalize_event(event, self, receipt=receipt)
        if event['event_id'] in self.ids:
            raise ValueError('Duplicate persisted event')
        self.ids.add(event['event_id'])
        kind = event['type']
        if kind == 'invoke':
            self.invocations[event['invocation_id']] = event
            if event.get('agent_path'):
                self.active_paths.add(event['agent_path'])
        elif kind == 'complete':
            ident = event['invocation_id']
            self.completed.add(ident)
            self.active_paths.discard(self.invocations[ident].get('agent_path'))
        return event


def normalize_event(event, existing, *, receipt=True):
    if not isinstance(event, dict):
        raise ValueError('Event must be an object')
    event = dict(event)
    kind = event.get('type')
    fields = {
        'invoke': {'invocation_id', 'role', 'parent_id', 'agent_path', 'thread_id', 'turn_id', 'model', 'effort'},
        'complete': {'invocation_id', 'status', 'findings'},
        'pause': set(), 'resume': {'thread_id', 'turn_id'},
    }
    if kind not in fields or set(event) - fields[kind] - {'event_id', 'type', 'timestamp', 'summary'}:
        raise ValueError('Unknown event type or field')
    text(event.get('event_id'))
    for key, value in event.items():
        if key != 'findings':
            text(value)
    if 'timestamp' not in event:
        if not receipt:
            raise ValueError('Persisted event lacks timestamp')
        event['timestamp'] = now()
    timestamp(event['timestamp'])
    if 'findings' in event and (not isinstance(event['findings'], list) or
                               any(not isinstance(item, str) for item in event['findings'])):
        raise ValueError('Findings must be strings')
    if not isinstance(existing, EventIndex):
        index = EventIndex()
        for prior in existing:
            index.add(prior)
        existing = index
    invocations, completed = existing.invocations, existing.completed
    if kind == 'invoke':
        ident = text(event.get('invocation_id'))
        text(event.get('role'))
        event.setdefault('parent_id', 'coordinator')
        if ident == 'coordinator' or ident in invocations:
            raise ValueError('Duplicate invocation ID')
        if event['parent_id'] != 'coordinator' and event['parent_id'] not in invocations:
            raise ValueError('Unknown parent invocation')
        if event.get('agent_path') in existing.active_paths:
            raise ValueError('Overlapping invocation on agent_path')
    if kind == 'complete':
        if event.get('invocation_id') not in invocations or event['invocation_id'] in completed:
            raise ValueError('Completion without active invocation')
        if event.get('status') not in ('completed', 'failed', 'interrupted'):
            raise ValueError('Invalid completion status')
    return event


def journal(run):
    index = EventIndex()
    with safe_path(run / 'events.jsonl').open(encoding='utf-8', newline='\n') as stream:
        return [index.add(json.loads(line)) for line in stream]


def inventory(sessions):
    sessions = safe_path(sessions)
    if not sessions.exists():
        return []
    paths = []
    for directory, dirs, files in os.walk(sessions, followlinks=False):
        for name in dirs:
            safe_path(Path(directory) / name)
        for name in files:
            if name.endswith('.jsonl'):
                path = safe_path(Path(directory) / name)
                if not path.is_file():
                    raise ValueError('Session source must be a regular file')
                stat = path.stat()
                paths.append({'path': str(path), 'end': stat.st_size, 'identity': f'{stat.st_dev}:{stat.st_ino}'})
    return sorted(paths, key=lambda source: source['path'])


def records(source, diagnostics, *, start=0, checkpoint=None):
    path = safe_path(source['path'])
    with path.open('rb') as stream:
        stat = os.fstat(stream.fileno())
        if f'{stat.st_dev}:{stat.st_ino}' != source['identity'] or not 0 <= start <= source['end'] <= stat.st_size:
            raise ValueError('Session source changed identity or was truncated')
        stream.seek(start)
        offset = start
        while offset < source['end']:
            line = stream.readline(source['end'] - offset)
            end = offset + len(line)
            if not line.endswith(b'\n'):
                diagnostics.append('Truncated source record')
                break
            if checkpoint is not None:
                checkpoint['offset'] = end
            try:
                item = json.loads(line)
                if (not isinstance(item, dict) or not isinstance(item.get('payload'), dict) or
                        not isinstance(item.get('type'), str) or not item['type']):
                    raise ValueError('Malformed metadata')
                if item['type'] == 'event_msg' and item['payload'].get('type') in ('task_started', 'task_complete'):
                    try:
                        timestamp(item.get('timestamp'))
                    except (ValueError, TypeError):
                        diagnostics.append('Malformed native task timestamp')
                        offset = end
                        continue
                yield offset, end, item
            except (ValueError, UnicodeError):
                diagnostics.append('Malformed source record')
            offset = end


def session_metadata(source):
    path = safe_path(source['path'])
    with path.open('rb') as stream:
        remaining = source['end']
        while remaining:
            line = stream.readline(remaining)
            remaining -= len(line)
            if not line.endswith(b'\n'):
                break
            try:
                item = json.loads(line)
            except (ValueError, UnicodeError):
                continue
            if isinstance(item, dict) and item.get('type') == 'session_meta':
                meta = item.get('payload')
                return meta if isinstance(meta, dict) else {}
    return {}


def spawn_metadata(meta):
    source = meta.get('source')
    if not isinstance(source, dict):
        return {}
    subagent = source.get('subagent')
    if not isinstance(subagent, dict):
        return {}
    spawn = subagent.get('thread_spawn')
    return spawn if isinstance(spawn, dict) else {}


def selected_sources(state, sources, invokes=()):
    candidates = [(source, session_metadata(source)) for source in sources]
    selected = [(source, meta) for source, meta in candidates if
                state.get('thread_id') is not None and meta.get('id') == state['thread_id']]
    threads = {meta.get('id') for _, meta in selected}
    while True:
        additions = []
        for source, meta in candidates:
            if meta.get('id') in threads:
                continue
            spawn = spawn_metadata(meta)
            if spawn.get('parent_thread_id') not in threads:
                continue
            if any((event.get('agent_path') is not None or event.get('thread_id') is not None) and
                   (event.get('agent_path') is None or spawn.get('agent_path') == event['agent_path']) and
                   (event.get('thread_id') is None or meta.get('id') == event['thread_id']) for event in invokes):
                additions.append((source, meta))
        if not additions:
            break
        selected.extend(additions)
        threads.update(meta.get('id') for _, meta in additions)
    return selected


def update_native_turn(item, turn, contexts, tasks):
    payload = item['payload']
    if item['type'] == 'turn_context':
        contexts[turn] = {key: payload.get(key) for key in ('model', 'effort', 'root_turn_id')}
    elif item['type'] == 'event_msg' and payload.get('type') == 'task_started':
        tasks[turn] = {'timestamp': item['timestamp'], 'root_turn_id': payload.get('root_turn_id')}
    elif item['type'] == 'event_msg' and payload.get('type') == 'task_complete' and turn in tasks:
        tasks[turn]['duration_ms'] = payload.get('duration_ms')
        tasks[turn]['ended_at'] = item['timestamp']


def baseline(state):
    sources = inventory(state['sessions_dir']) if state['runtime'] == 'codex' else []
    selected = selected_sources(state, sources)
    responses, latest, observations = {}, None, {}
    requested_turn = state.get('turn_id')
    for source, _ in selected:
        seen, contexts, tasks, diagnostics = {}, {}, {}, []
        checkpoint = {'offset': 0}
        for _, _, item in records(source, diagnostics, checkpoint=checkpoint):
            payload = item['payload']
            turn = payload.get('turn_id')
            if not isinstance(turn, str) or not turn or (requested_turn and turn != requested_turn):
                continue
            update_native_turn(item, turn, contexts, tasks)
            if item['type'] == 'token_usage_record' and payload.get('thread_id') == state.get('thread_id'):
                key = (payload.get('thread_id'), turn, payload.get('response_id'))
                if all(isinstance(part, str) and part for part in key):
                    seen.setdefault(turn, set()).add(key)
        latest_source = max(((task['timestamp'], turn) for turn, task in tasks.items()), default=None)
        if latest_source is not None and (latest is None or latest_source > latest):
            latest = latest_source
        for turn, keys in seen.items():
            responses.setdefault(turn, set()).update(keys)
        observations[source['path']] = (checkpoint, contexts, tasks, diagnostics)

    if not requested_turn and latest:
        state['turn_id'] = latest[1]
    turn = state.get('turn_id')
    native = {}
    if turn:
        for path, (checkpoint, contexts, tasks, diagnostics) in observations.items():
            # A partial line may finish later. Resume at the last complete LF to check it once.
            native[path] = {**checkpoint, 'context': contexts.get(turn), 'task': tasks.get(turn),
                            'diagnostics': sorted(set(diagnostics) - {'Truncated source record'})}
    result = {'captured_at': now(), 'sources': [source for source, _ in selected],
              'responses': sorted(responses.get(turn, ())),
              'thread_id': state.get('thread_id'), 'turn_id': turn}
    if native:
        result['native_context'] = native
    return result


def valid_tokens(tokens):
    if not isinstance(tokens, dict):
        raise ValueError('Missing token usage')
    for key in TOKEN_KEYS:
        value = tokens.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
            raise ValueError('Invalid token counter')
    if (tokens['cached_input_tokens'] > tokens['input_tokens'] or
            tokens['reasoning_output_tokens'] > tokens['output_tokens'] or
            tokens['total_tokens'] != tokens['input_tokens'] + tokens['output_tokens']):
        raise ValueError('Invalid token subsets or total')
    return {key: tokens[key] for key in TOKEN_KEYS}


def unavailable(reason):
    return {'tokens': dict.fromkeys(TOKEN_KEYS), 'coverage': {'state': 'unavailable', 'reason': reason}}


def collect(state, events, sealed_at):
    boundary = {'captured_at': sealed_at, 'sources': []}
    sources = inventory(state['sessions_dir']) if state['runtime'] == 'codex' else []
    # Freeze every byte limit before parsing any source or rendering a report.
    base = state['baseline']
    starts = {s['path']: s for s in base['sources']}
    sessions = []
    active_events = events[state['epoch_event_start']:]
    invokes = [e for e in active_events if e['type'] == 'invoke']
    for source, meta in selected_sources(state, sources, invokes):
        previous = starts.get(source['path'])
        if previous and previous['identity'] != source['identity']:
            raise ValueError('Session source replaced since baseline')
        source['start'] = previous['end'] if previous else 0
        if source['start'] > source['end']:
            raise ValueError('Session source was truncated since baseline')
        diagnostics, contexts, tasks, usage = [], {}, {}, {}
        checkpoint = base.get('native_context', {}).get(source['path'])
        start = 0
        if checkpoint:
            turn = base['turn_id']
            start = checkpoint['offset']
            if checkpoint['context'] is not None:
                contexts[turn] = dict(checkpoint['context'])
            if checkpoint['task'] is not None:
                tasks[turn] = dict(checkpoint['task'])
            diagnostics.extend(checkpoint['diagnostics'])
        for offset, _, item in records(source, diagnostics, start=start):
            payload = item['payload']
            turn = payload.get('turn_id')
            if not isinstance(turn, str) or not turn:
                continue
            if checkpoint and turn != base['turn_id']:
                continue
            update_native_turn(item, turn, contexts, tasks)
            if (item['type'] == 'token_usage_record' and offset >= source['start']
                    and payload.get('thread_id') == meta.get('id')):
                usage.setdefault(turn, []).append((payload.get('response_id'), payload.get('usage')))
        spawn = spawn_metadata(meta)
        sessions.append({'thread': meta.get('id'), 'spawn': spawn, 'contexts': contexts,
                         'tasks': tasks, 'usage': usage, 'source': source, 'diagnostics': diagnostics})
    rows = [{'id': 'coordinator', 'parent_id': None, 'role': 'coordinator', 'status': state['status'],
             'model': None, 'effort': None, 'started_at': state['started_at'], 'ended_at': sealed_at, 'duration_ms': max(0, (timestamp(sealed_at) - timestamp(base['captured_at'])).total_seconds()*1000),
             'summary': 'Measured through seal; later reporting and publication excluded', 'findings': []}]
    completed = {e['invocation_id']: e for e in events if e['type'] == 'complete'}
    for event in invokes:
        done = completed.get(event['invocation_id'], {})
        rows.append({'id': event['invocation_id'], 'parent_id': event['parent_id'], 'role': event['role'],
                     'status': done.get('status', 'interrupted' if state['status'] == 'interrupted' else 'running'),
                     'model': event.get('model'), 'effort': event.get('effort'),
                     'started_at': event['timestamp'], 'ended_at': done.get('timestamp', sealed_at),
                     'duration_ms': max(0, (timestamp(done.get('timestamp', sealed_at))-timestamp(event['timestamp'])).total_seconds()*1000),
                     'summary': done.get('summary', event.get('summary', '')), 'findings': done.get('findings', [])})
    selected_threads = {'coordinator': base.get('thread_id')}
    used = set()
    invocations = {event['invocation_id']: event for event in invokes}
    for row in rows:
        event = invocations.get(row['id'])
        candidates = []
        unmatched_diagnostics = []
        for session in sessions:
            if event is not None:
                parent_thread = selected_threads.get(event['parent_id'])
                if (parent_thread is not None and session['spawn'].get('parent_thread_id') == parent_thread and
                        (event.get('agent_path') is None or session['spawn'].get('agent_path') == event['agent_path']) and
                        (event.get('thread_id') is None or session['thread'] == event['thread_id'])):
                    unmatched_diagnostics.extend(session['diagnostics'])
            for turn, task in session['tasks'].items():
                if event is None:
                    match = session['thread'] == base.get('thread_id') and turn == base.get('turn_id')
                else:
                    parent_thread = selected_threads.get(event['parent_id'])
                    lineage = session['spawn'].get('parent_thread_id') == parent_thread and parent_thread is not None
                    context = session['contexts'].get(turn, {})
                    root = task.get('root_turn_id') or context.get('root_turn_id')
                    match = (lineage and root == base.get('turn_id') and
                             (event.get('agent_path') is None or session['spawn'].get('agent_path') == event['agent_path']) and
                             (event.get('thread_id') is None or session['thread'] == event['thread_id']) and
                             (event.get('turn_id') is None or turn == event['turn_id']) and
                             (event.get('agent_path') is not None or event.get('thread_id') is not None))
                    if match:
                        start_time = timestamp(task['timestamp'])
                        done = completed.get(event['invocation_id'], {})
                        match = timestamp(event['timestamp']) <= start_time <= timestamp(done.get('timestamp', sealed_at))
                if match and (session['thread'], turn) not in used:
                    candidates.append((session, turn))
        row.update(unavailable('; '.join(sorted(set(unmatched_diagnostics))) if unmatched_diagnostics else
                               'Native telemetry unavailable or invocation identity ambiguous'))
        if len(candidates) != 1:
            continue
        session, turn = candidates[0]
        selected_threads[row['id']] = session['thread']
        used.add((session['thread'], turn))
        context = session['contexts'].get(turn, {})
        row['model'] = row['model'] or context.get('model')
        row['effort'] = row['effort'] or context.get('effort')
        if row['id'] != 'coordinator':
            row['started_at'] = session['tasks'][turn]['timestamp']
            row['ended_at'] = session['tasks'][turn].get('ended_at', row['ended_at'])
            duration = session['tasks'][turn].get('duration_ms')
            if isinstance(duration, (int, float)) and not isinstance(duration, bool) and math.isfinite(duration) and duration >= 0:
                row['duration_ms'] = duration
        seen, bad, excluded = {}, list(session['diagnostics']), {tuple(item) for item in base['responses']}
        for response, usage in session['usage'].get(turn, ()):
            key = (session['thread'], turn, response)
            try:
                text(response)
                if key in excluded:
                    continue
                counters = valid_tokens(usage)
            except ValueError as error:
                bad.append(str(error))
                continue
            if key in seen and seen[key] != counters:
                bad.append('Conflicting response usage')
                seen[key] = None
            else:
                seen[key] = counters
        values = [v for v in seen.values() if v is not None]
        if values and not bad:
            row['tokens'] = {k: sum(v[k] for v in values) for k in TOKEN_KEYS}
            row['coverage'] = {'state': 'measured', 'reason': 'Deduplicated response usage within sealed source window'}
        elif bad:
            row.update(unavailable('; '.join(sorted(set(bad)))))
        boundary['sources'].append({**session['source'], 'thread_id': session['thread'],
                                    'turn_id': turn, 'status': 'partial' if bad else 'captured', 'diagnostics': bad})
    return rows, boundary


def aggregate(rows):
    measured = [row for row in rows if all(row['tokens'][k] is not None for k in TOKEN_KEYS)]
    state = 'measured' if all(row['coverage']['state'] == 'measured' for row in rows) else ('partial' if measured else 'unavailable')
    return {'tokens': {k: sum(row['tokens'][k] for row in measured) if measured else None for k in TOKEN_KEYS},
            'coverage': {'state': state, 'reason': 'Sum of measured rows; unavailable rows excluded' if state != 'measured' else 'All rows measured'}}


def object_fields(value, required, optional=()):
    if not isinstance(value, dict) or not set(required) <= value.keys() or set(value) - set(required) - set(optional):
        raise ValueError('Invalid persisted object schema')


def nonnegative(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
        raise ValueError('Invalid persisted nonnegative number')


def validate_source(source, sealed=False):
    required = {'path', 'end', 'identity'}
    if sealed:
        required |= {'start', 'thread_id', 'turn_id', 'status', 'diagnostics'}
    object_fields(source, required)
    if not Path(text(source['path'])).is_absolute():
        raise ValueError('Persisted source path must be absolute')
    text(source['identity'])
    if type(source['end']) is not int or source['end'] < 0:
        raise ValueError('Invalid persisted source offset')
    if sealed:
        if type(source['start']) is not int or not 0 <= source['start'] <= source['end']:
            raise ValueError('Invalid persisted source interval')
        text(source['thread_id'])
        text(source['turn_id'])
        if source['status'] not in ('partial', 'captured') or not isinstance(source['diagnostics'], list):
            raise ValueError('Invalid persisted source diagnostics')
        for diagnostic in source['diagnostics']:
            text(diagnostic)


def validate_boundary(boundary, cumulative=False):
    object_fields(boundary, {'captured_at', 'sources'}, {'windows'} if cumulative else ())
    timestamp(boundary['captured_at'])
    if not isinstance(boundary['sources'], list):
        raise ValueError('Invalid persisted source list')
    for source in boundary['sources']:
        validate_source(source, sealed=True)
    if cumulative:
        if not isinstance(boundary.get('windows'), list) or not boundary['windows']:
            raise ValueError('Missing measurement windows')
        for window in boundary['windows']:
            validate_boundary(window)


def validate_snapshot(snapshot, state):
    object_fields(snapshot, {'schema_version', 'run_id', 'epoch', 'command', 'runtime', 'status',
                             'sealed_at', 'events', 'invocations', 'totals', 'source_boundary'},
                   {'application_attestation'})
    if snapshot['command'] != state['command'] or snapshot['runtime'] != state['runtime']:
        raise ValueError('Invalid sealed command identity')
    if (snapshot.get('schema_version') != 1 or snapshot.get('run_id') != state['run_id'] or
            snapshot.get('epoch') != state['epoch'] or snapshot.get('status') not in STATUSES):
        raise ValueError('Invalid sealed snapshot identity')
    timestamp(snapshot['sealed_at'])
    attestation = snapshot.get('application_attestation')
    if attestation is not None:
        object_fields(attestation, {'goal', 'task', 'card', 'base', 'tree'})
        for key in ('goal', 'task', 'card'):
            if not isinstance(attestation[key], str) or not attestation[key]:
                raise ValueError('Invalid sealed application attestation')
        if any(not isinstance(attestation[key], str) or not GIT_OID.fullmatch(attestation[key])
               for key in ('base', 'tree')):
            raise ValueError('Invalid sealed application tree identity')
    validate_boundary(snapshot['source_boundary'], cumulative=True)
    if not isinstance(snapshot['events'], list) or not isinstance(snapshot['invocations'], list):
        raise ValueError('Invalid persisted event or invocation list')
    index = EventIndex()
    for event in snapshot['events']:
        index.add(event)
    invocation_ids = {'coordinator', *index.invocations}
    seen_ids = set()
    for row in snapshot['invocations']:
        object_fields(row, {'id', 'parent_id', 'role', 'status', 'model', 'effort', 'duration_ms',
                            'summary', 'findings', 'tokens', 'coverage', 'started_at', 'ended_at'})
        text(row['id'])
        text(row['role'])
        if timestamp(row['ended_at']) < timestamp(row['started_at']):
            raise ValueError('Invalid sealed invocation time interval')
        if row['id'] not in invocation_ids or row['id'] in seen_ids:
            raise ValueError('Invalid sealed invocation reference')
        seen_ids.add(row['id'])
        if row['id'] == 'coordinator':
            if row['parent_id'] is not None or row['role'] != 'coordinator':
                raise ValueError('Invalid sealed Coordinator identity')
        else:
            invocation = index.invocations[row['id']]
            if any(row[key] != invocation[key] for key in ('parent_id', 'role')):
                raise ValueError('Sealed invocation differs from its invoke event')
        if row['status'] not in (*STATUSES, 'running'):
            raise ValueError('Invalid sealed invocation status')
        for key in ('model', 'effort'):
            if row[key] is not None:
                text(row[key])
        if not isinstance(row['summary'], str) or not isinstance(row['findings'], list) or any(not isinstance(f, str) for f in row['findings']):
            raise ValueError('Invalid sealed safe details')
    if seen_ids != invocation_ids:
        raise ValueError('Missing sealed invocation')
    object_fields(snapshot['totals'], {'tokens', 'coverage'})
    for row in [*snapshot['invocations'], snapshot['totals']]:
        object_fields(row['coverage'], {'state', 'reason'})
        tokens = row['tokens']
        if not isinstance(tokens, dict) or set(tokens) != set(TOKEN_KEYS):
            raise ValueError('Invalid persisted token schema')
        if not all(v is None for v in tokens.values()):
            valid_tokens(tokens)
        if row['coverage']['state'] not in ('measured', 'partial', 'unavailable'):
            raise ValueError('Invalid persisted coverage')
        text(row['coverage']['reason'])
        if 'duration_ms' in row:
            if row['duration_ms'] is not None:
                nonnegative(row['duration_ms'])
    return snapshot


def validate_native_context(base):
    mappings = base['native_context']
    limits = {source['path']: source['end'] for source in base['sources']}
    if not isinstance(mappings, dict) or not mappings.keys() <= limits.keys() or (mappings and not base['turn_id']):
        raise ValueError('Invalid native baseline context')
    for path, context in mappings.items():
        object_fields(context, {'context', 'task', 'offset', 'diagnostics'})
        if type(context['offset']) is not int or not 0 <= context['offset'] <= limits[path]:
            raise ValueError('Invalid native baseline byte offset')
        if not isinstance(context['diagnostics'], list):
            raise ValueError('Invalid native baseline diagnostics')
        for diagnostic in context['diagnostics']:
            text(diagnostic)
        if context['context'] is not None:
            object_fields(context['context'], {'model', 'effort', 'root_turn_id'})
        if context['task'] is not None:
            object_fields(context['task'], {'timestamp', 'root_turn_id'}, {'duration_ms', 'ended_at'})
            timestamp(context['task']['timestamp'])
            if 'ended_at' in context['task']:
                timestamp(context['task']['ended_at'])


def validate_state(state):
    object_fields(state, {'schema_version', 'run_id', 'root', 'command', 'runtime', 'status', 'epoch',
                         'started_at', 'thread_id', 'turn_id', 'sessions_dir', 'epoch_event_start', 'baseline'})
    if (state.get('schema_version') != 1 or state.get('status') not in ('running', *STATUSES) or
            state.get('command') not in ('full', 'plan', 'iac', 'audit', 'sync', 'fix', 'task', 'code', 'review') or
            state.get('runtime') not in ('codex', 'claude', 'opencode') or
            type(state.get('epoch')) is not int or state['epoch'] < 1):
        raise ValueError('Invalid run schema or lifecycle')
    text(state['run_id'])
    timestamp(state['started_at'])
    for key in ('thread_id', 'turn_id'):
        if state[key] is not None:
            text(state[key])
    for key in ('root', 'sessions_dir'):
        if not Path(text(state[key])).is_absolute():
            raise ValueError('Persisted run paths must be absolute')
    if type(state['epoch_event_start']) is not int or state['epoch_event_start'] < 0:
        raise ValueError('Invalid epoch journal offset')
    base = state['baseline']
    object_fields(base, {'captured_at', 'sources', 'responses', 'thread_id', 'turn_id'}, {'native_context'})
    timestamp(base['captured_at'])
    if not isinstance(base['sources'], list) or not isinstance(base['responses'], list):
        raise ValueError('Invalid persisted baseline')
    for source in base['sources']:
        validate_source(source)
    if 'native_context' in base:
        validate_native_context(base)
    for identity in base['responses']:
        if not isinstance(identity, list) or len(identity) != 3 or any(v is not None and not isinstance(v, str) for v in identity):
            raise ValueError('Invalid baseline response identity')
    for key in ('thread_id', 'turn_id'):
        if base[key] != state[key]:
            raise ValueError('Baseline identity differs from active run')
    return state


def load(run):
    return validate_state(read_json(run / 'run.json'))


def exclusive_json(path, value):
    safe_path(path)
    fd, temporary = tempfile.mkstemp(prefix='.report-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            stream.write(encode(value)+'\n')
            stream.flush()
            os.fsync(stream.fileno())
        os.link(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def resume_state(state, entry, event_index):
    resumed = {**state, 'epoch': state['epoch'] + 1, 'status': 'running',
               'epoch_event_start': event_index,
               'thread_id': entry.get('thread_id') or os.environ.get('CODEX_THREAD_ID') or state.get('thread_id'),
               'turn_id': entry.get('turn_id')}
    resumed['baseline'] = baseline(resumed)
    return resumed


def prepared_resume(run, state, entry, event_index, create=False):
    path = safe_path(run/f"resume-{state['epoch']+1:04d}.json")
    if not path.exists():
        if not create:
            raise ValueError('Resume recovery baseline is missing; original journal preserved')
        resumed = resume_state(state, entry, event_index)
        exclusive_json(path, {'schema_version': 1, 'event': entry, 'state': resumed})
    prepared = read_json(path)
    object_fields(prepared, {'schema_version', 'event', 'state'})
    resumed = validate_state(prepared['state'])
    if (prepared['schema_version'] != 1 or prepared['event'] != entry or resumed['run_id'] != state['run_id'] or
            resumed['epoch'] != state['epoch']+1 or resumed['status'] != 'running' or
            resumed['epoch_event_start'] != event_index):
        raise ValueError('Resume recovery identity does not match journal')
    return resumed


def reconcile(run, state, events):
    snapshot_path = safe_path(run/f"epoch-{state['epoch']:04d}.json")
    if state['status'] == 'running' and snapshot_path.exists():
        snapshot = validate_snapshot(read_json(snapshot_path), state)
        if snapshot['events'] != events:
            raise ValueError('Committed snapshot differs from journal')
        state = {**state, 'status': snapshot['status']}
        atomic(run/'run.json', encode(state)+'\n')
    if state['status'] == 'paused':
        sealed = validate_snapshot(read_json(snapshot_path), state)
        count = len(sealed['events'])
        if events[:count] != sealed['events']:
            raise ValueError('Paused snapshot differs from journal')
        if len(events) > count:
            entry = events[count]
            if entry['type'] != 'resume':
                raise ValueError('Paused journal has no resume transition')
            state = prepared_resume(run, state, entry, count)
            atomic(run/'run.json', encode(state)+'\n')
    return state


# Public Standard rates per million tokens: uncached input, cached input, output.
REPORT_RATES = {
    'gpt-6.3-astra': {'codex_standard_credits': [200, 10, 1000], 'api_standard_short_usd': [8, .4, 40]},
    'gpt-6.2-astra': {'codex_standard_credits': [200, 10, 1000], 'api_standard_short_usd': [8, .4, 40]},
    'gpt-6.2-sol': {'codex_standard_credits': [50, 2.5, 250], 'api_standard_short_usd': [2, .1, 10]},
    'gpt-6.1-terra': {'codex_standard_credits': [25, 1.25, 125], 'api_standard_short_usd': [1, .05, 5]},
    'gpt-6-luna': {'codex_standard_credits': [2.5, .25, 12.5], 'api_standard_short_usd': [.1, .01, .5]},
}
REPORT_ASSUMPTIONS = [
    'Codex credits · Standard: сравнение по публичным ставкам, не фактическое списание и не доля лимита подписки.',
    'API · Standard speed / Short context: сценарий сравнения, не фактический счёт.',
    'Скорость, длинный контекст, cache-write и регион не собраны; фактические условия могут отличаться.',
    'Кэш — часть входа; reasoning — часть выхода. Они не прибавляются повторно.',
    'Частичное покрытие показывает только известную подытоговую сумму; отсутствующие данные не равны нулю.',
]


def report_duration(value):
    if value is None:
        return 'Нет данных'
    seconds = round(value / 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f'{hours} ч {minutes} мин {seconds} с'
    return f'{minutes} мин {seconds} с' if minutes else f'{seconds} с'


def report_tokens(tokens, coverage):
    incoming, cached = tokens.get('input_tokens'), tokens.get('cached_input_tokens')
    return {'input_no_cache': incoming - cached if incoming is not None and cached is not None else None,
            'cached_input': cached, 'output': tokens.get('output_tokens'),
            'reasoning_output': tokens.get('reasoning_output_tokens'), 'coverage': coverage['state']}


def report_estimates(tokens, model, runtime):
    estimates = {}
    for basis in ('codex_standard_credits', 'api_standard_short_usd'):
        rates = REPORT_RATES.get(model, {}).get(basis)
        counts = [tokens[k] for k in ('input_no_cache', 'cached_input', 'output')]
        reason = None
        if basis == 'codex_standard_credits' and runtime != 'codex':
            reason = 'Codex credits доступны только для runtime codex.'
        elif rates is None:
            reason = 'Для точного имени модели нет проверенной ставки.'
        elif tokens['coverage'] == 'unavailable' or any(v is None for v in counts):
            reason = 'Недостаточно данных об использовании токенов.'
        components = ({key: None for key in ('input_no_cache', 'cached_input', 'output')} if reason else
                      {key: n * rate / 1000000 for key, n, rate in zip(
                          ('input_no_cache', 'cached_input', 'output'), counts, rates)})
        estimates[basis] = ({'value': None, 'coverage': 'unavailable', 'reason': reason,
                             'components': components} if reason else
                            {'value': sum(components.values()), 'coverage': tokens['coverage'],
                             'reason': 'Оценка по публичной ставке; покрытие токенов: ' + tokens['coverage'],
                             'components': components})
    return estimates


def report_union(intervals):
    total, last = 0, float('-inf')
    for begin, end in sorted(intervals):
        total += max(0, end - max(begin, last))
        last = max(last, end)
    return total


def report_view(snapshot):
    rows = snapshot['invocations']
    root = next(r for r in rows if r['id'] == 'coordinator')
    begin, end = timestamp(root['started_at']).timestamp() * 1000, timestamp(root['ended_at']).timestamp() * 1000
    elapsed = max(0, end - begin)
    children, invocations = [], []
    for row in rows:
        start = timestamp(row['started_at']).timestamp() * 1000
        stop = timestamp(row['ended_at']).timestamp() * 1000
        clipped_start, clipped_end = max(begin, start), min(end, stop)
        if row['id'] != 'coordinator' and clipped_end > clipped_start:
            children.append((clipped_start, clipped_end))
        tokens = report_tokens(row['tokens'], row['coverage'])
        invocations.append({**row, 'tokens': tokens,
                            'timing': {'wall_ms': max(0, stop - start), 'native_duration_ms': row['duration_ms'],
                                       'offset_ms': max(0, min(elapsed, start - begin)),
                                       'clipped_ms': max(0, clipped_end - clipped_start)},
                            'estimates': report_estimates(tokens, row['model'], snapshot['runtime'])})
    pauses, paused_at = [], None
    for event in snapshot['events']:
        point = timestamp(event['timestamp']).timestamp() * 1000
        if event['type'] == 'pause' and paused_at is None:
            paused_at = point
        elif event['type'] == 'resume' and paused_at is not None:
            pauses.append((max(begin, paused_at), min(end, point)))
            paused_at = None
    if paused_at is not None:
        pauses.append((max(begin, paused_at), end))
    pause = report_union([(a, b) for a, b in pauses if b > a])
    union = report_union(children)
    timing = {'elapsed_ms': elapsed, 'active_ms': root['duration_ms'], 'pause_ms': pause,
              'child_union_ms': union, 'outside_child_ms': max(0, elapsed - union),
              'elapsed_label': report_duration(elapsed), 'active_label': report_duration(root['duration_ms']),
              'pause_label': report_duration(pause)}
    estimates = {}
    for basis in ('codex_standard_credits', 'api_standard_short_usd'):
        known = [r['estimates'][basis] for r in invocations if r['estimates'][basis]['value'] is not None]
        complete = len(known) == len(invocations) and all(r['coverage'] == 'measured' for r in known)
        estimates[basis] = {'value': sum(r['value'] for r in known) if known else None,
                            'coverage': 'measured' if complete else 'partial' if known else 'unavailable',
                            'reason': f'Известные ставки и токены: {len(known)}/{len(invocations)} вызовов. ' +
                                      ('Полное покрытие.' if complete else 'Известный подытог; пробелы не считаются нулём.'),
                            'known_rows': len(known), 'total_rows': len(invocations)}
    return {'schema_version': 1, 'timing': timing,
            'tokens': report_tokens(snapshot['totals']['tokens'], snapshot['totals']['coverage']),
            'estimates': estimates, 'invocations': invocations,
            'pricing': {'verified_at': '2026-12-22', 'sources': ['https://learn.chatgpt.com/docs/pricing',
                         'https://developers.openai.com/api/docs/pricing'],
                        'assumptions': REPORT_ASSUMPTIONS, 'rates_per_million': REPORT_RATES}}


REPORT_STYLE = """
.enki-report {
  color-scheme: light dark;
  --er-bg: #f6f7f9; --er-panel: #fff; --er-text: #202a3a; --er-muted: #59687b;
  --er-line: #dde3eb; --er-accent: #315eea; --er-soft: #edf2ff;
  --er-cache: #aabbd0; --er-ok: #187558;
  font: 400 14px/1.5 -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
  color: var(--er-text); background: var(--er-bg); border-radius: 14px;
  padding: clamp(15px, 3vw, 30px); max-width: 1200px; margin: auto; overflow-wrap: anywhere;
}
@media (prefers-color-scheme: dark) {
  .enki-report {
    --er-bg: #12161c; --er-panel: #1b2029; --er-text: #e4eaf2; --er-muted: #a5b2c3;
    --er-line: #343e4d; --er-accent: #8aa8ff; --er-soft: #283651;
    --er-cache: #61768f; --er-ok: #6ed3ab;
  }
}
.enki-report * { box-sizing: border-box; }
.enki-report h1 { font-size: 28px; line-height: 1.2; font-weight: 500; margin: 0 0 10px; letter-spacing: -.7px; }
.enki-report h2 { font-size: 16px; font-weight: 500; margin: 0; }
.enki-report p { margin: 0; }
.enki-report .er-muted, .enki-report .er-notice { color: var(--er-muted); }
.enki-report .er-small, .enki-report .er-notice { font-size: 12px; }
.enki-report .er-chrome { display: flex; gap: 12px; color: var(--er-muted); margin-bottom: 28px; flex-wrap: wrap; }
.enki-report .er-logo { color: var(--er-text); letter-spacing: 3px; }
.enki-report .er-head { display: flex; justify-content: space-between; gap: 16px; align-items: start; margin-bottom: 24px; }
.enki-report .er-status { font-size: 12px; padding: 5px 10px; border: 1px solid var(--er-line); border-radius: 20px; background: var(--er-panel); }
.enki-report .er-kpis { display: grid; grid-template-columns: 1.2fr 1fr 1fr; gap: 1px; background: var(--er-line); border: 1px solid var(--er-line); border-radius: 12px; overflow: hidden; margin-bottom: 24px; }
.enki-report .er-kpi { background: var(--er-panel); padding: 20px; }
.enki-report .er-value { font-size: 29px; font-weight: 500; letter-spacing: -.8px; margin: 7px 0 4px; font-variant-numeric: tabular-nums; }
.enki-report .er-section { background: var(--er-panel); border: 1px solid var(--er-line); border-radius: 12px; padding: 20px; margin: 18px 0; }
.enki-report .er-sectionhead { display: flex; justify-content: space-between; gap: 14px; align-items: center; margin-bottom: 18px; flex-wrap: wrap; }
.enki-report .er-axis { display: flex; justify-content: space-between; color: var(--er-muted); font-size: 12px; margin-left: 150px; margin-bottom: 7px; }
.enki-report .er-lane { display: grid; grid-template-columns: 140px 1fr; gap: 10px; align-items: center; margin: 7px 0; }
.enki-report .er-lanelabel { font-size: 12px; }
.enki-report .er-track { height: 24px; position: relative; background: var(--er-bg); border-radius: 4px; overflow: hidden; }
.enki-report .er-block { position: absolute; height: 100%; background: var(--er-accent); border-radius: 3px; min-width: 2px; border: 0; padding: 0; }
.enki-report .er-parent { background: var(--er-cache); }
.enki-report .er-notice { margin-top: 14px; }
.enki-report .er-split { display: grid; grid-template-columns: 1fr 1fr; gap: 32px; }
.enki-report .er-compare { display: grid; grid-template-columns: 120px 1fr 54px; gap: 10px; align-items: center; margin-top: 16px; font-size: 12px; }
.enki-report .er-meter { background: var(--er-bg); height: 8px; border-radius: 8px; overflow: hidden; }
.enki-report .er-meter span { display: block; height: 100%; background: var(--er-accent); }
.enki-report .er-insight { border-left: 3px solid var(--er-accent); padding-left: 13px; margin-top: 16px; color: var(--er-muted); font-size: 12px; }
.enki-report .er-tablewrap { overflow-x: auto; }
.enki-report table { border-collapse: collapse; width: 100%; min-width: 760px; font-size: 12px; text-align: left; }
.enki-report td, .enki-report th { border-bottom: 1px solid var(--er-line); padding: 12px 10px; vertical-align: top; }
.enki-report th { color: var(--er-muted); font-weight: 400; }
.enki-report button, .enki-report input { font: inherit; color: var(--er-text); }
.enki-report button { cursor: pointer; }
.enki-report button:focus-visible, .enki-report input:focus-visible, .enki-report summary:focus-visible { outline: 2px solid var(--er-accent); outline-offset: 3px; }
.enki-report .er-link, .enki-report th button { background: none; border: 0; padding: 0; text-align: left; }
.enki-report .er-link { color: var(--er-accent); }
.enki-report .er-tabs { display: flex; gap: 4px; flex-wrap: wrap; }
.enki-report .er-tabs button { border: 1px solid var(--er-line); border-radius: 6px; padding: 6px 10px; background: var(--er-panel); }
.enki-report .er-tabs button[aria-pressed="true"] { background: var(--er-soft); color: var(--er-accent); }
.enki-report .er-filter { display: flex; gap: 10px; align-items: center; font-size: 12px; color: var(--er-muted); margin-bottom: 12px; flex-wrap: wrap; }
.enki-report input { padding: 8px 10px; border: 1px solid var(--er-line); border-radius: 6px; background: var(--er-bg); min-width: 0; max-width: 100%; }
.enki-report .er-detail { margin-top: 18px; padding: 18px; border: 1px solid var(--er-line); border-radius: 8px; background: var(--er-bg); }
.enki-report .er-detailgrid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 18px; margin: 14px 0; }
.enki-report .er-detailgrid strong { display: block; font-weight: 500; margin-top: 4px; }
.enki-report .er-pill { display: inline-block; padding: 2px 6px; border-radius: 4px; background: var(--er-soft); color: var(--er-accent); font-size: 11px; margin-left: 7px; }
.enki-report .er-selected { background: var(--er-soft); }
.enki-report details { font-size: 12px; color: var(--er-muted); }
.enki-report summary { cursor: pointer; padding: 8px 0; }
.enki-report .er-rates p, .enki-report .er-rates ul { margin: 10px 0; }
.enki-report a { color: var(--er-accent); }
.enki-report pre { white-space: pre-wrap; overflow-wrap: anywhere; }
.enki-report .er-foot { display: flex; justify-content: space-between; gap: 15px; flex-wrap: wrap; color: var(--er-muted); font-size: 11px; margin-top: 22px; }
.enki-report [hidden] { display: none !important; }
@media (max-width: 680px) {
  .enki-report h1 { font-size: 24px; }
  .enki-report .er-head { flex-wrap: wrap; }
  .enki-report .er-kpis, .enki-report .er-split { grid-template-columns: 1fr; }
  .enki-report .er-kpi { padding: 14px 18px; }
  .enki-report .er-value { font-size: 25px; }
  .enki-report .er-axis { margin-left: 105px; }
  .enki-report .er-lane { grid-template-columns: 95px 1fr; }
  .enki-report .er-section { padding: 15px; }
  .enki-report .er-detailgrid { grid-template-columns: 1fr; gap: 10px; }
  .enki-report .er-compare { grid-template-columns: 100px 1fr 48px; gap: 6px; }
}
@media (pointer: coarse) {
  .enki-report button, .enki-report summary { min-height: 44px; }
  .enki-report .er-track { height: 44px; }
}
"""


REPORT_SCRIPT = """
(() => {
  const root = document.getElementById('REPORT_ID');
  const view = JSON.parse(root.querySelector('.report-view-data').textContent);
  const rows = view.invocations;
  const known = {measured: 'Измерено', partial: 'Частично', unavailable: 'Нет данных'};
  const statuses = {completed: 'Завершён', failed: 'Ошибка', paused: 'Приостановлен', interrupted: 'Прерван'};
  const show = value => value == null ? 'Нет данных' : String(value);
  const number = value => value == null ? 'Нет данных' : new Intl.NumberFormat('ru-RU', {maximumFractionDigits: 8}).format(value);
  const compact = value => value == null ? 'Нет данных' : new Intl.NumberFormat('ru-RU', {notation: 'compact', maximumFractionDigits: 1}).format(value);
  const priceNumber = value => value == null ? 'Нет данных' : value !== 0 && Math.abs(value) < 0.001 ? '<0,001' : new Intl.NumberFormat('ru-RU', {maximumFractionDigits: 3}).format(value);
  const duration = value => {
    if (value == null) return 'Нет данных';
    const seconds = Math.round(value / 1000);
    return seconds >= 60 ? Math.floor(seconds / 60) + ' мин ' + seconds % 60 + ' с' : seconds + ' с';
  };
  const add = (tag, parent, text, className) => {
    const node = document.createElement(tag);
    if (text != null) node.textContent = text;
    if (className) node.className = className;
    parent.appendChild(node);
    return node;
  };
  let basis = 'codex_standard_credits', selected = 'coordinator', sort = 'order', direction = 1;
  const scenario = () => basis === 'codex_standard_credits' ? 'Codex credits · Standard, оценка' : 'API · Standard speed / Short context, сценарий';
  const price = (estimate, concise = true) => (concise ? priceNumber(estimate.value) : number(estimate.value)) + (estimate.value == null ? '' : basis === 'codex_standard_credits' ? ' credits' : ' USD') + (estimate.coverage === 'partial' ? ' · известный подытог' : '');
  function detail(row) {
    const panel = root.querySelector('.er-detail');
    panel.replaceChildren();
    const heading = add('h2', panel, row.id);
    add('span', heading, known[row.tokens.coverage] || row.tokens.coverage, 'er-pill');
    add('p', panel, show(row.model) + ' · effort ' + show(row.effort) + ' · ' + (statuses[row.status] || row.status), 'er-small er-muted');
    const grid = add('div', panel, null, 'er-detailgrid');
    for (const [label, value] of [
      ['Вход без кэша / из кэша', number(row.tokens.input_no_cache) + ' / ' + number(row.tokens.cached_input)],
      ['Выход / в т. ч. reasoning', number(row.tokens.output) + ' / ' + number(row.tokens.reasoning_output)],
      ['Интервал / счётчик runtime', duration(row.timing.wall_ms) + ' / ' + duration(row.timing.native_duration_ms)]
    ]) {
      const cell = add('div', grid);
      add('span', cell, label, 'er-small er-muted');
      add('strong', cell, value);
    }
    add('p', panel, 'Родитель: ' + show(row.parent_id) + ' · ' + row.started_at + ' → ' + row.ended_at, 'er-small er-muted');
    add('p', panel, row.id === 'coordinator' ? 'Интервал координатора включает ожидание и дочерние вызовы; счётчик runtime суммирует активные окна.' : 'Интервал по отметкам начала и конца; счётчик runtime сохранён отдельно.', 'er-notice');
    add('p', panel, scenario() + ': ' + price(row.estimates[basis], false), 'er-notice');
    const components = row.estimates[basis].components;
    if (components) add('p', panel, 'Оценка по компонентам (' + (basis === 'codex_standard_credits' ? 'credits' : 'USD') + '): без кэша ' + number(components.input_no_cache) + ' · кэш ' + number(components.cached_input) + ' · выход ' + number(components.output), 'er-small er-muted');
    add('p', panel, row.estimates[basis].reason + ' ' + row.coverage.reason, 'er-small er-muted');
    add('p', panel, row.summary, 'er-notice');
    if (row.findings.length) {
      const list = add('ul', panel);
      row.findings.forEach(finding => add('li', list, finding));
    }
  }
  function draw() {
    root.querySelector('.er-estimate-value').textContent = price(view.estimates[basis]);
    root.querySelector('.er-estimate-label').textContent = scenario();
    root.querySelector('.er-estimate-coverage').textContent = view.estimates[basis].reason;
    root.querySelector('.er-price-heading').textContent = (basis === 'codex_standard_credits' ? 'Credits²' : 'API USD²') + ' ↕';
    root.querySelectorAll('[data-basis]').forEach(button => button.setAttribute('aria-pressed', String(button.dataset.basis === basis)));
    const filter = root.querySelector('.filter').value.toLowerCase();
    const filtered = rows.filter(row => (JSON.stringify(row) + ' ' + (statuses[row.status] || row.status) + ' ' + (known[row.coverage.state] || row.coverage.state)).toLowerCase().includes(filter)).slice();
    const value = row => sort === 'input_no_cache' ? row.tokens.input_no_cache : sort === 'wall_ms' ? row.timing.wall_ms : sort === 'estimate' ? row.estimates[basis].value : row[sort];
    if (sort !== 'order') filtered.sort((a, b) => {
      const x = value(a), y = value(b);
      if (x == null || y == null) return x == null ? y == null ? 0 : 1 : -1;
      return direction * (typeof x === 'number' && typeof y === 'number' ? x - y : String(x).localeCompare(String(y)));
    });
    const body = root.querySelector('.er-agents');
    body.replaceChildren();
    filtered.forEach(row => {
      const tr = add('tr', body, null, row.id === selected ? 'er-selected' : '');
      const cell = add('td', tr);
      const button = add('button', cell, (row.parent_id ? '↳ ' : '') + row.id, 'er-link');
      button.type = 'button';
      button.setAttribute('aria-expanded', String(row.id === selected));
      button.setAttribute('aria-controls', root.id + '-detail');
      button.addEventListener('click', () => { selected = row.id; draw(); });
      add('div', cell, row.role + ' · ' + show(row.model) + ' · ' + show(row.effort), 'er-small er-muted');
      add('div', cell, statuses[row.status] || row.status, 'er-small er-muted');
      add('td', tr, duration(row.timing.wall_ms));
      for (const key of ['input_no_cache', 'cached_input', 'output']) add('td', tr, compact(row.tokens[key]));
      const estimate = add('td', tr, price(row.estimates[basis]));
      add('div', estimate, known[row.estimates[basis].coverage] || row.estimates[basis].coverage, 'er-small er-muted');
    });
    if (!filtered.length) add('td', add('tr', body), 'Нет вызовов по этому фильтру.').colSpan = 6;
    root.querySelector('.er-filter-count').textContent = filtered.length + '/' + rows.length;
    detail(rows.find(row => row.id === selected) || rows[0]);
    const coordinator = rows.find(row => row.id === 'coordinator');
    const total = view.estimates[basis], own = coordinator.estimates[basis];
    const ratio = total.coverage === 'measured' && own.coverage === 'measured' && total.value > 0 ? own.value / total.value : null;
    root.querySelector('.er-price-share').textContent = ratio == null ? '—' : number(Math.round(ratio * 100)) + '%';
    root.querySelector('.er-price-meter').style.width = ratio == null ? '0%' : Math.min(100, Math.max(0, ratio * 100)) + '%';
    root.querySelector('.er-price-share-label').textContent = scenario();
  }
  root.querySelector('.filter').addEventListener('input', draw);
  root.querySelectorAll('[data-key]').forEach(button => button.addEventListener('click', () => {
    direction = sort === button.dataset.key ? -direction : 1;
    sort = button.dataset.key;
    root.querySelectorAll('[data-key]').forEach(other => other.parentElement.setAttribute('aria-sort', other === button ? direction === 1 ? 'ascending' : 'descending' : 'none'));
    draw();
  }));
  root.querySelectorAll('[data-basis]').forEach(button => button.addEventListener('click', () => { basis = button.dataset.basis; draw(); }));
  root.querySelectorAll('[data-agent-index]').forEach(button => button.addEventListener('click', () => {
    selected = rows[Number(button.dataset.agentIndex)].id;
    draw();
    root.querySelector('.er-detail').scrollIntoView({block: 'nearest'});
  }));
  draw();
})();
"""


def report_number(value):
    if value is None:
        return 'Нет данных'
    return f'{value:,.8f}'.rstrip('0').rstrip('.').replace(',', ' ').replace('.', ',')


def report_compact_number(value):
    if value is None:
        return 'Нет данных'
    if abs(value) >= 1000000:
        return report_number(value / 1000000) + ' млн'
    if abs(value) >= 1000:
        return report_number(value / 1000) + ' тыс.'
    return report_number(value)


def report_price(value):
    if value is None:
        return 'Нет данных'
    if value != 0 and abs(value) < 0.001:
        return '<0,001'
    return f'{value:,.3f}'.rstrip('0').rstrip('.').replace(',', ' ').replace('.', ',')


def report_json(value):
    return encode(value).replace('<', '\\u003c').replace('>', '\\u003e').replace('&', '\\u0026').replace('\u2028', '\\u2028').replace('\u2029', '\\u2029')


def render(snapshot, run):
    view = report_view(snapshot)
    ident = 'enki-' + snapshot['run_id'].encode('utf-8').hex() + '-' + str(snapshot['epoch'])
    escape = lambda value: html.escape(str(value))
    timing, tokens = view['timing'], view['tokens']
    rows = view['invocations']
    root = next(row for row in rows if row['id'] == 'coordinator')
    coverage = {'measured': 'Измерено', 'partial': 'Частично · известный подытог', 'unavailable': 'Нет данных'}
    status = {'completed': 'Завершён', 'failed': 'Ошибка', 'paused': 'Приостановлен', 'interrupted': 'Прерван'}
    basis = 'codex_standard_credits'
    estimate = view['estimates'][basis]
    scenario = 'Codex credits · Standard, оценка'
    price = report_price(estimate['value']) + (' credits' if estimate['value'] is not None else '')
    if estimate['coverage'] == 'partial':
        price += ' · известный подытог'
    lanes = []
    static_rows = []
    for index, row in enumerate(rows):
        left = 100 * row['timing']['offset_ms'] / timing['elapsed_ms'] if timing['elapsed_ms'] else 0
        width = 100 * row['timing']['clipped_ms'] / timing['elapsed_ms'] if timing['elapsed_ms'] else 0
        label = ('↳ ' if row['parent_id'] else '') + row['id']
        bar = (f'<button type="button" class="er-block {"er-parent" if row["id"] == "coordinator" else ""}" '
               f'style="left:{left:.5f}%;width:{width:.5f}%" data-agent-index="{index}" '
               f'aria-label="{escape(label)}, {report_duration(row["timing"]["wall_ms"])}; открыть детали"></button>') if width else ''
        lanes.append(f'<div class="er-lane"><span class="er-lanelabel">{escape(label)}</span><div class="er-track">{bar}</div></div>')
        details = {'parent_id': row['parent_id'], 'summary': row['summary'], 'findings': row['findings'],
                   'tokens': row['tokens'], 'coverage': row['coverage'], 'timing': row['timing'],
                   'started_at': row['started_at'], 'ended_at': row['ended_at'], 'estimates': row['estimates']}
        static_rows.append('<tr><td><details><summary>' + escape(label) + '</summary><pre>' +
                           escape(json.dumps(details, ensure_ascii=False, sort_keys=True, indent=2)) + '</pre></details><div>' +
                           escape(row['role'] + ' · ' + str(row['model']) + ' · ' + str(row['effort'])) +
                           '</div><div>' + escape(status.get(row['status'], row['status'])) + '</div></td><td>' +
                           report_duration(row['timing']['wall_ms']) + '</td>' +
                           ''.join('<td>' + report_compact_number(row['tokens'][key]) + '</td>' for key in ('input_no_cache', 'cached_input', 'output')) +
                           '<td>' + report_price(row['estimates'][basis]['value']) + '<div>' +
                           coverage[row['estimates'][basis]['coverage']] + '</div></td></tr>')
    comparisons = []
    for label, own, total, complete, extra in [
        ('Вход без кэша', root['tokens']['input_no_cache'], tokens['input_no_cache'], tokens['coverage'] == 'measured', ''),
        ('Выход', root['tokens']['output'], tokens['output'], tokens['coverage'] == 'measured', ''),
        (scenario, root['estimates'][basis]['value'], estimate['value'], estimate['coverage'] == 'measured', 'price')
    ]:
        ratio = own / total if complete and own is not None and total is not None and total > 0 else None
        width = min(100, max(0, ratio * 100)) if ratio is not None else 0
        comparisons.append(f'<div class="er-compare"><span class="er-{extra}-share-label">{label}</span>' +
                           f'<div class="er-meter"><span class="er-{extra}-meter" style="width:{width:.5f}%"></span></div>' +
                           f'<span class="er-{extra}-share">{report_number(round(ratio * 100)) + "%" if ratio is not None else "—"}</span></div>')
    rates = ''.join('<tr><td>' + escape(model) + '</td><td>' + ' / '.join(report_number(n) for n in rate['codex_standard_credits']) +
                    '</td><td>' + ' / '.join(report_number(n) for n in rate['api_standard_short_usd']) + '</td></tr>'
                    for model, rate in REPORT_RATES.items())
    fragment = f'''<section class="enki-report" id="{ident}" lang="ru" aria-label="Обзор запуска Enki">
<style>{REPORT_STYLE}</style>
<div class="er-chrome"><span class="er-logo">ENKI</span><span>/</span><span>Обзор запуска</span><span>/</span><span>{escape(snapshot['run_id'])}</span></div>
<div class="er-head"><div><h1>Как прошёл запуск</h1><p class="er-muted er-small">enki {escape(snapshot['command'])} · {escape(snapshot['runtime'])} · {escape(snapshot['sealed_at'])} · epoch {snapshot['epoch']}</p></div><span class="er-status">{escape(status.get(snapshot['status'], snapshot['status']))}</span></div>
<div class="er-kpis">
  <div class="er-kpi"><span class="er-muted er-small">Полное время запуска</span><div class="er-value">{timing['elapsed_label']}</div><p class="er-muted er-small">Активные окна: {timing['active_label']} · паузы: {timing['pause_label']}</p></div>
  <div class="er-kpi"><span class="er-muted er-small">Вход без кэша</span><div class="er-value">{report_compact_number(tokens['input_no_cache'])}</div><p class="er-muted er-small">Выход: {report_compact_number(tokens['output'])} · вход из кэша: {report_compact_number(tokens['cached_input'])}<br>{coverage[tokens['coverage']]}</p></div>
  <div class="er-kpi"><span class="er-muted er-small">Оценка по публичной ставке</span><div class="er-value er-estimate-value">{price}</div><p class="er-muted er-small er-estimate-label">{scenario}</p><p class="er-muted er-small er-estimate-coverage">{escape(estimate['reason'])}</p></div>
</div>
<div class="er-section timeline"><div class="er-sectionhead"><h2>Схема вызовов во времени</h2><span class="er-muted er-small">1 координатор → {len(rows) - 1} дочерних вызовов</span></div><div class="er-axis"><span>0 с</span><span>{timing['elapsed_label']}</span></div>{''.join(lanes)}
<p class="er-notice">Серый — координатор, включая ожидание · синий — интервал агента.<br>Объединение интервалов агентов: {report_duration(timing['child_union_ms'])} · вне их интервалов: {report_duration(timing['outside_child_ms'])}. Последнее включает инструменты, переходы и паузы; это не время вычислений координатора.</p></div>
<div class="er-section"><div class="er-split"><div><h2>Доля координатора</h2>{''.join(comparisons)}</div><div><h2>Что определяет расход</h2><div class="er-insight">Вход без кэша, выход и кэш показаны отдельно. Кэш — часть входа, reasoning — часть выхода; повторного суммирования нет.<br>Доли доступны при полном покрытии и ненулевом итоге. Интервалы вложенных и параллельных вызовов объединены без повторов.</div></div></div></div>
<div class="er-section"><div class="er-sectionhead"><h2>Расход по агентам</h2><div class="er-tabs" aria-label="Способ оценки"><button type="button" data-basis="codex_standard_credits" aria-pressed="true">Codex credits</button><button type="button" data-basis="api_standard_short_usd" aria-pressed="false">API · Standard / Short</button></div></div>
<label class="er-filter">Фильтр агентов <input class="filter" placeholder="Роль, модель или статус" type="search"><span class="er-filter-count">{len(rows)}/{len(rows)}</span></label>
<div class="er-tablewrap"><table><thead><tr><th aria-sort="none"><button type="button" data-key="id">Агент / модель ↕</button></th><th aria-sort="none"><button type="button" data-key="wall_ms">Интервал ↕</button></th><th aria-sort="none"><button type="button" data-key="input_no_cache">Вход без кэша ↕</button></th><th>Вход из кэша</th><th>Выход¹</th><th aria-sort="none"><button type="button" data-key="estimate" class="er-price-heading">Credits² ↕<div>{scenario}</div></button></th></tr></thead><tbody class="er-agents">{''.join(static_rows)}</tbody></table></div>
<div class="er-detail" id="{ident}-detail" aria-live="polite" tabindex="-1"><h2>Детали вызова</h2><p class="er-muted er-small">Откройте строку агента для подробностей.</p></div>
<p class="er-notice">¹ Reasoning входит в выход. ² {scenario}. Кэш входит во вход. Оценки частичных данных — известный подытог. Условия расчёта — ниже.</p></div>
<details class="er-rates"><summary>Тарифы, источники и границы измерения</summary><p>Публичные ставки проверены {view['pricing']['verified_at']}. На 1 млн токенов: вход без кэша / вход из кэша / выход.</p>
<div class="er-tablewrap"><table><thead><tr><th>Модель</th><th>Codex credits · Standard</th><th>API USD · Standard speed / Short context, сценарий</th></tr></thead><tbody>{rates}</tbody></table></div>
<ul>{''.join('<li>' + escape(item) + '</li>' for item in REPORT_ASSUMPTIONS)}</ul><p>{' · '.join('<a href="' + escape(url) + '">' + escape(url) + '</a>' for url in view['pricing']['sources'])}</p>
<p>Полное время — от начала до конца координатора, включая паузы. Активные окна — отдельный счётчик runtime; интервалы дочерних вызовов обрезаны по границам запуска и объединены. Счётчик runtime каждого вызова сохранён в деталях.</p>
<p>Измерено до закрытия снимка: Coordinator measured through seal; later reporting and publication excluded.</p></details>
<div class="er-foot"><span>Enki · {escape(snapshot['runtime'])} · epoch {snapshot['epoch']}</span><span>{coverage[tokens['coverage']]} · {escape(snapshot['totals']['coverage']['reason'])}</span></div>
<script type="application/json" class="report-data">{report_json(snapshot)}</script>
<script type="application/json" class="report-view-data">{report_json(view)}</script>
<script>{REPORT_SCRIPT.replace('REPORT_ID', ident)}</script></section>
'''
    atomic(run / 'report.fragment.html', fragment)
    atomic(run / 'report.html', '<!doctype html><html lang="ru"><head><meta charset="utf-8">'
           '<meta name="viewport" content="width=device-width, initial-scale=1"><title>Enki · Обзор запуска</title>'
           '</head><body>' + fragment + '</body></html>\n')


def result(state, run, artifacts=False):
    output = {key: state[key] for key in ('schema_version', 'run_id', 'status', 'epoch')}
    output['run_dir'] = str(run)
    if artifacts:
        output.update(report_path=str(run/'report.html'), fragment_path=str(run/'report.fragment.html'),
                      snapshot_path=str(run/f"epoch-{state['epoch']:04d}.json"))
    return output


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError(message)


def main(argv=None):
    parser = Parser(description=__doc__)
    commands = parser.add_subparsers(dest='operation', required=True)
    start = commands.add_parser('start')
    start.add_argument('--root', required=True)
    start.add_argument('--command', required=True, choices=('full', 'plan', 'iac', 'audit', 'sync', 'fix', 'task', 'code', 'review'))
    start.add_argument('--runtime', required=True, choices=('codex', 'claude', 'opencode'))
    start.add_argument('--thread-id')
    start.add_argument('--turn-id')
    start.add_argument('--sessions-dir')
    start.add_argument('--run-dir')
    event = commands.add_parser('event')
    event.add_argument('--run-dir', required=True)
    group = event.add_mutually_exclusive_group(required=True)
    group.add_argument('--event-json')
    group.add_argument('--event-file')
    finish = commands.add_parser('finish')
    finish.add_argument('--run-dir', required=True)
    finish.add_argument('--status', required=True, choices=STATUSES)
    report = commands.add_parser('report')
    report.add_argument('--run-dir', required=True)
    try:
        args = parser.parse_args(argv)
        if args.operation == 'start':
            root = safe_path(args.root)
            if not root.is_dir():
                raise ValueError('Root must be a directory')
            ident = uuid.uuid4().hex
            run = safe_path(args.run_dir or root/'.enki'/'runs'/ident)
            if (run/'run.json').exists():
                raise ValueError('Run already initialized')
            for name in ('run.json', 'events.jsonl'):
                safe_path(run/name)
                if (run/name).exists():
                    raise ValueError('Run destination contains journal artifacts')
            sessions = safe_path(args.sessions_dir or Path(os.environ.get('CODEX_HOME', str(Path.home()/'.codex')))/'sessions')
            state = {'schema_version': 1, 'run_id': ident, 'root': str(root), 'command': args.command,
                     'runtime': args.runtime, 'status': 'running', 'epoch': 1, 'started_at': now(),
                     'thread_id': args.thread_id or os.environ.get('CODEX_THREAD_ID'), 'turn_id': args.turn_id,
                     'sessions_dir': str(sessions), 'epoch_event_start': 0}
            state['baseline'] = baseline(state)
            run.mkdir(parents=True, exist_ok=True)
            atomic(run/'events.jsonl', '')
            atomic(run/'run.json', encode(state)+'\n')
            output = result(state, run)
        else:
            run = safe_path(args.run_dir)
            state = load(run)
            if args.operation == 'report' and state['status'] != 'running':
                events = []
            else:
                events = journal(run)
                state = reconcile(run, state, events)
            if args.operation == 'event':
                raw = json.loads(args.event_json) if args.event_json else read_json(Path(args.event_file))
                duplicate = next((e for e in events if e['event_id'] == raw.get('event_id')), None) if isinstance(raw, dict) else None
                if duplicate:
                    candidate = dict(raw)
                    candidate.setdefault('timestamp', duplicate['timestamp'])
                    if candidate.get('type') == 'invoke':
                        candidate.setdefault('parent_id', 'coordinator')
                    if candidate != duplicate:
                        raise ValueError('Conflicting event ID reuse')
                else:
                    entry = normalize_event(raw, events)
                    if entry['type'] == 'resume':
                        if state['status'] != 'paused':
                            raise ValueError('Only a paused sealed run can resume')
                        prepared_path = safe_path(run/f"resume-{state['epoch']+1:04d}.json")
                        if prepared_path.exists() and 'timestamp' not in raw:
                            entry['timestamp'] = read_json(prepared_path)['event']['timestamp']
                            timestamp(entry['timestamp'])
                        state = prepared_resume(run, state, entry, len(events), create=True)
                    elif state['status'] != 'running':
                        raise ValueError('Run is sealed')
                    events.append(entry)
                    atomic(run/'events.jsonl', ''.join(encode(e)+'\n' for e in events))
                    atomic(run/'run.json', encode(state)+'\n')
                output = result(state, run)
            else:
                snapshot_path = safe_path(run/f"epoch-{state['epoch']:04d}.json")
                for name in ('report.html', 'report.fragment.html'):
                    safe_path(run/name)
                if args.operation == 'finish' and state['status'] == 'running':
                    state['status'] = args.status
                    sealed_at = now()
                    rows, boundary = collect(state, events, sealed_at)
                    boundaries = [boundary]
                    if state['epoch'] > 1:
                        old_state = {**state, 'epoch': state['epoch']-1}
                        previous = validate_snapshot(read_json(run/f"epoch-{state['epoch']-1:04d}.json"), old_state)
                        old_rows = {r['id']: r for r in previous['invocations']}
                        old_root = old_rows.pop('coordinator')
                        new_root = rows[0]
                        new_root['duration_ms'] += old_root['duration_ms']
                        if old_root['coverage']['state'] == new_root['coverage']['state'] == 'measured':
                            new_root['tokens'] = {k: old_root['tokens'][k]+new_root['tokens'][k] for k in TOKEN_KEYS}
                        else:
                            new_root.update(unavailable('One or more measurement epochs unavailable'))
                        completions = {e['invocation_id']: e for e in events if e['type'] == 'complete'}
                        for ident, carried in old_rows.items():
                            if carried['status'] == 'running':
                                known = all(carried['tokens'][key] is not None for key in TOKEN_KEYS)
                                carried['coverage'] = {
                                    'state': 'partial' if known else 'unavailable',
                                    'reason': 'Prior epoch usage retained; resumed invocation continuation was not collected'}
                            done = completions.get(ident)
                            if done:
                                carried['status'] = done['status']
                                carried['summary'] = done.get('summary', carried['summary'])
                                carried['findings'] = done.get('findings', carried['findings'])
                                carried['ended_at'] = done['timestamp']
                        rows = [new_root, *old_rows.values(), *rows[1:]]
                        boundaries = previous['source_boundary'].get('windows', [previous['source_boundary']]) + [boundary]
                    snapshot = {'schema_version': 1, 'run_id': state['run_id'], 'epoch': state['epoch'],
                                'command': state['command'], 'runtime': state['runtime'], 'status': state['status'],
                                'sealed_at': sealed_at, 'events': events, 'invocations': rows, 'totals': aggregate(rows),
                                'source_boundary': {**boundary, 'windows': boundaries}}
                    if state['status'] == 'completed' and state['command'] == 'code':
                        attestation = application_attestation(state)
                        if attestation is not None:
                            snapshot['application_attestation'] = attestation
                    validate_snapshot(snapshot, state)
                    exclusive_json(snapshot_path, snapshot)
                    atomic(run/'run.json', encode(state)+'\n')
                else:
                    if state['status'] == 'running':
                        raise ValueError('Run must be sealed before reporting')
                    if args.operation == 'finish' and args.status != state['status']:
                        raise ValueError('Cannot change sealed status')
                    snapshot = validate_snapshot(read_json(snapshot_path), state)
                render(snapshot, run)
                output = result(state, run, True)
        print(encode(output))
        return 0
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        print(encode({'error': str(error)}))
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
