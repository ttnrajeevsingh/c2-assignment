"""SQLite database with two tables: API keys and the audit log."""

import sqlite3
from pathlib import Path

DB_FILE = Path("data/app.db")


def connect():
    """Open the database. The tables are created the first time."""
    DB_FILE.parent.mkdir(exist_ok=True)
    conn = sqlite3.connect(DB_FILE)

    # We store a hash of each key, never the key itself
    conn.execute("""
        CREATE TABLE IF NOT EXISTS api_keys (
            key_hash TEXT PRIMARY KEY,
            team TEXT,
            revoked INTEGER
        )
    """)

    # One row per call. No raw keys and no document text are stored here.
    conn.execute("""
        CREATE TABLE IF NOT EXISTS audit_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            time TEXT,
            team TEXT,
            tool TEXT,
            query TEXT,
            outcome TEXT
        )
    """)
    return conn
