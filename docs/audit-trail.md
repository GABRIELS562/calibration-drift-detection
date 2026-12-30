# The audit trail

Every drift evaluation, candidate, approval, rejection and rollback is one
line in an append-only, hash-chained log. This page covers how it is kept,
how to verify it, and what it does not protect against. The reasoning is
in [ADR-0005](adr/0005-validating-a-changing-system.md).

## How it works

Each entry holds `seq`, a UTC `timestamp`, `action`, `actor`, `details`,
`prev_hash`, and `hash`. The hash is SHA-256 over the canonical JSON of
everything else in the entry, including `prev_hash`. Editing, removing or
reordering any entry breaks every link after it
([`src/drift/audit.py`](../src/drift/audit.py)).

The live log is runtime state and is not committed to `main`. Instead:

| Copy | Where | Written by | Lifetime |
|---|---|---|---|
| Published trail | `audit.jsonl` on the **`audit-log` branch** | the `drift-check`, `promote` and `rollback` workflows | permanent, protected branch |
| Second copy | workflow artifact `audit-<workflow>-<run id>` | the same runs | 90 days (GitHub default) |
| Sample | [`docs/audit-trail-example.jsonl`](audit-trail-example.jsonl) | committed by hand | permanent, used in tests |

Each writing run ([`.github/actions/audit-log`](../.github/actions/audit-log/action.yml)):

1. fetches `audit-log` and **verifies** the chain before writing anything;
2. does its work, appending entries;
3. **verifies again, and checks the new log is the old log plus new lines,
   byte for byte** (`verify-audit --extends`), so an internally valid but
   regenerated chain is refused;
4. pushes with a **normal push**. If another run moved the branch in the
   meantime the push is rejected as a non-fast-forward and the run fails.
   It never overwrites.

All three workflows share the concurrency group `audit-log`, so writes are
serialised, and each has `permissions: contents: write` and nothing else.
These properties are enforced by
[`tests/test_audit_workflows.py`](../tests/test_audit_workflows.py).

## Verifying it

```bash
# the committed sample: 7 entries
uv run python -m drift.cli verify-audit --path docs/audit-trail-example.jsonl

# the published trail
git fetch origin audit-log
git show origin/audit-log:audit.jsonl > /tmp/audit.jsonl
uv run python -m drift.cli verify-audit --path /tmp/audit.jsonl
```

Exit code `0` means it verified, and `3` means it did not. The failure
message names the first broken entry:

```text
AUDIT VERIFICATION FAILED: /tmp/tampered.jsonl: entry 2: contents do not match its hash
```

Two independent checks run on a schedule:

| Check | Where | What it checks | How it fails |
|---|---|---|---|
| [`audit-verify.yml`](../.github/workflows/audit-verify.yml) | GitHub Actions, daily 05:00 UTC | **every commit** on `audit-log` is a valid chain and an append-only extension of the one before | the workflow fails and names the commit |
| [`audit-verify` CronJob](../deploy/chart/templates/audit-verify-cronjob.yaml) | the cluster, daily 05:30 UTC | the published tip | `drift_audit_chain_valid 0` on `/metrics` → `AuditVerificationFailed` alert ([runbook](runbooks/AuditVerificationFailed.md)) |

The alert also fires if no verification has succeeded for two days, so a
verification job that stops running is not mistaken for a clean trail.

Tampering is demonstrated in tests, not only described:
`tests/test_audit.py::test_tampering_with_one_line_of_the_sample_is_detected`,
`test_append_only_rejects_a_rewritten_history`,
`tests/test_cli.py::test_verify_audit_fails_loudly_on_tampering`.

## Branch protection to apply by hand

The `audit-log` branch is only append-only if GitHub refuses force pushes
and deletion. This is repository configuration, so it cannot be set from
code. Apply it once:

**Settings → Rules → Rulesets → New ruleset → New branch ruleset**

| Field | Value |
|---|---|
| Ruleset name | `audit-log is append-only` |
| Enforcement status | **Active** |
| Bypass list | *empty* (no one, including admins) |
| Target branches | **Add target → Include by pattern → `audit-log`** |
| Restrict deletions | ✅ on |
| Block force pushes | ✅ on |
| Everything else | **off**, especially *Restrict updates*, *Require a pull request* and *Require status checks*, which would block the workflows' normal pushes |

Then check it:

```bash
gh api repos/GABRIELS562/calibration-drift-detection/rules/branches/audit-log \
  --jq '.[].type'
# expected: deletion, non_fast_forward
```

## What it does not protect against

- **It is tamper-evident, not tamper-proof.** Someone with admin rights
  could disable the ruleset, rewrite the branch and re-enable it. The
  scheduled history walk would then pass, because the history itself was
  replaced. External, write-once storage (S3 Object Lock in the
  [AWS design](aws/06-security.md)) is the fix. It is not implemented.
- **Queued runs can be dropped.** GitHub keeps one *pending* run per
  concurrency group. If three writers queue at once, the middle one is
  cancelled before it starts. It writes nothing, so the trail stays
  consistent, but that evaluation or approval has to be re-run. At a
  weekly drift check and occasional promotions this is rare.
- **A job that dies between writing to MLflow and pushing the trail**
  leaves the registry change without a published audit entry. The
  artifact copy keeps it, and the next run's fetch does not see it. The
  MLflow version tags remain a second, independent record of the
  decision.
- **Local runs write to a local log.** `audit/audit.jsonl` in a developer
  checkout is not the published trail.
