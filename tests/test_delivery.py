"""Delivery rules: CI never holds cluster credentials, and deploys are by digest.

Argo CD pulls desired state from git (ADR-0008, docs/deployment.md). These
tests fail if a workflow gains a way to reach the cluster, or if the chart
or the pin job drift back to deploying a mutable tag.
"""

import re
from pathlib import Path
from typing import Any, Final

import yaml

ROOT: Final = Path(__file__).resolve().parents[1]
WORKFLOWS: Final = ROOT / ".github" / "workflows"
CHART: Final = ROOT / "deploy" / "chart"
CLUSTER_ACCESS: Final = re.compile(
    r"kubeconfig|KUBE_|kubectl|helm (upgrade|install)|argocd (login|app sync)"
    r"|azure/k8s|aws eks update-kubeconfig|gcloud container clusters get-credentials"
    r"|https://[^\s\"']+:6443",
    re.IGNORECASE,
)


def _image_workflow() -> dict[str, Any]:
    return yaml.safe_load((WORKFLOWS / "image.yml").read_text())


def test_no_workflow_can_reach_the_cluster() -> None:
    for path in sorted(WORKFLOWS.glob("*.yml")):
        match = CLUSTER_ACCESS.search(path.read_text())
        assert match is None, f"{path.name}: {match.group(0) if match else ''}"


def test_argo_cd_pulls_the_chart_from_this_repository() -> None:
    app = yaml.safe_load((ROOT / "deploy" / "argocd" / "application.yaml").read_text())
    source = app["spec"]["source"]

    assert source["repoURL"].endswith("/calibration-drift-detection.git")
    assert source["path"] == "deploy/chart"
    assert app["spec"]["syncPolicy"]["automated"]["selfHeal"] is True


def test_every_chart_template_uses_the_digest_aware_image_helper() -> None:
    for path in sorted((CHART / "templates").glob("*.yaml")):
        text = path.read_text()
        assert ".Values.image.tag" not in text, path.name
        assert ".Values.image.pullPolicy" not in text, path.name


def test_values_carry_exactly_one_digest_pin() -> None:
    pins = re.findall(r"^  digest: .*$", (CHART / "values.yaml").read_text(), re.MULTILINE)

    assert len(pins) == 1
    assert re.fullmatch(r'  digest: "(sha256:[0-9a-f]{64})?"', pins[0])


def test_the_pin_commit_cannot_retrigger_the_image_build() -> None:
    workflow = _image_workflow()
    paths = workflow[True]["push"]["paths"]  # YAML 1.1 reads `on:` as True

    assert not any(p.startswith("deploy") for p in paths)
    assert workflow["jobs"]["build"]["if"] == "github.actor != 'github-actions[bot]'"


def test_the_pin_job_only_edits_the_values_file_and_never_forces() -> None:
    pin = _image_workflow()["jobs"]["pin"]
    script = "\n".join(s.get("run", "") for s in pin["steps"])

    assert pin["permissions"] == {"contents": "write"}
    assert "git add deploy/chart/values.yaml" in script
    assert "git add -A" not in script and "git add ." not in script
    assert "--force" not in script and "push -f" not in script


def test_build_and_pin_hold_only_the_permissions_they_need() -> None:
    workflow = _image_workflow()

    assert workflow["permissions"] == {}
    assert workflow["jobs"]["build"]["permissions"] == {"contents": "read", "packages": "write"}


def test_an_image_is_pinned_only_after_its_scan_passes() -> None:
    jobs = _image_workflow()["jobs"]
    scan = "\n".join(step.get("run", "") for step in jobs["scan"]["steps"])

    assert "scan" in jobs["pin"]["needs"]
    assert "--exit-code 1" in scan and "--severity CRITICAL,HIGH" in scan
    assert jobs["scan"]["permissions"] == {"contents": "read", "packages": "read"}
