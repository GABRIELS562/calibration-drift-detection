# Change control: how a model reaches production

Drift is detected automatically and a replacement model is prepared
automatically, but only a named person can put it into production. The
reasoning is in [ADR-0004](adr/0004-gated-promotion.md); this page is the
proof, claim by claim.

```mermaid
flowchart LR
    B[New production batch] --> W{Westgard rules<br/>ADR-0003}
    W -- in control / warn only --> L[drift_evaluated<br/>audit entry]
    W -- sensor rejected --> C[Candidate trained]
    C --> P[Registered as<br/>pending-approval<br/>no alias]
    P --> G{{GitHub environment<br/>'production'<br/>required reviewer}}
    G -- approve + reason --> A[approve&#40;&#41;<br/>moves 'production' alias]
    G -- reject + reason --> R[reject&#40;&#41;<br/>alias untouched]
    A --> S[API serves it<br/>with version + data hash]
    S -. rollback + reason<br/>same gate .-> RB[rollback&#40;&#41;<br/>previous approved version]
    L & P & A & R & RB --> T[(Hash-chained<br/>audit log)]
```

## Claims and their proof

| Claim | Where it is enforced | Test that fails if it stops being true |
|---|---|---|
| Training never promotes. A candidate is registered `pending-approval` with no alias. | [`registry.register_candidate`](../src/drift/registry.py) | `tests/test_registry.py::test_candidate_registers_as_pending_not_production`, `tests/test_retrain.py::test_candidate_is_registered_pending_and_nothing_is_promoted` |
| Only `approve` and `rollback` can move the production alias, anywhere in the codebase. | [`registry.approve`, `registry.rollback`](../src/drift/registry.py) | `tests/test_change_control.py::test_only_approve_and_rollback_move_the_production_alias` (scans every module's syntax tree for alias-mutating calls) |
| Promotion, rejection and rollback need a named actor and a reason. | `registry._require_actor` | `tests/test_registry.py::test_approve_requires_an_actor` |
| A version can be approved only while pending: never twice, and a rejected version never later. | `registry._require_pending` | `test_cannot_approve_twice`, `test_rejected_version_cannot_be_approved_later` |
| Rollback restores the previous approved version and records who and why. | `registry.rollback` | `test_rollback_restores_previous_approved_version`, `test_rollback_without_prior_approved_version_fails` |
| In GitHub, the approver is authenticated, not self-asserted: promote and rollback jobs run in the protected `production` environment. **Not yet true for the live registry**; see below. | [`promote.yml`](../.github/workflows/promote.yml), [`rollback.yml`](../.github/workflows/rollback.yml) | `tests/test_change_control.py::test_gate_workflows_run_in_the_protected_environment` |
| No other workflow can call the gate. | all workflows | `test_only_gate_workflows_invoke_the_gate` |
| Workflow inputs (the reason, the version) cannot inject shell commands into the gated job. | `env:` indirection in each workflow, integer check in [`drift.cli`](../src/drift/cli.py) | `test_workflow_inputs_never_reach_a_shell_script_directly`, `tests/test_cli.py` |

## What the GitHub gate does not control today

GitHub's runners cannot reach the private MLflow registry, so the promote
and rollback workflows act on a throwaway registry. Live approvals are made
with `drift.cli` from the private network. Every row above except the
GitHub one still holds for them: only `approve` and `rollback` move the
alias, and both refuse without a named actor and a reason. What is lost is
that the actor is self-asserted, no second person is asked, and the audit
entry stays on the machine that made it. See ADR-0004 (correction of
2026-12-29) and the [proposed fix](design/approved-version-in-git.md).

## The one control code cannot prove

The required-reviewer rule on the `production` environment is repository
configuration, not source. Without it the promote workflow runs unattended.
Verify it directly:

```bash
gh api repos/GABRIELS562/calibration-drift-detection/environments/production \
  --jq '.protection_rules[] | select(.type=="required_reviewers") | .reviewers[].reviewer.login'
```
