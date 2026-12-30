# Traceability statement

_What an assessor asks for: given a prediction, show me everything behind it._

## The chain

```
prediction
  └── model version              MLflow registry, alias `production`
        ├── approval record      version tags: approved_by, approval_reason, approved_at
        │     └── audit entry    audit/audit.jsonl, hash-chained
        ├── MLflow run           parameters, metrics, uv.lock environment
        ├── training dataset     dataset_sha256 on both the run and the version
        │     └── raw batches    data/raw/batchN.dat, SHA-256 verifiable
        └── reference dist.      data/reference/baseline_stats.json (same hash, in git)
              └── control limits per gas, per sensor — the drift verdict that caused this version
```

Every link is a recorded value, not an inference. None of it is reconstructed
after the fact.

## Walking it, for the version currently in production

**1. Which model served this prediction?**

```bash
uv run python -m drift.cli status
```
The alias `production` points at exactly one version. A prediction served by
the API (Phase 5) returns that version alongside its result.

**2. Who approved it, when, and why?**

The version tags carry `approved_by`, `approval_reason`, `approved_at`. The
same decision appears in `audit/audit.jsonl` as an `approved` event.

When the approval runs through the `promote` workflow, it also appears in
the GitHub deployment record, a third system that authenticates the person.
On the deployed system that is not the case today: GitHub cannot reach the
registry, so live approvals are made with the CLI. They are recorded in the
version tags and in the local audit log of the machine that made them, and
the actor is self-asserted (ADR-0004, correction of 2026-12-29).

**3. What was it trained on?**

The version's `dataset_sha256` tag and the run's `training_batches`
parameter. Re-hash the raw files to confirm they are the same bytes:

```bash
uv run python -c "
from drift.data import RAW_DIR
from drift.reference import sha256_of_file
print(sha256_of_file(RAW_DIR / 'batch7.dat'))"
```

**4. What was 'normal' when the decision was made?**

`data/reference/baseline_stats.json` — committed, so `git log` shows every
change to it and who made it. It carries the dataset hash of batch 1, which
is the hash on baseline model version 1.

**5. Why was this version produced at all?**

The `trigger` tag states the batch, the sensors rejected, the analyte, the
z-score and the rule that fired. The corresponding `drift_evaluated` audit
entry holds the full verdict for that batch, written before the candidate
existed.

**6. Was anything rejected along the way?**

`uv run python -m drift.cli status` lists every version, including
`rejected` and `rolled-back` ones, with the actor and reason. Candidates
that performed worse than the incumbent were registered too.

**7. Has the record been altered?**

```bash
uv run python -c "
from drift.audit import AUDIT_LOG_PATH, verify_chain
print(verify_chain(AUDIT_LOG_PATH), 'entries verified')"
```

The live log at `audit/audit.jsonl` is runtime state and is not committed,
for the same reason `mlflow.db` is not: in deployment it belongs in
write-once storage outside the repository (Phase 6), and a hash-chained file
under version control would be broken by any merge. A clean example of a
full trail is committed at `docs/audit-trail-example.jsonl` as evidence of
the shape; it verifies with the same command.
Each entry carries the hash of the entry before it. Editing, deleting or
reordering any entry breaks the chain, and the error names the entry.

## Worked example

The trail for the current repository state, top to bottom:

| # | Event | Actor | What it establishes |
|---|---|---|---|
| 1 | `baseline_registered` | train | v1 exists, trained on `batch1.dat` (hash recorded) |
| 2 | `approved` | jgabriels | v1 promoted — with a reason, by a person |
| 3 | `drift_evaluated` | pipeline | batch 3 in control, no action |
| 4 | `drift_evaluated` | pipeline | batch 5: 4 sensors under warning (4₁ₛ, acetaldehyde) |
| 5 | `drift_evaluated` | pipeline | batch 7: 5 sensors rejected on toluene |
| 6 | `candidate_registered` | pipeline | v2 created, pending, incumbent 0.547 vs candidate 0.995 |
| 7 | `approved` | jgabriels | v2 promoted after sensor replacement |

Entry 3 matters as much as entry 5: the record shows the batches where the
system decided *not* to act, and why. A trail containing only the alarms
cannot demonstrate that the system was watching in between.

## Worked example: one real prediction

From a real run of [`scripts/demo.sh`](../scripts/demo.sh) (step 7 of
[`docs/evidence/demo-transcript.txt`](evidence/demo-transcript.txt)), after a
candidate was approved and then rolled back. One batch-1 sample is sent to
the API:

```json
{
  "prediction": 1,
  "gas": "ethanol",
  "model_version": "1",
  "dataset_sha256": "f346beee8e0c5e31ac5961845b6d96a70dc1ccf799481592fb2f0d96a81952e6"
}
```

Following the two values it returns:

| Link | Where it is read | Value |
|---|---|---|
| Model version | the response | `1` |
| Who approved it, when, why | MLflow version tags | `approved_by: reviewer@lab`, `approved_at: 2026-12-26T…`, `approval_reason: initial validated baseline on batch 1` |
| The same decision, independently | `audit/audit.jsonl`, entry 2 (`approved`, hash-chained) | same actor, version and reason |
| Training data | the response's `dataset_sha256` and the version tag | `f346beee…952e6` |
| The raw bytes | `sha256(data/raw/batch1.dat)`, re-hashed | `f346beee…952e6` |
| The reference distribution | `data/reference/baseline_stats.json` → `dataset_sha256` | `f346beee…952e6` |

All three hashes match, so the model that answered was trained on exactly
the bytes that define "normal" for the control charts. A reviewer can rerun
this in about two minutes with `./scripts/demo.sh`.

## What this does not yet establish

- **Predictions are not individually logged.** Every response carries the
  serving model version and dataset hash, so the caller holds the link. The
  server keeps no per-request record, so the chain cannot be walked from
  the server side for a past prediction.
- **The published trail is tamper-evident, not tamper-proof.** It lives on
  a protected `audit-log` branch and is verified daily
  ([audit-trail.md](audit-trail.md)), but an administrator who disables the
  ruleset can rewrite it consistently. A write-once store (S3 Object Lock in
  the AWS design) is the answer, and it is not implemented.
- **Nothing enforces that the writer is the only writer.** The tests are
  prevented from touching the live log by an autouse fixture rather than by
  a permission; a process running as the same user could append to it.
- **The raw dataset is not committed**, by choice. Its hash is, so a
  re-download can be verified — but the bytes themselves live outside the
  repository.
