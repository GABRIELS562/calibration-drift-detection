# Control mapping

How each control in this repository is **designed to support** what ISO/IEC
17025:2017 and GAMP 5 ask of a measurement system that changes over time.

Read this as an engineer's map, not an assessment. The project is not
accredited, validated or audited against either framework, and nothing here
claims it is. Clause references are indicative. A real laboratory would
place these controls inside its own quality system, and its own assessor
would decide whether they are enough.

Each row names the file that implements the control and the test that
checks it, so every claim can be verified (`tests/test_docs.py` fails if a
named test disappears).

## Controls

| # | What the framework asks for | How this repo is designed to support it | Evidence | ISO 17025 | GAMP 5 |
|---|---|---|---|---|---|
| 1 | Only a validated method produces reported results | A model reaches `production` only through a named person's approval. Training registers a candidate with no alias. | `src/drift/registry.py`, `test_candidate_registers_as_pending_not_production`, `test_only_approve_and_rollback_move_the_production_alias` | 7.2.1 | Validation before release |
| 2 | Changes are authorised, recorded and traceable | `approve()` refuses without an actor and a reason, and records both on the model version and in the audit trail | `test_approve_requires_an_actor`, `test_approve_sets_production_alias_and_records_who` | 7.2.1.5, 8.5 | Change management |
| 3 | The person asking for a change is not the person approving it | The pipeline can only register candidates. The promote and rollback workflows run in the `production` GitHub environment and wait for its required reviewer. **That gate does not yet control the live registry** (first gap below). | `docs/change-control.md`, `test_gate_workflows_run_in_the_protected_environment`, `test_only_gate_workflows_invoke_the_gate` | 6.2, 4.1 | Separation of duties |
| 4 | Gate inputs cannot be used to run other commands | Workflow inputs reach the shell only through environment variables, and the version must be a positive integer | `test_workflow_inputs_never_reach_a_shell_script_directly`, `test_version_must_be_a_positive_integer` | 7.11.3 | System security |
| 5 | Results trace back to the method that produced them | Every prediction returns the model version and the SHA-256 of its training data. That hash links to the committed reference statistics and the approval record. | `docs/traceability.md` (worked example), `test_predict_returns_a_class_and_the_serving_version` | 6.5, 7.8 | Data integrity (ALCOA+) |
| 6 | Records are attributable, contemporaneous and original | Append-only `audit.jsonl`, one entry per event, each with actor and UTC timestamp | `src/drift/audit.py`, `test_appending_never_rewrites_earlier_lines`, `test_action_and_actor_are_required` | 7.5, 8.4 | ALCOA+ |
| 7 | Changes to records are detectable | SHA-256 hash chain; verification names the first broken entry | `test_verify_detects_an_edited_entry`, `test_verify_detects_a_deleted_entry`, `test_verify_detects_an_appended_forgery` | 8.4.2 | Audit trail integrity |
| 8 | Records outlive the system that wrote them | CI writers publish the trail to a protected `audit-log` branch (fetch, verify, append, verify, normal push) and keep a copy as a run artifact | `docs/audit-trail.md`, `test_every_writer_restores_the_trail_before_and_publishes_after`, `test_the_audit_branch_is_never_force_pushed` | 8.4.2 | Record retention |
| 9 | Record integrity is checked, not assumed | Daily verification of every commit on the audit branch in CI, and in the cluster, exported as a metric with an alert and runbook | `.github/workflows/audit-verify.yml`, `test_scheduled_verification_is_read_only_and_checks_every_commit`, `test_metrics_report_a_broken_audit_chain` | 8.4, 8.8 | Periodic review |
| 10 | Quality control of results | Westgard multirules on each sensor's response per gas, every batch | `src/drift/westgard.py`, `test_1_3s_fires_on_current_point_beyond_3_sigma`, `test_2_2s_needs_two_consecutive_same_side_beyond_2_sigma` | 7.7.1 | Ongoing performance verification |
| 11 | A defined action on an out-of-control result | Reject rules trigger a candidate; warning rules alone never do (ADR-0003) | `test_any_rejected_sensor_triggers`, `test_no_rejected_sensors_does_not_trigger` | 7.7.3 | Deviation handling |
| 12 | Nonconforming work is identified | Each rejection names the sensor, the gas and the rule | `test_trigger_reason_names_the_rule_and_analyte` | 7.10 | Deviation / CAPA input |
| 13 | A documented response to each alarm | One runbook per alert, linked from the alert itself | `docs/runbooks/`, `test_there_is_exactly_one_runbook_per_alert`, `test_every_alert_links_to_its_runbook` | 7.10, 8.7 | Incident management |
| 14 | Return to a known-good state | `rollback()` restores the previously approved version in one step and records who and why | `test_rollback_restores_previous_approved_version` | 7.10.2 | Contingency |
| 15 | Software is under configuration control | `uv.lock` pins all 147 packages by hash. Images deploy by digest, and the digest is recorded in git. | `docs/adr/0008-deploy-by-digest.md`, `test_values_carry_exactly_one_digest_pin`, `test_workloads_deploy_by_digest_when_one_is_pinned` | 7.11 | Configuration management |
| 16 | What is deployed is what was reviewed | No CI job holds cluster credentials; Argo CD pulls the chart from this repository | `test_no_workflow_can_reach_the_cluster`, `test_argo_cd_pulls_the_chart_from_this_repository` | 7.11.3 | Controlled release |
| 17 | Third-party components are assessed | Dependency audit, secret scan, image scan with a blocking gate, SBOM | `docs/supply-chain.md`, `test_an_image_is_pinned_only_after_its_scan_passes` | 6.6, 7.11 | Supplier assessment |
| 18 | The validated state is version-controlled | Reference statistics and thresholds are committed; changes go through a pull request | `data/reference/baseline_stats.json`, `test_compute_reference_stats_rejects_multiple_batches` | 7.11.3 | Configuration items |
| 19 | Model files cannot run code when loaded | skops serialisation with a declared list of trusted types, not pickle | `src/drift/train.py` (`SKOPS_TRUSTED_TYPES`), ADR-0002 | 7.11.3 | System security |
| 20 | Computer-generated advice is not a decision | The LLM summary is labelled advisory; no decision module imports it, and it cannot fail the run | `test_no_decision_path_imports_the_summariser`, `test_drift_check_runs_the_summary_after_the_verdict_and_cannot_fail_it` | 7.11 | Intended use |
| 21 | Intended use and limits are stated | Generated model cards per version, including an explicit "not a reportable method" statement | `src/drift/model_card.py`, `test_card_states_intended_use_and_limitations` | 7.8 | Intended use statement |
| 22 | Decisions are documented with their rationale | Architecture decision records, each with the options rejected | `docs/adr/README.md` | 8.3 | Design documentation |

## Gaps, stated deliberately

| Gap | Consequence | What would close it |
|---|---|---|
| **The GitHub approval gate does not control the live registry** | GitHub's runners cannot reach the private MLflow registry, so the promote and rollback workflows act on a throwaway registry created for the run. Live approvals are made with `drift.cli` from a machine on the private network. That path still refuses without a named actor and a reason, and still writes the version tags and an audit entry. But the actor is self-asserted rather than authenticated by GitHub, no second person is asked, and the audit entry goes to that machine's local log, not the published `audit-log` branch. | Hold the approved version in git, changed only by the protected workflow and pulled by the cluster: [proposed design](design/approved-version-in-git.md), not built |
| The audit trail is tamper-*evident*, not tamper-*proof* | A repository admin could delete the branch rule and rewrite the branch. Verification would detect it, but not prevent it. | WORM storage (S3 Object Lock) in a separate account, sketched in `docs/aws/` |
| One person holds both reviewer and admin rights | No separation between approving a change and administering the controls on approval | A second reviewer, and admin rights held by someone who does not approve |
| Individual predictions are not stored | Each response carries its model version and data hash, but nothing keeps a copy | A per-request record written by the caller or a prediction log |
| Re-evaluation is event-driven | A batch arriving triggers a check; nothing forces one on a calendar | A defined calibration interval with a scheduled check |
| Raw data is not in the repository | Only its hash is committed, so reproducing a run needs the public download | Accepted: licensing and size |
| The registry is SQLite with no authentication | Anyone on the host's private network can write to it | Postgres and MLflow authentication behind an ingress (`docs/deployment.md`) |
