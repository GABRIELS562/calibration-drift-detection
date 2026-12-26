# Supply chain and runtime hardening

Each control, where it lives, and what fails if it stops working.

## Build and dependencies

| Control | Where | Fails when |
|---|---|---|
| Reproducible build from a lock file | [`Dockerfile`](../Dockerfile) (`uv sync --locked`), [`ci.yml`](../.github/workflows/ci.yml) (`uv sync --locked`) | `uv.lock` does not match `pyproject.toml` |
| Dependency vulnerability audit | [`security.yml`](../.github/workflows/security.yml) → `dependencies` (pip-audit over the exact `uv.lock` set) | any known vulnerability not explicitly ignored with a written reason; also runs weekly |
| Secret scanning, full history | [`security.yml`](../.github/workflows/security.yml) → `secrets` (gitleaks over every commit) | a secret in any commit, not only the tip |
| Image vulnerability scan | [`image.yml`](../.github/workflows/image.yml) → `scan` (Trivy, fixable CRITICAL/HIGH) | the scan fails, so the `pin` job never runs and the image is never deployed |
| SBOM | `image.yml` → `scan` (SPDX artifact `sbom-<commit>`), plus a BuildKit SBOM attestation stored with the image | — |
| Build provenance | `image.yml` → `build` (`provenance: mode=max`, SLSA provenance attestation) | — |
| Deploy by digest | [ADR-0008](adr/0008-deploy-by-digest.md), `image.yml` → `pin`, [`_helpers.tpl`](../deploy/chart/templates/_helpers.tpl) | `tests/test_delivery.py` fails if any template uses the mutable tag |
| No cluster credentials in CI | pull-based delivery via [Argo CD](../deploy/argocd/application.yaml) | `tests/test_delivery.py::test_no_workflow_can_reach_the_cluster` |
| Scanner images pinned by digest | `security.yml`, `image.yml`, `ci.yml` | — (a moving tag would change the gate silently) |
| Automated update PRs | [`dependabot.yml`](../.github/dependabot.yml) (uv, Docker base images, Actions) | — |
| Model artefacts cannot run code on load | skops, not pickle ([ADR-0002](adr/0002-dataset-and-baseline.md), `train.SKOPS_TRUSTED_TYPES`) | — |

**Ignored vulnerabilities** are listed in `security.yml` with a reason each.
Today there is one: `CVE-2026-137940` in pillow, which has no fixed release.
Pillow arrives only through mlflow → matplotlib, and the project never
handles images.

## Runtime

Checked on the **rendered** chart, so a values override cannot quietly
remove them: [`tests/test_chart_security.py`](../tests/test_chart_security.py).

| Control | API | MLflow | Evaluate job | Audit-verify job |
|---|---|---|---|---|
| Non-root (uid 10001), `RuntimeDefault` seccomp | ✅ | ✅ | ✅ | ✅ |
| Read-only root filesystem | ✅ | ✅ | ✅ | ✅ |
| `allowPrivilegeEscalation: false`, all capabilities dropped | ✅ | ✅ | ✅ | ✅ |
| CPU and memory limits | ✅ | ✅ | ✅ | ✅ |
| Egress-restricted NetworkPolicy (MLflow + DNS only) | ✅ | — | — | — |

## Not done, and why

- **Image signing (cosign) and admission-time verification.** Provenance
  is recorded, but nothing in the cluster refuses an unsigned image. This
  needs a policy controller (Kyverno or Sigstore policy-controller), and
  it is the next supply-chain step.
- **Actions pinned by commit SHA.** Third-party actions are pinned by major
  version tag (`@v4`). Dependabot keeps them current, but a compromised tag
  would be picked up.
- **NetworkPolicy for MLflow and the jobs.** Only the API pod is
  restricted. The jobs need egress to the dataset host and GitHub.
- **Authentication on MLflow and the API.** Both are reachable without
  credentials on the host's network ([deployment.md](deployment.md#known-limitations)).
