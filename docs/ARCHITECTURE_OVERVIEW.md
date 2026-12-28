# Data Detective — architecture overview

## End-to-end architecture

```mermaid
flowchart TD
  A[Weather API or offline JSON fixture] --> B[Extract and preserve raw payload]
  B --> C[Bronze: raw JSON]
  B --> D[Schema drift detection and contract validation]
  D -->|Valid| E[Transform typed weather records]
  D -->|Blocking drift and healing enabled| F[Repair orchestration]
  F --> G[Approved fingerprint patch / deterministic rules / bounded model proposal]
  G --> H[Independent validator + historical overlap where required]
  H -->|Validated| E
  H -->|Rejected| Q[Quarantine + failure audit]
  D -->|Blocking drift; no safe repair| Q
  E --> I[Silver: Parquet]
  I --> J[Gold: DuckDB analytical tables]
  J --> K[Execution and drift/healing audit]
  K --> L[Prometheus metrics via Pushgateway]
  L --> M[Prometheus]
  M --> N[Grafana dashboards and alerting]
  O[Docker scheduler] --> A
```

*Conceptual view:* failure auditing can happen even when no Parquet/Gold weather rows are loaded, and the observability path is provided by the application wrapper for each execution.

## Key engineering choices

**Bronze → Silver → Gold:** raw evidence is preserved before validation, Parquet provides columnar intermediate storage, and DuckDB holds queryable Gold records and run history.

**Fail closed on blocking drift:** invalid input does not silently enter the analytical weather table. Failed runs retain reason information and quarantine artifacts.

**Constrained repair operations:** the model, when enabled, proposes only mappings, numeric casts, and justified unit conversions. Validation and historical checks remain independent of the model. Known aliases can be repaired without LLM access.

**Idempotent analytical layer:** reprocessing the same input produced two run audit records but only 24 distinct Gold weather rows in the verified fixture case.

**Observability:** operational metrics are exposed through Pushgateway and scraped by Prometheus; Grafana visualizes the operational state. Alertmanager and a notifier service are part of the local monitoring stack.

**Deployment and CI:** Docker Compose supports the local runtime. GitHub Actions validates Python 3.12 on Ubuntu and Windows; the main-branch workflow publishes a vetted image to GHCR. Pull-request and check requirements are configured via an active `Protect main` ruleset.

## Boundaries

The evidence covers a weather-data ETL prototype and its reproducible fixture tests. It is not a claim of general-purpose self-repair of arbitrary schemas, fault-free production availability, or live-LLM certification.
