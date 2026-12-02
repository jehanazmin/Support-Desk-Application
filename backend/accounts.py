"""Accounts: create (with a 6-digit e-mail code), sign in, forgot password, delete, and the staff account.

Security rules from the brief:
  - the e-mail address must look valid; the password must be at least PASSWORD_MIN_LENGTH characters
  - before a sign-up code is sent, the database is checked: an address that already has an account is told to
    sign in or reset the password
  - at most LOGIN_TRIES_PER_MINUTE wrong passwords per address per minute
  - a reset link works once, for 30 minutes; at most RESETS_PER_MINUTE and RESETS_PER_DAY links per address
  - passwords are stored only as scrypt hashes; the browser reaches the server over HTTPS (README: Start)
  - deleting an account needs the password typed again
"""
import base64
import hashlib
import logging
import os
import re
import secrets

import db
import gmail_tool
import privacy

log = logging.getLogger("accounts")
EMAIL = re.compile(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
                   r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*\.[A-Za-z]{2,}")
MAX_PASSWORD = 128
CODE_TRIES, CODES_PER_HOUR, ALL_CODES_PER_HOUR = 5, 3, 100
ALL_FAILED_PER_MINUTE = 100
SCRYPT = {"n": 2 ** 15, "r": 8, "p": 1, "maxmem": 64 * 1024 * 1024, "dklen": 32}


class AccountError(Exception):
    """A message that is safe to show the person."""


class AccountExists(AccountError):
    """Sign-up with an address that already has an account."""


def setting(name: str, default: int) -> int:
    return int(os.environ.get(name) or default)


def min_length() -> int:
    return setting("PASSWORD_MIN_LENGTH", 10)


# ---- checks
def clean_email(email: str) -> str:
    email = (email or "").strip().lower()
    if len(email) > 254 or not EMAIL.fullmatch(email) or ".." in email:
        raise AccountError("Enter a valid e-mail address, for example name@example.com.")
    return email


def password_problems(password: str, email: str = "") -> list[str]:
    found = []
    if len(password or "") < min_length():
        found.append(f"The password must have at least {min_length()} characters.")
    if len(password or "") > MAX_PASSWORD:
        found.append(f"The password may have at most {MAX_PASSWORD} characters.")
    if password and email and password.strip().lower() in (email, email.split("@")[0]):
        found.append("The password must not be your e-mail address.")
    if password and len(set(password)) < 4:
        found.append("The password is too easy to guess.")
    return found


# ---- password hashes (scrypt, from Python's own library)
def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, **SCRYPT)
    encode = lambda raw: base64.b64encode(raw).decode()
    return f"scrypt${SCRYPT['n']}${SCRYPT['r']}${SCRYPT['p']}${encode(salt)}${encode(digest)}"


def password_matches(password: str, stored: str) -> bool:
    try:
        _, n, r, p, salt, digest = stored.split("$")
        expected = base64.b64decode(digest)
        found = hashlib.scrypt((password or "").encode(), salt=base64.b64decode(salt), n=int(n), r=int(r), p=int(p),
                               maxmem=SCRYPT["maxmem"], dklen=len(expected))
    except (ValueError, TypeError):
        return False
    return secrets.compare_digest(found, expected)


_DUMMY = None


def _waste_time(password: str) -> None:
    """Same work as a real check, so the time taken does not tell whether an account exists."""
    global _DUMMY
    _DUMMY = _DUMMY or hash_password(secrets.token_hex(8))
    password_matches(password, _DUMMY)


def _code_hash(row_id: str, code: str) -> str:
    return privacy.fingerprint(f"{row_id}:{(code or '').strip()}")


def get(account_id: int) -> dict | None:
    with db.connect() as conn:
        return conn.execute("SELECT id, email, role, language FROM accounts WHERE id = %s", (account_id,)).fetchone()


def exists(email: str) -> bool:
    with db.connect() as conn:
        return bool(conn.execute("SELECT 1 FROM accounts WHERE email = %s", (email,)).fetchone())


# ---- create account
def start_signup(email: str, password: str, confirm: str, language: str, ai_consent: bool) -> str:
    """Checks everything, then e-mails a 6-digit code. Returns the id to pass to finish_signup."""
    email = clean_email(email)
    if problems := password_problems(password, email):
        raise AccountError(" ".join(problems))
    if password != confirm:
        raise AccountError("The two passwords are not the same.")
    if exists(email):                                       # the brief: check the database BEFORE sending a code
        raise AccountExists("Email existed in the system. Please Log in.")
    key, row_id = privacy.fingerprint(email), secrets.token_urlsafe(24)
    code = f"{secrets.randbelow(1_000_000):06d}"
    with db.connect() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(hashtext('supportdesk-signup'))")
        counts = conn.execute(
            """SELECT count(*) FILTER (WHERE email_hash = %(key)s) AS mine,
                      count(*) FILTER (WHERE email_hash = %(key)s AND created_at > now() - interval '1 minute') AS now,
                      count(*) AS everyone
               FROM signups WHERE created_at > now() - interval '1 hour'""", {"key": key}).fetchone()
        if counts["now"]:
            raise AccountError("Please wait one minute before asking for another code.")
        if counts["mine"] >= CODES_PER_HOUR or counts["everyone"] >= ALL_CODES_PER_HOUR:
            raise AccountError("Too many codes were asked for. Please try again in an hour.")
        conn.execute(
            """INSERT INTO signups (id, email, email_hash, password_hash, language, ai_consent, code_hash, expires_at)
               VALUES (%s, %s, %s, %s, %s, %s, %s, now() + make_interval(mins => %s))""",
            (row_id, email, key, hash_password(password), language, bool(ai_consent), _code_hash(row_id, code),
             privacy.CODE_MINUTES))
        privacy.record(conn, email, "signup_code_requested")
    try:
        gmail_tool.send_email(email, "Your code to create your support account",
                              f"Your code is {code}. It works for {privacy.CODE_MINUTES} minutes.\n"
                              "If you did not ask for it, ignore this e-mail. Do not share the code.")
    except gmail_tool.MailError as error:
        log.error("sign-up code not sent: %s", error)
        raise AccountError("We could not send the code. Please try again later.") from None
    return row_id


def finish_signup(row_id: str, code: str) -> dict:
    """The code from the e-mail proves the address. Creates the account and returns it."""
    with db.connect() as conn:
        row = conn.execute(
            """UPDATE signups SET tries = tries + 1
               WHERE id = %s AND NOT used AND expires_at > now() AND tries < %s
               RETURNING email, password_hash, language, ai_consent, code_hash""", (row_id, CODE_TRIES)).fetchone()
    if not row or not secrets.compare_digest(row["code_hash"], _code_hash(row_id, code)):
        raise AccountError("That code did not work. Check it, or start again for a new code.")
    with db.connect() as conn:
        if not conn.execute("UPDATE signups SET used = true WHERE id = %s AND NOT used", (row_id,)).rowcount:
            raise AccountError("That code did not work. Check it, or start again for a new code.")
        account = conn.execute(
            """INSERT INTO accounts (email, password_hash, language) VALUES (%s, %s, %s)
               ON CONFLICT (email) DO NOTHING RETURNING id, email, role, language""",
            (row["email"], row["password_hash"], row["language"])).fetchone()
        if not account:
            raise AccountExists("Email existed in the system. Please Log in.")
        privacy.record_signup(conn, account["id"], row["language"], row["ai_consent"])
        privacy.record(conn, row["email"], "account_created")
    return account


# ---- sign in
def sign_in(email: str, password: str) -> dict:
    email = clean_email(email)
    key = privacy.fingerprint(email)
    limit = setting("LOGIN_TRIES_PER_MINUTE", 3)
    with db.connect() as conn:
        failed = conn.execute(
            """SELECT count(*) FILTER (WHERE email_hash = %s) AS mine, count(*) AS everyone FROM login_attempts
               WHERE NOT succeeded AND created_at > now() - interval '1 minute'""", (key,)).fetchone()
    if failed["mine"] >= limit:
        raise AccountError(f"Too many wrong passwords ({limit} in one minute). Please wait one minute and try again.")
    if failed["everyone"] >= ALL_FAILED_PER_MINUTE:
        raise AccountError("Too many sign-in tries on this site right now. Please wait one minute.")
    with db.connect() as conn:
        account = conn.execute("SELECT id, email, role, language, password_hash FROM accounts WHERE email = %s",
                               (email,)).fetchone()
    if account:
        right = password_matches(password, account["password_hash"])
    else:
        _waste_time(password)
        right = False
    with db.connect() as conn:
        conn.execute("INSERT INTO login_attempts (email_hash, succeeded) VALUES (%s, %s)", (key, right))
        privacy.record(conn, email, "signed_in" if right else "sign_in_failed")
        if right:
            conn.execute("UPDATE accounts SET last_seen_at = now() WHERE id = %s", (account["id"],))
    if not right:
        left = limit - failed["mine"] - 1
        raise AccountError("Wrong e-mail or password." + (f" {left} more tries this minute." if 0 < left < limit else ""))
    return {name: account[name] for name in ("id", "email", "role", "language")}


# ---- forgot password
def request_reset(email: str, app_url: str) -> None:
    """E-mails a link that works once, for 30 minutes. The answer is the same whether or not the account exists."""
    email = clean_email(email)
    key = privacy.fingerprint(email)
    per_minute, per_day = setting("RESETS_PER_MINUTE", 1), setting("RESETS_PER_DAY", 5)
    token = secrets.token_urlsafe(32)
    with db.connect() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (key,))
        counts = conn.execute(
            """SELECT count(*) FILTER (WHERE created_at > now() - interval '1 minute') AS minute, count(*) AS day
               FROM password_resets WHERE email_hash = %s AND created_at > now() - interval '24 hours'""",
            (key,)).fetchone()
        if counts["minute"] >= per_minute:
            raise AccountError("Please wait one minute before asking for another link.")
        if counts["day"] >= per_day:
            raise AccountError(f"A password can be reset at most {per_day} times in 24 hours. "
                               "Please try again tomorrow, or contact us.")
        account = conn.execute("SELECT id FROM accounts WHERE email = %s", (email,)).fetchone()
        conn.execute(
            """INSERT INTO password_resets (email_hash, account_id, token_hash, expires_at)
               VALUES (%s, %s, %s, now() + make_interval(mins => %s))""",
            (key, account["id"] if account else None, privacy.fingerprint(token) if account else None,
             privacy.RESET_MINUTES))
        privacy.record(conn, email, "reset_requested")
    if not account:
        return
    link = f"{app_url.rstrip('/')}/?reset={token}"
    try:
        gmail_tool.send_email(email, "Reset your support account password",
                              f"Open this link to choose a new password:\n{link}\n\n"
                              f"It works once, for {privacy.RESET_MINUTES} minutes. If you did not ask for it, ignore "
                              "this e-mail: your password stays the same.")
    except gmail_tool.MailError as error:
        log.error("reset link not sent: %s", error)


def reset_is_valid(token: str) -> bool:
    with db.connect() as conn:
        return bool(conn.execute(
            """SELECT 1 FROM password_resets WHERE token_hash = %s AND used_at IS NULL AND expires_at > now()""",
            (privacy.fingerprint(token or ""),)).fetchone())


def finish_reset(token: str, password: str, confirm: str) -> None:
    with db.connect() as conn:
        row = conn.execute(
            """SELECT r.account_id, a.email FROM password_resets r JOIN accounts a ON a.id = r.account_id
               WHERE r.token_hash = %s AND r.used_at IS NULL AND r.expires_at > now()""",
            (privacy.fingerprint(token or ""),)).fetchone()
    if not row:
        raise AccountError("This link has expired or was already used. Ask for a new one.")
    if problems := password_problems(password, row["email"]):
        raise AccountError(" ".join(problems))
    if password != confirm:
        raise AccountError("The two passwords are not the same.")
    with db.connect() as conn:
        used = conn.execute("""UPDATE password_resets SET used_at = now()
                               WHERE token_hash = %s AND used_at IS NULL AND expires_at > now()""",
                            (privacy.fingerprint(token),)).rowcount
        if not used:
            raise AccountError("This link has expired or was already used. Ask for a new one.")
        conn.execute("UPDATE password_resets SET used_at = now() WHERE account_id = %s AND used_at IS NULL",
                     (row["account_id"],))                       # older links stop working too
        conn.execute("UPDATE accounts SET password_hash = %s, password_changed_at = now() WHERE id = %s",
                     (hash_password(password), row["account_id"]))
        conn.execute("UPDATE sessions SET ended_at = now() WHERE account_id = %s AND ended_at IS NULL",
                     (row["account_id"],))                       # every signed-in browser is signed out
        privacy.record(conn, row["email"], "password_reset")


# ---- delete account
def delete(account: dict, password: str) -> None:
    """The brief: to confirm, the person types the password again. Requests, consents and sessions go with it."""
    with db.connect() as conn:
        row = conn.execute("SELECT password_hash, role FROM accounts WHERE id = %s", (account["id"],)).fetchone()
    if not row or not password_matches(password, row["password_hash"]):
        privacy.log(account["email"], "delete_password_wrong")
        raise AccountError("The password is not right. The account was not deleted.")
    if row["role"] != "customer":
        raise AccountError("A staff account is removed by the shop owner, not here.")
    with db.connect() as conn:
        conn.execute("DELETE FROM accounts WHERE id = %s", (account["id"],))
        privacy.record(conn, account["email"], "account_deleted")


# ---- the staff account (manage.py add-staff)
def create_staff(email: str, password: str) -> str:
    email = clean_email(email)
    if problems := password_problems(password, email):
        raise AccountError(" ".join(problems))
    with db.connect() as conn:
        row = conn.execute(
            """INSERT INTO accounts (email, password_hash, role) VALUES (%s, %s, 'emp')
               ON CONFLICT (email) DO UPDATE SET role = 'emp', password_hash = EXCLUDED.password_hash,
                                                 password_changed_at = now()
               RETURNING (xmax = 0) AS created""", (email, hash_password(password))).fetchone()
        privacy.record(conn, email, "staff_account_set")
    return "created" if row["created"] else "updated (now staff, with the new password)"
  
