# Architecture decision records

Each record states the context, the decision, the options rejected and the
consequences. Read the relevant one before changing what it covers.

| ADR | Decision | Status | Governs |
|---|---|---|---|
| [0001](0001-project-purpose.md) | The deliverable is the governance around a deliberately simple model, not the model | Accepted, built | Scope |
| [0002](0002-dataset-and-baseline.md) | UCI Gas Sensor Array Drift; batch 1 is the reference; random forest baseline saved with skops | Accepted, built | `data.py`, `train.py`, `reference.py` |
| [0003](0003-drift-thresholds.md) | Westgard multirules per sensor per gas drive action; PSI is descriptive only | Accepted, built | `westgard.py`, `detect.py`, `retrain.py` |
| [0004](0004-gated-promotion.md) | Retraining produces a candidate; only a named person produces a deployment | Accepted, built | `registry.py`, `promote.yml`, `rollback.yml` |
| [0005](0005-validating-a-changing-system.md) | Validate the process that produces models, then each model against it; hash-chained audit trail | Accepted, built | `audit.py`, `model_card.py` |
| [0006](0006-build-vs-buy-ml-platform.md) | On AWS: buy the registry, build the rest | Accepted, **design only, not built** | `docs/aws/` |
| [0007](0007-inference-hosting.md) | On AWS: Bedrock on-demand for the summariser | Accepted, **design only, not built** | `docs/aws/07-inference.md` |
| [0008](0008-deploy-by-digest.md) | Deploy by immutable digest; CI records the digest in git | Accepted, built | `image.yml`, `deploy/chart/` |

## Writing a new one

Copy the headings of an existing record (Status, Context, Decision,
Options considered, Consequences), take the next number, and add a row here.
`tests/test_docs.py` fails if a record is missing from this table.
