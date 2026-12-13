# Milestone 5 — Metrics adapter fix

Apply AFTER extracting the main Milestone 5 ZIP. This patch changes only
`observability/metrics.py` and `tests/test_observability.py`.

Issue 1: existing ETL Docker image was not rebuilt when only monitoring services
were built. Rebuild `etl` after applying this patch.
Issue 2: scheduled ETL has nested result; previously emitted false-success
statistics; fix normalizes scheduled results.

No change to database, compose configuration, credentials or weather data.
Full Windows verification: `python -m pytest -q` should now have 57 tests.
