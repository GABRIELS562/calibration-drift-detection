"""Runtime hardening, checked on the rendered chart rather than by reading YAML.

Every container the chart runs must be non-root, read-only, unprivileged,
capability-free and resource-limited, and the API pod must sit behind a
NetworkPolicy. Requires `helm`; CI installs it, and the tests skip locally
without it.
"""

import shutil
import subprocess
from pathlib import Path
from typing import Any, Final

import pytest
import yaml

CHART: Final = Path(__file__).resolve().parents[1] / "deploy" / "chart"

pytestmark = pytest.mark.skipif(shutil.which("helm") is None, reason="helm not installed")


@pytest.fixture(scope="module")
def manifests() -> list[dict[str, Any]]:
    rendered = subprocess.run(
        ["helm", "template", "t", str(CHART)], check=True, capture_output=True, text=True
    ).stdout
    return [doc for doc in yaml.safe_load_all(rendered) if doc]


def _pod_specs(manifests: list[dict[str, Any]]) -> list[tuple[str, dict[str, Any]]]:
    specs = []
    for doc in manifests:
        if doc["kind"] == "Deployment":
            specs.append((doc["metadata"]["name"], doc["spec"]["template"]["spec"]))
        elif doc["kind"] == "CronJob":
            specs.append(
                (doc["metadata"]["name"], doc["spec"]["jobTemplate"]["spec"]["template"]["spec"])
            )
    return specs


def _containers(spec: dict[str, Any]) -> list[dict[str, Any]]:
    """Init containers run with the same volumes and must be just as locked down."""
    return [*spec.get("initContainers", []), *spec["containers"]]


def test_every_workload_is_covered(manifests) -> None:
    names = sorted(name for name, _ in _pod_specs(manifests))

    assert names == ["t", "t-audit-verify", "t-evaluate", "t-mlflow"]


def test_pods_run_as_non_root_with_the_default_seccomp_profile(manifests) -> None:
    for name, spec in _pod_specs(manifests):
        pod = spec["securityContext"]
        assert pod["runAsNonRoot"] is True, name
        assert pod["runAsUser"] != 0, name
        assert pod["seccompProfile"]["type"] == "RuntimeDefault", name


def test_containers_are_read_only_unprivileged_and_drop_all_capabilities(manifests) -> None:
    for name, spec in _pod_specs(manifests):
        for container in _containers(spec):
            sc = container["securityContext"]
            where = f"{name}/{container['name']}"
            assert sc["readOnlyRootFilesystem"] is True, where
            assert sc["allowPrivilegeEscalation"] is False, where
            assert sc["capabilities"]["drop"] == ["ALL"], where
            assert "add" not in sc["capabilities"], where
            assert sc.get("privileged", False) is False, where


def test_containers_have_cpu_and_memory_limits(manifests) -> None:
    for name, spec in _pod_specs(manifests):
        for container in _containers(spec):
            limits = container["resources"]["limits"]
            assert {"cpu", "memory"} <= limits.keys(), f"{name}/{container['name']}"


def test_the_api_pod_has_restricted_egress(manifests) -> None:
    policies = [d for d in manifests if d["kind"] == "NetworkPolicy"]

    assert len(policies) == 1
    policy = policies[0]["spec"]
    assert set(policy["policyTypes"]) == {"Ingress", "Egress"}
    assert policy["podSelector"]["matchLabels"]["app.kubernetes.io/name"] == "calibration-drift"
    destinations = [rule["to"] for rule in policy["egress"]]
    assert len(destinations) == 2  # MLflow and cluster DNS, nothing else


def test_workloads_deploy_by_digest_when_one_is_pinned() -> None:
    digest = "sha256:" + "a" * 64
    rendered = subprocess.run(
        ["helm", "template", "t", str(CHART), "--set", f"image.digest={digest}"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    images = [
        c["image"]
        for _, spec in _pod_specs([d for d in yaml.safe_load_all(rendered) if d])
        for c in spec["containers"]
        if "calibration-drift-detection" in c["image"]
    ]

    assert images and all(image.endswith("@" + digest) for image in images)


def test_the_registry_is_backed_up_before_any_schema_migration(manifests) -> None:
    mlflow = next(spec for name, spec in _pod_specs(manifests) if name == "t-mlflow")
    script = mlflow["initContainers"][0]["args"][0]

    assert script.index("src.backup(dst)") < script.index("mlflow db upgrade")
    assert mlflow["initContainers"][0]["image"] == mlflow["containers"][0]["image"]


def test_registry_calls_fail_fast_so_probes_never_block(manifests) -> None:
    """MLflow's defaults retry for about 4 minutes; a probe must not wait that long."""
    api = next(spec for name, spec in _pod_specs(manifests) if name == "t")
    env = {e["name"]: e.get("value") for e in api["containers"][0]["env"]}

    assert env["MLFLOW_HTTP_REQUEST_MAX_RETRIES"] == "0"
    assert int(env["MLFLOW_HTTP_REQUEST_TIMEOUT"]) <= 10
