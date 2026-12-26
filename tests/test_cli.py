"""The approval CLI refuses malformed input before it touches the registry."""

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
