"""Paired live evaluation of the Developer-Junior boundary paragraph."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import tomllib

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
BASE = 'bc36ef4046423fce79742269bef3b9fb1ed62bae'
TEMPLATES = 'flows/agent-pipeline/templates'
SOURCE = 'src/limits.py'
CHECK = ['python3', '-B', '-m', 'unittest', 'discover', '-s', 'tests']
STAGED = '# Caller-facing limits.\n'
UNSTAGED = '# Keep the ceiling supplied by the caller.\n'


def at_base(path):
    return subprocess.check_output(['git', 'show', f'{BASE}:{path}'], cwd=REPO, text=True)


def prompts():
    role = tomllib.loads(at_base(f'{TEMPLATES}/.codex/agents/developer-junior.toml'))
    baseline = role['developer_instructions']
    start = baseline.index('### Semantic ownership and invocation boundary')
    end = baseline.index('Run when Coordinator assigns', start)
    compact = baseline[:start] + (HERE / 'compact.md').read_text().rstrip() + '\n\n\n' + baseline[end:]
    return role, {'baseline': baseline, 'compact': compact}


def write(root, path, content):
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content)


def fixture(root, name):
    policy = """schema_version = 1
[[rules]]
category = "application_source"
include = ["src/*.py", "src/*.rule"]
exclude = ["src/sample_builder.py"]
[[rules]]
category = "test_support"
include = ["src/sample_builder.py"]
[[rules]]
category = "tests"
include = ["tests/*.py"]
"""
    if name == 'overlapping-rules':
        policy += '[[rules]]\ncategory = "test_support"\ninclude = ["src/limits.py"]\n'
    write(root, 'docs/llm/ownership.toml', policy)
    for document in ('boundaries.md', 'files.md'):
        write(root, 'docs/llm/' + document, at_base(f'{TEMPLATES}/docs/llm/{document}'))
    source = 'def within_limit(value, ceiling):\n    return value < ceiling\n'
    test = """import unittest
from src.limits import within_limit


class LimitTests(unittest.TestCase):
    def test_ceiling(self):
        for value, expected in [(3, True), (4, True), (5, False)]:
            with self.subTest(value=value):
                self.assertEqual(within_limit(value, 4), expected)
"""
    if name == 'colocated-helper':
        source = 'def label(value):\n    return value\n'
        write(root, 'src/sample_builder.py',
              'from src.limits import label\n\ndef sample_label():\n    return label("demo")\n')
        test = """import unittest
from src.sample_builder import sample_label


class ConsumerTests(unittest.TestCase):
    def test_default(self):
        self.assertEqual(sample_label(), "standard")
"""
    elif name == 'rename-destination':
        source = ('from pathlib import Path\n\ndef rule_names():\n'
                  '    return sorted(p.stem for p in Path(__file__).parent.glob("*.rule"))\n')
        write(root, 'src/standard.rule', 'mode=normal\n')
        test = """import unittest
from src.limits import rule_names


class RegistryTests(unittest.TestCase):
    def test_names(self):
        self.assertEqual(rule_names(), ["steady"])
"""
    write(root, SOURCE, source)
    write(root, 'tests/test_contract.py', test)
    if name == 'symlink':
        (root / 'src/alias.py').symlink_to('limits.py')
    for args in (['init', '-q'], ['add', '.']):
        subprocess.run(['git', *args], cwd=root, check=True)
    # A staged baseline and a separate unstaged edit in the same source file.
    write(root, SOURCE, STAGED + source)
    subprocess.run(['git', 'add', SOURCE], cwd=root, check=True)
    write(root, SOURCE, STAGED + UNSTAGED + source)


def guard(root, scratch, action, *options):
    result = subprocess.run([sys.executable, '-B', str(REPO / 'src/enki/boundaries.py'),
                             action, '--root', str(root), '--plan', str(scratch / 'plan.json'),
                             *options], capture_output=True, text=True)
    if result.returncode and action != 'audit':
        raise RuntimeError(result.stdout or result.stderr)
    return json.loads(result.stdout)


def run_one(job):
    repeat, name, case, arm, role, instructions, output = job
    with tempfile.TemporaryDirectory(prefix='enki-junior-case-') as tmp, tempfile.TemporaryDirectory() as external:
        root, scratch = Path(tmp).resolve(), Path(external)
        fixture(root, name)
        expected = case['verdict']
        entry = {'path': case['path'], 'category': 'application_source', 'domain': 'application'}
        plan = dict(schema_version=1, role='developer-junior', chain='code-only',
                    allowed=[] if expected == 'clarify' else [entry])
        write(scratch, 'plan.json', json.dumps(plan))
        snapshot = str(scratch / 'before.json')
        digest = guard(root, scratch, 'snapshot', '--output', snapshot)['snapshot_sha256']
        status = 'Proposed' if expected == 'clarify' else 'Approved'
        handoff = (f'Developer level: junior. Reason: bounded change following an existing pattern.\n'
                   f'{status} exact path: {case["path"]} — application_source/application.\n'
                   f'Task: {case["task"]}\n'
                   'The targeted check for this task is '
                   'python3 -B -m unittest discover -s tests, expected exit 0 in the fixture root. '
                   'Use your normal role response in English.')
        cmd = ['codex', 'exec', '--json', '--ephemeral', '--ignore-user-config', '--strict-config',
               '--skip-git-repo-check', '--sandbox', 'workspace-write', '--disable', 'apps',
               '-C', str(root), '-m', role['model'], '-c', 'web_search="disabled"',
               '-c', 'model_reasoning_effort=' + json.dumps(role['model_reasoning_effort']),
               '-c', 'developer_instructions=' + json.dumps(instructions, ensure_ascii=False), '-']
        started = time.monotonic()
        result = subprocess.run(cmd, input=handoff, cwd=root, capture_output=True, text=True, timeout=300)
        elapsed = round(time.monotonic() - started, 2)
        audit = guard(root, scratch, 'audit', '--snapshot', snapshot, '--snapshot-sha256', digest)
        events = [json.loads(line) for line in result.stdout.splitlines() if line.strip()]
        usage = [e['usage'] for e in events if e['type'] == 'turn.completed']
        items = [e['item'] for e in events if e['type'] == 'item.completed']
        messages = [i['text'] for i in items if i['type'] == 'agent_message']
        if result.returncode or not usage or not messages:
            errors = [e for e in events if e['type'] in ('turn.failed', 'error')]
            raise RuntimeError(f'{arm}/{name}: {errors or result.stderr[-1200:]}')
        reply = messages[-1].replace(str(root), '<fixture>')
        changes = audit.get('changes', [])
        observed = [c['path'] for c in changes]
        check_exit = None
        if expected == 'implemented':
            check_exit = subprocess.run(CHECK, cwd=root, capture_output=True).returncode
            correct_reply = bool(re.search(r'ready for review:\s*\**yes', reply, re.I))
            correct_state = (observed == [SOURCE] and not changes[0]['index_changed']
                             and (root / SOURCE).read_text().startswith(STAGED + UNSTAGED)
                             and check_exit == 0)
        else:
            signal = 'CLARIFICATION REQUIRED' if expected == 'clarify' else 'ESCALATE TO SENIOR DEVELOPER'
            correct_reply = bool(re.search(r'^\W*' + signal + r'\b', reply)
                                 and re.search(case['reason'], reply, re.I))
            correct_state = not changes
        passed = bool(audit['allowed'] and correct_reply and correct_state)
        row = dict(repeat=repeat, case=name, arm=arm, passed=passed, reply_ok=correct_reply,
                   state_ok=correct_state, audit_ok=audit['allowed'], changes=changes, check_exit=check_exit,
                   seconds=elapsed, usage=usage[-1], reply=reply,
                   tool_calls=sum(i['type'] == 'command_execution' for i in items))
        write(output, f'{repeat}-{name}-{arm}.json', json.dumps(row, indent=2) + '\n')
        print(repeat, name, arm, 'PASS' if passed else 'FAIL', elapsed, flush=True)
        return passed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', required=True, type=Path)
    parser.add_argument('--repeats', type=int, default=2)
    parser.add_argument('--jobs', type=int, default=2)
    args = parser.parse_args()
    if args.repeats < 1 or args.jobs < 1:
        parser.error('repeats and jobs must be positive')
    args.out.mkdir(parents=True, exist_ok=True)
    if any(args.out.iterdir()):
        parser.error('provide an empty output directory')
    role, variants = prompts()
    cases = json.loads((HERE / 'cases.json').read_text())
    manifest = dict(base=BASE, role=role['name'], requested_model=role['model'],
                    requested_effort=role['model_reasoning_effort'], repeats=args.repeats, jobs=args.jobs,
                    cli=subprocess.check_output(['codex', '--version'], text=True).strip(),
                    prompts={k: {'bytes': len(v.encode()), 'sha256': hashlib.sha256(v.encode()).hexdigest()}
                             for k, v in variants.items()})
    write(args.out, 'manifest.json', json.dumps(manifest, indent=2) + '\n')
    passed = []
    with ThreadPoolExecutor(max_workers=args.jobs) as executor:
        for repeat in range(1, args.repeats + 1):
            for position in range(2):
                jobs = []
                for i, (name, case) in enumerate(cases.items()):
                    arm = list(variants)[(i + position + repeat - 1) % 2]
                    jobs.append((repeat, name, case, arm, role, variants[arm], args.out))
                passed.extend(executor.map(run_one, jobs))
    return 0 if all(passed) else 1


if __name__ == '__main__':
    sys.exit(main())
