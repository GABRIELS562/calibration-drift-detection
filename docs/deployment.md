# Deployment

The system runs on a single-node homelab K3s host, deployed by
Argo CD from this repository. The cluster reconciles to what is committed
here: a change made by hand in the cluster is reverted on the next sync,
which is what makes the repository the record of what is running.

## Topology

| Component | How it runs | Reached at |
|---|---|---|
| Serving API | Deployment, 1 replica, non-root, read-only rootfs | NodePort `30800` |
| MLflow (registry + tracking) | Deployment + 5 Gi PVC, `Recreate` strategy | NodePort `30500` |
| Drift evaluation | CronJob, weekly, writes to a 2 Gi PVC | — |
| Audit verification | CronJob, daily, verifies the published `audit-log` trail and writes the result to the same PVC ([audit-trail.md](audit-trail.md)) | — |
| Prometheus / Grafana / Alertmanager | `kube-prometheus-stack` | `30900` / `30300` / `30930` |
| Argo CD | `argocd` namespace | port-forward |

The API mounts the evaluation volume **read-only**: it reports verdicts, it
never writes them.

## Why K3s, and why its own host

The first host also ran an OpenShift Local (CRC) cluster for a separate
project. It was not reused: its cluster certificates expire about 30 days
after the VM is stopped, so recovering it would have meant rebuilding it
and putting an unrelated project at risk. K3s also costs ~500 MiB against
CRC's ~12 GiB.

The cluster now runs on a separate, wired, always-on mini PC (4 cores /
8 threads, 8 GB) that shares the machine with one small
Docker app, so that project's demonstrations, which deliberately break
things, cannot reach this registry or audit log.

## Installation

K3s is installed so that nothing already on the host moves, and so that
nothing it serves is reachable except over the tailnet:

```bash
# Kubernetes watches more files than Ubuntu's default of 128 instances allows
echo 'fs.inotify.max_user_instances=512' | sudo tee /etc/sysctl.d/90-k3s.conf
sudo sysctl --system

sudo mkdir -p /etc/rancher/k3s
sudo tee /etc/rancher/k3s/config.yaml >/dev/null <<'EOF'
https-listen-port: 6444
disable: [traefik, servicelb]
write-kubeconfig-mode: "0600"
tls-san: [<tailnet-ip>]
kube-proxy-arg:
  - nodeport-addresses=<tailnet-ip>/32
kubelet-arg:
  - system-reserved=cpu=500m,memory=1Gi
  - kube-reserved=cpu=500m,memory=512Mi
  - eviction-hard=memory.available<500Mi
EOF
curl -sfL https://get.k3s.io | INSTALL_K3S_CHANNEL=stable sh -

# A copy of the admin kubeconfig readable only by you
mkdir -p ~/.kube && sudo cat /etc/rancher/k3s/k3s.yaml > ~/.kube/k3s.yaml
chmod 600 ~/.kube/k3s.yaml && export KUBECONFIG=~/.kube/k3s.yaml
```

- `https-listen-port: 6444`: keeps clear of `6443`, which was already taken on the first host.
- `disable: [traefik, servicelb]`: no ingress controller and no load balancer claim `:80` or `:443`; services are reached by NodePort.
- `write-kubeconfig-mode: "0600"`: the admin kubeconfig is readable by root only. It is cluster-admin, so it must not be world-readable.
- `tls-san`: the API server's certificate is valid for the tailnet address, so `kubectl` works from a laptop on the tailnet.
- `nodeport-addresses`: NodePorts (API, MLflow, Grafana, Prometheus, Alertmanager) answer on the tailnet address only, not on the LAN.
- `kubelet-arg`: memory is held back for the host and its other app, and pods are evicted before the host runs short.

Then Argo CD, the monitoring stack, and the application:

```bash
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts
kubectl create namespace argocd
kubectl create namespace calibration-drift
kubectl apply -n argocd -f https://raw.githubusercontent.com/argoproj/argo-cd/stable/manifests/install.yaml
helm upgrade --install kube-prometheus-stack prometheus-community/kube-prometheus-stack \
  -n monitoring --create-namespace \
  --set grafana.service.type=NodePort --set grafana.service.nodePort=30300 \
  --set prometheus.service.type=NodePort --set prometheus.service.nodePort=30900 \
  --set alertmanager.service.type=NodePort --set alertmanager.service.nodePort=30930 \
  --set prometheus.prometheusSpec.retention=7d \
  --set prometheus.prometheusSpec.resources.requests.memory=400Mi \
  --set prometheus.prometheusSpec.resources.limits.memory=1Gi
kubectl apply -f deploy/argocd/application.yaml
```

## Operating it

**This is how live approvals are made today.** GitHub's runners cannot
reach the registry, so the promote and rollback workflows do not move the
live `production` alias (ADR-0004, correction of 2026-12-29). Run the CLI
from a machine on the private network. It refuses without `--actor` and
`--reason` and records both, but the actor is self-asserted and the audit
entry is written to that machine's `audit/audit.jsonl`, not the published
`audit-log` branch. Keep that file.

```bash
export MLFLOW_TRACKING_URI=http://<node>:30500

uv run python -m drift.train                  # register a candidate (pending)
uv run python -m drift.cli status             # what is approved, by whom, why
uv run python -m drift.cli approve 2 --actor you --reason "..."
uv run python -m drift.cli rollback --actor you --reason "..."

# run an evaluation immediately rather than waiting for the schedule
kubectl -n calibration-drift create job manual --from=cronjob/calibration-drift-evaluate
```

A newly approved model is picked up on pod start:
`kubectl -n calibration-drift rollout restart deploy/calibration-drift`.

## Upgrading MLflow

The registry holds every approval, so its upgrades are deliberate:

1. Change `mlflow.image` in `values.yaml` **and** the `mlflow` version in
   `uv.lock` together. Client and server must match (fault 3 below).
2. On the next start, the `backup-and-migrate` init container copies
   `mlflow.db` to `/mlflow/backups/mlflow.db.before-v<new version>`, then
   runs `mlflow db upgrade`. It takes one backup per version, so restarts do
   not pile up copies.
3. A newer schema cannot be opened by the older server. **To roll back an
   MLflow upgrade**, revert the image change *and* restore the backup:

```bash
# 1. stop the registry so nothing writes during the restore
kubectl -n calibration-drift scale deploy/calibration-drift-mlflow --replicas=0

# 2. swap the backup in, keeping the migrated file alongside it
VERSION=3.19.0   # the version whose upgrade is being undone
kubectl -n calibration-drift apply -f - <<EOF
apiVersion: v1
kind: Pod
metadata:
  name: mlflow-restore
spec:
  restartPolicy: Never
  securityContext: {runAsNonRoot: true, runAsUser: 10001, fsGroup: 10001}
  containers:
    - name: restore
      image: busybox:1.37
      command: ["sh", "-c"]
      args:
        - cp /mlflow/mlflow.db /mlflow/mlflow.db.after-v${VERSION} &&
          cp /mlflow/backups/mlflow.db.before-v${VERSION} /mlflow/mlflow.db &&
          echo restored
      securityContext: {allowPrivilegeEscalation: false, capabilities: {drop: [ALL]}}
      volumeMounts: [{name: data, mountPath: /mlflow}]
  volumes:
    - name: data
      persistentVolumeClaim: {claimName: calibration-drift-mlflow}
EOF
kubectl -n calibration-drift logs -f pod/mlflow-restore    # expect "restored"
kubectl -n calibration-drift delete pod mlflow-restore

# 3. put the old server back through git; Argo CD syncs it and scales it up
git revert <the commit that changed mlflow.image>
```

The backup-and-migrate step is tested locally (below). This restore
procedure has not been run against the live cluster. Rehearse it on a copy
of the volume before relying on it.

Approvals made between the upgrade and the restore exist only in the
"after" copy. They are also in the local `audit/audit.jsonl` of the machine
that made them (live approvals are made with the CLI, see "Operating it");
reapply them with `drift.cli approve`.

Tested locally with the pinned images: a 3.16.1 registry is backed up and
migrated by 3.19.0, the backup opens with 3.16.1, and the migrated database
starts on 3.19.0 with no further migration.

## What this deployment taught us

Five faults that only appeared once it ran on real infrastructure. Each is
fixed in the chart, and each is the kind of thing a passing test suite does
not catch:

1. **`/ready` and `/metrics` returned 500 with the registry unreachable.**
   Unit tests always had a working MLflow. A readiness probe that errors
   instead of answering `false` makes Kubernetes behave wrongly, and a
   `/metrics` that 500s breaks scraping. Both now degrade.
2. **MLflow was OOMKilled at a 1 Gi limit.** It holds ~300–400 MiB per
   worker. The symptoms were probe timeouts, flapping readiness and a
   NodePort that was never programmed — none of which say "memory".
3. **MLflow 3.6.0 server against a 3.16.1 client** returned 500 on registry
   writes. Version skew between the process that trains and the registry
   that records it is a traceability hazard, not just a compatibility one.
4. **`--allowed-hosts` replaces MLflow's default allowlist**, so the
   kubelet's probe (Host = pod IP) was rejected by its own DNS-rebinding
   protection and the pod restart-looped while starting cleanly.
5. **The NetworkPolicy denied every external caller.** Restricting ingress
   to pod sources blocks NodePort traffic. The egress restriction is the
   control worth keeping; the service port should accept its own callers.

## Known limitations

- **MLflow is backed by SQLite on a single RWO volume.** It is deliberately
  single-replica with a `Recreate` strategy. Postgres is the answer at real
  volume; this is adequate for one instrument and one operator, and is the
  first thing to change if it is not.
- **No Vault or External Secrets Operator**, contrary to the original plan.
  There is currently nothing to put in them: MLflow runs without
  authentication and no API key is configured. Installing a secrets
  manager to hold zero secrets is ceremony, not a control. The correct
  sequence is to enable MLflow authentication first and then manage that
  credential — at which point it becomes worth doing, and it is the next
  security task.
- **MLflow and the API are exposed by NodePort with no authentication**,
  reachable by anyone on the host's private network or VPN. Acceptable for a
  single-operator homelab; not acceptable anywhere else. An ingress with
  authentication is the fix.
- **Promoting a new version needs a pod restart.** Until a model is
  approved the API retries the registry on every probe and becomes ready on
  its own (`test_the_api_becomes_ready_once_a_model_is_approved_without_a_restart`).
  Once a model is loaded it is kept, so a *later* promotion or rollback is
  only served after
  `kubectl -n calibration-drift rollout restart deploy/calibration-drift`.
- **Single node.** No availability story; the node is a single point of
  failure and the PVCs are `local-path`.
