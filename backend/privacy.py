"""The privacy notice, consent records, the security log, data export and deletion (Malaysia PDPA 2010, as amended).

The notice is shown on the "Create account" tab, before anything is collected. The AI chat needs a separate consent
that is never ticked in advance and can be withdrawn at any time; without it, requests go to staff and no model is
called.
"""
import hashlib
import hmac
import os

import db

CODE_MINUTES, RESET_MINUTES = 10, 30
LANGUAGES = {"English": "en", "Bahasa Malaysia": "ms"}
NEEDED = ("COMPANY_NAME", "PRIVACY_CONTACT_ROLE", "PRIVACY_CONTACT_PHONE", "PRIVACY_CONTACT_EMAIL", "AI_RECIPIENT")

# The words next to the consent tick box. Changing them, or the notice, asks everyone again.
CONSENT = {
    "en": "I am 18 or older, and I agree that my messages (with personal details removed) and my order details may "
          "be sent to {ai_recipient}, possibly outside Malaysia, so that an AI can answer me.",
    "ms": "Saya berumur 18 tahun ke atas, dan saya bersetuju mesej saya (selepas butiran peribadi dibuang) serta "
          "butiran pesanan saya dihantar kepada {ai_recipient}, mungkin di luar Malaysia, supaya AI dapat menjawab "
          "saya.",
}


def days(name: str, default: int) -> int:
    """How long records are kept. The Act sets no fixed number: your business decides and writes it in the notice."""
    return int(os.environ.get(name) or default)


def problems() -> list[str]:
    """Settings that are missing. The app does not start until this list is empty."""
    missing = [name for name in NEEDED if not os.environ.get(name, "").strip()]
    if len(os.environ.get("PRIVACY_KEY", "")) < 32:
        missing.append("PRIVACY_KEY (run: python backend/manage.py new-key)")
    return missing


def fingerprint(value: str) -> str:
    """A keyed one-way fingerprint. Without PRIVACY_KEY nobody can test which address a row belongs to."""
    key = os.environ.get("PRIVACY_KEY", "")
    if len(key) < 32:
        raise RuntimeError("PRIVACY_KEY is not set. Run: python backend/manage.py new-key")
    return hmac.new(key.encode(), (value or "").strip().lower().encode(), hashlib.sha256).hexdigest()


# ---- the notice
def _values() -> dict:
    if missing := problems():
        raise RuntimeError("Missing settings: " + ", ".join(missing))
    trace = os.environ.get("TRACE_RECIPIENT", "").strip()
    return {"company": os.environ["COMPANY_NAME"], "ai_recipient": os.environ["AI_RECIPIENT"],
            "contact_role": os.environ["PRIVACY_CONTACT_ROLE"], "contact_phone": os.environ["PRIVACY_CONTACT_PHONE"],
            "contact_email": os.environ["PRIVACY_CONTACT_EMAIL"], "code_minutes": CODE_MINUTES,
            "reset_minutes": RESET_MINUTES, "case_days": days("CASE_DAYS", 90), "log_days": days("LOG_DAYS", 90),
            "consent_days": days("CONSENT_DAYS", 730), "account_days": days("ACCOUNT_DAYS", 730),
            "quality_copy": (f" A copy of those same redacted AI steps is kept by {trace} for {days('TRACE_DAYS', 30)} "
                             "days to check the quality of the answers." if trace else ""),
            "quality_copy_ms": (f" Salinan langkah AI yang sama (selepas butiran dibuang) disimpan oleh {trace} "
                                f"selama {days('TRACE_DAYS', 30)} hari untuk menyemak mutu jawapan." if trace else "")}


def notice(language: str) -> str:
    text = (db.HERE / "privacy_notice.md").read_text(encoding="utf-8")
    english, malay = text.split("## Bahasa Malaysia")
    part = english.replace("## English", "") if language == "en" else malay
    return part.strip().format_map(_values())


def consent_wording(language: str) -> str:
    return CONSENT[language].format_map(_values())


def current() -> tuple[str, str]:
    """(version, the full wording) of what is shown today."""
    body = "\n\n".join(notice(code) + "\n\nTick box: " + consent_wording(code) for code in ("en", "ms"))
    return hashlib.sha256(body.encode()).hexdigest()[:16], body


def save_notice(conn) -> str:
    version, body = current()
    conn.execute("INSERT INTO notices (version, body) VALUES (%s, %s) ON CONFLICT (version) DO NOTHING", (version, body))
    return version


# ---- consent records
def record_signup(conn, account_id: int, language: str, ai: bool) -> None:
    """The account was created after the notice was shown; the AI consent only if the box was ticked."""
    version = save_notice(conn)
    conn.execute("INSERT INTO acknowledgements (account_id, notice_version, language) VALUES (%s, %s, %s)",
                 (account_id, version, language))
    if ai:
        conn.execute("""INSERT INTO consents (account_id, purpose, notice_version, language)
                        VALUES (%s, 'ai_chat', %s, %s)""", (account_id, version, language))


def has_consent(account_id: int) -> bool:
    """True only for the newest record: same wording as today and not withdrawn."""
    with db.connect() as conn:
        row = conn.execute("""SELECT notice_version, withdrawn_at FROM consents
                              WHERE account_id = %s AND purpose = 'ai_chat' ORDER BY id DESC LIMIT 1""",
                           (account_id,)).fetchone()
    return bool(row) and row["withdrawn_at"] is None and row["notice_version"] == current()[0]


def give_consent(account: dict, language: str) -> None:
    with db.connect() as conn:
        version = save_notice(conn)
        conn.execute("INSERT INTO acknowledgements (account_id, notice_version, language) VALUES (%s, %s, %s)",
                     (account["id"], version, language))
        conn.execute("""INSERT INTO consents (account_id, purpose, notice_version, language)
                        VALUES (%s, 'ai_chat', %s, %s)""", (account["id"], version, language))
        record(conn, account["email"], "consent_given")


def withdraw(account: dict) -> None:
    """Section 38: stop the processing as soon as the person withdraws."""
    with db.connect() as conn:
        conn.execute("UPDATE consents SET withdrawn_at = now() WHERE account_id = %s AND withdrawn_at IS NULL",
                     (account["id"],))
        record(conn, account["email"], "consent_withdrawn")


# ---- the security log
def record(conn, email: str, event: str) -> None:
    conn.execute("INSERT INTO access_log (email_hash, event) VALUES (%s, %s)", (fingerprint(email), event))


def log(email: str, event: str) -> None:
    with db.connect() as conn:
        record(conn, email, event)


# ---- access and deletion
def _plain(rows) -> list[dict]:
    return [{k: v if v is None or isinstance(v, (str, int, bool, list, dict)) else v.isoformat()
             for k, v in row.items()} for row in rows]


def export(account: dict, orders: list[dict]) -> dict:
    """Everything this service holds about the person, for an access request (section 30)."""
    with db.connect() as conn:
        found = {
            "account": _plain(conn.execute(
                "SELECT email, role, language, created_at, last_seen_at, password_changed_at FROM accounts WHERE id = %s",
                (account["id"],)).fetchall()),
            "orders": orders,
            "notice_records": _plain(conn.execute(
                "SELECT notice_version, language, recorded_at FROM acknowledgements WHERE account_id = %s ORDER BY id",
                (account["id"],)).fetchall()),
            "consent_records": _plain(conn.execute(
                """SELECT purpose, notice_version, language, given_at, withdrawn_at FROM consents
                   WHERE account_id = %s ORDER BY id""", (account["id"],)).fetchall()),
            "support_requests": _plain(conn.execute(
                """SELECT id, order_id, request, route, status, ack_text, final_reply, created_at, decided_at
                   FROM cases WHERE account_id = %s ORDER BY id""", (account["id"],)).fetchall()),
            "security_log": _plain(conn.execute(
                "SELECT event, created_at FROM access_log WHERE email_hash = %s ORDER BY id",
                (fingerprint(account["email"]),)).fetchall()),
        }
        record(conn, account["email"], "data_downloaded")
    return found


def purge() -> dict[str, int]:
    """Retention principle (section 10): delete what is no longer needed. Safe to run at any time."""
    with db.connect() as conn:
        run = lambda query, *values: conn.execute(query, values).rowcount
        done = {
            "sign-up codes": run("DELETE FROM signups WHERE created_at < now() - interval '1 day'"),
            "sign-in tries": run("DELETE FROM login_attempts WHERE created_at < now() - interval '1 day'"),
            "reset links": run("DELETE FROM password_resets WHERE created_at < now() - interval '2 days'"),
            "sessions": run("""DELETE FROM sessions WHERE ended_at IS NOT NULL
                               OR last_seen_at < now() - interval '1 day'"""),
            "support requests": run("DELETE FROM cases WHERE created_at < now() - make_interval(days => %s)",
                                    days("CASE_DAYS", 90)),
            "log lines": run("DELETE FROM access_log WHERE created_at < now() - make_interval(days => %s)",
                             days("LOG_DAYS", 90)),
            "withdrawn consents": run("""DELETE FROM consents
                                         WHERE withdrawn_at < now() - make_interval(days => %s)""",
                                      days("CONSENT_DAYS", 730)),
            "unused accounts": run("""DELETE FROM accounts WHERE role = 'customer'
                                      AND last_seen_at < now() - make_interval(days => %s)""",
                                   days("ACCOUNT_DAYS", 730)),
        }
        conn.execute("""DELETE FROM notices n
                        WHERE NOT EXISTS (SELECT 1 FROM consents c WHERE c.notice_version = n.version)
                          AND NOT EXISTS (SELECT 1 FROM acknowledgements a WHERE a.notice_version = n.version)""")
    return done
