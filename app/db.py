"""SQLite storage for tickets."""
import sqlite3

DB_NAME = "tickets.db"


def get_connection():
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row
    return conn


def create_table():
    conn = get_connection()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS tickets (
            id TEXT PRIMARY KEY,
            subject TEXT NOT NULL,
            body TEXT NOT NULL,
            status TEXT NOT NULL,
            attempts INTEGER NOT NULL DEFAULT 0,
            last_error TEXT,
            category TEXT,
            priority TEXT,
            summary TEXT
        )
    """)
    conn.commit()
    conn.close()


def add_ticket(ticket_id, subject, body):
    # INSERT OR IGNORE: if the id already exists, nothing happens
    conn = get_connection()
    cursor = conn.execute(
        "INSERT OR IGNORE INTO tickets (id, subject, body, status, attempts) VALUES (?, ?, ?, 'pending', 0)",
        (ticket_id, subject, body)
    )
    conn.commit()
    added = cursor.rowcount == 1
    conn.close()
    return added


def get_ticket(ticket_id):
    conn = get_connection()
    row = conn.execute("SELECT * FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
    conn.close()
    if row is None:
        return None
    return dict(row)


def list_tickets(category, priority, page, per_page):
    sql = "SELECT * FROM tickets WHERE 1=1"
    params = []

    if category:
        sql += " AND category = ?"
        params.append(category)
    if priority:
        sql += " AND priority = ?"
        params.append(priority)

    sql += " ORDER BY id LIMIT ? OFFSET ?"
    params.append(per_page)
    params.append((page - 1) * per_page)

    conn = get_connection()
    rows = conn.execute(sql, params).fetchall()
    conn.close()
    return [dict(row) for row in rows]


def get_pending_tickets():
    conn = get_connection()
    rows = conn.execute("SELECT * FROM tickets WHERE status = 'pending'").fetchall()
    conn.close()
    return [dict(row) for row in rows]


def save_result(ticket_id, category, priority, summary, attempts):
    conn = get_connection()
    conn.execute(
        """UPDATE tickets
           SET status = 'classified', category = ?, priority = ?, summary = ?,
               attempts = ?, last_error = NULL
           WHERE id = ?""",
        (category, priority, summary, attempts, ticket_id)
    )
    conn.commit()
    conn.close()


def save_error(ticket_id, attempts, error, status):
    # status is 'pending' (will retry) or 'failed' (no more tries)
    conn = get_connection()
    conn.execute(
        "UPDATE tickets SET status = ?, attempts = ?, last_error = ? WHERE id = ?",
        (status, attempts, error, ticket_id)
    )
    conn.commit()
    conn.close()