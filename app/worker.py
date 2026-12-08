"""Background worker: classifies pending tickets one at a time."""
import time
from app import db, classifier, validator

MAX_ATTEMPTS = 3
SLEEP_SECONDS = 2

def handle_error(ticket, error):
    attempts = ticket["attempts"] + 1

    if attempts >= MAX_ATTEMPTS:
        db.save_error(ticket["id"], attempts, error, "failed")
        print("Ticket", ticket["id"], "FAILED:", error)
    else:
        db.save_error(ticket["id"], attempts, error, "pending")
        print("Ticket", ticket["id"], "will retry:", error)


def process_ticket(ticket):
    # 1. Send to the classifier (it can crash or time out):
    try:
        raw_text = classifier.classify(ticket["subject"], ticket["body"])
    except Exception as e:
        handle_error(ticket, "LLM error: " + str(e))
        return

    # 2. Check the output before saving anything:
    result, error = validator.validate(raw_text)

    if error:
        handle_error(ticket, error)
        return

    # 3. Valid, so save it:
    db.save_result(
        ticket["id"],
        result["category"],
        result["priority"],
        result["summary"],
        ticket["attempts"] + 1
    )

    print("Ticket", ticket["id"], "classified")


def run_worker():
    print("Worker started")

    while True:
        try:
            tickets = db.get_pending_tickets()
            for ticket in tickets:
                process_ticket(ticket)
        except Exception as e:
            # Never let one bad round kill the worker; log it and try again next round
            print("Worker error:", e)
        time.sleep(SLEEP_SECONDS)