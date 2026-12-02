"""Support requests ("cases") in the database: saving them, the staff queue, and the dashboard numbers.

Status of a case:
  answered    chat route: answered in the chat box                                  (done by the agent)
  sending     an automatic e-mail is being sent
  sent        auto route: the reply was e-mailed automatically                      (done by the agent)
  follow_up   ack route: the acknowledgement was e-mailed; staff must reply         (pending for staff)
  pending     staff route, or an automatic e-mail that failed: waits for approval   (pending for staff)
  approved    staff sent the agent's draft as it was                                (done by staff)
  edited      staff edited the draft, then sent it                                  (done by staff)
  closed      staff sent the follow-up reply to an acknowledged case                (done by staff)
  rejected    staff escalated to a team lead; nothing was sent                      (done by staff)
"""
import json

import db

PENDING = ("pending", "follow_up")
DONE = ("answered", "sent", "approved", "edited", "closed", "rejected")
CLAIM_SECONDS = 120


class CaseError(Exception):
    """A message that is safe to show staff."""


def create(record: dict) -> int:
    fields = ("account_id", "order_id", "request", "category", "urgency", "sentiment", "refund_requested", "summary",
              "route", "status", "draft", "final_reply")
    values = [record.get(name) for name in fields]
    values = [value if value is not None or name not in ("draft", "final_reply") else "" for name, value in
              zip(fields, values)]
    done = record["status"] in DONE
    with db.connect() as conn:
        return conn.execute(
            f"""INSERT INTO cases ({', '.join(fields)}, reasons, agent_log, decided_at)
                VALUES ({', '.join(['%s'] * len(fields))}, %s, %s, CASE WHEN %s THEN now() END) RETURNING id""",
            (*values, json.dumps(record.get("reasons") or []), json.dumps(record.get("agent_log") or []),
             done)).fetchone()["id"]


def mail_sent(case_id: int, route: str, text: str, delivery: str) -> None:
    with db.connect() as conn:
        if route == "auto":
            conn.execute("""UPDATE cases SET status = 'sent', final_reply = %s, delivery = %s, decided_at = now()
                            WHERE id = %s""", (text, delivery, case_id))
        else:                                                   # ack: staff must still follow up
            conn.execute("""UPDATE cases SET status = 'follow_up', ack_text = %s, delivery = %s, draft = ''
                            WHERE id = %s""", (text, delivery, case_id))


def mail_failed(case_id: int, error: str) -> None:
    with db.connect() as conn:
        conn.execute("""UPDATE cases SET status = 'pending', route = 'staff', delivery = %s,
                               reasons = reasons || %s::jsonb WHERE id = %s""",
                     (f"Not sent: {error}", json.dumps([f"The automatic e-mail was not sent ({error})"]), case_id))


def count_recent(account_id: int, hours: int) -> int:
    with db.connect() as conn:
        return conn.execute("""SELECT count(*) AS n FROM cases WHERE account_id = %s
                               AND created_at > now() - make_interval(hours => %s)""",
                            (account_id, hours)).fetchone()["n"]


def count_formal(account_id: int, hours: int) -> int:
    """Requests that became an e-mail or a staff task (not chat answers)."""
    with db.connect() as conn:
        return conn.execute("""SELECT count(*) AS n FROM cases WHERE account_id = %s AND route <> 'chat'
                               AND created_at > now() - make_interval(hours => %s)""",
                            (account_id, hours)).fetchone()["n"]


def of_account(account_id: int, limit: int = 50) -> list[dict]:
    """The customer's own formal requests, newest first."""
    with db.connect() as conn:
        return conn.execute(
            """SELECT id, order_id, request, route, status, ack_text, final_reply, created_at, decided_at
               FROM cases WHERE account_id = %s AND route <> 'chat' ORDER BY id DESC LIMIT %s""",
            (account_id, limit)).fetchall()


# ---- staff
def pending() -> list[dict]:
    with db.connect() as conn:
        return conn.execute(
            f"""SELECT c.*, a.email FROM cases c JOIN accounts a ON a.id = c.account_id
                WHERE c.status IN {PENDING} ORDER BY c.created_at""").fetchall()


def recent(limit: int = 200, status: str | None = None) -> list[dict]:
    with db.connect() as conn:
        return conn.execute(
            """SELECT c.id, c.created_at, a.email, c.order_id, c.category, c.route, c.status, c.request,
                      c.final_reply, c.decided_at, s.email AS decided_by
               FROM cases c JOIN accounts a ON a.id = c.account_id LEFT JOIN accounts s ON s.id = c.decided_by
               WHERE %(status)s::text IS NULL OR c.status = %(status)s
               ORDER BY c.id DESC LIMIT %(limit)s""", {"status": status, "limit": limit}).fetchall()


def claim(case_id: int, staff_id: int) -> dict:
    """Lock a pending case for one person for two minutes, so a reply cannot be sent twice."""
    with db.connect() as conn:
        row = conn.execute(
            f"""UPDATE cases c SET claimed_by = %s, claimed_at = now() FROM accounts a
                WHERE c.id = %s AND a.id = c.account_id AND c.status IN {PENDING}
                  AND (c.claimed_at IS NULL OR c.claimed_at < now() - make_interval(secs => %s) OR c.claimed_by = %s)
                RETURNING c.*, a.email""", (staff_id, case_id, CLAIM_SECONDS, staff_id)).fetchone()
    if not row:
        raise CaseError(f"Request #{case_id} was already handled, or someone else is working on it.")
    return row


def release(case_id: int, problem: str) -> None:
    with db.connect() as conn:
        conn.execute("UPDATE cases SET claimed_by = NULL, claimed_at = NULL, delivery = %s WHERE id = %s",
                     (problem, case_id))


def finish(case_id: int, staff_id: int, status: str, reply: str, delivery: str, note: str = "") -> None:
    with db.connect() as conn:
        conn.execute(
            """UPDATE cases SET status = %s, final_reply = %s, delivery = %s, note = %s, decided_by = %s,
                                decided_at = now(), claimed_by = NULL, claimed_at = NULL
               WHERE id = %s""", (status, reply, delivery, note, staff_id, case_id))


def customer_email(case: dict) -> str:
    return case["email"]


def dashboard() -> dict:
    """The numbers for the staff dashboard, by calendar day in the shop's time zone."""
    with db.connect() as conn:
        done = conn.execute(
            f"""WITH d AS (SELECT (decided_at AT TIME ZONE %(tz)s)::date AS day, decided_by IS NULL AS by_agent
                           FROM cases WHERE status IN {DONE} AND decided_at > now() - interval '8 days'),
                     t AS (SELECT (now() AT TIME ZONE %(tz)s)::date AS today)
                SELECT count(*) FILTER (WHERE day = today) AS today,
                       count(*) FILTER (WHERE day = today AND by_agent) AS today_agent,
                       count(*) FILTER (WHERE day = today - 1) AS yesterday,
                       count(*) FILTER (WHERE day = today - 1 AND by_agent) AS yesterday_agent,
                       count(*) FILTER (WHERE day > today - 7) AS week,
                       count(*) FILTER (WHERE day > today - 7 AND by_agent) AS week_agent
                FROM d, t""", {"tz": db.TIMEZONE}).fetchone()
        waiting = conn.execute(
            f"""SELECT count(*) AS now,
                       count(*) FILTER (WHERE (created_at AT TIME ZONE %(tz)s)::date
                                              = (now() AT TIME ZONE %(tz)s)::date) AS today,
                       count(*) FILTER (WHERE status = 'pending') AS approval,
                       count(*) FILTER (WHERE status = 'follow_up') AS follow_up
                FROM cases WHERE status IN {PENDING}""", {"tz": db.TIMEZONE}).fetchone()
        days = conn.execute(
            f"""SELECT (decided_at AT TIME ZONE %(tz)s)::date AS day,
                       count(*) FILTER (WHERE decided_by IS NULL) AS by_agent,
                       count(*) FILTER (WHERE decided_by IS NOT NULL) AS by_staff
                FROM cases WHERE status IN {DONE}
                  AND (decided_at AT TIME ZONE %(tz)s)::date > (now() AT TIME ZONE %(tz)s)::date - 7
                GROUP BY 1 ORDER BY 1""", {"tz": db.TIMEZONE}).fetchall()
        routes = conn.execute(
            """SELECT route, count(*) AS n FROM cases
               WHERE (created_at AT TIME ZONE %(tz)s)::date > (now() AT TIME ZONE %(tz)s)::date - 7
               GROUP BY route ORDER BY route""", {"tz": db.TIMEZONE}).fetchall()
    return {"done": done, "waiting": waiting, "days": days, "routes": routes}
