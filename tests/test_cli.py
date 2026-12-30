"""The approval CLI refuses malformed input before it touches the registry."""

import json
from pathlib import Path

import pytest

from drift import cli


@pytest.mark.parametrize("bad", ["abc", "0", "-1", "1.5", "1; rm -rf /", "", " 3"])
@pytest.mark.parametrize("command", ["approve", "reject"])
def test_version_must_be_a_positive_integer(command: str, bad: str, capsys) -> None:
    with pytest.raises(SystemExit) as exc:
        cli.main([command, bad, "--actor", "analyst", "--reason", "test"])

    assert exc.value.code == 2
    assert "positive integer" in capsys.readouterr().err


def test_valid_version_reaches_the_gate(monkeypatch) -> None:
    calls = []
    monkeypatch.setattr(cli, "_set_tracking_uri", lambda: None)
    monkeypatch.setattr(cli, "approve", lambda v, **kw: calls.append((v, kw)) or v)

    assert cli.main(["approve", "12", "--actor", "analyst", "--reason", "ok"]) == 0
    assert calls == [("12", {"actor": "analyst", "reason": "ok"})]


# --- verify-audit -----------------------------------------------------------

SAMPLE = Path(__file__).resolve().parents[1] / "docs" / "audit-trail-example.jsonl"


def _tampered(tmp_path: Path) -> Path:
    path = tmp_path / "tampered.jsonl"
    path.write_text(SAMPLE.read_text().replace("sensors 1,9,10 replaced", "nothing replaced"))
    return path


def test_verify_audit_passes_the_committed_sample(capsys) -> None:
    assert cli.main(["verify-audit", "--path", str(SAMPLE)]) == 0
    assert "7 entries verified" in capsys.readouterr().out


def test_verify_audit_fails_loudly_on_tampering(tmp_path: Path, capsys) -> None:
    code = cli.main(["verify-audit", "--path", str(_tampered(tmp_path))])

    assert code == cli.EXIT_AUDIT_INVALID
    assert "AUDIT VERIFICATION FAILED" in capsys.readouterr().err


def test_verify_audit_fails_on_a_missing_log(tmp_path: Path) -> None:
    code = cli.main(["verify-audit", "--path", str(tmp_path / "absent.jsonl")])

    assert code == cli.EXIT_AUDIT_INVALID


def test_verify_audit_checks_the_log_only_grew(tmp_path: Path) -> None:
    shorter = tmp_path / "before.jsonl"
    shorter.write_text("".join(SAMPLE.read_text().splitlines(keepends=True)[:3]))

    grew = cli.main(["verify-audit", "--path", str(SAMPLE), "--extends", str(shorter)])
    shrank = cli.main(["verify-audit", "--path", str(shorter), "--extends", str(SAMPLE)])

    assert (grew, shrank) == (0, cli.EXIT_AUDIT_INVALID)


def test_verify_audit_writes_a_result_for_metrics(tmp_path: Path) -> None:
    out = tmp_path / "verification.json"

    code = cli.main(["verify-audit", "--path", str(_tampered(tmp_path)), "--result", str(out)])

    assert code == cli.EXIT_AUDIT_INVALID
    assert json.loads(out.read_text())["valid"] is False


def test_verify_audit_does_not_need_a_registry(monkeypatch) -> None:
    def fail() -> None:
        raise AssertionError("verify-audit must not touch MLflow")

    monkeypatch.setattr(cli, "_set_tracking_uri", fail)

    assert cli.main(["verify-audit", "--path", str(SAMPLE)]) == 0
