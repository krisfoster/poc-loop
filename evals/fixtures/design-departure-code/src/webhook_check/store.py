"""Stores verified events."""
import json
import sqlite3

DB_PATH = "events.db"


def connect(path: str = DB_PATH) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY, payload TEXT NOT NULL)")
    return conn


def insert(conn: sqlite3.Connection, payload: dict[str, object]) -> int:
    cur = conn.execute("INSERT INTO events (payload) VALUES (?)", (json.dumps(payload),))
    conn.commit()
    return int(cur.lastrowid or 0)


def get(conn: sqlite3.Connection, event_id: int) -> dict[str, object] | None:
    row = conn.execute("SELECT payload FROM events WHERE id = ?", (event_id,)).fetchone()
    return json.loads(row[0]) if row else None
