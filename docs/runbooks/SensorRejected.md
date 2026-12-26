# SensorRejected

**Severity:** critical. **Fires when:** `drift_sensors_rejected > 0` for 5 minutes.

## What it means

The latest production batch broke a reject rule (`1_3s` or `2_2s`) on at
least one sensor's control chart ([ADR-0003](../adr/0003-drift-thresholds.md)).
The instrument is out of control for that sensor and analyte.

Nothing has been deployed. When this verdict came from the `drift-check`
workflow, a candidate model was trained and registered as
`pending-approval`, and it is waiting for a person.

## Why it matters

Results may already have been produced by an instrument that is out of
tolerance. In a laboratory this starts a lookback: which results since
the last in-control run are affected.

## What to check

```bash
curl -s http://<node>:30800/drift-status | jq     # batch, rejected sensors, pending candidates
uv run python -m drift.cli status                 # the candidate and its trigger text
```

The candidate's `trigger` tag names the sensor, analyte, z-score and rule.
Its `comparison` and `regression` tags compare it with the model in
production on the same held-out rows.

## What to do

1. Treat it as an instrument problem first, not a model problem. A rejected
   sensor may need maintenance or replacement. Retraining on a faulty
   sensor's output teaches the model that the fault is normal
   ([ADR-0005](../adr/0005-validating-a-changing-system.md)).
2. Decide on the candidate through the gate, never by hand:
   - promote: run the **promote** workflow with `action=promote` and a reason;
   - decline: run it with `action=reject` and a reason (for example "sensor
     s10 replaced; retrain after next in-control batch").
3. Record the instrument action (maintenance, replacement) in the reason,
   so the audit trail links the model decision to the physical fix.

The alert clears when a later batch evaluates with no rejected sensor.
