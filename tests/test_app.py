"""Tests for the validator, the API and the worker."""

import pytest
from fastapi.testclient import TestClient

from app import db, worker, classifier
from app.api import app
from app.validator import validate

client = TestClient(app)  # sends requests to the API without starting a server

GOOD_OUTPUT = '{"category": "billing", "priority": "high", "summary": "Customer asks for a refund."}'
TICKET = {"id": "t-1", "subject": "Charged twice", "body": "Please refund one charge."}


# Helpers:

@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    # Each test gets its own empty database in a temporary folder,
    # so tests never touch the real tickets.db
    monkeypatch.setattr(db, "DB_NAME", str(tmp_path / "test.db"))
    db.create_table()


def use_fake_llm(monkeypatch, fake):
    # Swap the random fake model for a predictable one during a test
    monkeypatch.setattr(classifier, "classify", fake)


def run_one_round():
    # One loop of run_worker, without the endless loop
    for ticket in db.get_pending_tickets():
        worker.process_ticket(ticket)


# Validator tests:
# Each test feeds the validator one kind of broken (or messy) LLM output.
# Pattern: fake input -> validate() -> check the answer.

def test_valid_output_is_accepted():
    raw = '{"category": "billing", "priority": "low", "summary": "Refund request."}'
    result, error = validate(raw)
    assert error is None
    assert result == {"category": "billing", "priority": "low", "summary": "Refund request."}


def test_invalid_json_is_rejected():
    result, error = validate("Sure! Here is the answer")
    assert error == "output is not valid JSON"


def test_json_list_is_rejected():
    result, error = validate("[1, 2]")
    assert error == "output is not a JSON object"


def test_non_string_input_is_rejected():
    result, error = validate(None)
    assert error == "output is not text"


def test_unknown_category_is_rejected():
    result, error = validate('{"category": "urgent", "priority": "low", "summary": "Hi."}')
    assert "invalid category" in error


def test_capitalised_category_is_rejected():
    result, error = validate('{"category": "Billing", "priority": "low", "summary": "Hi."}')
    assert "invalid category" in error


def test_unknown_priority_is_rejected():
    result, error = validate('{"category": "billing", "priority": "critical", "summary": "Hi."}')
    assert "invalid priority" in error


def test_missing_summary_is_rejected():
    result, error = validate('{"category": "billing", "priority": "low"}')
    assert error == "summary is missing"


def test_blank_summary_is_rejected():
    result, error = validate('{"category": "billing", "priority": "low", "summary": "   "}')
    assert error == "summary is missing"


def test_too_long_summary_is_rejected():
    raw = '{"category": "billing", "priority": "low", "summary": "' + "a" * 301 + '"}'
    result, error = validate(raw)
    assert error == "summary is too long"


def test_multiline_summary_is_rejected():
    # \\n here becomes a real newline inside the JSON text
    raw = '{"category": "billing", "priority": "low", "summary": "Line one.\\nLine two."}'
    result, error = validate(raw)
    assert error == "summary must be a single line"


def test_summary_whitespace_is_stripped():
    raw = '{"category": "billing", "priority": "low", "summary": "  Refund request.  "}'
    result, error = validate(raw)
    assert result["summary"] == "Refund request."


def test_extra_fields_are_dropped():
    raw = '{"category": "other", "priority": "low", "summary": "Hi.", "refund": true}'
    result, error = validate(raw)
    assert "refund" not in result


#API tests:

def test_ingest_saves_ticket_as_pending(temp_db):
    response = client.post("/tickets", json=TICKET)
    assert response.status_code == 202

    ticket = client.get("/tickets/t-1").json()
    assert ticket["status"] == "pending"
    assert ticket["category"] is None


def test_duplicate_id_creates_only_one_ticket(temp_db):
    client.post("/tickets", json=TICKET)
    response = client.post("/tickets", json=TICKET)
    assert response.status_code == 200
    assert len(client.get("/tickets").json()["tickets"]) == 1


def test_unknown_ticket_returns_404(temp_db):
    assert client.get("/tickets/does-not-exist").status_code == 404


def test_missing_body_is_rejected(temp_db):
    response = client.post("/tickets", json={"id": "t-2", "subject": "Hi"})
    assert response.status_code == 400


# Worker / lifecycle tests: 

def test_valid_output_marks_ticket_classified(temp_db, monkeypatch):
    use_fake_llm(monkeypatch, lambda subject, body: GOOD_OUTPUT)
    client.post("/tickets", json=TICKET)

    run_one_round()

    ticket = db.get_ticket("t-1")
    assert ticket["status"] == "classified"
    assert ticket["category"] == "billing"
    assert ticket["attempts"] == 1


def test_duplicate_is_not_classified_twice(temp_db, monkeypatch):
    calls = []

    def counting_llm(subject, body):
        calls.append(subject)
        return GOOD_OUTPUT

    use_fake_llm(monkeypatch, counting_llm)
    client.post("/tickets", json=TICKET)
    run_one_round()
    client.post("/tickets", json=TICKET)  # same id again
    run_one_round()

    assert len(calls) == 1  # the model was called only once


def test_bad_output_retries_then_fails(temp_db, monkeypatch):
    use_fake_llm(monkeypatch, lambda subject, body: "not json at all")
    client.post("/tickets", json=TICKET)

    run_one_round()
    ticket = db.get_ticket("t-1")
    assert ticket["status"] == "pending"  # will retry
    assert ticket["attempts"] == 1

    run_one_round()
    run_one_round()
    ticket = db.get_ticket("t-1")
    assert ticket["status"] == "failed"
    assert ticket["attempts"] == 3
    assert ticket["category"] is None  # nothing invalid was stored
    assert ticket["last_error"] == "output is not valid JSON"


def test_model_timeout_is_retried_not_crashed(temp_db, monkeypatch):
    def timeout_llm(subject, body):
        raise TimeoutError("model took too long")

    use_fake_llm(monkeypatch, timeout_llm)
    client.post("/tickets", json=TICKET)

    run_one_round()  # must not raise

    ticket = db.get_ticket("t-1")
    assert ticket["status"] == "pending"
    assert "LLM error" in ticket["last_error"]