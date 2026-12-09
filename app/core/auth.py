"""API keys. The team always comes from the key, never from the question."""

import hashlib

from app.core.db import connect

# Demo keys for testing. A real system would create keys for each user.
# Each row is: (key, team, revoked)
DEMO_KEYS = [
    ("hr_key", "hr", 0),
    ("finance_key", "finance", 0),
    ("general_key", "general", 0),
    ("revoked_key", "finance", 1),
    ("admin_key", "admin", 0),  # can only read the audit log
]

DOCUMENT_TEAMS = ["hr", "finance", "general"]


def read_api_key(headers):
    """Accept the key as 'X-API-Key: <key>' or 'Authorization: Bearer <key>'."""
    api_key = headers.get("x-api-key")
    if api_key:
        return api_key
    authorization = headers.get("authorization", "")
    if authorization.startswith("Bearer "):
        return authorization[len("Bearer "):]
    return None


def hash_key(api_key):
    return hashlib.sha256(api_key.encode()).hexdigest()


def save_demo_keys():
    conn = connect()
    for api_key, team, revoked in DEMO_KEYS:
        conn.execute(
            "INSERT OR REPLACE INTO api_keys (key_hash, team, revoked) VALUES (?, ?, ?)",
            (hash_key(api_key), team, revoked),
        )
    conn.commit()
    conn.close()


def find_team(api_key):
    """Return the team of a key, or None if the key is missing, unknown or revoked."""
    if not api_key:
        return None

    conn = connect()
    row = conn.execute(
        "SELECT team, revoked FROM api_keys WHERE key_hash = ?", (hash_key(api_key),)
    ).fetchone()
    conn.close()

    if row is None:
        return None
    team, revoked = row
    if revoked == 1:
        return None
    return team


def get_document_team(api_key):
    """The team for searching documents. The admin key is not allowed to search."""
    team = find_team(api_key)
    if team in DOCUMENT_TEAMS:
        return team
    return None


def is_admin(api_key):
    return find_team(api_key) == "admin"
