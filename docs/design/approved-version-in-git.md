# Design note: the approved model version, held in git

**Status: proposed, not built.** Written 2026-12-29 to close the gap
recorded in ADR-0004 (correction of 2026-12-29). Building it needs its own
ADR, or an amendment to ADR-0004.

## The gap

The GitHub `production` environment authenticates the approver, but GitHub's
runners cannot reach the private MLflow registry, so they cannot move the
live `production` alias. Live approvals are made with the CLI, where the
actor is self-asserted. The obvious fix, giving CI a route into the cluster
or the registry, would undo a property the project is built on: CI holds no
cluster credentials, and the cluster pulls what is in git (ADR-0008).

## The idea

Make the approved version a value in git, and let the cluster act on it.
This is the same pattern as deploying by digest (ADR-0008): CI writes a
reviewed value to git, and the cluster pulls it.

1. **The value.** `deploy/chart/values.yaml` gains `model.approvedVersion`
   (empty until the first approval).
2. **Who may change it.** Only `promote.yml` and `rollback.yml`, after the
   `production` environment's reviewer approves. The job commits the new
   value to `main`, as the pin job does. The commit message carries the
   version, the reason, `github.actor` and the run URL. CI touches git and
   nothing else.
3. **The cluster pulls it.** Argo CD syncs the change. An in-cluster step
   (a pre-sync hook job, or an init step of the API pod) calls the existing
   `registry.approve` or `registry.rollback`. It passes the version, the
   actor and the reason taken from git, and the commit SHA as a new
   `approval_commit` tag. `registry` stays the only code that moves the
   alias, and the guard in `test_change_control.py` is unchanged.
4. **Serving follows.** The version is in the pod template, so a change
   rolls the API pods. That also removes the "promotion needs a restart"
   limitation.

This is the "promotion by pull request" option that ADR-0004 rejected, and
the reason it was rejected is what this design fixes. ADR-0004 objected that
the approval would live in git while the version lived in MLflow, with
nothing binding them. Here the in-cluster step writes the commit SHA onto
the model version, so each record points at the other.

## What it would keep and gain

- CI still has no cluster or registry credentials. It writes to git, which
  is protected by the `main` ruleset.
- The approver is authenticated by GitHub on the live system, not only on
  a throwaway registry.
- `git log -- deploy/chart/values.yaml` becomes a reviewable change history
  of what was approved, when, by whom and why.
- The job can append the approval to the published `audit-log` branch as
  the workflows already do, so live approvals reach the verified trail.

## Open questions to settle before building

- **Refusals happen late.** If git names a version the registry would refuse
  (unknown, rejected, already superseded), the in-cluster step must fail
  loudly, leave production unchanged, and raise an alert. The reviewer then
  learns about it after approving, not before.
- **The reviewer can't see the candidates.** GitHub cannot list them, so
  the reviewer needs the candidate's evidence (model card, comparison)
  from somewhere it can see, such as a summary published by the in-cluster
  job.
- **Where candidates are made.** The in-cluster evaluation job today only
  summarises. For this design, candidates must be registered in the live
  registry, so that job would also run the pipeline.
- **Concurrent commits to `values.yaml`.** The pin job and the promote job
  both write it. They need a shared concurrency group, or the same
  rebase-and-retry loop the pin job uses.
- **Git and the registry disagree.** If someone uses the CLI anyway, the
  alias and git differ. Either the in-cluster step reconciles back to git,
  or a metric reports the mismatch and an alert fires.

## Tests it would need

- `promote.yml` and `rollback.yml` edit only `model.approvedVersion`, only
  after the environment approval, and never force-push.
- No workflow gains cluster or registry credentials (the existing
  `test_no_workflow_can_reach_the_cluster` stays green).
- The in-cluster step refuses an unknown or rejected version and leaves the
  alias untouched.
- The `approval_commit` tag is written and matches the commit that changed
  the value.
