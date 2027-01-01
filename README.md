# Calibration Drift Detection

> Drift is detected automatically, a replacement model is prepared
> automatically, but only a named person can put it into production, and
> every step is recorded in a way that can be verified later.

Analytical instruments drift. A gas sensor that was calibrated and validated
in January will, a year later, give readings whose statistical character has
quietly changed: not enough to trip a hard fault, but enough that a model
trained on the original behaviour is deciding on data it has never seen. In
an accredited laboratory this is not a modelling nuisance. It means results
may already have gone to clients from a measurement system that changed
without anyone noticing.

This project builds the governance around that problem, not a clever model.
The classifier is a deliberately simple random forest. The deliverable is
the approval gate, the audit trail, the traceability chain and the delivery
pipeline around them, and the reasoning for each in
[`docs/adr/`](docs/adr/README.md).

It is written from the point of view of someone who spent 16 years in an
ISO/IEC 17025 forensic laboratory and now works in DevOps. The controls are
**designed to support** what that standard and GAMP 5 ask for; the
project is not accredited or validated, and
[`docs/control-mapping.md`](docs/control-mapping.md) says exactly where it
falls short.

## What happens

```mermaid
flowchart LR
    B[New batch] --> W{Westgard rules<br/>per sensor, per gas}
    W -- in control or warning --> R[Recorded, no action]
    W -- rejected --> C[Candidate trained and<br/>registered: pending]
    C --> H{Named person approves<br/>actor and reason required}
    H -- approve --> P[production alias moves]
    H -- reject --> X[Recorded, production unchanged]
    P --> A[API serves it, returning<br/>model version and data hash]
    W & C & H --> L[(Hash-chained audit trail<br/>on a protected branch)]
```

1. **Detect.** Each batch is checked with Westgard multirules on every
   sensor's steady-state response, per gas, in units of the reference
   batch's spread ([ADR-0003](docs/adr/0003-drift-thresholds.md)). PSI and
   chi-square reports are produced as well, but only describe.
2. **Prepare.** A rejected sensor triggers training of a candidate, which
   is registered as `pending-approval` with no alias. Nothing that trains
   can promote ([ADR-0004](docs/adr/0004-gated-promotion.md)).
3. **Decide.** Only `registry.approve` and `registry.rollback` move the
   `production` alias. They refuse without a named actor and a reason. In
   GitHub they run only in the `production` environment, whose required
   reviewer must approve first. **That GitHub gate does not yet control the
   live registry**, which GitHub cannot reach: live approvals are made with
   the CLI from the private network (see [Limits](#limits)).
4. **Record.** Every evaluation, registration, approval, rejection and
   rollback is appended to a SHA-256 hash-chained log. Runs in GitHub
   publish it to an `audit-log` branch that only grows and is verified
   daily; CLI approvals stay in the log of the machine that made them.
5. **Serve.** The API serves only the approved version, stays not-ready
   until one exists, and returns the model version and the training data's
   hash with every prediction.

## Five-minute tour

Every claim below points at the file that implements it and the test that
checks it.

| Claim | Where | Proof |
|---|---|---|
| Nothing but `approve` and `rollback` can move production | [change-control.md](docs/change-control.md) | `tests/test_change_control.py` scans the code and fails on a new path |
| An approval without a named person is refused | `src/drift/registry.py` | `test_approve_requires_an_actor` |
| The audit trail detects edits, deletions and forgeries | [audit-trail.md](docs/audit-trail.md) | `tests/test_audit.py`, demo scenario 8 |
| One prediction traces to its data, reference and approval | [traceability.md](docs/traceability.md#worked-example-one-real-prediction) | three matching hashes from a real run |
| CI has no cluster credentials; Argo CD pulls by digest | [deployment.md](docs/deployment.md), [ADR-0008](docs/adr/0008-deploy-by-digest.md) | `tests/test_delivery.py` |
| An image that fails its scan never deploys | [supply-chain.md](docs/supply-chain.md) | `test_an_image_is_pinned_only_after_its_scan_passes` |
| Every alert has a runbook | [runbooks/](docs/runbooks/README.md) | `tests/test_runbooks.py` |
| The LLM summary is advisory and cannot change a decision | `src/drift/advisory.py` | `tests/test_advisory.py` |
| Each failure case behaves as described | [evidence/](docs/evidence/README.md) | `scripts/demo.sh`, with a [real transcript](docs/evidence/demo-transcript.txt) |

## Run it

Requires [uv](https://docs.astral.sh/uv/); Python 3.12 is fetched
automatically.

```bash
uv sync
uv run pytest -q                 # unit, workflow and chart tests
uv run ruff check . && uv run ruff format --check .
```

The dataset is not redistributed here. Fetch it once:

```bash
mkdir -p data/raw && cd data/raw && curl -sSL -o ds.zip \
  "https://archive.ics.uci.edu/static/public/224/gas+sensor+array+drift+dataset.zip" \
  && unzip -q ds.zip && mv Dataset/*.dat . && rm -rf Dataset ds.zip && cd ../..
```

Then reproduce every scenario (drift, refusal, approval, rollback, trace,
tampering) in a throwaway worktree that leaves your checkout untouched:

```bash
./scripts/demo.sh
```

Or step through the pieces yourself:

```bash
uv run python -m drift.train                  # baseline on batch 1, pending approval
uv run python -m drift.pipeline --batch 7     # exit 10: candidate registered, awaiting a person
uv run python -m drift.cli status
uv run python -m drift.cli approve 2 --actor you@lab --reason "reviewed batch 7 drift"
uv run python -m drift.cli verify-audit
uv run uvicorn drift.api:app --port 8000      # /ready, /predict, /metrics
```

## How it is delivered

| Workflow | What it does |
|---|---|
| `ci.yml` | Lint, format, tests, `helm lint`, actionlint |
| `security.yml` | Secret scan over the full history, dependency audit |
| `image.yml` | Build, Trivy scan (blocking), SBOM and provenance, then pin the digest in `values.yaml` |
| `drift-check.yml` | Weekly: evaluate a batch, register a candidate if needed, publish the audit trail |
| `promote.yml`, `rollback.yml` | The gate mechanism: run only after the `production` environment's reviewer approves. Today they act on a throwaway registry, not the live one (see Limits) |
| `audit-verify.yml` | Daily: verify every commit on the `audit-log` branch |
| `eval.yml` | Summariser changes must not regress against the committed baseline |

Argo CD on a single-node K3s cluster syncs the Helm chart in
[`deploy/chart/`](deploy/chart/) from this repository. Every container runs
as non-root on a read-only filesystem with all capabilities dropped. Alerts
go through kube-prometheus-stack. Details, and what the first deployment got
wrong: [deployment.md](docs/deployment.md).

An AWS target-state design is in [`docs/aws/`](docs/aws/) (ADR-0006 and
ADR-0007). It is a design, not deployed code.

## Limits

Stated plainly, because a control whose limits are not known is not a
control:

- **The GitHub approval gate does not control the live system.** GitHub
  cannot reach the private MLflow registry, so the promote and rollback
  workflows act on a throwaway registry. Live approvals are made with
  `drift.cli` from the private network: they still need a named actor and
  a reason and are still recorded, but the actor is self-asserted, no
  second person is asked, and the record stays in that machine's local
  audit log. A fix that keeps CI away from the cluster is
  [proposed](docs/design/approved-version-in-git.md), not built.
- **Single node, single operator.** No high availability. The registry is
  SQLite on one volume, and MLflow and the API have no authentication
  beyond the host's private network.
- **The audit trail is tamper-evident, not tamper-proof.** A repository
  admin could remove the branch rule and rewrite history. Verification
  would catch it; nothing would prevent it.
- **One person is both reviewer and admin.** Even where the GitHub gate
  applies, it proves a named person approved; it cannot prove that person
  was independent.
- **Promoting a new version needs a pod restart** to be served. The first
  approval is picked up on its own.
- **Predictions are traceable but not stored.** Each response carries its
  version and data hash; keeping a record is the caller's job.
- **CI drift checks use a throwaway registry** unless
  `MLFLOW_TRACKING_URI` is set as a repository variable.
- **The model is deliberately simple**, and the dataset is public and
  historical. This shows the governance, not a validated method.

The full list, with consequences and fixes:
[control-mapping.md](docs/control-mapping.md#gaps-stated-deliberately) and
[deployment.md](docs/deployment.md#known-limitations).

## The data

[UCI Gas Sensor Array Drift](https://archive.ics.uci.edu/dataset/224/gas+sensor+array+drift+dataset):
13,910 measurements from 16 metal-oxide gas sensors, collected over 36 months
in 10 chronological batches, across six gases. The sensors really degraded
during collection, which is why this dataset and not a synthetic one.

The loader in `src/drift/data.py` names the 128 features `s01_f1 … s16_f8`.
Per sensor, `f1` is the steady-state resistance change, `f2` its normalised
form, and `f3–f8` are rising and falling transients.

| Finding | Consequence |
|---|---|
| All 128 features are continuous, with no missing values | PSI applies to every feature; chi-square is needed only for the label |
| Batch sizes range from 161 (batch 4) to 3,613 (batch 7) | Small batches make p-values noisy; PSI is the more stable signal there |
| Toluene is absent from batches 3–5 | Label drift exists separately from feature drift |
| Sensor 1's steady-state mean falls from ~125,000 (batch 1) to ~2,000 (batch 8) | The drift is large and visible before any test |

Batch 1 is the reference; batches 2–10 arrive as production windows.
Reference statistics come from batch 1 alone and are committed to
`data/reference/`. Results for every batch:
[westgard-summary.md](docs/westgard-summary.md).

## Where things are

| Path | What |
|---|---|
| `src/drift/` | Detection, training, registry gate, audit, API, summariser |
| `tests/` | pytest, including tests of the workflows, chart and docs |
| `deploy/` | Helm chart and Argo CD application |
| `docs/adr/` | Decision records, [indexed](docs/adr/README.md) |
| `docs/runbooks/` | One page per alert |
| `docs/evidence/` | Demo transcript and the list of captures |
| `data/reference/` | Batch 1 statistics, committed as part of the validated state |

## License and data credit

The code is released under the [MIT License](LICENSE).

The dataset is **not** part of this repository and is not covered by that
license. It is the Gas Sensor Array Drift Dataset, published by the UCI
Machine Learning Repository under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/):

> Vergara, A. (2012). Gas Sensor Array Drift Dataset [Dataset]. UCI Machine
> Learning Repository. https://doi.org/10.24432/C5RP6W

The committed reference statistics in `data/reference/` are derived from
batch 1 of that dataset.

Written with [Claude Code](https://claude.com/claude-code) as a coding
assistant. The design, the constraints and every approval are the
author's. Commits it co-authored carry a `Co-Authored-By: Claude` trailer.
