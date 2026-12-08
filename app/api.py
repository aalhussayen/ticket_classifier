"""HTTP API: ingest tickets and read them back."""
import threading

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app import db, worker
from app.validator import ALLOWED_CATEGORIES, ALLOWED_PRIORITIES

app = FastAPI()


# INGEST:
@app.post("/tickets")
def create_ticket(data: dict):
    ticket_id = data.get("id")
    subject = data.get("subject")
    body = data.get("body")

    if ticket_id is None or not str(ticket_id).strip() or not isinstance(subject, str) or not subject.strip() or not isinstance(body, str) or not body.strip():
        return JSONResponse({"error": "id, subject and body are required"}, status_code=400)

    ticket_id = str(ticket_id).strip()

    # We only save the ticket here, classification happens later in the worker
    added = db.add_ticket(ticket_id, subject, body)

    if added:
        return JSONResponse({"message": "Ticket received", "id": ticket_id, "status": "pending"}, status_code=202)

    # Same id sent again, so we don't save it twice or classify it again:
    return JSONResponse({"message": "Ticket already exists", "id": ticket_id}, status_code=200)


# READ BACK: one ticket 
@app.get("/tickets/{ticket_id}")
def get_ticket(ticket_id: str):
    ticket = db.get_ticket(ticket_id)
    if ticket is None:
        return JSONResponse({"error": "Ticket not found"}, status_code=404)
    return ticket


# READ BACK: list with filters & pagination
@app.get("/tickets")
def list_tickets(request: Request):
    category = request.query_params.get("category")
    priority = request.query_params.get("priority")

    try:
        page = int(request.query_params.get("page", 1))
        per_page = int(request.query_params.get("per_page", 10))
    except ValueError:
        return JSONResponse({"error": "page and per_page must be numbers"}, status_code=400)

    if page < 1:
        page = 1
    if per_page < 1 or per_page > 50:
        per_page = 10

    if category and category not in ALLOWED_CATEGORIES:
        return JSONResponse({"error": "Unknown category"}, status_code=400)
    if priority and priority not in ALLOWED_PRIORITIES:
        return JSONResponse({"error": "Unknown priority"}, status_code=400)

    tickets = db.list_tickets(category, priority, page, per_page)

    return {"page": page, "per_page": per_page, "tickets": tickets}


if __name__ == "__main__":
    import uvicorn

    db.create_table()

    # start worker in the background
    worker_thread = threading.Thread(target=worker.run_worker, daemon=True)
    worker_thread.start()

    uvicorn.run(app, host="127.0.0.1", port=5000)
