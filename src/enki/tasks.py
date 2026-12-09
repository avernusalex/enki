#!/usr/bin/env python3
"""Standalone project task records and Coordinator-owned lifecycle CLI."""
from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import sys
import tempfile
from contextlib import closing, nullcontext
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

if not __package__ and getattr(sys.flags, 'safe_path', False):
    sys.path.insert(0, str(Path(__file__).resolve().parent))

STATUSES = ('todo', 'in_progress', 'blocked', 'done', 'deleted')
FLOWS = ('fix', 'full', 'iac', 'code')
PARENTS = Path('docs/llm/milestones')
TASKS = Path('docs/llm/tasks')
WORKTREE_MARKER = 'enki-worktree.json'
FIELDS = {'schema_version', 'id', 'title', 'description', 'acceptance_criteria',
          'milestone', 'status', 'created_at', 'updated_at', 'verification', 'history'}
EVENT_FIELDS = {'timestamp', 'from', 'to', 'flow', 'run_id', 'reason', 'verification'}


def safe_path(value):
    path = Path(value).absolute()
    for component in (path, *path.parents):
        if component.is_symlink():
            raise ValueError(f'Symlink is not permitted: {component}')
        if component != path and component.exists() and not component.is_dir():
            raise ValueError(f'Unsafe ancestor: {component}')
    return Path(os.path.abspath(path))


def git_task_paths(root):
    if __package__:
        from .memory import git
    else:
        from memory import git
    git_dir = Path(git(root, 'rev-parse', '--absolute-git-dir')).resolve()
    common_dir = Path(git(root, 'rev-parse', '--path-format=absolute', '--git-common-dir')).resolve()
    return git_dir, common_dir


def require_no_local_task_records(root):
    store = safe_path(root / TASKS)
    if store.exists() and (not store.is_dir() or any(store.glob('*.json'))):
        raise ValueError(f'Linked worktree has separate local task records: {store}')


def local_task_location(root):
    if not (root / '.git').exists():
        return root, None
    git_dir, common_dir = git_task_paths(root)
    marker = safe_path(git_dir / WORKTREE_MARKER)
    if git_dir == common_dir or not marker.exists():
        return root, common_dir

    identity = json.loads(marker.read_text(encoding='utf-8'))
    if not isinstance(identity, dict) or set(identity) != {'primary'}:
        raise ValueError(f'Invalid Enki worktree marker: {marker}')
    path = Path(nonblank(identity['primary']))
    if not path.is_absolute():
        raise ValueError(f'Invalid primary checkout in Enki worktree marker: {marker}')
    primary = safe_path(path)
    if not (primary / '.git').exists() or git_task_paths(primary) != (common_dir, common_dir):
        raise ValueError('Primary checkout unavailable or changed. Run enki worktree prepare again.')
    require_no_local_task_records(root)
    return primary, common_dir


def nonblank(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError('Expected a nonblank string')
    return value


def strings(value, *, required=False):
    if not isinstance(value, list) or (required and not value):
        raise ValueError('Expected a list of strings')
    for item in value:
        nonblank(item)


def task_number(value):
    if not isinstance(value, str) or not re.fullmatch(r'T-[0-9]+', value):
        raise ValueError('Invalid task ID')
    number = int(value[2:])
    if number < 1 or value != f'T-{number:03d}':
        raise ValueError('Noncanonical task ID')
    return number


def timestamp(value):
    if not isinstance(value, str) or not re.fullmatch(
            r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]+)?(?:Z|\+00:00)', value):
        raise ValueError('Expected UTC RFC3339 timestamp')
    return datetime.fromisoformat(value.replace('Z', '+00:00'))


def milestone_path(value):
    if not isinstance(value, str) or '\\' in value or '\0' in value:
        raise ValueError('Invalid milestone reference')
    parts = value.split('/')
    if (len(parts) != 4 or parts[:3] != list(PARENTS.parts)
            or any(part in ('', '.', '..') for part in parts)
            or Path(parts[-1]).suffix != '.md' or parts[-1] == '00-template.md'):
        raise ValueError('Expected a direct canonical milestone path')
    return value


def resolve_milestone(root, selector):
    nonblank(selector)
    if '\\' in selector or any(part in ('', '.', '..') for part in selector.split('/')):
        raise ValueError('Unsafe milestone selector')
    if '/' in selector:
        milestone_path(selector)
        candidates = [root / selector]
    else:
        directory = safe_path(root / PARENTS)
        if not directory.is_dir():
            raise ValueError('Milestone directory is missing')
        candidates = []
        for path in directory.iterdir():
            if path.suffix != '.md' or path.name == '00-template.md':
                continue
            if re.fullmatch(r'[0-9]+', selector):
                prefix = re.match(r'([0-9]+)-', path.stem)
                matches = prefix is not None and int(prefix[1]) == int(selector)
            else:
                matches = selector in (path.stem, path.name)
            if matches:
                candidates.append(path)
    if len(candidates) != 1:
        raise ValueError('Milestone selector must match exactly one parent')
    path = safe_path(candidates[0])
    if not path.is_file():
        raise ValueError('Milestone parent must be a regular Markdown file')
    return milestone_path(path.relative_to(root).as_posix())


def validate_event(event, previous):
    if not isinstance(event, dict) or set(event) != EVENT_FIELDS:
        raise ValueError('Malformed task history event')
    timestamp(event['timestamp'])
    strings(event['verification'])
    if not isinstance(event['reason'], str) or event['to'] not in STATUSES:
        raise ValueError('Invalid task history fields')
    if previous is None:
        if (event['from'] is not None or event['to'] != 'todo'
                or event['flow'] is not None or event['run_id'] is not None
                or event['reason'] != '' or event['verification']):
            raise ValueError('Invalid creation event')
        return
    if event['from'] != previous['to'] or timestamp(event['timestamp']) < timestamp(previous['timestamp']):
        raise ValueError('Task history is not chronological or continuous')
    before, after = event['from'], event['to']
    if after == 'deleted':
        if (before not in ('todo', 'blocked', 'done') or event['flow'] is not None
                or event['run_id'] is not None or event['reason'] != ''
                or event['verification'] != previous['verification']):
            raise ValueError('Invalid deletion event')
        return
    if event['flow'] not in FLOWS:
        raise ValueError('Invalid execution flow')
    nonblank(event['run_id'])
    if after == 'in_progress':
        if before not in ('todo', 'blocked') or event['verification']:
            raise ValueError('Invalid execution start')
    elif after in ('blocked', 'done'):
        if (before != 'in_progress' or event['flow'] != previous['flow']
                or event['run_id'] != previous['run_id']):
            raise ValueError('Outcome must match the active execution attempt')
        if after == 'blocked':
            nonblank(event['reason'])
        elif not event['verification']:
            raise ValueError('Completed task requires verification evidence')
    else:
        raise ValueError('Invalid lifecycle transition')


def validate_record(record, ident):
    if not isinstance(record, dict) or set(record) != FIELDS:
        raise ValueError('Malformed task record')
    if type(record['schema_version']) is not int or record['schema_version'] != 1:
        raise ValueError('Unsupported task schema')
    task_number(record['id'])
    if record['id'] != ident:
        raise ValueError('Task ID does not match its filename')
    nonblank(record['title'])
    nonblank(record['description'])
    strings(record['acceptance_criteria'], required=True)
    strings(record['verification'])
    if record['milestone'] is not None:
        milestone_path(record['milestone'])
    timestamp(record['created_at'])
    timestamp(record['updated_at'])
    if not isinstance(record['history'], list) or not record['history']:
        raise ValueError('Task history must be nonempty')
    previous = None
    for event in record['history']:
        validate_event(event, previous)
        previous = event
    if (record['created_at'] != record['history'][0]['timestamp']
            or record['updated_at'] != previous['timestamp']
            or record['status'] != previous['to']
            or record['verification'] != previous['verification']):
        raise ValueError('Task fields disagree with its history')


def unique_keys(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise ValueError(f'Duplicate JSON key: {key}')
        value[key] = item
    return value


def load_store(store):
    safe_path(store)
    if not store.exists():
        return {}
    if not store.is_dir():
        raise ValueError('Task store must be a directory')
    records = {}
    for path in store.iterdir():
        if path.suffix != '.json':
            continue
        task_number(path.stem)
        safe_path(path)
        if not path.is_file():
            raise ValueError('Task record must be a regular file')
        record = json.loads(path.read_text(encoding='utf-8'), object_pairs_hook=unique_keys)
        validate_record(record, path.stem)
        records[path.stem] = record
    return records


def atomic_write(path, record):
    safe_path(path)
    descriptor, temporary = tempfile.mkstemp(prefix='.task-', dir=path.parent)
    try:
        with os.fdopen(descriptor, 'w', encoding='utf-8') as stream:
            stream.write(json.dumps(record, ensure_ascii=False, indent=2, allow_nan=False) + '\n')
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError(message)


def now_utc():
    return datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')


def new_record(args, ident, parent):
    nonblank(args.title)
    nonblank(args.description)
    strings(args.acceptance, required=True)
    now = now_utc()
    event = {'timestamp': now, 'from': None, 'to': 'todo', 'flow': None,
             'run_id': None, 'reason': '', 'verification': []}
    return {'schema_version': 1, 'id': ident, 'title': args.title,
            'description': args.description, 'acceptance_criteria': args.acceptance,
            'milestone': parent, 'status': 'todo', 'created_at': now,
            'updated_at': now, 'verification': [], 'history': [event]}


def change_record(args, record):
    now = now_utc()
    delete = args.operation == 'delete'
    event = {'timestamp': now, 'from': record['status'],
             'to': 'deleted' if delete else args.status,
             'flow': None if delete else args.flow,
             'run_id': None if delete else args.run_id,
             'reason': '' if delete else args.reason,
             'verification': record['verification'] if delete else args.verification}
    validate_event(event, record['history'][-1])
    return {**record, 'status': event['to'], 'updated_at': now,
            'verification': event['verification'], 'history': [*record['history'], event]}


def local_task_operation(args, root):
    primary, common_dir = local_task_location(root)
    store = safe_path(primary / TASKS)
    needs_lock = common_dir is not None and args.operation not in ('get', 'list')
    lock = (closing(sqlite3.connect(safe_path(common_dir / 'enki-local-tasks.sqlite3'), timeout=30))
            if needs_lock else nullcontext())
    with lock as connection:
        if connection is not None:
            # Keep the read, ID allocation and atomic record replacement under one cross-process lock.
            connection.execute('BEGIN IMMEDIATE')
        records = load_store(store)
        parent = resolve_milestone(primary, args.milestone) if getattr(args, 'milestone', None) is not None else None
        if args.operation == 'list':
            tasks = [records[ident] for ident in sorted(records, key=task_number)
                     if (args.include_deleted or records[ident]['status'] != 'deleted')
                     and (parent is None or records[ident]['milestone'] == parent)]
            return {'schema_version': 1, 'tasks': tasks}

        changed = args.operation != 'get'
        if args.operation == 'create':
            ident = f'T-{max(map(task_number, records), default=0) + 1:03d}'
            record = new_record(args, ident, parent)
        else:
            ident = args.id
            task_number(ident)
            if ident not in records:
                raise ValueError(f'Task not found: {ident}')
            record = records[ident]
            if args.operation == 'delete' and record['status'] == 'deleted':
                changed = False
            elif changed:
                record = change_record(args, record)
        path = store / f'{ident}.json'
        if changed:
            validate_record(record, ident)
            store.mkdir(parents=True, exist_ok=True)
            atomic_write(path, record)
        return {'schema_version': 1, 'task': record, 'path': str(path), 'changed': changed}


def external_task_operation(args, root):
    if not (root / '.git').exists():
        return None
    if __package__:
        from . import memory
    else:
        import memory
    settings = memory.load_settings(root)
    if settings['mode'] != 'external':
        return None

    outbox = memory.open_outbox(root, settings)
    memory.flush_outbox(outbox, settings)
    snapshot = memory.repository_snapshot(outbox, settings)
    rows = snapshot['tasks']
    parent = None
    dependencies = ()
    if getattr(args, 'milestone', None) is not None:
        parent = memory.shared_milestone(snapshot, args.milestone)
        parent_record = next(row for row in snapshot['documents'] if row['kind'] == 'milestone' and row['key'] == parent)
        if parent_record.get('sync') == 'queued':
            dependencies = (parent_record['operation'],)
    if args.operation == 'list':
        listing = [row for row in sorted(rows, key=lambda row: task_number(row['id']))
            if (args.include_deleted or row['data']['status'] != 'deleted')
            and (parent is None or row['data']['milestone'] == parent)
        ]
        memory.start_outbox_worker(root, outbox)
        return {'schema_version': 1, 'tasks': [row['data'] for row in listing],
                'pending': [row['id'] for row in listing if row.get('sync') == 'queued']}

    if args.operation == 'create':
        ident = 'T-' + str(2**128 + uuid4().int)
        key, expected = ident, 0
        record = new_record(args, ident, parent)
        action, data = 'task-create', {'record': record}
    else:
        task_number(args.id)
        row = next((row for row in rows if args.id in {row['id'], row['key'], *row.get('aliases', [])}), None)
        if row is None:
            raise ValueError(f'Task not found in shared memory: {args.id}')
        record, key, expected = row['data'], row['key'], row['version']
        if args.operation == 'get' or (args.operation == 'delete' and record['status'] == 'deleted'):
            memory.start_outbox_worker(root, outbox)
            return {'schema_version': 1, 'task': record, 'changed': False, 'sync': row.get('sync', 'applied')}
        record = change_record(args, record)
        action, data = 'task-update', {'record': record}
        if args.operation == 'transition':
            branch = memory.git(root, 'branch', '--show-current')
            if not branch:
                raise ValueError('A shared task needs a named Git branch.')
            data['branch'] = branch
            if args.status == 'done':
                ref = 'refs/heads/' + branch
                data.update(revision=memory.verified_revision(root, args.remote, ref), evidence_ref=ref)

    validate_record(record, record['id'])
    operation = memory.enqueue_repository(outbox, action, key, expected, data, after=dependencies)
    memory.flush_outbox(outbox, settings)
    memory.start_outbox_worker(root, outbox)
    result = memory.synced_result(outbox, operation)
    if 'sync' not in result:
        return {'schema_version': 1, 'task': result['data'], 'changed': True, 'sync': 'applied'}
    return {'schema_version': 1, 'task': record, 'changed': result['sync'] == 'queued', **result}


def main(argv=None):
    parser = Parser(description=__doc__)
    commands = parser.add_subparsers(dest='operation', required=True)
    for name in ('create', 'list', 'get', 'delete', 'transition'):
        command = commands.add_parser(name)
        command.add_argument('--root', required=True)
        if name == 'create':
            command.add_argument('--title', required=True)
            command.add_argument('--description', required=True)
            command.add_argument('--acceptance', action='append', required=True)
        if name in ('create', 'list'):
            command.add_argument('--milestone')
        if name == 'list':
            command.add_argument('--include-deleted', action='store_true')
        if name in ('get', 'delete', 'transition'):
            command.add_argument('--id', required=True)
        if name == 'transition':
            command.add_argument('--status', choices=('in_progress', 'blocked', 'done'), required=True)
            command.add_argument('--flow', choices=FLOWS, required=True)
            command.add_argument('--run-id', required=True)
            command.add_argument('--reason', default='')
            command.add_argument('--verification', action='append', default=[])
            command.add_argument('--remote', default='origin', help='Git remote for external completion evidence.')
    try:
        args = parser.parse_args(argv)
        root = safe_path(args.root)
        if not root.is_dir():
            raise ValueError('Task root must be an existing directory')
        shared = external_task_operation(args, root)
        if shared is not None:
            print(json.dumps(shared, ensure_ascii=False, allow_nan=False))
            return 2 if shared.get('sync') in {'conflict', 'failed'} else 0
        result = local_task_operation(args, root)
        print(json.dumps(result, ensure_ascii=False, allow_nan=False))
        return 0
    except (ValueError, OSError, sqlite3.Error) as error:
        print(json.dumps({'error': str(error)}, ensure_ascii=False))
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
