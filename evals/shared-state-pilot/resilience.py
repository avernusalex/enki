"""Recreate only this pilot's services and restore their backup into a disposable database."""

import hashlib
import json
import subprocess as sp
import sys
import time
from pathlib import Path
from uuid import uuid4

from client import ServiceError, rpc

HERE = Path(__file__).resolve().parent
COMPOSE = ["docker", "compose", "-f", str(HERE / "compose.yaml")]
SQL = ["psql", "-X", "-A", "-t", "-v", "ON_ERROR_STOP=1", "-U", "postgres"]
SCHEMA_FILES = (
    "10-schema.sql",
    "20-gateway.sql",
    "30-repository.sql",
    "40-catalog.sql",
)


def run(cmd, **kwargs):
    return sp.run(cmd, check=True, stdout=sp.PIPE, **kwargs).stdout


def fingerprint(prefix, database):
    result = {}
    inventory = "SELECT tablename FROM pg_tables WHERE schemaname = 'memory' ORDER BY tablename"
    tables = run(prefix + SQL + ["-d", database, "-c", inventory]).decode().splitlines()
    if not tables:
        raise RuntimeError(f"No memory tables in {database}")
    for table in tables:
        quoted = '"' + table.replace('"', '""') + '"'
        query = f'SELECT to_jsonb(t)::text FROM memory.{quoted} t ORDER BY to_jsonb(t)::text COLLATE "C"'
        rows = run(prefix + SQL + ["-d", database, "-c", query])
        result[table] = {
            "rows": len(rows.splitlines()),
            "sha256": hashlib.sha256(rows).hexdigest(),
        }
    return result


def perform(workspace):
    demo = json.loads((workspace / "evidence.json").read_text())
    project = demo["project"]
    live = COMPOSE + ["exec", "-T", "db"]
    before = fingerprint(live, "enki")

    def status():
        return {
            key: rpc("context", p=project, task_key=key)["task"]["status"]
            for key in ("T-001", "T-002")
        }

    assert status() == {"T-001": "blocked", "T-002": "done"}
    # Stop only the named loopback pilot and always bring it back, including on assertion failure.
    run(COMPOSE + ["stop", "api"])
    try:
        try:
            status()
        except ServiceError as exc:
            assert exc.status == 503, str(exc)
            offline_status = exc.status
        else:
            raise AssertionError("Stopped service was reported as available")
    finally:
        run(COMPOSE + ["up", "-d", "--force-recreate", "--wait"])
    for _ in range(50):
        try:
            after_status = status()
            break
        except ServiceError:
            time.sleep(0.2)
    else:
        raise RuntimeError("Pilot API did not recover")
    assert before == fingerprint(live, "enki")
    dump = workspace / "pilot.dump"
    with dump.open("wb") as stream:
        sp.run(
            live + ["pg_dump", "-Fc", "-U", "postgres", "-d", "enki"],
            check=True,
            stdout=stream,
        )
    # A separate, non-published container starts with the shipped schema; restore into another empty DB.
    name = "enki-memory-restore-" + uuid4().hex[:10]
    test = ["docker", "exec", "-i", name]
    run(
        [
            "docker",
            "run",
            "-d",
            "--rm",
            "--network",
            "none",
            "--name",
            name,
            "-e",
            "POSTGRES_HOST_AUTH_METHOD=trust",
            "-e",
            "POSTGRES_DB=bootstrap",
            *[
                arg
                for name in SCHEMA_FILES
                for arg in ("-v", f"{HERE / name[3:]}:/docker-entrypoint-initdb.d/{name}:ro")
            ],
            "postgres:18.7",
        ]
    )
    try:
        for _ in range(60):
            probe = sp.run(
                test
                + SQL
                + [
                    "-h",
                    "127.0.0.1",
                    "-d",
                    "bootstrap",
                    "-c",
                    "SELECT EXISTS (SELECT 1 FROM pg_proc WHERE pronamespace='api'::regnamespace AND proname='complete_task')",
                ],
                capture_output=True,
                check=False,
            )
            if probe.returncode == 0 and probe.stdout.strip() == b"t":
                break
            time.sleep(0.5)
        else:
            raise RuntimeError("Clean initialization failed")
        run(test + ["createdb", "-U", "postgres", "restored"])
        with dump.open("rb") as stream:
            run(
                test
                + ["pg_restore", "--exit-on-error", "-U", "postgres", "-d", "restored"],
                stdin=stream,
            )
        restored = fingerprint(test, "restored")
        assert restored == before
    finally:
        run(["docker", "stop", name])
    report = {
        "project": project,
        "service_down_code": offline_status,
        "after_recreate": after_status,
        "restored_full_tables": restored,
        "backup_bytes": dump.stat().st_size,
        "backup_sha256": hashlib.sha256(dump.read_bytes()).hexdigest(),
    }
    (workspace / "recovery.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    perform(Path(sys.argv[1]).resolve())
