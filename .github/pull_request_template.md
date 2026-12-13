## Why is this change needed?

Describe the drift, behavior or feature and expected result.

## Safety and evidence

- [ ] Full offline Python tests passed (`python -m pytest -q`).
- [ ] Approved-repair files (if present) contain only fingerprint + bounded patch operations.
- [ ] No `.env`, credentials, Telegram bot token, personal data, DuckDB, bronze/silver files or generated output are included.
- [ ] If changing AI mapping, checked historical overlap, units, field semantics and source fingerprint.
- [ ] Reviewed the Docker Compose and alerting impact.
- [ ] This PR requires a deliberate human merge; no automatic AI patch merge.

## Verification

Paste non-sensitive command results or CI links.
