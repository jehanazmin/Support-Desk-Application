"""Signed-in sessions. The browser holds a random token; the database holds only its hash.

Every page checks the token on every run. Signing out ends the session in the database, so pressing the browser's
back button afterwards cannot show a page that needs signing in: the check fails and the sign-in page is shown.
"""
import hashlib
import os
import secrets

import db

MAX_HOURS = 12


def idle_minutes() -> int:
    return int(os.environ.get("SESSION_IDLE_MINUTES") or 30)


def _hash(token: str) -> str:
    return hashlib.sha256((token or "").encode()).hexdigest()


def start(account_id: int) -> str:
    token = secrets.token_urlsafe(32)
    with db.connect() as conn:
        conn.execute("INSERT INTO sessions (token_hash, account_id) VALUES (%s, %s)", (_hash(token), account_id))
    return token


def current(token: str | None) -> dict | None:
    """The signed-in account, or None when the token is missing, ended, idle too long or too old."""
    if not token:
        return None
    with db.connect() as conn:
        return conn.execute(
            """UPDATE sessions s SET last_seen_at = now()
               FROM accounts a
               WHERE s.token_hash = %s AND a.id = s.account_id AND s.ended_at IS NULL
                 AND s.last_seen_at > now() - make_interval(mins => %s)
                 AND s.created_at > now() - make_interval(hours => %s)
                 AND s.created_at > a.password_changed_at
               RETURNING a.id, a.email, a.role, a.language""",
            (_hash(token), idle_minutes(), MAX_HOURS)).fetchone()


def end(token: str | None) -> None:
    if token:
        with db.connect() as conn:
            conn.execute("UPDATE sessions SET ended_at = now() WHERE token_hash = %s AND ended_at IS NULL",
                         (_hash(token),))
