#!/usr/bin/env bash
# Reproduce every governed-change scenario end to end, locally.
#
#   ./scripts/demo.sh            # all scenarios
#   PAUSE=1 ./scripts/demo.sh    # wait for Enter between scenarios (for recording)
#
# Needs: uv, git, curl, jq, and the UCI dataset in data/raw/ (see README).
# Runs in a throwaway git worktree with its own SQLite registry, audit log
# and reference statistics, so nothing in this checkout is modified.
set -euo pipefail

ROOT="$(git rev-parse --show-toplevel)"
PORT="${PORT:-8765}"
API="http://127.0.0.1:${PORT}"
SCRATCH="$(mktemp -d)"
WORK="$SCRATCH/demo"
API_PID=""

for tool in uv git curl jq; do
  command -v "$tool" >/dev/null || { echo "missing: $tool" >&2; exit 1; }
done
[ -f "$ROOT/data/raw/batch1.dat" ] || { echo "dataset missing: see README" >&2; exit 1; }

cleanup() {
  cd "$ROOT"
  [ -n "$API_PID" ] && kill "$API_PID" 2>/dev/null || true
  git -C "$ROOT" worktree remove --force "$WORK" 2>/dev/null || true
  rm -rf "$SCRATCH"
}
trap cleanup EXIT

say() { printf '\n\033[1m== %s\033[0m\n' "$*"; [ -n "${PAUSE:-}" ] && read -r -p "(enter)" _ || true; }
run() { printf '\033[2m$ %s\033[0m\n' "$*" >&2; "$@"; }

start_api() {
  [ -n "$API_PID" ] && kill "$API_PID" 2>/dev/null && wait "$API_PID" 2>/dev/null || true
  uv run uvicorn drift.api:app --port "$PORT" --log-level warning &
  API_PID=$!
  for _ in $(seq 1 60); do curl -sf "$API/health" >/dev/null && return; sleep 0.5; done
  echo "API did not start" >&2; exit 1
}

# One real sample from a batch, as the JSON body /predict expects.
sample() {
  uv run python -c "
import json; from drift.data import load_batch, feature_columns
row = load_batch($1).iloc[0]
print(json.dumps({'features': {c: float(row[c]) for c in feature_columns()}}))"
}

git -C "$ROOT" worktree add --quiet --detach "$WORK" HEAD
ln -s "$ROOT/data/raw" "$WORK/data/raw"
cd "$WORK"
uv sync --locked --quiet
export MLFLOW_TRACKING_URI="sqlite:///$WORK/mlflow.db" MLFLOW_DISABLE_AGENT_HINT=1
export DRIFT_ACTOR="reviewer@lab"

say "1. A baseline is trained. It registers as pending; nothing is in production."
run uv run python -m drift.train | grep -E "version=|metrics="
run uv run python -m drift.cli status

say "2. With no approved model, the service refuses to be ready and to predict."
start_api
run curl -s "$API/ready" | jq -c
printf '\033[2m$ curl -X POST %s/predict ...\033[0m\n' "$API"
curl -s -o /dev/null -w "HTTP %{http_code}\n" -X POST "$API/predict" \
  -H 'content-type: application/json' -d "$(sample 1)"

say "3. A named reviewer approves the baseline, with a reason."
run uv run python -m drift.cli approve 1 --reason "initial validated baseline on batch 1"
start_api
run curl -s "$API/ready" | jq -c

say "4. Batch 7 arrives. Sensors are rejected; a candidate is prepared and left pending."
set +e
uv run python -m drift.pipeline --batch 7
echo "pipeline exit code: $? (10 = candidate waiting for a human)"
set -e
run uv run python -m drift.cli status

say "5. An approval without a person is refused; with one, the candidate is promoted."
run uv run python -m drift.cli approve 2 --actor "" --reason "no one" || true
run uv run python -m drift.cli approve 2 --reason "sensors 1, 9, 10 serviced; candidate reviewed"
start_api
run curl -s "$API/ready" | jq -c

say "6. Rollback: production returns to the previous approved version in one step."
run uv run python -m drift.cli rollback --reason "demo: revert to v1"
start_api
run uv run python -m drift.cli status

say "7. Trace one prediction back to its approval, training data and reference."
printf '\033[2m$ curl -X POST %s/predict (one real batch-1 sample)\033[0m\n' "$API"
PREDICTION="$(curl -s -X POST "$API/predict" -H 'content-type: application/json' -d "$(sample 1)")"
echo "$PREDICTION" | jq
VERSION="$(echo "$PREDICTION" | jq -r .model_version)"
TRAINED_ON="$(echo "$PREDICTION" | jq -r .dataset_sha256)"
echo "approval record for version $VERSION (MLflow version tags):"
uv run python -c "
import mlflow; t = mlflow.MlflowClient().get_model_version('calibration-drift-classifier', '$VERSION').tags
for k in ('approval_status', 'approved_by', 'approval_reason', 'approved_at', 'dataset_sha256'):
    print(f'  {k}: {t.get(k)}')"
echo "the same decision in the audit log:"
jq -c "select(.action == \"approved\" and .details.version == \"$VERSION\") | {seq, actor, details, hash: .hash[0:16]}" audit/audit.jsonl
echo "the training data, re-hashed from the raw file:"
RAW="$(uv run python -c "from drift.data import RAW_DIR; from drift.reference import sha256_of_file; print(sha256_of_file(RAW_DIR / 'batch1.dat'))")"
echo "  sha256(batch1.dat)            = $RAW"
echo "  reference statistics carry    = $(jq -r .dataset_sha256 data/reference/baseline_stats.json)"
echo "  the prediction says           = $TRAINED_ON"
[ "$RAW" = "$TRAINED_ON" ] && echo "  -> all three match"

say "8. The audit trail verifies; editing one line is caught, and the alert gauge drops to 0."
run uv run python -m drift.cli verify-audit --path audit/audit.jsonl --result artifacts/audit/verification.json
curl -s "$API/metrics" | grep "^drift_audit_chain_valid"
cp audit/audit.jsonl tampered.jsonl
sed -i.bak '2s/initial validated baseline on batch 1/approved without review/' tampered.jsonl
echo "(changed one word in entry 2: the approval reason)"
set +e
uv run python -m drift.cli verify-audit --path tampered.jsonl \
  --result artifacts/audit/verification.json
echo "verify-audit exit code: $? (3 = verification failed)"
set -e
curl -s "$API/metrics" | grep "^drift_audit_chain_valid"
echo "(drift_audit_chain_valid 0 is what fires AuditVerificationFailed in the cluster)"

say "Done. The worktree, registry and audit log are deleted on exit."
