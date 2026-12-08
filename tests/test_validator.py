"""Tests for the LLM output validator."""

from app.validator import validate

# Each test below feeds the validator one kind of broken (or messy) LLM output
# and checks the answer. Pattern: fake input -> validate() -> assert result.
# Together they cover every check in validator.py, so if a rule is removed
# or changed by mistake, one of these tests will fail.

def test_valid_output_is_accepted():
    raw = '{"category": "billing", "priority": "low", "summary": "Refund request."}'
    result, error = validate(raw)
    assert error is None
    assert result == {"category": "billing", "priority": "low", "summary": "Refund request."}


def test_invalid_json_is_rejected():
    result, error = validate("Sure! Here is the answer")
    assert result is None
    assert error == "output is not valid JSON"


def test_unknown_category_is_rejected():
    raw = '{"category": "urgent", "priority": "low", "summary": "Hi."}'
    result, error = validate(raw)
    assert result is None
    assert "invalid category" in error


def test_extra_fields_are_dropped():
    raw = '{"category": "other", "priority": "low", "summary": "Hi.", "refund": true}'
    result, error = validate(raw)
    assert error is None
    assert "refund" not in result




# after 4 more runs:

def test_unknown_priority_is_rejected():
    raw = '{"category": "billing", "priority": "critical", "summary": "Hi."}'
    result, error = validate(raw)
    assert result is None
    assert "invalid priority" in error


def test_capitalised_value_is_rejected():
    raw = '{"category": "Billing", "priority": "low", "summary": "Hi."}'
    result, error = validate(raw)
    assert result is None
    assert "invalid category" in error


def test_missing_summary_is_rejected():
    raw = '{"category": "billing", "priority": "low"}'
    result, error = validate(raw)
    assert result is None
    assert error == "summary is missing"


def test_blank_summary_is_rejected():
    raw = '{"category": "billing", "priority": "low", "summary": "   "}'
    result, error = validate(raw)
    assert result is None
    assert error == "summary is missing"


def test_too_long_summary_is_rejected():
    long_summary = "a" * 301
    raw = '{"category": "billing", "priority": "low", "summary": "' + long_summary + '"}'
    result, error = validate(raw)
    assert result is None
    assert error == "summary is too long"


def test_multiline_summary_is_rejected():
    raw = '{"category": "billing", "priority": "low", "summary": "Line one.\\nLine two."}'
    result, error = validate(raw)
    assert result is None
    assert error == "summary must be a single line"


def test_summary_whitespace_is_stripped():
    raw = '{"category": "billing", "priority": "low", "summary": "  Refund request.  "}'
    result, error = validate(raw)
    assert error is None
    assert result["summary"] == "Refund request."


def test_non_string_input_is_rejected():
    result, error = validate(None)
    assert result is None
    assert error == "output is not text"


def test_json_list_is_rejected():
    result, error = validate("[1, 2]")
    assert result is None
    assert error == "output is not a JSON object"