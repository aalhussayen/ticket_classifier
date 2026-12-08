"""Validates raw LLM output before anything is stored."""

import json

ALLOWED_CATEGORIES = ["billing", "technical", "account", "other"]
ALLOWED_PRIORITIES = ["low", "medium", "high"]
MAX_SUMMARY_LENGTH = 300


def validate(raw_text):
    """Return (result, None) if valid, or (None, error_message) if not."""

    if not isinstance(raw_text, str):
        return None, "output is not text"
    try:
        data = json.loads(raw_text)
    except ValueError:
        return None, "output is not valid JSON"

    if not isinstance(data, dict):
        return None, "output is not a JSON object"

    category = data.get("category")
    priority = data.get("priority")
    summary = data.get("summary")

    if category not in ALLOWED_CATEGORIES:
        return None, "invalid category: " + str(category)[:30]

    if priority not in ALLOWED_PRIORITIES:
        return None, "invalid priority: " + str(priority)[:30]

    if not isinstance(summary, str) or summary.strip() == "":
        return None, "summary is missing"
    summary = summary.strip()

    if len(summary) > MAX_SUMMARY_LENGTH:
        return None, "summary is too long"

    if "\n" in summary:
        return None, "summary must be a single line"

    # Only keep the 3 fields we expect and ignore anything extra:
    result = {
        "category": category,
        "priority": priority,
        "summary": summary.strip()
    }
    return result, None

