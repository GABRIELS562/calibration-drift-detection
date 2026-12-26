# DriftServiceDown

**Severity:** critical. **Fires when:** `up{job="calibration-drift"} == 0` for 5 minutes.

## What it means

Prometheus cannot scrape the API's `/metrics`. Either the API is down, or
something between Prometheus and the pod is broken. While this fires,
every other alert for this system is blind: no drift verdicts, no pending
count, no audit status.

## What to check

```bash
kubectl -n calibration-drift get pods,svc,endpoints
kubectl -n calibration-drift describe pod -l app.kubernetes.io/name=calibration-drift
kubectl -n calibration-drift logs deploy/calibration-drift --previous --tail=50
curl -s -o /dev/null -w '%{http_code}\n' http://<node>:30800/health
```

| Symptom | Likely cause |
|---|---|
| Pod `CrashLoopBackOff` or `OOMKilled` | image or startup fault, or memory limit too low |
| Pod Running, `/health` fails | process hung; check logs |
| Pod Running and healthy, still `up == 0` | ServiceMonitor or label mismatch, or a NetworkPolicy blocking the scrape (the ingress rule must allow port 8000 from Prometheus) |
| `ImagePullBackOff` | the pinned digest is missing from the registry, or the package is private |

## What to do

1. Restore the pod. For a bad image, revert the last pin commit on
   `deploy/chart/values.yaml` (`git revert <sha>`) and let Argo CD sync back
   to the previous digest ([ADR-0008](../adr/0008-deploy-by-digest.md)). Do
   not `kubectl edit` the deployment: self-heal will undo it.
2. Once `up` returns to 1, check the other alerts. Anything that would have
   fired during the outage fires now.

Model state is unaffected: the production alias lives in the registry and
does not change when the API restarts.
