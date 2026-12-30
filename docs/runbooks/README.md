# Runbooks

One page per alert in
[`prometheusrule.yaml`](../../deploy/chart/templates/prometheusrule.yaml).
Each alert's `runbook_url` points here, and `tests/test_runbooks.py` fails
if an alert has no page or a page lacks *What it means* and *What to do*.

| Alert | Severity | In one line |
|---|---|---|
| [SensorRejected](SensorRejected.md) | critical | The instrument is out of control; a candidate model is waiting for a human. |
| [SensorWarning](SensorWarning.md) | warning | An early trend signal. Investigate; nothing is forced. |
| [CandidateAwaitingApprovalTooLong](CandidateAwaitingApprovalTooLong.md) | warning | A decision has been pending for over 24 h. |
| [NoApprovedModelServed](NoApprovedModelServed.md) | critical | The API is up but refusing predictions (503). |
| [AuditVerificationFailed](AuditVerificationFailed.md) | critical | The audit trail does not verify, or has not been verified for 2 days. |
| [DriftServiceDown](DriftServiceDown.md) | critical | Prometheus cannot scrape the API. |

Names used throughout: namespace `calibration-drift`, API deployment
`calibration-drift`, registry `calibration-drift-mlflow`, CronJobs
`calibration-drift-evaluate` and `calibration-drift-audit-verify`.
