"""Rules for the workflows that write to, and verify, the published audit trail.

The audit-log branch is only trustworthy if every writer restores it before
appending, publishes it with a normal push, and cannot race another writer.
These tests fail if a workflow that writes audit entries stops doing so.
"""

from pathlib import Path
from typing import Any, Final

import yaml

ROOT: Final = Path(__file__).resolve().parents[1]
WORKFLOWS: Final = ROOT / ".github" / "workflows"
ACTION: Final = ROOT / ".github" / "actions" / "audit-log" / "action.yml"
ACTION_REF: Final = "./.github/actions/audit-log"
# Commands that append to audit/audit.jsonl when they run.
AUDIT_WRITERS: Final = ("drift.pipeline", 'drift.cli "$command"', "drift.cli rollback")


def _load(path: Path) -> dict[str, Any]:
    return yaml.safe_load(path.read_text())


def _writer_jobs() -> list[tuple[str, dict[str, Any], dict[str, Any]]]:
    found = []
    for path in sorted(WORKFLOWS.glob("*.yml")):
        workflow = _load(path)
        for job in workflow["jobs"].values():
            scripts = "\n".join(s.get("run", "") for s in job.get("steps", []))
            if any(cmd in scripts for cmd in AUDIT_WRITERS):
                found.append((path.name, workflow, job))
    return found


def _audit_steps(job: dict[str, Any]) -> list[str]:
    return [s["with"]["mode"] for s in job["steps"] if s.get("uses") == ACTION_REF]


def test_the_writers_are_the_ones_expected() -> None:
    assert sorted(name for name, _, _ in _writer_jobs()) == [
        "drift-check.yml",
        "promote.yml",
        "rollback.yml",
    ]


def test_every_writer_restores_the_trail_before_and_publishes_after() -> None:
    for name, _, job in _writer_jobs():
        assert _audit_steps(job) == ["fetch", "publish"], name


def test_every_writer_holds_the_shared_audit_lock() -> None:
    for name, _, job in _writer_jobs():
        assert job.get("concurrency") == {"group": "audit-log", "cancel-in-progress": False}, name


def test_writers_get_contents_write_and_nothing_more() -> None:
    for name, workflow, job in _writer_jobs():
        assert workflow["permissions"] == {"contents": "write"}, name
        assert "permissions" not in job, name


def test_every_writer_keeps_a_second_copy_as_an_artifact() -> None:
    for name, _, job in _writer_jobs():
        uploads = [
            s for s in job["steps"] if str(s.get("uses", "")).startswith("actions/upload-artifact")
        ]
        assert any(s["with"]["path"].strip() == "audit/" for s in uploads), name


def test_the_audit_branch_is_never_force_pushed() -> None:
    scripts = "\n".join(s["run"] for s in _load(ACTION)["runs"]["steps"])

    assert 'git -C "$branch" push origin HEAD:refs/heads/audit-log' in scripts
    for forbidden in ("--force", "push -f", "+HEAD", "+refs/heads/audit-log:refs/heads"):
        assert forbidden not in scripts


def test_publish_checks_the_log_only_grew_before_pushing() -> None:
    publish = next(s["run"] for s in _load(ACTION)["runs"]["steps"] if "publish" in s["if"])

    assert publish.index("--extends") < publish.index("push origin")


def test_scheduled_verification_is_read_only_and_checks_every_commit() -> None:
    workflow = _load(WORKFLOWS / "audit-verify.yml")
    script = "\n".join(s.get("run", "") for s in workflow["jobs"]["verify"]["steps"])

    assert workflow["permissions"] == {"contents": "read"}
    assert "schedule" in workflow[True]  # YAML 1.1 reads the `on:` key as True
    assert "git rev-list --reverse" in script and "--extends" in script
