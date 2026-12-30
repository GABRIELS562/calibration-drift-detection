# ADR-0008: Deploy by digest, pinned in git by CI

## Status

Accepted — 2026-12-26

## Context

The chart deployed `ghcr.io/…/calibration-drift-detection:main` with
`imagePullPolicy: IfNotPresent`. That combination does not deploy new
code:

1. CI builds a new image and moves the `main` tag to it.
2. Nothing in git changes, so Argo CD sees no difference between desired
   and live state and does nothing.
3. Even when a pod is recreated, `IfNotPresent` finds an image already
   cached under `:main` on the node and runs that, whatever the tag now
   points to.

The cluster therefore kept running whichever image the node first pulled,
while the registry, the tag and the git history all suggested otherwise.
For a project whose claim is that the repository is the record of what is
running, this is the worst kind of fault: nothing fails and nothing
alerts, but the record is wrong. "Which code produced this prediction?"
had no reliable answer.

## Decision

**Deploy by immutable digest, and record the digest in git.**

- The chart references the image as `repository@sha256:…` whenever
  `image.digest` is set
  ([`_helpers.tpl`](../../deploy/chart/templates/_helpers.tpl)). With a
  digest, `IfNotPresent` is correct: a cached copy *is* the right image.
  If no digest has ever been pinned, the chart falls back to the tag with
  `imagePullPolicy: Always`, so even the fallback does not repeat the
  fault.
- After a build on `main`, a separate `pin` job in
  [`image.yml`](../../.github/workflows/image.yml) commits the new digest to
  `deploy/chart/values.yaml`, as `calibration-drift-bot`. Argo CD sees a git
  change and rolls the deployment. The commit is the deployment record:
  `git log -p deploy/chart/values.yaml` lists every image that has run,
  when, and which source commit built it.
- The pin job has `contents: write` and nothing else. The build job has
  `packages: write` and no write access to the repository. Neither has
  cluster credentials.

**Loop guards.** The bot commit must not trigger another build:

- `image.yml` runs only on changes to `src/**`, the Dockerfile, the lock
  file and itself, and a commit that only touches `values.yaml` matches
  none of them;
- pushes made with `GITHUB_TOKEN` do not start workflow runs;
- the build job also skips commits whose actor is `github-actions[bot]`.

Any one of these is enough. The three are independent, so a change to one
does not reopen the loop. `tests/test_delivery.py` asserts all of them.

## Consequences

**Easy:**
- The running image is exactly the one named in git, and the git log is
  its deployment history.
- Rollback of an image is `git revert` of a pin commit. Argo CD does the
  rest.
- A later supply-chain gate (scan, signature) slots in naturally: an image
  that fails it is simply never pinned, so it is never deployed.

**Hard / accepted costs:**
- **A bot commits to `main`.** If `main` is protected with required pull
  requests, the push is refused. The bot then needs a bypass in the
  ruleset, or pins must move to an auto-merged PR. Neither is configured
  today.
- **Bot commits get no CI run** (they use `GITHUB_TOKEN`). They change one
  line in `values.yaml`, and `helm lint` would catch a malformed one only
  on the next human commit.
- **Model promotion is unaffected.** A digest pins the *code*. Which
  *model* the code serves is still the registry alias, moved only by the
  approval gate (ADR-0004), and a newly approved model still needs a pod
  restart.

## Options considered

- **Keep the tag and set `imagePullPolicy: Always`.** Fixes the cached
  image on pod restart, but Argo CD still has no git change to act on, so
  nothing restarts the pod. The record stays wrong, just less often.
- **Argo CD Image Updater.** Watches the registry and writes the digest
  back. It does the same job with another component to run and secure.
  Worth it with many images, but not for one.
- **Pin by pull request instead of a direct commit.** Each deployment
  becomes a reviewed change, which suits a stricter environment. It was
  rejected here because the code change was already reviewed when it
  merged, and a second approval for the same change adds friction without
  adding information. It is the right choice if `main` is put behind
  required reviews.
- **Unique tags (`sha-<commit>`) instead of digests.** Readable, but tags
  are mutable by anyone with push rights to the registry. A digest is not.

## Related

- ADR-0004 — gated promotion (models, not images)
- `deploy/chart/templates/_helpers.tpl` — image and pull-policy helpers
- `.github/workflows/image.yml` — build and pin
- `tests/test_delivery.py` — no cluster credentials in CI, loop guards,
  digest-only templates
