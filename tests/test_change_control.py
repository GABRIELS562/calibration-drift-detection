"""Change-control rules that hold for the whole codebase, not one function.

The registry tests prove that ``approve`` and ``rollback`` behave correctly.
These prove that nothing *else* can do what they do: a new code path that
moves the production alias, or a gate workflow that loses its protected
environment, fails here before it can be merged (ADR-0004).
"""

import ast
from pathlib import Path
from typing import Any, Final

import yaml

ROOT: Final = Path(__file__).resolve().parents[1]
SRC: Final = ROOT / "src" / "drift"
WORKFLOWS: Final = ROOT / ".github" / "workflows"

# Every MLflow client call that can change which model is served.
ALIAS_MUTATORS: Final = frozenset(
    {
        "set_registered_model_alias",
        "delete_registered_model_alias",
        "transition_model_version_stage",
    }
)
ALLOWED_MUTATIONS: Final = frozenset({("registry.py", "approve"), ("registry.py", "rollback")})
GATE_WORKFLOWS: Final = ("promote.yml", "rollback.yml")
GATE_COMMANDS: Final = ("drift.cli approve", "drift.cli reject", "drift.cli rollback")


def _alias_mutations(path: Path) -> set[tuple[str, str]]:
    """(file, enclosing function) for every alias-mutating call in ``path``."""
    found = set()
    tree = ast.parse(path.read_text())
    for func in ast.walk(tree):
        if not isinstance(func, ast.FunctionDef | ast.AsyncFunctionDef):
            continue
        for node in ast.walk(func):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr in ALIAS_MUTATORS
            ):
                found.add((path.name, func.name))
    return found


def _module_level_mutations(path: Path) -> bool:
    """True if an alias mutator is referenced outside any function."""
    tree = ast.parse(path.read_text())
    inside = {
        id(n)
        for f in ast.walk(tree)
        if isinstance(f, ast.FunctionDef | ast.AsyncFunctionDef)
        for n in ast.walk(f)
    }
    return any(
        isinstance(n, ast.Attribute) and n.attr in ALIAS_MUTATORS and id(n) not in inside
        for n in ast.walk(tree)
    )


def _workflow(name: str) -> dict[str, Any]:
    return yaml.safe_load((WORKFLOWS / name).read_text())


def _run_scripts(workflow: dict[str, Any]) -> list[str]:
    return [
        step["run"]
        for job in workflow["jobs"].values()
        for step in job.get("steps", [])
        if "run" in step
    ]


def test_only_approve_and_rollback_move_the_production_alias() -> None:
    mutations = set().union(*(_alias_mutations(p) for p in SRC.rglob("*.py")))

    assert mutations == ALLOWED_MUTATIONS


def test_no_alias_mutation_hides_outside_a_function() -> None:
    offenders = [p.name for p in SRC.rglob("*.py") if _module_level_mutations(p)]

    assert offenders == []


def test_the_guard_detects_a_new_promotion_path(tmp_path: Path) -> None:
    sneaky = tmp_path / "sneaky.py"
    sneaky.write_text(
        "def train_and_ship(client):\n"
        "    client.set_registered_model_alias('m', 'production', '9')\n"
    )

    assert _alias_mutations(sneaky) == {("sneaky.py", "train_and_ship")}


def test_gate_workflows_run_in_the_protected_environment() -> None:
    for name in GATE_WORKFLOWS:
        for job_name, job in _workflow(name)["jobs"].items():
            assert job.get("environment") == "production", f"{name}:{job_name}"


def test_only_gate_workflows_invoke_the_gate() -> None:
    for path in WORKFLOWS.glob("*.yml"):
        if path.name in GATE_WORKFLOWS:
            continue
        scripts = "\n".join(_run_scripts(_workflow(path.name)))
        assert not any(cmd in scripts for cmd in GATE_COMMANDS), path.name


def test_workflow_inputs_never_reach_a_shell_script_directly() -> None:
    for path in WORKFLOWS.glob("*.yml"):
        for script in _run_scripts(_workflow(path.name)):
            assert "${{ inputs." not in script, path.name
            assert "${{ github.event.inputs." not in script, path.name
