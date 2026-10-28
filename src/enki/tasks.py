#!/usr/bin/env python3
"""Standalone project task records and Coordinator-owned lifecycle CLI."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import tempfile

STATUSES = ('todo', 'in_progress', 'blocked', 'done', 'deleted')
FLOWS = ('fix', 'full', 'iac', 'code')
PARENTS = Path('docs/llm/milestones')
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
    try:
        args = parser.parse_args(argv)
        root = safe_path(args.root)
        if not root.is_dir():
            raise ValueError('Task root must be an existing directory')
        store = safe_path(root / 'docs/llm/tasks')
        records = load_store(store)
        parent = resolve_milestone(root, args.milestone) if getattr(args, 'milestone', None) is not None else None
        if args.operation == 'list':
            tasks = [records[ident] for ident in sorted(records, key=task_number)
                     if (args.include_deleted or records[ident]['status'] != 'deleted')
                     and (parent is None or records[ident]['milestone'] == parent)]
            result = {'schema_version': 1, 'tasks': tasks}
        else:
            changed = args.operation != 'get'
            if args.operation == 'create':
                nonblank(args.title)
                nonblank(args.description)
                strings(args.acceptance, required=True)
                ident = f'T-{max(map(task_number, records), default=0) + 1:03d}'
                now = datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')
                event = {'timestamp': now, 'from': None, 'to': 'todo', 'flow': None,
                         'run_id': None, 'reason': '', 'verification': []}
                record = {'schema_version': 1, 'id': ident, 'title': args.title,
                          'description': args.description, 'acceptance_criteria': args.acceptance,
                          'milestone': parent, 'status': 'todo', 'created_at': now,
                          'updated_at': now, 'verification': [], 'history': [event]}
            else:
                ident = args.id
                task_number(ident)
                if ident not in records:
                    raise ValueError(f'Task not found: {ident}')
                record = records[ident]
                if args.operation == 'delete' and record['status'] == 'deleted':
                    changed = False
                elif changed:
                    now = datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')
                    event = {'timestamp': now, 'from': record['status'],
                             'to': 'deleted' if args.operation == 'delete' else args.status,
                             'flow': None if args.operation == 'delete' else args.flow,
                             'run_id': None if args.operation == 'delete' else args.run_id,
                             'reason': '' if args.operation == 'delete' else args.reason,
                             'verification': record['verification'] if args.operation == 'delete' else args.verification}
                    validate_event(event, record['history'][-1])
                    record = {**record, 'status': event['to'], 'updated_at': now,
                              'verification': event['verification'], 'history': [*record['history'], event]}
            path = store / f'{ident}.json'
            if changed:
                validate_record(record, ident)
                store.mkdir(parents=True, exist_ok=True)
                atomic_write(path, record)
            result = {'schema_version': 1, 'task': record, 'path': str(path), 'changed': changed}
        print(json.dumps(result, ensure_ascii=False, allow_nan=False))
        return 0
    except (ValueError, OSError) as error:
        print(json.dumps({'error': str(error)}, ensure_ascii=False))
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
