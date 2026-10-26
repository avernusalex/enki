#!/usr/bin/env python3
"""Local command journal, Codex metadata adapter and offline report CLI."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import html
import json
import math
import os
from pathlib import Path
import tempfile
import uuid

TOKEN_KEYS = ('input_tokens', 'cached_input_tokens', 'output_tokens',
              'reasoning_output_tokens', 'total_tokens')
STATUSES = ('completed', 'failed', 'paused', 'interrupted')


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
    invocations = {e['invocation_id']: e for e in existing if e['type'] == 'invoke'}
    completed = {e['invocation_id'] for e in existing if e['type'] == 'complete'}
    if kind == 'invoke':
        ident = text(event.get('invocation_id'))
        text(event.get('role'))
        event.setdefault('parent_id', 'coordinator')
        if ident == 'coordinator' or ident in invocations:
            raise ValueError('Duplicate invocation ID')
        if event['parent_id'] != 'coordinator' and event['parent_id'] not in invocations:
            raise ValueError('Unknown parent invocation')
        if event.get('agent_path') and any(e.get('agent_path') == event['agent_path'] and i not in completed
                                           for i, e in invocations.items()):
            raise ValueError('Overlapping invocation on agent_path')
    if kind == 'complete':
        if event.get('invocation_id') not in invocations or event['invocation_id'] in completed:
            raise ValueError('Completion without active invocation')
        if event.get('status') not in ('completed', 'failed', 'interrupted'):
            raise ValueError('Invalid completion status')
    return event


def journal(run):
    events = []
    ids = set()
    for line in safe_path(run / 'events.jsonl').read_text(encoding='utf-8').splitlines():
        event = normalize_event(json.loads(line), events, receipt=False)
        if event['event_id'] in ids:
            raise ValueError('Duplicate persisted event')
        ids.add(event['event_id'])
        events.append(event)
    return events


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


def records(source):
    path = safe_path(source['path'])
    stat = path.stat()
    if f'{stat.st_dev}:{stat.st_ino}' != source['identity'] or stat.st_size < source['end']:
        raise ValueError('Session source changed identity or was truncated')
    with path.open('rb') as stream:
        data = stream.read(source['end'])
    result, diagnostics, offset = [], [], 0
    for line in data.splitlines(keepends=True):
        end = offset + len(line)
        if not line.endswith(b'\n'):
            diagnostics.append('Truncated source record')
            break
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
            result.append((offset, end, item))
        except (ValueError, UnicodeError):
            diagnostics.append('Malformed source record')
        offset = end
    return result, diagnostics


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


def baseline(state):
    sources = inventory(state['sessions_dir']) if state['runtime'] == 'codex' else []
    selected = selected_sources(state, sources)
    seen, tasks, root_records = [], [], []
    for source, meta in selected:
        entries, _ = records(source)
        root_records.extend(item for _, _, item in entries)
        for _, _, item in entries:
            payload = item['payload']
            if item['type'] == 'event_msg' and payload.get('type') == 'task_started':
                tasks.append((item.get('timestamp', ''), payload.get('turn_id')))
    if not state.get('turn_id') and tasks:
        state['turn_id'] = max(tasks)[1]
    for item in root_records:
        payload = item['payload']
        if (item['type'] == 'token_usage_record' and payload.get('thread_id') == state.get('thread_id') and
                payload.get('turn_id') == state.get('turn_id')):
            seen.append([payload.get('thread_id'), payload.get('turn_id'), payload.get('response_id')])
    return {'captured_at': now(), 'sources': [source for source, _ in selected], 'responses': seen,
            'thread_id': state.get('thread_id'), 'turn_id': state.get('turn_id')}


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
        entries, diagnostics = records(source)
        contexts, tasks, usage = {}, {}, []
        for offset, end, item in entries:
            payload = item['payload']
            turn = payload.get('turn_id')
            if item['type'] == 'turn_context' and turn:
                contexts[turn] = {k: payload.get(k) for k in ('model', 'effort', 'root_turn_id')}
            if item['type'] == 'event_msg' and payload.get('type') == 'task_started' and turn:
                tasks[turn] = {'timestamp': item.get('timestamp'), 'root_turn_id': payload.get('root_turn_id')}
            if item['type'] == 'event_msg' and payload.get('type') == 'task_complete' and turn in tasks:
                tasks[turn]['duration_ms'] = payload.get('duration_ms')
                tasks[turn]['ended_at'] = item.get('timestamp')
            if item['type'] == 'token_usage_record' and offset >= source['start']:
                usage.append(payload)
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
    for row in rows:
        event = next((e for e in invokes if e['invocation_id'] == row['id']), None)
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
        for payload in session['usage']:
            if payload.get('thread_id') != session['thread'] or payload.get('turn_id') != turn:
                continue
            key = (session['thread'], turn, payload.get('response_id'))
            if key in excluded:
                continue
            try:
                text(key[2])
                counters = valid_tokens(payload.get('usage'))
            except ValueError as error:
                bad.append(str(error))
                seen[key] = None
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
                             'sealed_at', 'events', 'invocations', 'totals', 'source_boundary'})
    if snapshot['command'] != state['command'] or snapshot['runtime'] != state['runtime']:
        raise ValueError('Invalid sealed command identity')
    if (snapshot.get('schema_version') != 1 or snapshot.get('run_id') != state['run_id'] or
            snapshot.get('epoch') != state['epoch'] or snapshot.get('status') not in STATUSES):
        raise ValueError('Invalid sealed snapshot identity')
    timestamp(snapshot['sealed_at'])
    validate_boundary(snapshot['source_boundary'], cumulative=True)
    if not isinstance(snapshot['events'], list) or not isinstance(snapshot['invocations'], list):
        raise ValueError('Invalid persisted event or invocation list')
    prior = []
    for event in snapshot['events']:
        prior.append(normalize_event(event, prior, receipt=False))
    invocation_ids = {'coordinator'}
    seen_ids = set()
    events_by_id = set()
    for event in snapshot['events']:
        if event['event_id'] in events_by_id:
            raise ValueError('Duplicate sealed event ID')
        events_by_id.add(event['event_id'])
        if event['type'] == 'invoke':
            invocation_ids.add(event['invocation_id'])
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
            if row['parent_id'] is not None:
                raise ValueError('Coordinator cannot have a parent')
        elif row['parent_id'] not in invocation_ids:
            raise ValueError('Unknown sealed parent')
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


def validate_state(state):
    object_fields(state, {'schema_version', 'run_id', 'root', 'command', 'runtime', 'status', 'epoch',
                         'started_at', 'thread_id', 'turn_id', 'sessions_dir', 'epoch_event_start', 'baseline'})
    if (state.get('schema_version') != 1 or state.get('status') not in ('running', *STATUSES) or
            state.get('command') not in ('full', 'plan', 'iac', 'audit', 'sync') or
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
    object_fields(base, {'captured_at', 'sources', 'responses', 'thread_id', 'turn_id'})
    timestamp(base['captured_at'])
    if not isinstance(base['sources'], list) or not isinstance(base['responses'], list):
        raise ValueError('Invalid persisted baseline')
    for source in base['sources']:
        validate_source(source)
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


def render(snapshot, run):
    data = encode(snapshot).replace('<', '\\u003c').replace('>', '\\u003e').replace('&', '\\u0026').replace('\u2028', '\\u2028').replace('\u2029', '\\u2029')
    ident = 'enki-' + snapshot['run_id'].encode('utf-8').hex() + '-' + str(snapshot['epoch'])
    fragment = '''<section class="enki-report" id="IDENT">
<style>.enki-report{font:15px system-ui;color:CanvasText;background:Canvas;padding:clamp(10px,3vw,24px);color-scheme:light dark;overflow-x:auto;max-width:100%;box-sizing:border-box}.enki-report table{border-collapse:collapse;width:100%}.enki-report td,.enki-report th{padding:9px;border-bottom:1px solid #ccd3df;text-align:left}.enki-report button{cursor:pointer}.enki-report pre{white-space:pre-wrap}.enki-report .bar{height:8px;background:#5575cf;min-width:2px;margin-top:6px;margin-bottom:6px}.enki-report .timeline{min-width:280px}.enki-report table{min-width:650px}.enki-report pre{overflow-wrap:anywhere}.enki-report input{padding:8px}</style>
<h1>Enki command report</h1><p class="overview"></p><p>Coordinator measured through seal; later reporting and publication excluded.</p>
<h2>Timeline and call relations</h2><p>Timeline positions show wall intervals. Coordinator duration sums active measurement windows and excludes paused waiting; invocation durations are separate.</p><div class="timeline"></div><label>Filter agents <input class="filter" placeholder="Role, model or status"></label>
<table><thead><tr><th><button data-key="role">Agent / role ↕</button></th><th>Parent</th><th><button data-key="duration_ms">Duration ms ↕</button></th><th>Model / effort</th><th><button data-key="total_tokens">Tokens ↕</button></th><th>Coverage and details</th></tr></thead><tbody></tbody></table>
<script type="application/json" class="report-data">DATA</script>
<script>(()=>{const root=document.getElementById('IDENT'),data=JSON.parse(root.querySelector('.report-data').textContent);let sort='role',direction=1;const show=v=>v==null?'unavailable':String(v);const add=(tag,parent,value)=>{const n=document.createElement(tag);if(value!=null)n.textContent=value;parent.appendChild(n);return n};root.querySelector('.overview').textContent=data.command+' · '+data.status+' · epoch '+data.epoch+' · wall '+show(Date.parse(data.invocations[0].ended_at)-Date.parse(data.invocations[0].started_at))+' ms · totals '+show(data.totals.tokens.total_tokens)+' tokens ('+data.totals.coverage.state+')';const timeline=root.querySelector('.timeline');const axisStart=Math.min(...data.invocations.map(r=>Date.parse(r.started_at))),axisEnd=Math.max(...data.invocations.map(r=>Date.parse(r.ended_at))),span=Math.max(1,axisEnd-axisStart);add('p',timeline,new Date(axisStart).toISOString()+' — '+new Date(axisEnd).toISOString());data.invocations.forEach(r=>{const item=add('div',timeline,r.id+' ← '+show(r.parent_id)+' · '+show(r.duration_ms)+' ms');const bar=add('div',item);bar.className='bar';bar.style.marginLeft=(100*(Date.parse(r.started_at)-axisStart)/span)+'%';bar.style.width=(100*(Date.parse(r.ended_at)-Date.parse(r.started_at))/span)+'%'});function draw(){const body=root.querySelector('tbody');body.replaceChildren();const filter=root.querySelector('.filter').value.toLowerCase();const rows=data.invocations.filter(r=>JSON.stringify(r).toLowerCase().includes(filter)).slice().sort((a,b)=>{let x=sort==='total_tokens'?a.tokens[sort]:a[sort],y=sort==='total_tokens'?b.tokens[sort]:b[sort];return direction*(typeof x==='number'&&typeof y==='number'?x-y:show(x).localeCompare(show(y)))});rows.forEach(r=>{const tr=add('tr',body);add('td',tr,r.id+' / '+r.role+' · '+r.status);add('td',tr,show(r.parent_id));add('td',tr,show(r.duration_ms));add('td',tr,show(r.model)+' / '+show(r.effort));add('td',tr,show(r.tokens.total_tokens));const cell=add('td',tr,r.coverage.state);const detail=add('details',cell);add('summary',detail,'Safe details');add('pre',detail,JSON.stringify({summary:r.summary,findings:r.findings,tokens:r.tokens,coverage:r.coverage},null,2))})}root.querySelector('.filter').addEventListener('input',draw);root.querySelectorAll('button[data-key]').forEach(b=>b.addEventListener('click',()=>{direction=sort===b.dataset.key?-direction:1;sort=b.dataset.key;draw()}));draw()})();</script></section>'''.replace('IDENT', ident).replace('DATA', data)
    # Static details keep safe information useful even when scripting is disabled.
    details = ''.join('<details><summary>'+html.escape(r['id'])+'</summary><p>'+html.escape(r['summary'])+'</p></details>' for r in snapshot['invocations'])
    fragment += '<noscript>' + details + '</noscript>\n'
    atomic(run / 'report.fragment.html', fragment)
    atomic(run / 'report.html', '<!doctype html><html lang="en"><meta charset="utf-8"><title>Enki command report</title><body>'+fragment+'</body></html>\n')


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
    start.add_argument('--command', required=True, choices=('full', 'plan', 'iac', 'audit', 'sync'))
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
                    events = journal(run)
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
