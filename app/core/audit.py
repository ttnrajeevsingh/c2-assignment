"""Audit log: one row for every call, including rejected ones."""

from datetime import datetime, timezone

from app.core.db import connect


def log_call(team, tool, query, outcome):
    """outcome is one of: ok, not_found, unauthorized, error.
    Never pass a raw API key or document text to this function."""
    if team is None:
        team = "none"  # the call was rejected before we knew the team
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")

    conn = connect()
    conn.execute(
        "INSERT INTO audit_log (time, team, tool, query, outcome) VALUES (?, ?, ?, ?, ?)",
        (now, team, tool, query, outcome),
    )
    conn.commit()
    conn.close()


def recent_entries(limit=50):
    conn = connect()
    rows = conn.execute(
        "SELECT time, team, tool, query, outcome FROM audit_log ORDER BY id DESC LIMIT ?",
        (limit,),
    ).fetchall()
    conn.close()

    entries = []
    for time, team, tool, query, outcome in rows:
        entries.append({"time": time, "team": team, "tool": tool, "query": query, "outcome": outcome})
    return entries
