"""Process and source evidence shared by the standalone pilot harnesses."""

import hashlib
import json
import os
import signal
import subprocess
import sys
import time


def _wait_for_group(proc, deadline):
    try:
        proc.wait(timeout=max(0, deadline - time.monotonic()))
    except subprocess.TimeoutExpired:
        return False
    # A reaped leader does not imply that its private group has exited.
    while True:
        try:
            os.killpg(proc.pid, 0)
        except ProcessLookupError:
            return True
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return False
        time.sleep(min(0.1, remaining))


def communicate_with_shutdown(proc, prompt, timeout, grace=15):
    """Return (timed_out, cleanup_error) for a child started in a new session."""
    try:
        proc.communicate(prompt, timeout=timeout)
    except subprocess.TimeoutExpired:
        if proc.pid <= 1 or proc.pid == os.getpgrp():
            return True, "Cannot signal a process group that is not private"
        for sig in (signal.SIGTERM, signal.SIGKILL):
            deadline = time.monotonic() + grace
            try:
                try:
                    os.killpg(proc.pid, sig)
                except ProcessLookupError:
                    pass
                if _wait_for_group(proc, deadline):
                    return True, None
            except OSError as exc:
                return True, f"Could not confirm process group shutdown after {sig.name}: {exc}"
        return True, "Could not confirm process group shutdown by the SIGKILL deadline"
    return False, None


def source_cli(distro, python=sys.executable):
    """Run the pinned package with the current interpreter's isolated mode."""
    invocation = (
        "import runpy, sys; sys.path.insert(0, sys.argv.pop(1)); "
        "runpy.run_module('enki.cli', run_name='__main__', alter_sys=True)"
    )
    return [python, "-I", "-B", "-c", invocation, str(distro.resolve() / "src")]


def read_transcript(path):
    """Keep complete JSONL events when the final record was cut short."""
    events = []
    with path.open("rb") as stream:
        for number, line in enumerate(stream, 1):
            if not line.strip():
                continue
            try:
                events.append(json.loads(line.decode("utf-8")))
            except (UnicodeDecodeError, json.JSONDecodeError):
                if line.endswith(b"\n"):
                    raise
                return events, f"truncated JSONL record at line {number}"
    return events, None


def wait_for_reader(previous, arm, timeout=3600):
    cases = json.loads((previous / "design.json").read_text())["cases"]
    case = previous / cases[arm]
    receipt = case / "reader/process.json"
    deadline = time.monotonic() + timeout
    while True:
        try:
            process = json.loads(receipt.read_text())
        except (FileNotFoundError, json.JSONDecodeError):
            # The predecessor may still be writing its receipt.
            pass
        else:
            if process.get("cleanup_error"):
                raise RuntimeError(f"Predecessor {case} failed reader cleanup: {process['cleanup_error']}")
            return
        status_file = case / "case-status.json"
        if status_file.is_file():
            status = json.loads(status_file.read_text())
            raise RuntimeError(
                f"Predecessor {case} {status['status']} without a reader receipt: "
                f"{status.get('error', 'no reader outcome')}"
            )
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise RuntimeError(f"Predecessor {case} exceeded the reader deadline")
        time.sleep(min(3, remaining))


def source_identity(distro):
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=distro)

    listing = git("ls-tree", "-r", "-z", "HEAD")
    files = []
    for entry in listing.split(b"\0")[:-1]:
        metadata, raw_path = entry.split(b"\t", 1)
        mode, kind, object_id = metadata.decode("ascii").split()
        files.append(
            {"path": os.fsdecode(raw_path), "mode": mode, "type": kind, "object": object_id}
        )
    return {
        "commit": git("rev-parse", "HEAD").decode("ascii").strip(),
        "tree": git("rev-parse", "HEAD^{tree}").decode("ascii").strip(),
        "inventory_sha256": hashlib.sha256(listing).hexdigest(),
        "files": files,
    }
