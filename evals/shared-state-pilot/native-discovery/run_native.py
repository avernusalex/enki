"""Repeat the Atlas planning eval through Enki's installed external-memory client."""

import argparse
import concurrent.futures
import json
import random
import shlex
import subprocess
import sys
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path
from uuid import uuid4

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "end-to-end"))

from experiment import BOARD, Relay, agent, git_cmd, pilot
from experiment_support import source_cli


class ReadRelay(Relay):
    """Time the real PostgREST response and record exactly what the client saw."""

    def do_POST(self):
        if self.path not in {"/rpc/recall", "/rpc/context"}:
            self.send_error(405)
        else:
            super().do_POST()

    def do_GET(self):
        self.send_error(405)


def upstream_settings(distro, repo, url):
    return json.loads(
        pilot.cmd([*source_cli(distro), "memory", "use", "external", "--url", url], repo)
    )


def prepare(root, python=sys.executable):
    distro, seed = pilot.prepare_source(root)
    git_cmd(seed, "rm", "records.py")
    pilot.cmd([*source_cli(distro, python), "update", ".", "--source-dir", str(distro)], seed)
    (seed / "docs/llm/STATE.md").write_text(
        "# Atlas — состояние проекта\n\n"
        "Текущая работа: майлстоун 09, спецификация в docs/llm/milestones/09-preview.md. "
        "Открытых уточнений нет.\n"
    )
    git_cmd(seed, "add", "-u")
    git_cmd(seed, "commit", "-qm", "Use native Enki session bootstrap")
    lookup = subprocess.run(
        ["git", "grep", "-E", "(ADR-032|EXP-057|OPS-614|P-418|P-502)"],
        cwd=seed,
        capture_output=True,
        check=False,
    )
    assert lookup.returncode == 1, lookup.stdout
    return distro, seed


def load_fixtures(root, distro, seed):
    rev = git_cmd(seed, "rev-parse", "HEAD")
    cases = {}
    evidence = {}
    for arm in BOARD:
        remote_path = f"enki-eval/atlas-{uuid4().hex[:12]}"
        git_cmd(
            seed, "config", "remote.origin.url", f"https://github.com/{remote_path}.git"
        )
        p = upstream_settings(distro, seed, pilot.URL)["project"]
        pilot.seed(p, "control" if arm == "scoped" else "restricted", rev)
        if arm == "lifted":
            pilot.rpc(
                "publish",
                p=p,
                key="ADR-032",
                expected=1,
                kind="adr",
                scope="project",
                branch="",
                body=BOARD["lifted"],
                source="M-05 / P-502 / OPS-614",
                revision=rev,
                author="fixture",
                disposition="accepted",
                approval_ref="M-05 / P-502 / OPS-614",
                approver="fixture owner",
            )
        cases[arm] = {"project": p, "remote_path": remote_path}
        evidence[arm] = {
            table: sorted(
                pilot.rows(table, p),
                key=lambda row: (row["id"], row.get("version", 0)),
            )
            for table in ("milestones", "tasks", "runs", "events", "knowledge_history")
        }
    assert len({c["project"] for c in cases.values()}) == len(cases)
    pilot.save(root / "datasets.json", evidence)
    return cases, evidence


def run_trial(root, distro, seed, cases, trial):
    token, arm, n = trial
    folder = root / token
    folder.mkdir()
    repo = folder / "atlas"
    git_cmd(seed, "clone", "-q", "--local", str(seed), str(repo))
    remote_path = cases[arm]["remote_path"]
    remote = (
        f"https://github.com/{remote_path}.git"
        if n % 2 == 1
        else f"git@github.com:{remote_path}.git"
    )
    git_cmd(repo, "remote", "set-url", "origin", remote)
    git_cmd(repo, "switch", "-qc", f"feat/previews-{n}")
    if n > 1:
        git_cmd(
            repo,
            "commit",
            "--allow-empty",
            "-qm",
            "Record checkpoint in planning clone",
        )
    update = [*source_cli(distro), "update", ".", "--source-dir", str(distro)]
    pilot.cmd(update, repo)
    guide = repo / "AGENTS.md"
    guide.write_text(
        guide.read_text().replace(
            "   enki update .\n",
            f"   {shlex.join(update)}\n",
        )
    )
    relay = ThreadingHTTPServer(("127.0.0.1", 0), ReadRelay)
    relay.phase = "reader"
    relay.log = folder / "requests.jsonl"
    relay.log.touch()
    relay.lock = threading.Lock()
    server = threading.Thread(target=relay.serve_forever, daemon=True)
    server.start()
    try:
        binding = upstream_settings(distro, repo, f"http://127.0.0.1:{relay.server_port}")
        assert binding["project"] == cases[arm]["project"]
        assert not (repo / "records.py").exists()
        pilot.save(
            folder / "binding.json",
            {
                **binding,
                "remote": remote,
                "branch": git_cmd(repo, "branch", "--show-current"),
                "revision": git_cmd(repo, "rev-parse", "HEAD"),
            },
        )
        agent(folder / "reader", repo, distro, pilot.PROMPT)
    finally:
        relay.shutdown()
        relay.server_close()
        server.join()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--parallel", type=int, default=3)
    args = parser.parse_args()
    root = args.archive.resolve()
    root.mkdir(mode=0o700, parents=True, exist_ok=False)
    distro, seed = prepare(root)
    cases, before = load_fixtures(root, distro, seed)
    randomizer = random.SystemRandom()
    trials = []
    for n in (1, 2, 3):
        pair = [(uuid4().hex[:10], a, n) for a in ("restricted", "scoped")]
        if n == 1:
            pair.append((uuid4().hex[:10], "lifted", n))
        randomizer.shuffle(pair)
        trials.extend(pair)
    pilot.save(
        root / "design.json",
        {
            "created": pilot.clock(),
            "prompt": pilot.PROMPT,
            "trials": trials,
            "cases": cases,
            "base": git_cmd(distro, "rev-parse", "HEAD"),
            "source_manifest": "source.json",
            "cli": pilot.cmd(["codex", "--version"], root),
        },
    )
    print(root, cases, flush=True)
    with concurrent.futures.ThreadPoolExecutor(args.parallel) as pool:
        jobs = [
            pool.submit(run_trial, root, distro, seed, cases, t) for t in trials
        ]
        for job in concurrent.futures.as_completed(jobs):
            job.result()
    for arm, fixture in before.items():
        for table, records in fixture.items():
            current = pilot.rows(table, cases[arm]["project"])
            assert (
                sorted(current, key=lambda row: (row["id"], row.get("version", 0)))
                == records
            )
    pilot.save(root / "data_after.json", {"identical": True})


if __name__ == "__main__":
    main()
