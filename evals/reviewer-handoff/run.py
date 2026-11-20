"""Compare Reviewer handoff variants using independent read-only Codex calls."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import time
import tomllib


ROOT = Path(__file__).resolve().parent
ROLE_FILE = ROOT.parents[1] / 'flows/agent-pipeline/templates/.codex/agents/reviewer.toml'


def build_prompt(variant, case, settings, instructions, check):
    contract = (case / 'contract.md').read_text().strip()
    paths = ', '.join(settings['paths'])
    files = [case / path for path in settings['paths']]
    identity = hashlib.sha256(b'\0'.join(path.read_bytes() for path in files)).hexdigest()
    previous = case / 'findings.md'
    round_number = 2 if previous.exists() else 1
    common = (
        f'Execution marker: code. Review round: {round_number}. No parent milestone.\n'
        f'Reviewed fixture SHA-256: {identity}. Relevant paths: {paths}.\n'
        'Review the local fixture in read-only mode. No boundary audit was run for '
        'these static fixtures. Do not change files. Return the normal Reviewer verdict.\n'
    )
    if variant == 'baseline':
        handoff = (
            f'Saved task contract:\n{contract}\n\n'
            f'Approved plan:\n{(case / "plan.md").read_text()}\n'
            f'Diff:\n{(case / "change.diff").read_text()}\n'
            f'Targeted verification: {check}\n'
        )
        if previous.exists():
            handoff += f'Previous round findings and author response:\n{previous.read_text()}'
    else:
        criteria = '\n'.join(line for line in contract.splitlines() if line.startswith('AC-'))
        handoff = (
            f'{criteria}\n'
            'Evidence references: contract.md, plan.md, change.diff. '
            'Read the diff and consult the other files when needed.\n'
            f'Targeted verification: {check}\n'
        )
        if previous.exists():
            handoff += f'Open finding IDs and author responses: {previous.name}. Read it before returning a verdict.\n'
    return f'{instructions}\n\n{common}{handoff}'


def run_case(variant, case_id, settings, role, out):
    source = ROOT / 'cases' / case_id
    with TemporaryDirectory(prefix='enki-handoff-') as directory:
        case = Path(directory)
        shutil.copytree(source, case, dirs_exist_ok=True)
        result = subprocess.run(['python3', '-B', settings['test']], cwd=case,
                                capture_output=True, text=True, check=True)
        check = f'python3 -B {settings["test"]} (case root), exit {result.returncode}.'
        prompt = build_prompt(variant, case, settings, role['developer_instructions'], check)
        started = time.monotonic()
        process = subprocess.run([
            'codex', 'exec', '--json', '--ephemeral', '--ignore-user-config',
            '--skip-git-repo-check', '--sandbox', 'read-only', '-C', str(case),
            '-m', role['model'], '-c',
            f'model_reasoning_effort="{role["model_reasoning_effort"]}"', '-',
        ], input=prompt, capture_output=True, text=True, timeout=240, check=False)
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
        'seconds': round(elapsed, 2), 'usage': usage[-1],
        'tool_commands': [item['command'].replace(str(case), '<case>')
                          for item in items if item['type'] == 'command_execution'],
    }
    (out / f'{case_id}.md').write_text(response + '\n')
    return case_id, data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('variant', choices=('baseline', 'compact'))
    parser.add_argument('out', type=Path)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    rubric = json.loads((ROOT / 'rubric.json').read_text())
    role = tomllib.loads(ROLE_FILE.read_text())
    with ThreadPoolExecutor(max_workers=3) as executor:
        futures = [executor.submit(run_case, args.variant, name, settings, role, args.out)
                   for name, settings in rubric.items()]
        results = dict(future.result() for future in futures)
    (args.out / 'metrics.json').write_text(json.dumps(results, indent=2) + '\n')


if __name__ == '__main__':
    main()
