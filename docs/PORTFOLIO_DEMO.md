# Data Detective — portfolio demonstration evidence

## Scope and distinction

This document records demonstrations completed locally on **December 27, 2026**. Offline fixture runs were isolated under an untracked `data/portfolio-demo-*` path and published no operational metrics. The screenshots in `docs/assets/` show the separately running scheduled/monitored instance. They do not depict the fixture test runs.

## Offline ETL and quality gates

| Scenario | Observed result |
| --- | --- |
| Normal ingestion | `status=success`; 24 processed; Bronze JSON, Silver Parquet, Gold DuckDB paths produced |
| Re-ingestion of same fixture | second successful run; Gold still 24 unique rows rather than 48 |
| Blocking schema drift | missing `hourly.temperature_2m`; exit code 1; a failed run and one quarantine payload with reason file; Gold unchanged at 24 |
| Known-alias healing | `temp_2m` renamed back by deterministic rules; `healed=true`, `healing_origin=rules`; Gold still 24 |
| Model proposal validation tests | 5/5 pytest tests passed using fake LLM providers |

The input fixture has **November 24, 2026 UTC** timestamps. These are reproducible offline tests, not claims about a current public weather feed.

### Guardrails demonstrated by tests

- Correct unknown mappings must match historical overlapping values.
- Unsafe AI proposals and unjustified cast/conversion operations are rejected.
- Failure-path payloads remain available for review in quarantine.
- Passing these tests **does not establish live Gemini/Ollama availability**.

## Monitoring screenshots

### Grafana operational overview

![Grafana operational overview](assets/grafana-overview.png)

The captured display showed latest success indicator `1`, last processed batch `96`, unique Gold records `840`, and `11.8` hours since the last successful run. These are snapshot readings, **not test-fixture counts**. The observed age of the last success is not evidence of a specific schedule; consult scheduler configuration to interpret it.

### Reliability panels

![Grafana reliability panels](assets/grafana-reliability.png)

Zero values in drift/quarantine/repair panels describe the **monitored operational time window** and do not contradict the separately isolated error-injection demonstrations.

### Prometheus targets

![Prometheus targets](assets/prometheus-targets.png)

The `prometheus` and `pushgateway` targets both reported `UP` at screenshot time. This verifies scraper connectivity for those targets, not entire application uptime.

## Reproduction notes

From the project root, run the documented offline fixture command with a **separate** `DATA_DETECTIVE_DATA_DIR`. Set `DD_HEALING=off`, `DD_AI_PROVIDER=off` and `DD_PUSHGATEWAY_URL` empty if a completely isolated no-LLM, no-publish run is desired. A normal run can be invoked with:

```powershell
.\.venv\Scripts\python.exe -m pipeline.run --fixture tests/fixtures/normal.json
.\.venv\Scripts\python.exe -m pipeline.inspect
```

For demonstrating repairs and rejection, see `tests/test_etl.py`, `tests/test_healer.py`, and `tests/test_healer_minimal.py`. Avoid running experiments against the operational `data/` directory.
