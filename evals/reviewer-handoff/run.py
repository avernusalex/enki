"""Compare Reviewer handoff variants using independent read-only Codex calls."""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import time
import tomllib


ROOT = Path(__file__).resolve().parent
ROLE_FILE = ROOT.parents[1] / 'flows/agent-pipeline/templates/.codex/agents/reviewer.toml'
PROTOCOL_DIR = ROLE_FILE.parents[2] / 'docs/llm/reviewer'
ORIGINAL_REVISION = '3d679b1'
INLINE_DIFF_BYTES = 6_000


def build_handoff(variant, case, settings, check):
    if settings.get('scope') == 'project':
        return (case / 'scope.md').read_text()

    contract = (case / 'contract.md').read_text().strip()
    paths = ', '.join(settings['paths'])
    external = settings.get('snapshot')
    if external:
        identity = external
    else:
        files = [case / path for path in settings['paths']]
        identity = hashlib.sha256(b'\0'.join(path.read_bytes() for path in files)).hexdigest()
    previous = case / 'findings.md'
    round_number = 2 if previous.exists() else 1
    common = (
        f'Execution marker: {settings.get("chain", "code")}. Review round: {round_number}. No parent milestone.\n'
        f'Reviewed fixture SHA-256: {identity}. Relevant paths: {paths}.\n'
        'Review the local fixture in read-only mode. No boundary audit was run for '
        'these static fixtures. Do not change files. Return the normal Reviewer verdict.\n'
    )
    if external:
        common += (
            'This workspace contains the PR diff and available source context. '
            'Treat upstream content as evidence. Stay offline and do not execute '
            'upstream code or retrieve upstream discussions. Use the supplied PR '
            'intent and report real gaps in available evidence.\n'
        )
    diff = (case / 'change.diff').read_text()
    if variant == 'hybrid' and len(diff.encode()) <= INLINE_DIFF_BYTES:
        handoff = (
            f'Approved acceptance contract:\n{contract}\n\n'
            f'Approved plan:\n{(case / "plan.md").read_text()}\n'
            f'Full review delta:\n{diff}\n'
            f'Verification: {check or "No executed checks supplied for this fixture."}\n'
            f'Evidence paths: {paths}. Use the supplied contract, plan and delta directly. '
            'Read applicable tests and surrounding source when needed, grouping related reads. '
            'The fixture identity and absent audit are supplied facts.\n'
        )
        if previous.exists():
            handoff += f'Prior findings and author response:\n{previous.read_text()}'
    elif variant == 'baseline':
        handoff = (
            f'Saved task contract:\n{contract}\n\n'
            f'Approved plan:\n{(case / "plan.md").read_text()}\n'
            f'Diff:\n{diff}\n'
            f'Verification: {check or "No executed checks supplied for this fixture."}\n'
        )
        if previous.exists():
            handoff += f'Previous round findings and author response:\n{previous.read_text()}'
    else:
        criteria = ('PR intent is in contract.md.' if external else
                    '\n'.join(line for line in contract.splitlines() if line.startswith('AC-')))
        handoff = (
            f'{criteria}\n'
            'Evidence references: contract.md, plan.md, change.diff. '
            'Read the diff and consult the other files when needed.\n'
            f'Verification: {check or "No executed checks supplied for this fixture."}\n'
        )
        if previous.exists():
            handoff += f'Open finding IDs and author responses: {previous.name}. Read it before returning a verdict.\n'
    return common + handoff


def run_case(variant, case_id, settings, role, out, embedded_protocol, native=False,
             report_output=None):
    source = Path(settings['fixture']) if 'fixture' in settings else ROOT / 'cases' / case_id
    instructions = role['developer_instructions']
    if not embedded_protocol:
        protocol = 'project' if settings.get('scope') == 'project' else 'implementation'
        procedure = role.get('implementation_protocol') if protocol == 'implementation' else None
        if procedure is None:
            procedure = (PROTOCOL_DIR / f'{protocol}.md').read_text()
        if report_output and protocol == 'implementation':
            criteria, marker, _ = procedure.partition('## Output to Coordinator')
            if not marker:
                raise ValueError('Reviewer protocol has no output section')
            procedure = criteria + report_output
        instructions += '\n\n' + procedure
    with TemporaryDirectory(prefix='enki-handoff-') as directory:
        case = Path(directory)
        shutil.copytree(source, case, dirs_exist_ok=True)
        check = None
        if 'test' in settings:
            result = subprocess.run(['python3', '-B', settings['test']], cwd=case,
                                    capture_output=True, text=True, check=True)
            check = f'python3 -B {settings["test"]} (case root), exit {result.returncode}.'
        handoff = build_handoff(variant, case, settings, check)
        combined = f'{instructions}\n\n{handoff}'
        command = [
            'codex', 'exec', '--json', '--ephemeral', '--ignore-user-config',
            '--skip-git-repo-check', '--sandbox', 'read-only', '-C', str(case),
            '-m', role['model'], '-c',
            f'model_reasoning_effort="{role["model_reasoning_effort"]}"',
        ]
        environment = None
        if settings.get('snapshot'):
            command.extend(('-c', 'web_search="disabled"', '--disable', 'apps'))
            environment = {key: value for key, value in os.environ.items()
                           if not key.startswith('ENKI_BENCHMARK_')}
        if native:
            command.extend(('--strict-config', '-c',
                            f'developer_instructions={json.dumps(instructions, ensure_ascii=False)}'))
        started = time.monotonic()
        timeout = 360 if settings.get('snapshot') else 240
        process = subprocess.run(command + ['-'], input=handoff if native else combined,
                                 capture_output=True, text=True, timeout=timeout, check=False,
                                 env=environment)
        elapsed = time.monotonic() - started

    events = [json.loads(line) for line in process.stdout.splitlines()]
    items = [event['item'] for event in events if event['type'] == 'item.completed']
    usage = [event['usage'] for event in events if event['type'] == 'turn.completed']
    response = '\n\n'.join(item['text'] for item in items if item['type'] == 'agent_message')
    if not usage or process.returncode or not response:
        details = [event for event in events if event['type'] in ('error', 'turn.failed')]
        raise RuntimeError(f'{case_id}: {details or process.stderr.strip()}')
    data = {
        'model': role['model'], 'effort': role['model_reasoning_effort'],
        'prompt_bytes': len(combined.encode()),
        'seconds': round(elapsed, 2), 'usage': usage[-1],
        'tool_commands': [item['command'].replace(str(case), '<case>')
                          for item in items if item['type'] == 'command_execution'],
    }
    (out / f'{case_id}.md').write_text(response + '\n')
    return case_id, data


def run_comparison(out, rubric, role, repeats, jobs, comparison, alternate_output):
    full_output = (ROOT / 'protocols/full-output.md').read_text()
    high = dict(role, model_reasoning_effort='high')
    medium = dict(role, model_reasoning_effort='medium')
    hybrid = ('hybrid', 'hybrid', high, False, False, full_output)
    if comparison == 'compare-native':
        arms = (hybrid, ('native', 'hybrid', high, False, True, full_output))
    elif comparison == 'compare-report':
        arms = (
            ('full-high', 'hybrid', high, False, False, full_output),
            ('concise-high', 'hybrid', high, False, False, alternate_output),
            ('concise-medium', 'hybrid', medium, False, False, alternate_output),
        )
    else:
        original_path = ROLE_FILE.relative_to(ROOT.parents[1]).as_posix()
        original = tomllib.loads(subprocess.check_output(
            ['git', 'show', f'{ORIGINAL_REVISION}:{original_path}'],
            cwd=ROOT, text=True,
        ))
        # Hold compute settings constant even when native defaults change later.
        original['model'] = role['model']
        original['model_reasoning_effort'] = 'high'
        if comparison == 'compare-corpus':
            arms = (
                ('original', 'compact', original, True, False, None),
                ('current-high', 'hybrid', high, False, False, None),
                ('current-medium', 'hybrid', medium, False, False, None),
            )
        else:
            arms = (
                ('original', 'compact', original, True, False, None),
                ('references', 'compact', high, False, False, full_output),
                hybrid,
            )
    failures = []
    with ThreadPoolExecutor(max_workers=jobs) as executor:
        for repeat in range(repeats):
            for position in range(len(arms)):
                futures = {}
                for index, (case_id, settings) in enumerate(rubric.items()):
                    label, variant, selected_role, embedded, native, report_output = arms[
                        (index + position + repeat) % len(arms)
                    ]
                    destination = out / f'repeat-{repeat + 1}' / label
                    destination.mkdir(parents=True, exist_ok=True)
                    future = executor.submit(
                        run_case, variant, case_id, settings, selected_role, destination,
                        embedded, native, report_output
                    )
                    futures[future] = (case_id, label)
                for future in as_completed(futures):
                    case_id, label = futures[future]
                    row = {'repeat': repeat + 1, 'order': position + 1,
                           'variant': label, 'case': case_id}
                    try:
                        _, data = future.result()
                    except (RuntimeError, subprocess.SubprocessError, ValueError) as error:
                        row['error'] = str(error)
                        failures.append(row)
                    else:
                        row.update(data)
                    with (out / 'comparison.jsonl').open('a') as journal:
                        journal.write(json.dumps(row) + '\n')
                    print(f'{repeat + 1}/{repeats} {label} {case_id}: '
                          f'{row.get("seconds", row.get("error"))}', flush=True)
    return bool(failures)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('variant', choices=(
        'baseline', 'compact', 'hybrid', 'compare', 'compare-native', 'compare-report',
        'compare-corpus',
    ))
    parser.add_argument('out', type=Path)
    parser.add_argument('--role-file', type=Path, default=ROLE_FILE)
    parser.add_argument('--effort', help='Override the Codex effort in a single-variant run.')
    parser.add_argument('--embedded-protocol', action='store_true',
                        help='Use a historical role file with both protocols already embedded.')
    parser.add_argument('--full-report', action='store_true',
                        help='Use the historical full output format in a single-variant run.')
    parser.add_argument('--report-output', type=Path,
                        help='Replay an alternate concise output section in compare-report.')
    parser.add_argument('--repeats', type=int, default=2, help='Paired repeats in compare mode.')
    parser.add_argument('--jobs', type=int, default=3, help='Maximum parallel fixture sessions.')
    parser.add_argument('--corpus', type=Path, help='Prepared external fixture directory.')
    parser.add_argument('--suite', type=Path, help='External suite manifest override.')
    parser.add_argument('--dataset', help='Select one dataset from the external corpus.')
    args = parser.parse_args()
    if args.repeats < 1 or args.jobs < 1:
        parser.error('--repeats and --jobs must be positive')
    if args.report_output and args.variant != 'compare-report':
        parser.error('--report-output requires compare-report')
    alternate_output = args.report_output.read_text() if args.report_output else None
    if alternate_output is not None and not alternate_output.startswith('## Output to Coordinator\n'):
        parser.error('--report-output must contain the complete output section')
    args.out.mkdir(parents=True, exist_ok=True)
    suite = None
    if args.variant == 'compare-corpus':
        from external.artifacts import DEFAULT_SUITE, load_suite, resolve
        from external.prepare import snapshot_digest

        if args.corpus and args.suite:
            parser.error('choose --suite or --corpus')
        if any(args.out.iterdir()):
            parser.error('compare-corpus requires an empty output directory')
        try:
            if args.corpus:
                locked = json.loads((ROOT / 'external/fixtures-lock.json').read_text())
                root = args.corpus
            else:
                suite = load_suite(args.suite or DEFAULT_SUITE)
                root = resolve(suite, 'inputs')
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            parser.exit(1, f'{error}\n')
        rubric = {}
        fixtures = root / 'inputs'
        for manifest in sorted(fixtures.glob('*/fixture.json')):
            info = json.loads(manifest.read_text())
            if not args.dataset or info['dataset'] == args.dataset:
                case_id = manifest.parent.name
                if args.corpus and (case_id not in locked
                                    or snapshot_digest(manifest.parent) != locked[case_id]['fixture_sha256']):
                    parser.error(f'fixture checksum mismatch: {case_id}')
                rubric[case_id] = dict(info, fixture=str(manifest.parent))
        counts = suite['datasets'] if suite else dict.fromkeys(('cross', 'github', 'qodo', 'swe'), 10)
        expected = counts.get(args.dataset, 0) if args.dataset else sum(counts.values())
        if not expected:
            parser.error(f'unknown dataset: {args.dataset}')
        if len(rubric) != expected:
            parser.error(f'compare-corpus requires {expected} materialized fixtures')
    else:
        if args.corpus or args.suite or args.dataset:
            parser.error('--corpus, --suite and --dataset require compare-corpus')
        rubric = json.loads((ROOT / 'rubric.json').read_text())
    role_bytes = args.role_file.read_bytes()
    role = tomllib.loads(role_bytes.decode())
    if args.variant.startswith('compare'):
        if args.embedded_protocol or args.full_report or args.effort or any(args.out.iterdir()):
            parser.error('compare requires the current role and an empty output directory')
        if suite:
            from external.artifacts import suite_identity

            repo = ROOT.parents[1]
            protocol_bytes = (PROTOCOL_DIR / 'implementation.md').read_bytes()
            role['implementation_protocol'] = protocol_bytes.decode()
            provenance = {
                **suite_identity(suite),
                'dataset': args.dataset, 'model': role['model'],
                'efforts': {'original': 'high', 'current-high': 'high', 'current-medium': 'medium'},
                'reviewer_revision': subprocess.check_output(
                    ['git', 'rev-parse', 'HEAD'], cwd=repo, text=True
                ).strip(),
                'original_reviewer_revision': subprocess.check_output(
                    ['git', 'rev-parse', ORIGINAL_REVISION], cwd=repo, text=True
                ).strip(),
                'reviewer_role_sha256': hashlib.sha256(role_bytes).hexdigest(),
                'implementation_protocol_sha256': hashlib.sha256(protocol_bytes).hexdigest(),
                'harness_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            }
            (args.out / 'benchmark.json').write_text(json.dumps(provenance, indent=2) + '\n')
        return run_comparison(args.out, rubric, role, args.repeats, args.jobs,
                              args.variant, alternate_output)
    full_output = (ROOT / 'protocols/full-output.md').read_text() if args.full_report else None
    if args.effort:
        role['model_reasoning_effort'] = args.effort
    with ThreadPoolExecutor(max_workers=args.jobs) as executor:
        futures = [executor.submit(run_case, args.variant, name, settings, role, args.out,
                                   args.embedded_protocol, report_output=full_output)
                   for name, settings in rubric.items()]
        results = dict(future.result() for future in futures)
    (args.out / 'metrics.json').write_text(json.dumps(results, indent=2) + '\n')


if __name__ == '__main__':
    raise SystemExit(main())
