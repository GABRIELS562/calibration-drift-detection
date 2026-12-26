# NoApprovedModelServed

**Severity:** critical. **Fires when:** `drift_model_ready == 0` for 10 minutes.

## What it means

The API process is running but has no approved model loaded. `/ready`
returns `false`, the pod is NotReady, and `POST /predict` answers 503. This
is the designed behaviour: the service refuses to predict rather than
serve an unapproved model.

## Likely causes

| Cause | How to tell |
|---|---|
| Nothing has ever been approved | `drift.cli status` shows `production: nothing promoted` |
| The registry is unreachable | API logs show connection errors; `calibration-drift-mlflow` pod not Ready |
| The production alias points at a version whose artifacts cannot load | the registry is fine, but the API logs a load failure |

## What to check

```bash
kubectl -n calibration-drift get pods
kubectl -n calibration-drift logs deploy/calibration-drift --tail=50
kubectl -n calibration-drift logs deploy/calibration-drift-mlflow --tail=50
MLFLOW_TRACKING_URI=http://<node>:30500 uv run python -m drift.cli status
```

## What to do

- **Nothing approved:** approve the baseline or a candidate through the
  **promote** workflow. Do not set the alias by hand.
- **Registry down:** recover MLflow first (see
  [deployment.md](../deployment.md#what-this-deployment-taught-us) for
  known failure modes: OOM at low limits, host-header allowlist, version
  skew). The API recovers on its own once it can reach the registry after
  a restart: `kubectl -n calibration-drift rollout restart deploy/calibration-drift`.
- **Bad version:** run the **rollback** workflow with a reason. It restores
  the previous approved version.

The model is loaded at startup, so after any fix restart the API
deployment.
