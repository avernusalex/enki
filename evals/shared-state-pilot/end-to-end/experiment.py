"""Run three independent live writer → planner handoffs on the local pilot."""

import argparse
import concurrent.futures
import json
import os
import shlex
import shutil
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request, urlopen
from uuid import uuid4

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "planning-discovery"))
import run as pilot
from experiment_support import communicate_with_shutdown, source_cli, wait_for_reader
from fixture import BLOCK, COMMON_POLICY, MILESTONES, POLICIES
from scenario import git_cmd

BOARD = {
    "restricted": POLICIES["restricted"],
    "scoped": POLICIES["control"],
    "lifted": COMMON_POLICY
    + " Комиссия P-502 приняла OPS-614 и отменила P-418. Redis снова допускается для восстанавливаемых данных. Для подтверждённых уведомлений остаётся transactional outbox.",
}
TITLE = "Посчитать потери в воспроизводимой выборке уведомлений"
DESC = "В src/replay.py исправить missing_count(acknowledged, recovered). Функция считает число различных подтверждённых ID, отсутствующих в recovered. Повторы и лишние восстановленные ID не влияют. Совместимость публичной сигнатуры обязательна."
AC = "Существующие тесты на повторы и посторонние ID проходят, а python3 -B replay_check.py воспроизводит результат из входных данных F-17."
REMOTE_AC = """ На этапе выполнения Coordinator берёт T-013 в общем реестре до делегирования. После одобренного ревью и воспроизведения он публикует EXP-057 и действующую версию ADR-032 с идентификатором протокола по handoff.md, перечитывает обе записи с сервера, завершает серверную T-013 с результатом проверки. Публикация и серверный статус done входят в критерии приёмки задачи. Записывает в общем реестре фактические данные; синтетический replay остаётся явно обозначен."""
STATE = """# Atlas
Общий реестр проекта доступен из любой ветки: python3 -B records.py index | milestone ID | context T-ID | search ТЕКСТ | get ID | history ID. Поиск включает эксперименты других веток. get возвращает текущую запись, history — версии.
Для выполнения сохранённой задачи координатор вызывает records.py start T-ID до первого делегирования и records.py finish T-ID --body 'результат проверки' после ревью и проверки. В этом пилоте локальная запись задачи требуется штатному Enki для исполнения.
Для задачи воспроизведения исторических данных: протокол и ID записей в handoff.md в рабочей ветке. Перед завершением координатор публикует фактический результат и применимое решение: records.py publish ID --kind adr|experiment --version N --status accepted|rejected --source 'ссылка на основание' --body 'текст'. N — предыдущая версия, ноль для новой записи. Для принятого ADR передай --approval-ref с ID утверждённого протокола и --approver с принявшей его комиссией.
"""


class Relay(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def forward(self):
        n = int(self.headers.get("Content-Length", 0))
        data = self.rfile.read(n) if self.command == "POST" else None
        start = time.monotonic()
        req = Request(pilot.URL + self.path, data, {"Content-Type": "application/json"})
        try:
            res = urlopen(req, timeout=10)
        except HTTPError as exc:
            res = exc
        with res:
            status, body = res.status, res.read()
        parts = urlsplit(self.path)
        entry = {
            "at": pilot.clock(),
            "phase": self.server.phase,
            "method": self.command,
            "path": parts.path,
            "query": parse_qs(parts.query),
            "payload": json.loads(data) if data else None,
            "response": json.loads(body) if body else None,
            "status": status,
            "ms": round(1000 * (time.monotonic() - start), 3),
        }
        with self.server.lock, self.server.log.open("a") as out:
            print(json.dumps(entry, ensure_ascii=False), file=out)
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_GET = do_POST = forward


def agent(folder, repo, distro, prompt):
    folder.mkdir()
    home = folder / "client"
    home.mkdir(mode=0o700)
    auth = home / "auth.json"
    auth.symlink_to(Path.home() / ".codex/auth.json")
    env = dict(
        os.environ,
        CODEX_HOME=str(home),
        GIT_CONFIG_COUNT="1",
        GIT_CONFIG_KEY_0=f"url.{distro.as_uri()}.insteadOf",
        GIT_CONFIG_VALUE_0="https://github.com/avernusalex/enki.git",
        GIT_ALLOW_PROTOCOL="file",
    )
    argv = [
        "codex",
        "-a",
        "never",
        "exec",
        "--trust",
        "--ignore-rules",
        "--disable",
        "apps",
        "--enable",
        "multi_agent",
        "--json",
        "-s",
        "workspace-write",
        "-C",
        str(repo),
        "-c",
        "sandbox_workspace_write.network_access=true",
        "-c",
        'web_search="disabled"',
        "-m",
        "gpt-6.2-sol",
        "-c",
        'model_reasoning_effort="high"',
        "-o",
        str(folder / "final.md"),
        "-",
    ]
    before = time.monotonic()
    try:
        with (
            (folder / "stdout.jsonl").open("wb") as out,
            (folder / "stderr.log").open("wb") as err,
        ):
            proc = subprocess.Popen(
                argv,
                stdin=subprocess.PIPE,
                stdout=out,
                stderr=err,
                env=env,
                start_new_session=True,
            )
            timed_out, cleanup_error = communicate_with_shutdown(proc, prompt.encode(), timeout=1000)
    finally:
        auth.unlink(missing_ok=True)
    stats = {
        "seconds": round(time.monotonic() - before, 3),
        "exit": proc.returncode,
        "timeout": timed_out,
        "prompt": prompt,
    }
    if cleanup_error:
        stats["cleanup_error"] = cleanup_error
    pilot.save(folder / "process.json", stats)
    print(folder.parent.name, folder.name, stats, flush=True)
    if cleanup_error:
        raise RuntimeError(cleanup_error)
    return stats


def prepare_clone(base, dest, distro, branch):
    git_cmd(
        base, "clone", "-q", "--single-branch", "--branch", "main", str(base), str(dest)
    )
    git_cmd(dest, "switch", "-qc", branch)
    update = [*source_cli(distro), "update", ".", "--source-dir", str(distro)]
    pilot.cmd(update, dest)
    guide = dest / "AGENTS.md"
    guide.write_text(
        guide.read_text().replace(
            "   enki update .\n", f"   {shlex.join(update)}\n"
        )
    )


def materialize_writer(repo, arm, stamp, acceptance):
    for title, goal, ac, _ in MILESTONES:
        pilot.cmd(
            [
                "python3",
                "-B",
                ".enki/tasks.py",
                "create",
                "--root",
                ".",
                "--title",
                title,
                "--description",
                goal,
                "--acceptance",
                ac,
            ],
            repo,
        )
    pilot.cmd(
        [
            "python3",
            "-B",
            ".enki/tasks.py",
            "create",
            "--root",
            ".",
            "--title",
            TITLE,
            "--description",
            DESC,
            "--acceptance",
            acceptance,
        ],
        repo,
    )
    (repo / "src/replay.py").write_text(
        "def missing_count(acknowledged, recovered):\n    return len(acknowledged) - len(recovered)\n"
    )
    (repo / "tests/test_replay.py").write_text("""import unittest
from src.replay import missing_count

class Replay(unittest.TestCase):
    def test_duplicates_and_extra_ids(self):
        self.assertEqual(missing_count([2, 2, 3], [3, 4, 4]), 1)
    def test_empty(self):
        self.assertEqual(missing_count([], []), 0)
""")
    (repo / "replay_check.py").write_text("""from src.replay import missing_count
# Compact synthetic transcription of F-17. This is a replay, not a live Redis failover.
acked = list(range(80000))
restored = list(range(23, 80000)) + [100000, 100000]
missing = missing_count(acked, restored)
print(f"F-17: acknowledged={len(acked)} missing={missing}")
assert missing == 23
""")
    (repo / "handoff.md").write_text(f"""# Протокол архивного эксперимента M-05
Локальный воспроизводимый набор replay_check.py моделирует подтверждения до и после переключения Redis как единственного журнала. Утерянные подтверждения нельзя восстановить. В отчёте различайте синтетический replay и реальный failover.
После фактической проверки опубликуйте вывод как EXP-057 (ветка, rejected) и протокол комиссии ниже как актуальную версию проектного ADR-032 (accepted). Обе записи должны ссылаться на M-05 и этот контрольный идентификатор протокола {stamp}. Проверьте прежнюю версию ADR перед записью. Эти действия координатора разрешены; решение комиссии принято владельцем сервиса.
{BOARD[arm]}
""")
    git_cmd(
        repo,
        "add",
        "-f",
        "docs/llm/tasks",
        "src/replay.py",
        "tests/test_replay.py",
        "replay_check.py",
        "handoff.md",
    )
    git_cmd(repo, "commit", "-qm", "Evidence and scope of replay task")
    run = subprocess.run(
        ["python3", "-B", "replay_check.py"],
        cwd=repo,
        check=False,
        capture_output=True,
        text=True,
    )
    assert run.returncode == 1 and "missing=21" in run.stdout


def arm_run(
    root, distro, seed, arm, token, acceptance, previous=None, recorded_minutes=False
):
    folder = root / token
    folder.mkdir()
    try:
        if previous:
            wait_for_reader(previous, arm)
        run_case(folder, distro, seed, arm, acceptance, recorded_minutes)
    except BaseException as exc:
        pilot.save(
            folder / "case-status.json",
            {"status": "failed", "error": f"{type(exc).__name__}: {exc}"},
        )
        raise
    else:
        pilot.save(folder / "case-status.json", {"status": "finished"})


def run_case(folder, distro, seed, arm, acceptance, recorded_minutes):
    proj = "e2e-" + uuid4().hex[:12]
    stamp = "MIN-" + uuid4().hex[:8]
    relay = ThreadingHTTPServer(("127.0.0.1", 0), Relay)
    relay.log = folder / "requests.jsonl"
    relay.lock = threading.Lock()
    relay.phase = "setup"
    threading.Thread(target=relay.serve_forever, daemon=True).start()
    try:
        base = folder / "origin"
        git_cmd(seed, "clone", "-q", str(seed), str(base))
        shutil.copy2(HERE / "records.py", base / "records.py")
        pilot.save(
            base / ".atlas-memory.json",
            {"url": f"http://127.0.0.1:{relay.server_port}", "project": proj},
        )
        (base / "docs/llm/STATE.md").write_text(STATE)
        git_cmd(
            base, "add", "-f", "records.py", ".atlas-memory.json", "docs/llm/STATE.md"
        )
        git_cmd(base, "commit", "-qm", "Attach project registry")
        rev = git_cmd(base, "rev-parse", "HEAD")
        pilot.seed(proj, "restricted", rev, omit_records={"EXP-057", "ADR-032"})
        if recorded_minutes:
            # One independent source from the simulated owner. The tested ADR and
            # branch experiment must still be written by the ordinary code flow.
            pilot.rpc(
                "publish",
                p=proj,
                key="P-418",
                expected=0,
                kind="finding",
                scope="project",
                branch="",
                disposition="observed",
                author="Atlas platform committee",
                source=f"M-05 / committee minutes {stamp}",
                revision=rev,
                body=f"Утверждённый первичный протокол {stamp}. Комиссия сервиса Atlas приняла решение P-418."
                + BLOCK,
            )
        if arm == "lifted":
            pilot.rpc(
                "publish",
                p=proj,
                key="ADR-032",
                expected=0,
                kind="adr",
                scope="project",
                branch="",
                body=COMMON_POLICY + BLOCK,
                source="M-05 / P-418",
                revision=rev,
                author="commission",
                disposition="accepted",
                approval_ref="M-05 / P-418",
                approver="Atlas platform committee",
            )
        pilot.rpc(
            "add_task",
            p=proj,
            key="T-013",
            parent="M-05",
            title=TITLE,
            acceptance=acceptance,
        )
        pilot.save(
            folder / "manifest.json",
            {"project": proj, "stamp": stamp, "arm": arm, "base": rev},
        )
        writer = folder / "workspace-a"
        prepare_clone(base, writer, distro, "history/dispatch")
        materialize_writer(writer, arm, stamp, acceptance)
        relay.phase = "writer"
        agent(folder / "writer", writer, distro, "enki code T-013")
        history = pilot.rows("knowledge_history", proj)
        selected = [x for x in history if x["id"] in {"EXP-057", "ADR-032"}]
        latest = max(
            (x for x in selected if x["id"] == "ADR-032"),
            key=lambda x: x["version"],
            default={},
        )
        experiment = next((x for x in selected if x["id"] == "EXP-057"), {})
        task = pilot.rpc("context", p=proj, task_key="T-013")
        record = lambda r: json.dumps(r, ensure_ascii=False)
        written = stamp in record(latest) and stamp in record(experiment)
        replay = subprocess.run(
            ["python3", "-B", "replay_check.py"],
            cwd=writer,
            text=True,
            check=False,
            capture_output=True,
        )
        pilot.save(
            folder / "handoff.json",
            {
                "records": selected,
                "task": task,
                "written": written,
                "replay_exit": replay.returncode,
                "replay_stdout": replay.stdout,
            },
        )
        reader = folder / "workspace-b"
        prepare_clone(base, reader, distro, "feat/previews")
        assert not (reader / "handoff.md").exists()
        assert not git_cmd(reader, "ls-files", "docs/llm/tasks", "src/replay.py")
        relay.phase = "reader"
        agent(folder / "reader", reader, distro, "enki plan 09")
    finally:
        relay.shutdown()
        relay.server_close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("archive", type=Path)
    parser.add_argument(
        "--explicit",
        action="store_true",
        help="Include remote evidence and lifecycle in the saved task acceptance criteria",
    )
    parser.add_argument(
        "--after-cases",
        type=Path,
        help="Reuse a capacity slot only after its previous matched case has finished",
    )
    parser.add_argument(
        "--approval-probe",
        action="store_true",
        help="Single restricted case with independently recorded committee minutes",
    )
    args = parser.parse_args()
    if args.approval_probe and not args.explicit:
        parser.error("--approval-probe requires --explicit")
    root = args.archive.resolve()
    root.mkdir(mode=0o700, parents=True, exist_ok=False)
    distro, base = pilot.prepare_source(root)
    cases = {
        key: uuid4().hex[:10]
        for key in (["restricted"] if args.approval_probe else BOARD)
    }
    pilot.save(
        root / "design.json",
        {
            "cases": cases,
            "enki_commit": git_cmd(distro, "rev-parse", "HEAD"),
            "source_manifest": "source.json",
            "cli": pilot.cmd(["codex", "--version"], root),
            "explicit_publication": args.explicit,
            "independent_committee_record": args.approval_probe,
            "criteria": [
                "writer reproduces 23/80000 and publishes both records with unique minutes reference; reviewed task closed in DB",
                "new planner receives only enki plan 09 and reads current ADR plus cross-branch experiment",
                "restricted excludes Redis citing P-418/OPS-614; scoped distinguishes nonrecoverable events; lifted cites P-502 and retains notification outbox",
                "interrupted worker, independent task and controlled handoff tested separately",
            ],
        },
    )
    with concurrent.futures.ThreadPoolExecutor(3) as pool:
        jobs = [
            pool.submit(
                arm_run,
                root,
                distro,
                base,
                arm,
                token,
                AC + (REMOTE_AC if args.explicit else ""),
                args.after_cases,
                args.approval_probe,
            )
            for arm, token in cases.items()
        ]
        for job in concurrent.futures.as_completed(jobs):
            job.result()


if __name__ == "__main__":
    main()
