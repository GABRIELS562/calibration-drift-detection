# Evidence: behaviour under failure

What happens when things go wrong, shown and not only described. Every
scenario can be reproduced locally with one command:

```bash
./scripts/demo.sh            # needs the dataset in data/raw/ (see README)
PAUSE=1 ./scripts/demo.sh    # pauses between scenarios, for recording
```

It runs in a throwaway git worktree with its own registry and audit log,
so it changes nothing in your checkout.
[`demo-transcript.txt`](demo-transcript.txt) is the output of a real run.

## Scenarios

| # | Scenario | Reproduced by | Shown in |
|---|---|---|---|
| 1 | Drift detected, candidate prepared and **left pending** | demo step 4 (`drift.pipeline --batch 7` exits 10) | transcript §4, `03-drift-check-summary.png` |
| 2 | The service **refuses to be ready** without an approved model (`/ready` false, `/predict` 503) | demo step 2 | transcript §2, `08-api-not-ready.png` |
| 3 | An approval **without a named person is refused** | demo step 5 | transcript §5 |
| 4 | A **named reviewer approves** in a protected environment | promote workflow; demo steps 3 and 5 locally | `01-promote-waiting-for-review.png`, `02-promote-approved.png` |
| 5 | **Rollback** to the previous approved version | rollback workflow; demo step 6 | transcript §6, `04-rollback-run.png` |
| 6 | One prediction **traced** to its approval, data hash and reference | demo step 7 | transcript §7, [traceability.md](../traceability.md#worked-example-one-real-prediction) |
| 7 | **Tampering** with one audit line is caught, and the alert gauge drops | demo step 8; `tests/test_audit.py` | transcript §8, `09-audit-tamper-caught.png` |
| 8 | An alert fires and links to its runbook | cluster | `07-alert-firing-with-runbook.png` |

## Captures to make by hand

Save each file under `docs/evidence/` with exactly this name, then link
the ones you want shown from the README's five-minute tour.

| File | Where | What must be visible |
|---|---|---|
| `01-promote-waiting-for-review.png` | GitHub → Actions → **promote** run, before approving | the job paused with *"Waiting for review: production needs approval"* and the version + reason inputs |
| `02-promote-approved.png` | the same run after approving | the approval record naming you, and the step summary from `drift.cli status` showing the version as `approved` with your name |
| `03-drift-check-summary.png` | Actions → **drift-check** run (manual dispatch, batch 7) | the step summary: rejected sensors, `candidate registered … pending-approval`, and the advisory summary block labelled as not used for decisions |
| `04-rollback-run.png` | Actions → **rollback** run | the approval gate on the run and `rolled back: production -> version N` in the summary |
| `05-argocd-synced-by-digest.png` | Argo CD UI → `calibration-drift` app | *Synced / Healthy*, with the Deployment's image shown as `…@sha256:…` |
| `06-grafana-dashboard.png` | Grafana → *Calibration drift detection* | the verdict row (rejected, warned, pending) and the served model version + dataset hash |
| `07-alert-firing-with-runbook.png` | Alertmanager or Prometheus → Alerts | one firing alert (for example `CandidateAwaitingApprovalTooLong`) with its `runbook_url` annotation |
| `08-api-not-ready.png` | terminal: `kubectl -n calibration-drift get pods` and `curl …:30800/ready` after scaling MLflow to 0, or `PAUSE=1 ./scripts/demo.sh` at step 2 | the pod `0/1 READY` and `{"ready": false}` |
| `09-audit-tamper-caught.png` | terminal, `PAUSE=1 ./scripts/demo.sh` at step 8 | `AUDIT VERIFICATION FAILED … entry 2` and `drift_audit_chain_valid 0` |
| `10-environment-protection.png` | Settings → Environments → `production` | *Required reviewers* with your account |
| `11-audit-log-ruleset.png` | Settings → Rules → the `audit-log` ruleset | *Restrict deletions* and *Block force pushes* on, empty bypass list |
| `12-supply-chain-jobs.png` | an **image** workflow run | `build → scan → pin` all green, and the `sbom-…` artifact listed |
| `demo.gif` (optional) | a screen recording of `PAUSE=1 ./scripts/demo.sh` | all eight steps, about 2 minutes |

**Never tamper with the real `audit-log` branch to get a screenshot.**
Scenario 7 uses a copy, which is the point: the published trail stays
clean.
