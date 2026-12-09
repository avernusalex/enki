"""Verify the persistent repository memory mode through the Enki CLI."""

import hashlib
import json
import os
import re
import subprocess
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from urllib.parse import parse_qs, urlsplit
from uuid import UUID, uuid4

import pytest
from boundary_support import REPO_ROOT, git, write

from enki import cli
from enki import memory as memory_command


def enki(*args, cwd=None):
    env = dict(os.environ, PYTHONPATH=str(REPO_ROOT / "src"))
    return subprocess.run(
        [sys.executable, "-B", "-m", "enki.cli", *map(str, args)],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=15,
    )


def memory(root, *args):
    return enki("memory", *args, "--root", root)


def payload(result):
    assert result.returncode == 0, result.stderr + result.stdout
    return json.loads(result.stdout)


@pytest.fixture
def repository(tmp_path):
    root = tmp_path / "atlas"
    root.mkdir()
    git(root, "init", "--quiet", "-b", "main")
    write(root, "src/schema.txt")
    git(root, "add", ".")
    git(root, "commit", "--quiet", "-m", "Atlas baseline")
    return root


@pytest.fixture
def memory_api():
    seen = []
    responses = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen.append((self.path, body))
            code, result = responses.pop(0)
            if code is None:
                self.close_connection = True
                return
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(result).encode())

        def log_message(self, *_):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/api/", responses, seen
        finally:
            server.shutdown()
            thread.join()


def use_external(repo, url="https://memory.example/api/", project="team.atlas-1"):
    return memory(repo, "use", "external", "--url", url, "--project", project)


def test_project_catalog_uses_user_server_outside_git(memory_api, tmp_path):
    url, responses, seen = memory_api
    payload(enki("memory", "server", "set", url, cwd=tmp_path))
    result = {"projects": [], "truncated": False}
    responses.extend([(200, result), (200, result)])

    assert payload(enki("memory", "projects", cwd=tmp_path)) == result
    assert (
        payload(
            enki("memory", "projects", "--query", "Atlas", "--limit", 3, cwd=tmp_path)
        )
        == result
    )
    assert seen == [
        ("/api/rpc/project_catalog", {"query": "", "max_items": 25}),
        ("/api/rpc/project_catalog", {"query": "Atlas", "max_items": 3}),
    ]


def test_project_profile_uses_global_or_checkout_context(
    repository, memory_api, tmp_path
):
    url, responses, seen = memory_api
    payload(enki("memory", "server", "set", url, cwd=tmp_path))
    payload(use_external(repository, url=url, project="checkout"))
    git(repository, "switch", "--quiet", "-c", "feat/review")
    release = "v1.0.0"
    integration = {
        "level": "integration",
        "project": {"id": "external-target", "name": "Extended Atlas"},
        "integration": {"release": release, "version": 1, "body": "Release notes"},
    }
    work = {
        "level": "work",
        "project": {"id": "checkout", "name": "Atlas"},
        "work": {"branch": "feat/review", "tasks": [], "state": []},
    }
    responses.extend([(200, integration), (200, work)])

    assert (
        payload(
            enki(
                "memory",
                "profile",
                "external-target",
                "--level",
                "integration",
                "--version",
                release,
                "--limit",
                3,
                cwd=tmp_path,
            )
        )
        == integration
    )
    assert payload(memory(repository, "profile")) == work
    assert seen[0] == (
        "/api/rpc/project_profile",
        {
            "selector": "external-target",
            "level": "integration",
            "release": release,
            "on_branch": "",
            "max_items": 3,
        },
    )
    route, bound = seen[1]
    assert route == "/api/rpc/project_profile"
    assert bound["p"] == "checkout"
    assert bound["level"] == "auto"
    assert bound["on_branch"] == "feat/review"
    assert bound["max_items"] == 8
    assert not bound["selector"] and not bound["release"]


def test_profile_publication_uses_exact_release_and_replays_queued_reference(
    repository, memory_api
):
    url, responses, seen = memory_api
    settings = payload(use_external(repository, url=url))
    commit = git(repository, "rev-parse", "HEAD")
    ref_file = "docs/reference.md"
    original = "# Atlas Architecture\n"
    write(repository, ref_file, original)
    integration_file = "docs/integration.md"
    write(repository, integration_file, "# v1.2.3-beta handoff\n")
    release = "v1.2.3-beta"
    reference = {"version": 1, "kind": "reference", "key": "card"}
    integration = {"version": 1, "kind": "integration", "key": release}
    dependency = {"version": 1, "kind": "dependency", "key": "billing"}
    responses.extend(
        [
            (503, {"message": "offline"}),
            (200, reference),
            (200, integration),
            (200, dependency),
        ]
    )

    result = payload(
        memory(
            repository,
            "profile-publish",
            "reference",
            "--name",
            "Atlas",
            "--file",
            repository / ref_file,
        )
    )
    assert result["sync"] == "queued"
    write(repository, ref_file, "# Later text must not replace the queued profile\n")
    assert payload(memory(repository, "flush"))["applied"] == 1
    assert (
        payload(
            memory(
                repository,
                "profile-publish",
                "integration",
                "--version",
                release,
                "--file",
                repository / integration_file,
            )
        )
        == integration
    )
    assert (
        payload(
            memory(
                repository,
                "dependency",
                "Billing",
                "--project",
                "actual-billing",
                "--version",
                release,
            )
        )
        == dependency
    )

    assert [route for route, _ in seen] == ["/api/rpc/profile_apply"] * 4
    assert seen[0] == seen[1]
    ref, _, integrated, linked = [request for _, request in seen]
    assert {request["p"] for _, request in seen} == {settings["project"]}
    assert {request["expected"] for _, request in seen} == {0}
    assert all(
        str(UUID(request["operation"])) == request["operation"] for _, request in seen
    )
    assert [(entry["action"], entry["key"]) for entry in (ref, integrated, linked)] == [
        ("reference", "card"),
        ("integration", release),
        ("dependency", "billing"),
    ]
    assert ref["data"]["body"] == original
    assert ref["data"]["name"] == "Atlas"
    assert integrated["data"]["body"] == "# v1.2.3-beta handoff\n"
    assert linked["data"]["project"] == "actual-billing"
    assert linked["data"]["release"] == release
    for data in (ref["data"], integrated["data"], linked["data"]):
        assert data["source"]
        assert data["revision"] == commit


@pytest.mark.parametrize("initial", [(503, {"message": "unavailable"}), (None, None)])
def test_offline_state_write_flush_replays_immutable_request(
    repository, memory_api, tmp_path, initial
):
    url, responses, seen = memory_api
    settings = payload(use_external(repository, url=url))
    body = "# Session state\nReview the new tests.\n"
    source = write(tmp_path, "state.md", body)
    responses.append(initial)

    receipt = payload(
        memory(repository, "put", "state", "feature/session", "--file", source)
    )
    assert receipt["sync"] == "queued"
    ((route, operation),) = seen
    assert route == "/api/rpc/repository_apply"
    assert str(UUID(operation["operation"])) == operation["operation"]
    assert operation == {
        "p": settings["project"],
        "operation": operation["operation"],
        "action": "state",
        "key": "feature/session",
        "expected": 0,
        "data": {"body": body},
    }

    source.write_text("A later local edit should not change the queued operation.\n")
    responses.append((200, {"version": 1, "kind": "state", "key": "feature/session"}))
    flushed = payload(memory(repository, "flush"))
    assert {key: flushed[key] for key in ("applied", "pending", "conflicts")} == {
        "applied": 1,
        "pending": 0,
        "conflicts": 0,
    }
    assert seen == [(route, operation)] * 2
    assert payload(memory(repository, "flush"))["applied"] == 0
    assert len(seen) == 2


def test_state_flush_retains_conflict_and_applies_next_unrelated_operation(
    repository, memory_api, tmp_path
):
    url, responses, seen = memory_api
    payload(use_external(repository, url=url))
    first = write(tmp_path, "first.md", "Conflicting revision\n")
    second = write(tmp_path, "second.md", "Independent state\n")
    responses.extend([(503, {"message": "offline"})] * 2)
    for key, file in (("feature/session", first), ("feature/next", second)):
        receipt = payload(memory(repository, "put", "state", key, "--file", file))
        assert receipt["sync"] == "queued"
    initial = next(body for _, body in seen if body["key"] == "feature/session")
    before_flush = len(seen)
    responses.extend(
        [
            (409, {"code": "PT409", "message": "Version conflict"}),
            (200, {"version": 1, "kind": "state", "key": "feature/next"}),
        ]
    )

    flushed = json.loads(memory(repository, "flush").stdout)

    assert flushed["applied"] == 1
    assert flushed["conflicts"] == 1
    first_retry, second_retry = [body for _, body in seen[before_flush:]]
    assert first_retry == initial and first_retry["expected"] == 0
    assert second_retry["key"] == "feature/next"
    responses.append((409, {"code": "PT409", "message": "Version conflict"}))
    still_conflicted = json.loads(memory(repository, "flush").stdout)
    assert still_conflicted["conflicts"] == 1
    assert still_conflicted["applied"] == 0


def test_queued_task_is_not_replayed_or_listed_when_its_milestone_conflicts(
    repository, memory_api, tmp_path
):
    url, responses, seen = memory_api
    payload(use_external(repository, url=url))
    milestone = "docs/llm/milestones/01-parent.md"
    note = write(tmp_path, "parent.md", "# Parent milestone\n")
    offline = (503, {"message": "offline"})
    responses.append(offline)
    queued = payload(memory(repository, "put", "milestone", milestone, "--file", note))
    assert queued["sync"] == "queued"

    def native(*args):
        return subprocess.run(
            [
                sys.executable,
                "-B",
                "-m",
                "enki.tasks",
                *args,
                "--root",
                str(repository),
            ],
            env=dict(os.environ, PYTHONPATH=str(REPO_ROOT / "src")),
            capture_output=True,
            text=True,
            check=False,
            timeout=15,
        )

    responses.extend([offline] * 3)
    task = payload(
        native(
            "create",
            "--title",
            "Depends on parent",
            "--description",
            "Child task",
            "--acceptance",
            "Parent is confirmed",
            "--milestone",
            "01",
        )
    )
    assert task["sync"] == "queued"
    assert task["task"]["milestone"] == milestone
    responses.clear()
    conflict = (409, {"code": "PT409", "message": "Version conflict"})
    responses.extend([conflict, conflict])

    flush = json.loads(memory(repository, "flush").stdout)
    assert flush["conflicts"] == 1 and flush["applied"] == 0
    responses.clear()
    responses.append((200, {"tasks": [], "documents": []}))
    assert payload(native("list"))["tasks"] == []
    writes = [request for route, request in seen if route.endswith("/repository_apply")]
    assert writes and {request["action"] for request in writes} == {"milestone"}


def bind_from_remote(repo, *args, url="https://memory.example"):
    return memory(repo, "use", "external", "--url", url, *args)


@pytest.fixture(autouse=True)
def user_git_config(tmp_path, monkeypatch):
    config = tmp_path / "user.gitconfig"
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    monkeypatch.setenv("ENKI_MEMORY_AUTOSYNC", "0")
    return config


def test_memory_server_default_can_be_managed_outside_git(tmp_path, user_git_config):
    def server(*args):
        return enki("memory", "server", *args, cwd=tmp_path)

    assert payload(server("show")) == {"url": None}
    expected = {"url": "https://memory.example/api"}
    assert payload(server("set", expected["url"] + "/")) == expected
    assert payload(server("show")) == expected
    assert (
        git(
            tmp_path,
            "config",
            "--file",
            str(user_git_config),
            "--get",
            "enki.memoryurl",
        )
        == expected["url"]
    )
    assert server("set", "https://user:password@memory.example/api").returncode == 2
    assert payload(server("show")) == expected
    assert payload(server("unset")) == {"url": None}
    assert payload(server("show")) == {"url": None}


@pytest.mark.parametrize("upper", [None, "https://upper.example"])
def test_memory_server_unset_does_not_expose_lower_global_value(
    tmp_path, monkeypatch, capsys, upper
):
    lower = "https://lower.example"
    writable = {} if upper is None else {"url": upper}

    def layered_git(_root, *args, **_kwargs):
        if args == ("config", "--global", "--get", "enki.memoryurl"):
            return writable.get("url", lower)
        if args == ("config", "--global", "--unset-all", "enki.memoryurl"):
            writable.pop("url", None)
            return None
        if args[:-1] == ("config", "--global", "--replace-all", "enki.memoryurl"):
            writable["url"] = args[-1]
            return None
        if args == ("config", "--local", "--get", "enki.memory"):
            return json.dumps({"mode": "external", "project": "team/atlas"})
        pytest.fail(f"Unexpected Git arguments: {args!r}")

    monkeypatch.setattr(memory_command, "git", layered_git)

    def command(*args):
        code = cli.main(["memory", *args])
        return code, json.loads(capsys.readouterr().out)

    assert command("server", "show") == (0, {"url": upper or lower})
    assert command("server", "unset") == (0, {"url": None})
    assert command("server", "show") == (0, {"url": None})
    code, error = command("status", "--root", str(tmp_path))
    assert code == 2 and "memory server set" in error["error"]


def test_external_clones_follow_current_user_default_without_storing_url(
    repository, memory_api, tmp_path
):
    url, responses, seen = memory_api
    clone = tmp_path / "independent"
    git(repository, "clone", "--quiet", str(repository), str(clone))
    origin = "https://git.example.test/Team/Atlas.git"
    git(repository, "remote", "add", "origin", origin)
    git(clone, "remote", "set-url", "origin", origin)
    payload(enki("memory", "server", "set", url, cwd=tmp_path))
    assert payload(memory(repository, "status")) == {"mode": "local"}

    active = payload(memory(repository, "use", "external"))
    assert payload(memory(clone, "use", "external")) == active
    assert active["mode"] == "external" and active["url"] == url.rstrip("/")
    for checkout in (repository, clone):
        stored = json.loads(git(checkout, "config", "--local", "--get", "enki.memory"))
        assert stored["mode"] == "external" and stored["project"] == active["project"]
        assert "url" not in stored

    new_url = url.replace("/api/", "/next/")
    git(clone, "config", "--local", "enki.memoryurl", url.replace("/api/", "/local/"))
    responses.extend([(200, [{"id": "OLD"}]), (200, [{"id": "NEW"}])])
    assert payload(memory(repository, "recall")) == [{"id": "OLD"}]
    payload(enki("memory", "server", "set", new_url, cwd=tmp_path))
    for checkout in (repository, clone):
        assert payload(memory(checkout, "status")) == active | {
            "url": new_url.rstrip("/")
        }
    assert payload(memory(clone, "recall")) == [{"id": "NEW"}]
    saved = git(clone, "config", "--local", "--get", "enki.memory")
    payload(enki("memory", "server", "unset", cwd=tmp_path))
    no_server = memory(clone, "recall")
    assert no_server.returncode == 2, no_server.stdout + no_server.stderr
    assert "memory server set" in json.loads(no_server.stdout)["error"]
    assert git(clone, "config", "--local", "--get", "enki.memory") == saved
    assert [path for path, _ in seen] == ["/api/rpc/recall", "/next/rpc/recall"]
    assert {request["p"] for _, request in seen} == {active["project"]}


def test_repo_pinned_server_ignores_default_changes_and_failed_activation(
    repository, memory_api, tmp_path
):
    url, responses, seen = memory_api
    # This is the on-disk setting produced by earlier releases.
    pinned = {"mode": "external", "project": "team/atlas", "url": url.rstrip("/")}
    git(repository, "config", "--local", "enki.memory", json.dumps(pinned))
    payload(enki("memory", "server", "set", "https://example.test/one", cwd=tmp_path))
    assert payload(memory(repository, "status")) == pinned
    payload(enki("memory", "server", "set", "https://example.test/two", cwd=tmp_path))
    assert payload(memory(repository, "status")) == pinned
    assert payload(memory(repository, "use", "external", "--project", "existing")) == {
        "mode": "external",
        "project": "existing",
        "url": "https://example.test/two",
    }
    assert (
        payload(use_external(repository, url=url, project=pinned["project"])) == pinned
    )
    assert payload(enki("memory", "server", "unset", cwd=tmp_path)) == {"url": None}

    fails = memory(repository, "use", "external", "--project", "missing-default")
    assert fails.returncode == 2, fails.stdout + fails.stderr
    message = json.loads(fails.stdout)["error"]
    assert "--url" in message or "memory server set" in message
    assert payload(memory(repository, "status")) == pinned

    responses.append((200, []))
    assert payload(memory(repository, "recall")) == []
    assert [(path, body["p"]) for path, body in seen] == [
        ("/api/rpc/recall", pinned["project"])
    ]


@pytest.mark.parametrize("forge", ["github.com", "gitlab.com"])
def test_equivalent_forge_origin_urls_bind_independent_clones_to_same_project(
    repository, tmp_path, forge
):
    clone = tmp_path / "clone"
    git(repository, "clone", "--quiet", str(repository), str(clone))
    git(
        repository,
        "remote",
        "add",
        "origin",
        f"https://{forge.upper()}:443/Team/Atlas.git/",
    )
    git(clone, "remote", "set-url", "origin", f"git@{forge}:Team/Atlas")
    git(clone, "commit", "--allow-empty", "--quiet", "-m", "New clone revision")
    git(clone, "switch", "--quiet", "--detach")

    left = payload(bind_from_remote(repository))
    right = payload(bind_from_remote(clone))
    assert left == right == payload(memory(clone, "status"))
    assert re.fullmatch(r"repo-v1-[0-9a-f]{64}", left["project"])


def test_forge_normalization_preserves_repository_boundaries(
    repository,
):
    baseline = "https://github.com/Team/Atlas"
    git(repository, "remote", "add", "origin", baseline)
    original = payload(bind_from_remote(repository))["project"]

    for form in (
        "https://github.com:443/Team/Atlas.git",
        "ssh://git@github.com:22/Team/Atlas/",
        "git@github.com:/Team/Atlas.git",
    ):
        git(repository, "remote", "set-url", "origin", form)
        assert payload(bind_from_remote(repository))["project"] == original, form

    distinct = {original}
    for remote in (
        "https://github.com:8443/Team/Atlas",
        "https://github.com:22/Team/Atlas",
        "https://github.com/Else/Atlas",
        "https://github.com/Team/atlas",
        "https://gitlab.com/Team/Atlas",
    ):
        git(repository, "remote", "set-url", "origin", remote)
        project = payload(bind_from_remote(repository))["project"]
        assert project not in distinct, remote
        distinct.add(project)


def test_generic_ssh_remote_preserves_login_path_and_transport(repository):
    baseline = "ssh://alice@git.example.test/Team/Atlas.git"
    git(repository, "remote", "add", "origin", baseline)
    original = payload(bind_from_remote(repository))["project"]

    for form in (
        "ssh://alice@git.example.test:22/Team/Atlas.git",
        "ssh://alice@git%2eexample.test/Team/Atlas.git",
        "alice@GIT.EXAMPLE.TEST:/Team/Atlas.git",
    ):
        git(repository, "remote", "set-url", "origin", form)
        assert payload(bind_from_remote(repository))["project"] == original, form

    distinct = {original}
    for remote in (
        "alice@git.example.test:Team/Atlas.git",
        "bob@git.example.test:Team/Atlas.git",
        "ssh://bob@git.example.test/Team/Atlas.git",
        "ssh://alice@git.example.test/Team/Atlas",
        "ssh://alice@git.example.test/Team/Atlas.git/",
        "ssh://alice@git.example.test:2222/Team/Atlas.git",
        "https://git.example.test/Team/Atlas.git",
    ):
        git(repository, "remote", "set-url", "origin", remote)
        project = payload(bind_from_remote(repository))["project"]
        assert project not in distinct, remote
        distinct.add(project)


@pytest.mark.parametrize(
    "remote",
    [
        "ssh://ali%00ce@git.example.test/Team/Atlas.git",
        "ssh://alice@git.example.test/Team/Atlas%00.git",
    ],
)
def test_escaped_null_in_ssh_remote_does_not_replace_active_binding(repository, remote):
    initial = payload(use_external(repository))
    git(repository, "remote", "add", "origin", remote)

    assert bind_from_remote(repository).returncode != 0
    assert payload(memory(repository, "status")) == initial


@pytest.mark.parametrize(
    ("transport", "port"), [("http", 80), ("https", 443), ("git", 9418)]
)
def test_generic_remote_canonicalizes_ipv6_and_default_port(
    repository, transport, port
):
    git(
        repository,
        "remote",
        "add",
        "origin",
        f"{transport}://[2001:0DB8:0:0:0:0:0:2]:{port}/Team/Atlas.git",
    )
    original = payload(bind_from_remote(repository))["project"]
    git(
        repository,
        "remote",
        "set-url",
        "origin",
        f"{transport}://[2001:db8::2]/Team/Atlas.git",
    )
    assert payload(bind_from_remote(repository))["project"] == original


def test_unborn_repository_uses_first_configured_fetch_url_and_supports_remote_choice(
    tmp_path,
):
    git(tmp_path, "init", "--quiet", "-b", "unborn")
    git(
        tmp_path,
        "config",
        "--local",
        "--add",
        "remote.origin.url",
        "https://git.example.test/Team/Atlas.git",
    )
    git(
        tmp_path,
        "config",
        "--local",
        "--add",
        "remote.origin.url",
        "https://git.example.test/Team/Second.git",
    )
    git(
        tmp_path,
        "config",
        "--local",
        "remote.origin.pushurl",
        "https://git.example.test/Team/Push.git",
    )
    git(
        tmp_path,
        "config",
        "--local",
        "url.ssh://git@mirror.example.test/.insteadOf",
        "https://git.example.test/",
    )
    git(
        tmp_path,
        "remote",
        "add",
        "upstream",
        "https://GIT.EXAMPLE.TEST:443/Team/Atlas.git",
    )
    git(tmp_path, "remote", "add", "fork", "https://git.example.test/Fork/Atlas.git")

    origin = payload(bind_from_remote(tmp_path))
    assert payload(bind_from_remote(tmp_path, "--remote", "upstream")) == origin
    fork = payload(bind_from_remote(tmp_path, "--remote", "fork"))
    assert fork["project"] != origin["project"]
    assert payload(memory(tmp_path, "status")) == fork
    assert memory(tmp_path, "use", "local", "--remote", "upstream").returncode != 0
    assert bind_from_remote(tmp_path, "--remote", "missing").returncode != 0
    assert (
        bind_from_remote(
            tmp_path, "--remote", "upstream", "--project", "existing"
        ).returncode
        != 0
    )
    assert payload(memory(tmp_path, "status")) == fork


def test_explicit_project_remains_opaque_without_a_supported_remote(
    repository, tmp_path
):
    expected = {
        "mode": "external",
        "url": "https://memory.example/api",
        "project": " existing/team:Атлас ",
    }
    assert payload(use_external(repository, project=expected["project"])) == expected

    assert bind_from_remote(repository).returncode != 0
    git(repository, "remote", "add", "origin", str(tmp_path / "local"))
    for unsupported in (
        str(tmp_path / "local"),
        "file:///tmp/local.git",
        "https:///Team/Atlas",
        "https://git.example.test:invalid/Team/Atlas",
    ):
        git(repository, "remote", "set-url", "origin", unsupported)
        assert bind_from_remote(repository).returncode != 0, unsupported
        assert payload(memory(repository, "status")) == expected
        assert (
            payload(use_external(repository, project=expected["project"])) == expected
        )


def test_rpc_keeps_saved_identity_after_changing_remote_and_branch(
    repository, memory_api
):
    url, responses, seen = memory_api
    git(
        repository, "remote", "add", "origin", "https://git.example.test/Team/Atlas.git"
    )
    original = payload(bind_from_remote(repository, url=url))
    git(
        repository,
        "remote",
        "set-url",
        "origin",
        "https://git.example.test/Fork/Atlas.git",
    )
    git(repository, "switch", "--quiet", "-c", "refs-preview")
    record = {"task": {"id": "T-013"}}
    responses.extend([(200, []), (200, record)])

    assert payload(memory(repository, "status")) == original
    assert payload(memory(repository, "recall")) == []
    assert payload(memory(repository, "context", "T-013")) == record
    assert seen == [
        (
            "/api/rpc/recall",
            {
                "p": original["project"],
                "on_branch": "refs-preview",
                "include_other_branches": False,
            },
        ),
        ("/api/rpc/context", {"p": original["project"], "task_key": "T-013"}),
    ]
    assert (
        payload(bind_from_remote(repository, url=url))["project"] != original["project"]
    )


def test_memory_mode_persists_from_nested_path_between_invocations(repository):
    nested = repository / "src"

    assert payload(enki("memory", "status", cwd=nested)) == {"mode": "local"}
    expected = {
        "mode": "external",
        "url": "https://memory.example/api",
        "project": "team.atlas-1",
    }
    assert payload(use_external(nested)) == expected
    assert payload(memory(repository, "status")) == expected
    assert (
        json.loads(git(repository, "config", "--local", "--get", "enki.memory"))
        == expected
    )
    assert git(repository, "status", "--short") == ""
    assert payload(memory(nested, "use", "local")) == {"mode": "local"}
    assert payload(memory(repository, "status")) == {"mode": "local"}


def test_mode_shared_by_worktree_and_independent_in_clone(repository, tmp_path):
    expected = payload(use_external(repository))
    worktree = tmp_path / "worktree"
    clone = tmp_path / "clone"
    git(repository, "worktree", "add", "--quiet", "-b", "feat/preview", str(worktree))
    git(repository, "clone", "--quiet", str(repository), str(clone))

    assert payload(memory(worktree, "status")) == expected
    assert payload(memory(clone, "status")) == {"mode": "local"}
    assert payload(memory(worktree, "use", "local")) == {"mode": "local"}
    assert payload(memory(repository, "status")) == {"mode": "local"}


@pytest.mark.parametrize("installer", ["cli", "standalone"])
@pytest.mark.parametrize("linked", [False, True])
def test_install_and_update_preserve_memory_mode_and_ship_standalone_helper(
    repository, installer, linked, tmp_path
):
    expected = payload(use_external(repository))
    if linked:
        worktree = tmp_path / "linked"
        git(repository, "worktree", "add", "--quiet", "-b", "preview", str(worktree))
        repository = worktree
    for action in ("install", "update"):
        if installer == "cli":
            result = enki(action, repository, "--source-dir", REPO_ROOT)
        else:
            result = subprocess.run(
                [
                    sys.executable,
                    "-I",
                    "-B",
                    str(REPO_ROOT / "scripts/sync_agent_flow.py"),
                    str(repository),
                    "--source-dir",
                    str(REPO_ROOT),
                ],
                capture_output=True,
                text=True,
                check=False,
                timeout=15,
            )
        assert result.returncode == 0, result.stderr + result.stdout

    helper = repository / ".enki/memory.py"
    assert helper.read_bytes() == (REPO_ROOT / "src/enki/memory.py").read_bytes()
    result = subprocess.run(
        [sys.executable, "-I", "-B", str(helper), "status", "--root", str(repository)],
        capture_output=True,
        text=True,
        check=False,
        timeout=15,
    )
    assert payload(result) == expected
    assert payload(memory(repository, "status")) == expected


@pytest.mark.parametrize(
    "args",
    [
        ("use", "external"),
        ("use", "external", "--url", "https://memory.example"),
        ("use", "external", "--project", "atlas"),
        ("use", "external", "--url", "file:///tmp/api", "--project", "atlas"),
        (
            "use",
            "external",
            "--url",
            "https://name:password@memory.example",
            "--project",
            "atlas",
        ),
        (
            "use",
            "external",
            "--url",
            "https://memory.example?q=yes",
            "--project",
            "atlas",
        ),
        (
            "use",
            "external",
            "--url",
            "https://memory.example#api",
            "--project",
            "atlas",
        ),
        ("use", "external", "--url", "https://memory.example", "--project", "  "),
        ("use", "local", "--project", "atlas"),
        ("use", "local", "--url", "https://memory.example"),
    ],
)
def test_bad_configuration_does_not_replace_active_binding(repository, args):
    expected = payload(use_external(repository))
    assert memory(repository, *args).returncode != 0
    assert payload(memory(repository, "status")) == expected


def test_corrupt_config_is_an_error(repository):
    git(repository, "config", "--local", "enki.memory", "corrupt")
    assert memory(repository, "status").returncode != 0
    assert git(repository, "config", "--local", "--get", "enki.memory") == "corrupt"
    assert payload(memory(repository, "use", "local")) == {"mode": "local"}


def test_recall_and_context_use_saved_project_in_separate_processes(
    repository, memory_api
):
    url, responses, seen = memory_api
    git(repository, "switch", "--quiet", "-c", "feat/preview")
    decisions = [
        {"id": "ADR-032", "scope": "project"},
        {"id": "EXP-057", "scope": "branch"},
    ]
    context = {"task": {"id": "T-013", "status": "in_progress"}}
    responses.extend([(200, decisions[:1]), (200, decisions), (200, context)])
    payload(use_external(repository, url=url, project="team/atlas"))

    assert payload(memory(repository, "recall")) == decisions[:1]
    assert payload(memory(repository, "recall", "--all-branches")) == decisions
    assert payload(memory(repository, "context", "T-013")) == context
    assert seen == [
        (
            "/api/rpc/recall",
            {
                "p": "team/atlas",
                "on_branch": "feat/preview",
                "include_other_branches": False,
            },
        ),
        (
            "/api/rpc/recall",
            {
                "p": "team/atlas",
                "on_branch": "feat/preview",
                "include_other_branches": True,
            },
        ),
        ("/api/rpc/context", {"p": "team/atlas", "task_key": "T-013"}),
    ]


def test_external_failure_is_explicit_and_never_switches_mode(repository, memory_api):
    url, responses, seen = memory_api
    responses.extend([(503, {"message": "unavailable"}), (200, None)])
    assert memory(repository, "recall").returncode != 0
    assert not seen

    expected = payload(use_external(repository, url=url))
    assert memory(repository, "recall").returncode != 0
    assert memory(repository, "context", "T-013").returncode == 2
    assert payload(memory(repository, "status")) == expected
    assert [path for path, _ in seen] == ["/api/rpc/recall", "/api/rpc/context"]


def test_export_dry_run_selects_project_knowledge_without_http(repository, memory_api):
    url, _, seen = memory_api
    payload(use_external(repository, url=url))
    sources = {
        "docs/llm/decisions/0012-queue.md": "# Queue\n\nUse the transactional outbox.\n",
        "docs/llm/audit/storage.md": "# Storage review\n\nObserved at commit abcdef0.\n",
        "docs/llm/tech-debt.md": "# Debt\n\nRemove legacy ingestion adapter.\n",
    }
    for path, body in sources.items():
        write(repository, path, body)
    template = REPO_ROOT / "flows/agent-pipeline/templates"
    for path in (
        "docs/llm/decisions/0000-template.md",
        "docs/llm/decisions/0001-semantic-agent-boundaries.md",
        "docs/llm/audit/README.md",
    ):
        write(repository, path, (template / path).read_text())
    write(repository, "docs/llm/audit/empty.md", "  \n")
    write(repository, "docs/llm/milestones/01.md", "# Work in progress\n")

    result = payload(memory(repository, "export", "--dry-run"))
    assert result["project"] == "team.atlas-1"
    assert result["dry_run"] is True
    assert {entry["source"] for entry in result["entries"]} == sources.keys()
    assert all(entry["status"] == "ready" for entry in result["entries"])
    assert not seen


def test_export_requires_external_mode_even_for_dry_run(repository):
    write(repository, "docs/llm/tech-debt.md", "# Local note\n")
    result = memory(repository, "export", "--dry-run")
    assert result.returncode == 2, result.stdout + result.stderr
    assert "external" in json.loads(result.stdout)["error"].lower()


def test_export_explicit_document_publishes_utf8_with_worktree_provenance(
    repository, memory_api
):
    url, responses, seen = memory_api
    expected_body = "# Ревизия\r\n\r\nЗнание из рабочего дерева.\r\n"
    path = "docs/llm/manual-note.md"
    file = write(repository, path, "# Earlier text\n")
    git(repository, "add", path)
    git(repository, "commit", "--quiet", "-m", "Earlier evidence")
    head = git(repository, "rev-parse", "HEAD")
    file.write_bytes(expected_body.encode("utf-8"))
    write(repository, "docs/llm/tech-debt.md", "# Default choice ignored by --file\n")
    payload(use_external(repository, url=url))
    responses.append((200, 1))

    answer = payload(memory(repository, "export", "--file", path))
    assert answer["project"] == "team.atlas-1"
    assert answer["dry_run"] is False
    (entry,) = answer["entries"]
    assert entry["source"] == path and entry["status"] == "published"
    assert entry["id"].startswith("local-doc-")
    ((route, request),) = seen
    assert route == "/api/rpc/publish"
    assert request["p"] == answer["project"]
    assert request["key"] == entry["id"]
    assert request["expected"] == 0
    assert request["kind"] == "finding"
    assert request["disposition"] == "observed"
    assert request["scope"] == "project" and request["branch"] == ""
    assert request["body"] == expected_body
    assert request["revision"] == head
    assert path in request["source"]
    assert hashlib.sha256(file.read_bytes()).hexdigest() in request["source"]
    assert "worktree" in request["source"].lower()


def test_export_retry_preserves_existing_record_and_reports_changed_body(
    repository, memory_api
):
    url, responses, seen = memory_api
    path = "docs/llm/tech-debt.md"
    body = "# Existing knowledge\n"
    local = write(repository, path, body)
    payload(use_external(repository, url=url))
    responses.append((200, 1))
    first = payload(memory(repository, "export"))["entries"][0]
    saved = {
        "id": first["id"],
        "version": 1,
        "kind": "finding",
        "scope": "project",
        "branch": "",
        "body": body,
        "disposition": "observed",
        "source": "different provenance from a previous import",
    }

    responses.extend([(409, {"code": "PT409"}), (200, [saved])])
    retry = payload(memory(repository, "export"))["entries"][0]
    assert retry["id"] == first["id"] and retry["status"] == "unchanged"
    local.write_text("# Revised text has to be resolved manually\n")
    responses.extend([(409, {"code": "PT409"}), (200, [saved])])

    result = memory(repository, "export")
    assert result.returncode == 2, result.stdout + result.stderr
    conflict = json.loads(result.stdout)["entries"][0]
    assert conflict["id"] == first["id"] and conflict["status"] == "conflict"
    assert [urlsplit(route).path for route, _ in seen] == [
        "/api/rpc/publish",
        "/api/rpc/publish",
        "/api/rpc/recall",
        "/api/rpc/publish",
        "/api/rpc/recall",
    ]
    for route, request in seen:
        assert request["p"] == "team.atlas-1"
        if route.endswith("/publish"):
            assert request["key"] == first["id"] and request["expected"] == 0
        else:
            assert parse_qs(urlsplit(route).query)["id"] == [f"eq.{first['id']}"]
            assert request["include_other_branches"] is True


@pytest.mark.parametrize(
    "selection", ["parent", "absolute", "symlink", "symlink-parent"]
)
def test_export_rejects_escaping_or_symlink_selection_before_publish(
    repository, memory_api, tmp_path, selection
):
    url, _, seen = memory_api
    safe = "docs/llm/decisions/a.md"
    write(repository, safe, "# Safe decision\n")
    outside = write(tmp_path, "outside.md", "# Outside the Git repository\n")
    file_link = repository / "linked.md"
    file_link.symlink_to(outside)
    dir_link = repository / "linked-dir"
    dir_link.symlink_to(outside.parent, target_is_directory=True)
    unsafe = {
        "parent": "../outside.md",
        "absolute": str(outside),
        "symlink": "linked.md",
        "symlink-parent": "linked-dir/outside.md",
    }[selection]
    payload(use_external(repository, url=url))

    result = memory(repository, "export", "--file", safe, "--file", unsafe)
    assert result.returncode == 2, result.stdout + result.stderr
    assert json.loads(result.stdout)["error"]
    assert not seen


def test_export_retains_partial_results_when_api_becomes_unavailable(
    repository, memory_api
):
    url, responses, seen = memory_api
    names = [f"docs/llm/decisions/{name}.md" for name in ("a", "b", "c")]
    bodies = [f"# {path}\r\n" for path in names]
    for path, body in zip(names, bodies, strict=True):
        write(repository, path).write_bytes(body.encode("utf-8"))
    payload(use_external(repository, url=url))
    responses.extend([(200, 1), (503, {"message": "unavailable"})])

    entries = payload(memory(repository, "export"))["entries"]
    assert {entry["source"]: entry["status"] for entry in entries} == {
        names[0]: "published",
        names[1]: "queued",
        names[2]: "queued",
    }
    assert len(seen) == 2

    for path in names[1:]:
        write(repository, path, "# Edited after queuing\n")
    responses.extend([(200, 1), (200, 1)])

    flushed = payload(memory(repository, "flush"))
    assert flushed["applied"] == 2
    assert flushed["pending"] == flushed["conflicts"] == 0
    assert [route for route, _ in seen] == ["/api/rpc/publish"] * 4
    original_order = (0, 1, 1, 2)
    assert [request["key"] for _, request in seen] == [
        entries[index]["id"] for index in original_order
    ]
    assert [request["body"] for _, request in seen] == [
        bodies[index] for index in original_order
    ]
    assert seen[1] == seen[2]


def test_export_coordinator_uses_only_fresh_evidence_from_selected_repository(
    repository, memory_api, tmp_path
):
    url, responses, seen = memory_api
    root = tmp_path / "coordinator"
    root.mkdir()
    payload(enki("project", "init", root))
    other = tmp_path / "other-repo"
    git(repository, "clone", "--quiet", str(repository), str(other))
    fresh_source = "src/schema.txt"
    stale_source = "src/older.txt"
    stale_file = write(repository, stale_source, "Evidence available at capture\n")
    for key, repo, source, claim in (
        ("here", repository, fresh_source, "The selected repo owns this fact."),
        ("elsewhere", other, fresh_source, "Different repo at the same commit."),
        ("stale", repository, stale_source, "Evidence changed after capture."),
    ):
        payload(
            enki(
                "project",
                "knowledge",
                "set",
                key,
                "--root",
                root,
                "--claim",
                claim,
                "--repo",
                repo,
                "--source",
                source,
            )
        )
    stale_file.write_text("Updated evidence\n")
    db = root / ".enki/project.sqlite3"
    original_db = db.read_bytes()
    payload(use_external(repository, url=url))
    responses.append((200, 1))

    answer = payload(memory(repository, "export", "--coordinator", root))
    assert len(answer["entries"]) == 2
    entries = {entry["source"]: entry for entry in answer["entries"]}
    assert entries.keys() == {fresh_source, stale_source}
    entry = entries[fresh_source]
    assert entry["id"].startswith("local-claim-") and entry["status"] == "published"
    assert entries[stale_source]["status"] == "skipped"
    assert entries[stale_source]["reason"]
    ((route, request),) = seen
    assert route == "/api/rpc/publish"
    assert request["key"] == entry["id"]
    assert "The selected repo owns this fact." in request["body"]
    assert fresh_source in request["source"]
    assert request["revision"] == git(repository, "rev-parse", "HEAD")
    assert db.read_bytes() == original_db


@pytest.mark.parametrize("change", ["evidence", "revision"])
def test_export_coordinator_does_not_conflate_same_claim_with_changed_evidence(
    repository, memory_api, tmp_path, change
):
    url, responses, seen = memory_api
    root = tmp_path / "coordinator"
    root.mkdir()
    payload(enki("project", "init", root))
    source = "src/schema.txt"
    claim = "The selected repo owns this fact."

    def refresh_claim():
        payload(memory(repository, "use", "local"))
        payload(
            enki(
                "project",
                "knowledge",
                "set",
                "here",
                "--root",
                root,
                "--claim",
                claim,
                "--repo",
                repository,
                "--source",
                source,
            )
        )

    refresh_claim()
    payload(use_external(repository, url=url))
    responses.append((200, 1))
    first = payload(memory(repository, "export", "--coordinator", root))["entries"][0]
    original = seen[0][1]
    existing = {**original, "id": first["id"], "version": 1}
    if change == "evidence":
        (repository / source).write_text("Refreshed evidence at the same HEAD\n")
    else:
        git(repository, "commit", "--allow-empty", "--quiet", "-m", "New revision")
    refresh_claim()
    payload(use_external(repository, url=url))
    responses.extend([(409, {"code": "PT409"}), (200, [existing])])

    result = memory(repository, "export", "--coordinator", root)
    assert result.returncode == 2, result.stdout + result.stderr
    (entry,) = json.loads(result.stdout)["entries"]
    assert entry["id"] == first["id"] and entry["status"] == "conflict"
    attempted = seen[1][1]
    assert attempted["body"] == original["body"]
    field = "source" if change == "evidence" else "revision"
    assert attempted[field] != original[field]


def test_export_handles_git_root_path_with_trailing_space(repository):
    root = repository.with_name("atlas ")
    repository.rename(root)
    source = "docs/llm/tech-debt.md"
    write(root, source, "# Local knowledge\n")
    payload(use_external(root))

    answer = payload(memory(root / "src", "export", "--dry-run"))
    (entry,) = answer["entries"]
    assert entry["source"] == source and entry["status"] == "ready"


def test_complete_submits_only_clean_published_revision(
    repository, memory_api, tmp_path
):
    url, responses, seen = memory_api
    settings = payload(use_external(repository, url=url))
    origin = tmp_path / "origin.git"
    origin.mkdir()
    git(origin, "init", "--quiet", "--bare")
    git(repository, "remote", "add", "evidence", str(origin))
    git(repository, "push", "--quiet", "evidence", "refs/heads/main")
    revision = git(repository, "rev-parse", "HEAD")
    remote_before = git(origin, "rev-parse", "refs/heads/main")
    fields = {
        "run_key": str(uuid4()),
        "event_key": str(uuid4()),
        "expected": 2,
        "detail": "Verification and review passed",
        "verification": "Regression suite passed",
        "publications": [],
    }
    request = write(tmp_path, "request.json", json.dumps(fields))
    arguments = (
        "complete",
        request,
        "--remote",
        "evidence",
        "--published-ref",
        "refs/heads/main",
    )
    receipt = {
        "status": "done",
        "task_id": "T-001",
        "run_id": fields["run_key"],
        "version": 3,
        "revision": revision,
        "evidence_ref": "refs/heads/main",
        "knowledge": [],
    }
    responses.append((200, receipt))

    assert payload(memory(repository, *arguments)) == receipt
    assert seen == [
        (
            "/api/rpc/complete_task",
            fields
            | {
                "p": settings["project"],
                "revision": revision,
                "evidence_ref": "refs/heads/main",
            },
        ),
    ]

    dirty = write(
        repository, "untracked.txt", "Change absent from the published commit"
    )
    result = memory(repository, *arguments)
    assert result.returncode == 2, result.stdout + result.stderr
    dirty.unlink()
    git(repository, "commit", "--allow-empty", "--quiet", "-m", "Unpublished revision")
    result = memory(repository, *arguments)
    assert result.returncode == 2, result.stdout + result.stderr
    assert len(seen) == 1
    assert git(origin, "rev-parse", "refs/heads/main") == remote_before


def test_complete_refuses_dirty_submodule_even_when_local_config_hides_it(
    repository, memory_api, tmp_path
):
    url, responses, seen = memory_api
    component = tmp_path / "component"
    component.mkdir()
    git(component, "init", "--quiet", "-b", "main")
    write(component, "fixture.txt", "Published content\n")
    git(component, "add", ".")
    git(component, "commit", "--quiet", "-m", "Component baseline")

    submodule = "modules/proof"
    git(
        repository,
        "-c",
        "protocol.file.allow=always",
        "submodule",
        "add",
        "--quiet",
        str(component),
        submodule,
    )
    git(repository, "commit", "--quiet", "-m", "Pin evidence submodule")
    origin = tmp_path / "origin.git"
    origin.mkdir()
    git(origin, "init", "--quiet", "--bare")
    git(repository, "remote", "add", "origin", str(origin))
    git(repository, "push", "--quiet", "origin", "refs/heads/main")
    settings = payload(use_external(repository, url=url))
    assert settings["mode"] == "external"
    git(repository, "config", "--local", f"submodule.{submodule}.ignore", "all")
    write(repository, f"{submodule}/fixture.txt", "Unpublished content\n")
    assert not git(repository, "status", "--porcelain")
    assert submodule in git(
        repository, "status", "--porcelain", "--ignore-submodules=none"
    )

    fields = {
        "run_key": str(uuid4()),
        "event_key": str(uuid4()),
        "expected": 2,
        "detail": "Verification completed",
        "verification": "Regression suite passed",
        "publications": [],
    }
    request = write(tmp_path, "request.json", json.dumps(fields))
    responses.append((200, {"status": "done"}))

    result = memory(
        repository, "complete", request, "--published-ref", "refs/heads/main"
    )

    assert result.returncode == 2, result.stdout + result.stderr
    assert "clean" in json.loads(result.stdout)["error"].lower()
    assert not seen
