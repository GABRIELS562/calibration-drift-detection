# AuditVerificationFailed

**Severity:** critical. **Fires when:** `drift_audit_chain_valid == 0`, or no
successful verification in 48 hours, for 5 minutes.

## What it means

One of two things:

- **The chain is broken.** The published trail on the `audit-log` branch
  failed hash-chain verification: an entry was edited, removed, reordered
  or forged.
- **Verification is stale.** The in-cluster `audit-verify` job has not
  produced a result for two days. It may be failing to fetch the log, or
  not running at all. Integrity has not been shown to be broken, but it has
  not been shown to hold either.

## Why it matters

The audit trail is the evidence behind every approval, rejection and
rollback. Until the cause is known, treat the trail as untrusted. Do not
approve or roll back anything, because new entries would be appended to a
chain you cannot vouch for.

## What to check

```bash
# which half fired, and the recorded error
kubectl -n calibration-drift get jobs --sort-by=.metadata.creationTimestamp
kubectl -n calibration-drift logs job/<latest calibration-drift-audit-verify job>

# verify independently, from a clean clone
git fetch origin audit-log
git show origin/audit-log:audit.jsonl > /tmp/audit.jsonl
uv run python -m drift.cli verify-audit --path /tmp/audit.jsonl

# which commit broke it: run the scheduled history walk now
gh workflow run audit-verify.yml && gh run watch
```

## What to do

**If verification is stale (fetch or job failure):**
1. Fix the job. Check that the pod can reach `raw.githubusercontent.com`,
   that the `audit-log` branch exists, and that the CronJob is not
   suspended.
2. Trigger it: `kubectl -n calibration-drift create job verify-now --from=cronjob/calibration-drift-audit-verify`.
   The alert clears when a valid result is written.

**If the chain is broken:**
1. Freeze changes. Do not run promote, reject or rollback.
2. Identify the breaking commit (the `audit-verify` workflow names it) and
   who pushed it: `git log origin/audit-log --format='%H %an %ad %s'`.
3. Check that the `audit-log` ruleset is still active (no force push, no
   deletion): see [audit-trail.md](../audit-trail.md#branch-protection-to-apply-by-hand).
4. Recover the last good trail from the workflow artifacts
   (`audit-<workflow>-<run id>`) or from the last good commit. Compare it
   with the MLflow version tags, which independently record every
   approval.
5. Record this as an incident. A broken audit trail is a data-integrity
   nonconformance, not only an outage.
