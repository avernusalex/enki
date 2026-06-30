"""Regression tests for the installer's per-file sync classification.

These lock the five update classes of ``sync_file`` so a future refactor cannot
silently reintroduce the data-loss bug where ``enki update`` overwrote a user's
living state (``docs/llm/STATE.md`` / ``docs/llm/tech-debt.md``).
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from enki import cli  # noqa: E402


@pytest.fixture
def repo(tmp_path: Path) -> dict[str, Path]:
    target = tmp_path / "target"
    source = tmp_path / "source.txt"
    target.mkdir()
    source.write_text("template content\n")
    return {
        "target": target,
        "source": source,
        "backup_root": target / ".enki" / "backups" / "ts",
        "reference_root": target / ".enki" / "reference" / "agent-pipeline",
    }


def _sync(repo: dict[str, Path], destination: Path, **flags: bool) -> str:
    return cli.sync_file(
        repo["source"],
        destination,
        target_root=repo["target"],
        backup_root=repo["backup_root"],
        reference_root=repo["reference_root"],
        dry_run=False,
        no_backup=False,
        **flags,
    )


def test_creates_when_absent(repo: dict[str, Path]) -> None:
    destination = repo["target"] / "docs" / "llm" / "STATE.md"

    status = _sync(repo, destination, seed=True)

    assert status == "created"
    assert destination.read_text() == "template content\n"


def test_reports_same_when_identical(repo: dict[str, Path]) -> None:
    destination = repo["target"] / "docs" / "llm" / "pipeline.md"
    destination.parent.mkdir(parents=True)
    destination.write_text("template content\n")

    status = _sync(repo, destination)

    assert status == "same"


def test_seed_file_preserves_local_edits(repo: dict[str, Path]) -> None:
    destination = repo["target"] / "docs" / "llm" / "STATE.md"
    destination.parent.mkdir(parents=True)
    destination.write_text("user edited handoff state\n")

    status = _sync(repo, destination, seed=True)

    assert status == "skipped"
    assert destination.read_text() == "user edited handoff state\n"


def test_enki_managed_file_is_overwritten(repo: dict[str, Path]) -> None:
    destination = repo["target"] / "docs" / "llm" / "pipeline.md"
    destination.parent.mkdir(parents=True)
    destination.write_text("locally diverged\n")

    status = _sync(repo, destination)

    assert status == "updated"
    assert destination.read_text() == "template content\n"


def test_project_owned_file_skips_when_diverged(repo: dict[str, Path]) -> None:
    destination = repo["target"] / "docs" / "llm" / "audit" / "product.md"
    destination.parent.mkdir(parents=True)
    destination.write_text("audited project facts\n")

    status = _sync(repo, destination, project_owned=True)

    assert status in {"skipped", "referenced", "reference_pending"}
    assert destination.read_text() == "audited project facts\n"


def test_seed_and_project_owned_is_rejected(repo: dict[str, Path]) -> None:
    destination = repo["target"] / "docs" / "llm" / "STATE.md"
    destination.parent.mkdir(parents=True)
    destination.write_text("x\n")

    with pytest.raises(RuntimeError):
        _sync(repo, destination, seed=True, project_owned=True)


def test_seed_classification_matches_constant() -> None:
    assert cli.is_seed_template(Path("docs/llm/STATE.md"))
    assert cli.is_seed_template(Path("docs/llm/tech-debt.md"))
    assert not cli.is_seed_template(Path("docs/llm/pipeline.md"))
    assert not cli.is_seed_template(Path("docs/llm/audit/product.md"))


def test_iac_audit_template_is_project_owned_not_seed() -> None:
    # Versioned project-owned vs seed are mutually exclusive (AGENTS.md #7).
    assert cli.is_project_owned_template(Path("docs/llm/audit/iac.md"))
    assert cli.is_project_owned_template(Path("docs/llm/ops/iac.md"))
    assert not cli.is_seed_template(Path("docs/llm/audit/iac.md"))
    assert not cli.is_seed_template(Path("docs/llm/ops/iac.md"))


def test_iac_audit_template_skips_when_diverged(repo: dict[str, Path]) -> None:
    destination = repo["target"] / "docs" / "llm" / "audit" / "iac.md"
    destination.parent.mkdir(parents=True)
    destination.write_text("audited IaC facts\n")

    status = _sync(repo, destination, project_owned=True)

    assert status in {"skipped", "referenced", "reference_pending"}
    assert destination.read_text() == "audited IaC facts\n"


def test_iac_ops_template_skips_when_diverged(repo: dict[str, Path]) -> None:
    destination = repo["target"] / "docs" / "llm" / "ops" / "iac.md"
    destination.parent.mkdir(parents=True)
    destination.write_text("project IaC rules\n")

    status = _sync(repo, destination, project_owned=True)

    assert status in {"skipped", "referenced", "reference_pending"}
    assert destination.read_text() == "project IaC rules\n"
