"""Stores ledger entries."""
import sqlite3
from typing import Dict, Optional, Union

DB_PATH = "ledger.db"
Entry = Dict[str, Union[int, str]]


def connect(path: str = DB_PATH) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE IF NOT EXISTS entries (id INTEGER PRIMARY KEY, account TEXT NOT NULL, "
                 "amount_cents INTEGER NOT NULL, memo TEXT NOT NULL)")
    return conn


def insert(conn: sqlite3.Connection, account: str, amount_cents: int, memo: str) -> int:
    cur = conn.execute("INSERT INTO entries (account, amount_cents, memo) VALUES (?, ?, ?)", (account, amount_cents, memo))
    conn.commit()
    return int(cur.lastrowid or 0)


def get(conn: sqlite3.Connection, entry_id: int) -> Optional[Entry]:
    row = conn.execute("SELECT id, account, amount_cents, memo FROM entries WHERE id = ?", (entry_id,)).fetchone()
    if row is None:
        return None
    return {"id": int(row[0]), "account": str(row[1]), "amount_cents": int(row[2]), "memo": str(row[3])}


def reset(conn: sqlite3.Connection) -> None:
    conn.execute("DELETE FROM entries")
    conn.commit()
