# SensorWarning

**Severity:** warning. **Fires when:** `drift_sensors_warned > 0` for 30 minutes.

## What it means

A trend rule (`4_1s` or `10x`) fired on at least one sensor, but no reject
rule did. The sensor is drifting steadily within its limits. In this
dataset the first such signal (batch 5, acetaldehyde) came one batch
before the first rejection.

No candidate is trained for a warning, by design (ADR-0003, ADR-0004).

## What to do

1. Look at which sensors and analytes are warned:
   `curl -s http://<node>:30800/drift-status | jq .warned_sensors`.
2. Check the trend on the **Calibration drift** Grafana dashboard
   ("Rejected and warned sensors").
3. Schedule an instrument check for those sensors. If you judge a new model
   warranted, run the **drift-check** workflow manually. The pipeline
   still trains a candidate only on a rejection.
4. Nothing to approve and nothing to roll back. A warning is an
   investigation, not a stop.
