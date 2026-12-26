"""The advisory summary in the drift-check run, and its isolation from every decision.

The summariser may say anything, fail, or be absent: the pipeline's verdict,
exit code and candidate are computed without it (ADR-0004, summarise.py).
"""

import ast
from pathlib import Path
from types import SimpleNamespace
from typing import Final

import pytest
import yaml

from drift import advisory
from drift.summarise import default_client
from drift.westgard import ChartEvaluation, Rule, SensorVerdict, Verdict, WestgardResult

ROOT: Final = Path(__file__).resolve().parents[1]
DECISION_MODULES: Final = ("pipeline.py", "retrain.py", "registry.py", "westgard.py", "cli.py")
SUMMARISER_MODULES: Final = {"drift.summarise", "drift.advisory"}


def _result() -> WestgardResult:
    chart = ChartEvaluation(gas=6, column="s10_f1", z=-3.3, rules=frozenset({Rule.R_1_3S}))
    sensor = SensorVerdict(sensor="s10", status=Verdict.REJECT, triggers=(chart,))
    return WestgardResult(
        reference_batch=1, current_batch=8, history_batches=(2, 3, 4, 5, 6, 7), sensors=(sensor,)
    )


@pytest.fixture
def evaluated(monkeypatch):
    monkeypatch.setattr(advisory, "evaluate", lambda batch: SimpleNamespace(result=_result()))


def _imports(path: Path) -> set[str]:
    found = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            found |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module)
    return found


def test_no_decision_path_imports_the_summariser() -> None:
    for name in DECISION_MODULES:
        assert not _imports(ROOT / "src" / "drift" / name) & SUMMARISER_MODULES, name


def test_without_an_api_key_the_fallback_is_used_and_says_so(evaluated, capsys) -> None:
    assert advisory.main(["--batch", "8"], client=None) == 0
    out = capsys.readouterr().out

    assert "advisory, not used for any decision" in out
    assert "deterministic fallback" in out and "no ANTHROPIC_API_KEY" in out
    assert "s10" in out


def test_a_model_summary_is_labelled_with_its_source(evaluated, fake_client, capsys) -> None:
    assert advisory.main(["--batch", "8"], client=fake_client) == 0
    out = capsys.readouterr().out

    assert "advisory, not used for any decision" in out
    assert "Source: model" in out and "prompt v1" in out


def test_a_model_that_fails_falls_back_and_says_why(evaluated, fake_client, capsys) -> None:
    fake_client.messages.create = lambda **_: (_ for _ in ()).throw(RuntimeError("503"))

    assert advisory.main(["--batch", "8"], client=fake_client) == 0
    assert "model call failed or was refused" in capsys.readouterr().out


def test_any_failure_is_reported_but_never_fails_the_run(monkeypatch, capsys) -> None:
    def broken(batch: int):
        raise FileNotFoundError("data/raw/batch8.dat")

    monkeypatch.setattr(advisory, "evaluate", broken)

    assert advisory.main(["--batch", "8"], client=None) == 0
    assert "Advisory summary unavailable" in capsys.readouterr().out


def test_an_empty_api_key_means_no_client(monkeypatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")

    assert default_client() is None


def test_drift_check_runs_the_summary_after_the_verdict_and_cannot_fail_it() -> None:
    workflow = yaml.safe_load((ROOT / ".github" / "workflows" / "drift-check.yml").read_text())
    job = workflow["jobs"]["check"]
    names = [step.get("id") or step.get("name") for step in job["steps"]]
    summary = next(s for s in job["steps"] if "drift.advisory" in s.get("run", ""))

    assert names.index("pipeline") < job["steps"].index(summary)
    assert summary["continue-on-error"] is True
    assert job["outputs"] == {
        "candidate_pending": "${{ steps.pipeline.outputs.candidate_pending }}"
    }
