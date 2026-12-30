# CandidateAwaitingApprovalTooLong

**Severity:** warning. **Fires when:** `drift_candidates_pending > 0` for 24 hours.

## What it means

A candidate model has been `pending-approval` for more than a day. The gate
is working: nothing was deployed without a person. But the decision is
overdue. The model in production is the one the drift check judged worth
replacing.

## Why it matters

Approval fatigue is the gate's main weakness (ADR-0004, ADR-0005). A
backlog of pending candidates leads either to bulk approvals without
review or to an old model staying in service by default. Both defeat the
purpose of the gate.

## What to do

1. See what is waiting and why: `uv run python -m drift.cli status`.
2. Make a decision on each candidate with the **promote** workflow,
   `action=promote` or `action=reject`, with a reason. Rejecting is a
   legitimate outcome and is recorded the same way.
3. If several candidates are pending, decide on the newest one. Reject the
   older ones with a reason such as "superseded by version N", rather than
   leaving them pending.
4. If no reviewer is available, escalate. Do not remove the
   required-reviewer rule from the `production` environment to clear the
   backlog.
