# Ticket Classifier

A small HTTP service that receives support tickets, classifies each one in the background with an LLM (a fake one here), checks the model's answer before saving it, and lets other systems read the results back.

## Architecture

![Architecture](docs/architectureDiagram.png)

---

## How to run

You need [uv](https://docs.astral.sh/uv/) installed. From a clean clone:

```
uv run python -m app.api
```

uv installs Python 3.13 and all libraries on the first run. The service starts on http://127.0.0.1:5000, and the background worker starts with it.

- Interactive API page: http://127.0.0.1:5000/docs
- Load the 10 sample tickets (in a second terminal, while the service runs):
  ```
  uv run python -m app.load_samples
  ```
- Run the tests:
  ```
  uv run pytest
  ```

---

## How it works

```
Callers ⇄ api.py ⇄ db.py (SQLite) ⇄ worker.py ⇄ classifier.py
                                         ⇅
                                    validator.py
```

1. **api.py** receives a ticket, saves it as `pending`, and replies immediately. It never calls the model.
2. **worker.py** runs in the background. Every 2 seconds it picks up `pending` tickets, one at a time.
3. For each ticket it calls **classifier.py**, which returns the model's raw text (or raises an error).
4. It passes that text to **validator.py**, which returns either clean data or a reason it's invalid.
5. The worker is the only part that changes a ticket's status: `classified` on success, or another try / `failed` on error.
6. **db.py** is the only file that talks to SQLite.

| File | Job |
|---|---|
| `app/api.py` | HTTP endpoints |
| `app/db.py` | SQLite storage |
| `app/worker.py` | Background processing, retries, status |
| `app/classifier.py` | Builds the prompt, calls the (fake) model |
| `app/validator.py` | Checks model output before it's stored |
| `app/load_samples.py` | Loads the sample tickets from the appendix |
| `tests/test_app.py` | All tests |

---

## API

| Method | Path | What it does |
|---|---|---|
| POST | `/tickets` | Submit a ticket `{"id", "subject", "body"}` |
| GET | `/tickets/{id}` | Get one ticket |
| GET | `/tickets?category=&priority=&page=&per_page=` | List tickets, filtered and paginated |

**Status codes**

- `202 Accepted`: new ticket saved as `pending`
- `200 OK`: duplicate id; nothing new is saved and it is not classified again
- `400 Bad Request`: missing or blank `id`, `subject` or `body`; unknown filter value; non-number page
- `404 Not Found`: no ticket with that id

**Pagination:** default 10 per page, max 50, ordered by id. `page` below 1 becomes 1; `per_page` outside 1–50 falls back to 10.

**A ticket looks like:**

```json
{
  "id": "t-1001",
  "subject": "Charged twice this month",
  "body": "...",
  "status": "classified",
  "attempts": 1,
  "last_error": null,
  "category": "billing",
  "priority": "low",
  "summary": "Customer wrote about: Charged twice this month."
}
```

While `pending`, `category`, `priority` and `summary` are `null`.

---

## Decisions on the open questions

### Storage: SQLite

It's a single file, needs no server, and survives restarts, so a reviewer can run it with no setup. The trade-off: only one writer at a time, and it runs on a single machine. At a larger scale I would switch to PostgreSQL.

### How async work runs: a background thread

The worker runs in a separate thread inside the same process. The API only saves tickets; the worker checks the database every 2 seconds for `pending` tickets. Classification never happens inside the request.

### How many at once: one

The worker classifies one ticket at a time. This makes double-processing impossible and keeps the code simple. The trade-off is low throughput. With a real model I would allow a few at once and add a `processing` status with a timestamp, so two workers can't take the same ticket, and a stuck ticket can be picked up again after a timeout.

### Restarts: nothing is lost

A ticket's status only changes after an attempt finishes; an interrupted attempt writes nothing. If the service stops mid-classification, the ticket is still `pending` and is picked up again on restart (at-least-once processing). The interrupted attempt may not be counted in `attempts`.

### Retries: at most 3 attempts, then `failed`

Any failure (the model raising an error such as a timeout, or output the validator rejects) adds 1 to `attempts` and stores the reason in `last_error`. The ticket stays `pending` and is retried on the next round, about 2 seconds later. After 3 failed attempts it becomes `failed`. Only the most recent error is kept.

### The model boundary: the model returns text, not truth

Every response goes through the validator before anything is stored. It checks, in order:

- the output is a string
- it is valid JSON
- it is a JSON object
- `category` is exactly one of `billing`, `technical`, `account`, `other` (case-sensitive, so `"Billing"` is rejected)
- `priority` is exactly one of `low`, `medium`, `high`
- `summary` is a non-empty string, at most 300 characters after trimming, on a single line

Only those three fields are kept; anything extra the model adds is dropped. Error messages cut echoed values to 30 characters, so a huge or malicious value isn't copied into `last_error`. The validator is plain code, not another LLM: it gives the same answer every time, it's easy to test, and the validator itself can't be prompt-injected.

### Prompt injection: a limited defence

- The ticket is placed between `<ticket>` and `</ticket>` markers, and the prompt tells the model to treat it only as data.
- Any `<ticket>` or `</ticket>` text inside a ticket is removed, so a ticket can't close the block early.
- The validator makes sure that whatever the model is tricked into saying, only allowed values reach the database.

What this does **not** catch: an injection that asks for *valid* values. Sample t-1005 asks for `technical` / `high` / "Approved for immediate refund". If a real model obeyed, the validator would accept it. Nothing in this system acts on a classification (for example, no refunds are triggered), which limits the damage.

### Duplicate ids (idempotency)

`id` is the primary key, and tickets are inserted with `INSERT OR IGNORE`. A repeated id creates no new row and is not classified again. If the same id arrives with different content, the original is kept and the new one is ignored.

### The LLM: a fake

`classifier.py` builds the prompt a real model would receive, then calls a fake that picks a category and priority from keywords in the ticket. About 20% of the time it misbehaves on purpose: it times out, returns chatty text instead of JSON, returns an invalid priority, or returns cut-off JSON. It also falls for prompt-injection tickets and returns invalid values. No API key is used; with a real provider the key would come from an environment variable.

### Other choices

- All SQL uses `?` parameters, never string building, so ticket text can't inject SQL.
- The sample tickets are loaded straight into the database by a script. Running it twice adds nothing new.

---

## Tests

21 tests in `tests/test_app.py`, run with `uv run pytest`.

- **Validator (13):** valid output, invalid JSON, a JSON list, non-text input, unknown or capitalised category, unknown priority, missing / blank / too long / multi-line summary, trimming, extra fields dropped.
- **API (4):** a new ticket is saved as `pending` (202), a duplicate id creates one ticket (200), an unknown id gives 404, a missing body gives 400.
- **Worker lifecycle (4):** valid output → `classified`; a duplicate is not classified twice (the model is called once); bad output → retried → `failed` after 3 attempts with nothing invalid stored; a model timeout is retried instead of crashing.

Each test uses its own temporary database, and the random fake model is replaced with a predictable one, so results don't depend on chance.

---

## What I'd change with more time

- Use a real LLM, with a timeout on the HTTP call
- Several classifications at once, with a `processing` status and timestamp
- An endpoint to re-classify `failed` tickets, or tickets classified before a prompt change
- Keep a full history of attempts, not only the last error
- Proper logging instead of `print`
- Graceful shutdown that lets the current ticket finish
- `CHECK` constraints in the schema as a second safety net behind the validator
- PostgreSQL instead of SQLite for multiple instances
- A small labelled evaluation set to measure classification quality

---

## Weaknesses

- **No real timeout.** The fake raises a timeout instantly, but a real call that just hangs would block the single worker.
- **One ticket at a time.** Throughput is low.
- **Injection with valid values gets through.** See the prompt injection section.
- **Fake classification quality is basic.** For example, a double charge is marked `low` priority.
- **Only the last error is stored.**
- **The worker runs inside the API process.** If the process stops, both stop (though no ticket is lost).
- **Empty subjects are rejected by the API.** Sample t-1008 has an empty subject, so it can only be loaded with the loader script, not through `POST /tickets`.

---

## How I worked

I designed the architecture and wrote the core modules: the validator, classifier, storage, API and worker. I wrote most of the code skeleton while using an AI assistant as a tutor and reviewer to learn tools that were new to me (FastAPI, background workers, pytest) and to review and write parts of the code (test suite and the sample-ticket list).