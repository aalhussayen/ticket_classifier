# Notes / decisions

## Decided
- Storage: SQLite. Single file, no server to install, survives restarts,
  reviewer can run it from a clean clone with zero setup.
  Trade-off: one writer at a time, single machine. Would move to Postgres at scale.
- Python 3.13 via uv (not 3.15): libraries may not support the newest
  version yet; uv pins it per project.
- Architecture: API saves tickets as `pending`; a background worker is the hub
  that calls classifier + validator and is the only part that sets status.
- Validator is plain code, not another LLM: deterministic, testable,
  can't be prompt-injected.
- Idempotency: id is the PRIMARY KEY; a duplicate id must not create a row
  or re-run classification.
- Extra columns: `attempts` and `last_error` so failures are explainable.
- Max summary length: limited to 300 characters only.
- Strict matching: no case normalisation.

## Still open
- Duplicate id reply: 200 with existing ticket, or 409?
- Same id with different content: ignore, reject, or overwrite?
- How the worker runs (asyncio / thread / separate process)
- Concurrency: how many classifications at once
- Restart: what happens to a ticket stuck mid-classification
- Retry policy: tries, timeout length, wait between tries
- Prompt injection: what I do about it