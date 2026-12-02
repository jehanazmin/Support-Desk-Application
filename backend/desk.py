"""The support desk: runs the graph for one request, then does what the route says.

  chat   save the question and answer; nothing is e-mailed
  auto   e-mail the reply now (refund the agent may decide)
  ack    e-mail the acknowledgement now; the case waits in "Pending approval" for staff to follow up
  staff  the draft waits in "Pending approval"; nothing is sent until a person approves it

`assess` never touches the database or e-mail, so evaluation/eval.py can test it alone.
"""
import logging
import os

import cases
import gmail_tool
import graph as support
import harness
import privacy
import quality
import tools

log = logging.getLogger("desk")
CHATS_PER_HOUR = 20
_GRAPH = None


def _graph():
    global _GRAPH
    if _GRAPH is None:
        _GRAPH = support.build_graph()
    return _GRAPH


def plain_case(email: str, order: dict | None, text: str) -> dict:
    return {"customer_email": email, "order": order, "request": text}


def assess(case: dict, mine: list[dict], screened: dict, ai_allowed: bool = True,
           history: list[dict] | None = None) -> dict:
    """Run the graph once. Returns {"route", "values", "stats", "error"}."""
    if screened.get("blocked"):
        values = {**case, "risk_reasons": [screened["blocked"]], "log": [screened["blocked"]]}
        return {"route": "blocked", "values": values, "stats": harness.no_usage(), "error": None}
    app, thread = _graph(), support.new_thread_id()
    config = {"configurable": {"thread_id": thread}, **quality.config(thread)}
    start = {**case, "request": screened["text"], "orders": mine, "history": history or [],
             "stop": screened.get("stop", []), "review": screened.get("review", []), "ai_allowed": ai_allowed,
             "log": []}
    error, stats = None, harness.no_usage()
    try:
        stats = harness.run(app, config, start)
    except Exception as err:                                   # the request is kept and goes to a person
        error = type(err).__name__
        log.error("the agent failed: %s", error)               # the request text is never written to the log
    finally:
        values = dict(app.get_state(config).values or {})
        try:
            app.checkpointer.delete_thread(thread)             # nothing about the request stays in memory
        except Exception:
            pass
        quality.flush()
    if error or not values.get("route") or (values["route"] == "chat" and not values.get("answer")):
        values.setdefault("log", []).append(f"The AI step failed ({error or 'no result'}); sent to a person.")
        values["risk_reasons"] = list(values.get("risk_reasons") or []) + ["The AI failed: a person must answer"]
        values["route"] = "staff"
    values.setdefault("risk_reasons", [])
    return {"route": values["route"], "values": values, "stats": stats, "error": error}


# ---- the customer's request, from the chat screen
SUBJECT = "Riverside Gadgets support - request #{id}"


def submit(account: dict, order_id: str | None, text: str, history: list[dict]) -> dict:
    """Returns {"route", "message", "reply", "case_id"}. `message` is safe to show; `reply` is the answer or e-mail."""
    screened = harness.check_input(text)
    if screened["blocked"]:
        return {"route": "blocked", "message": screened["blocked"], "reply": "", "case_id": None}
    if cases.count_recent(account["id"], hours=1) >= CHATS_PER_HOUR:
        return {"route": "blocked", "message": f"You have sent {CHATS_PER_HOUR} messages in the last hour. "
                                               "Please try again later.", "reply": "", "case_id": None}
    mine = tools.orders_of(account["email"])
    order = tools.find_order(order_id, account["email"]) if order_id else None
    done = assess(plain_case(account["email"], order, screened["text"]), mine, screened,
                  ai_allowed=privacy.has_consent(account["id"]), history=history)
    route, values = done["route"], done["values"]
    record = {"account_id": account["id"], "order_id": order["order_id"] if order else None,
              "request": screened["text"], "category": values.get("category"), "urgency": values.get("urgency"),
              "sentiment": values.get("sentiment"), "refund_requested": values.get("refund_requested"),
              "summary": values.get("summary"), "route": route, "reasons": values.get("risk_reasons", []),
              "draft": values.get("draft") or "", "agent_log": values.get("log", [])}
    if route == "chat":
        case_id = cases.create({**record, "status": "answered", "final_reply": values["answer"]})
        return {"route": "chat", "message": "", "reply": values["answer"], "case_id": case_id}

    limit = int(os.environ.get("REQUESTS_PER_DAY") or 5)
    if cases.count_formal(account["id"], hours=24) >= limit:
        return {"route": "blocked", "message": f"You have sent {limit} support requests in 24 hours. Our team is "
                                               "working on them: please wait for our e-mail.", "reply": "",
                "case_id": None}

    status = {"auto": "sending", "ack": "sending", "staff": "pending"}[route]
    case_id = cases.create({**record, "status": status})
    if route == "staff":
        return {"route": "staff", "reply": "", "case_id": case_id,
                "message": f"Thank you. Request #{case_id} is with our support team. A person will review it and "
                           "reply to you by e-mail."}
    try:
        delivery = gmail_tool.send_email(account["email"], SUBJECT.format(id=case_id), values["draft"])
    except gmail_tool.MailError as error:                      # not sent: a person takes over
        cases.mail_failed(case_id, str(error))
        return {"route": "staff", "reply": "", "case_id": case_id,
                "message": f"Thank you. Request #{case_id} is with our support team, who will reply by e-mail."}
    cases.mail_sent(case_id, route, values["draft"], delivery)
    if route == "auto":
        return {"route": "auto", "reply": values["draft"], "case_id": case_id,
                "message": f"Request #{case_id}: our reply has been e-mailed to you. Here it is:"}
    return {"route": "ack", "reply": values["draft"], "case_id": case_id,
            "message": f"Request #{case_id}: we have e-mailed you an acknowledgement. Our team will check and "
                       "reply by e-mail."}


# ---- staff decisions
def _only_staff(account: dict) -> None:
    if not account or account.get("role") != "emp":
        raise cases.CaseError("Only staff can do this.")


def approve(case_id: int, staff: dict, text: str) -> str:
    """Send the (possibly edited) reply of a pending case. Returns what Gmail said. Raises cases.CaseError."""
    _only_staff(staff)
    case = cases.claim(case_id, staff["id"])                   # only one person can send it
    text = (text or "").strip()
    if len(text.split()) < 10:
        cases.release(case_id, "")
        raise cases.CaseError("Write the reply (at least 10 words) before sending it.")
    to = cases.customer_email(case)
    try:
        delivery = gmail_tool.send_email(to, SUBJECT.format(id=case_id), text)
    except gmail_tool.MailError as error:
        cases.release(case_id, str(error))
        raise cases.CaseError(f"Not sent: {error}") from None
    if case["status"] == "follow_up":
        status = "closed"
    else:
        status = "approved" if text == (case["draft"] or "").strip() else "edited"
    cases.finish(case_id, staff["id"], status, text, delivery)
    return delivery


def reject(case_id: int, staff: dict, note: str) -> None:
    """Escalate to a team lead. Nothing is sent to the customer."""
    _only_staff(staff)
    cases.claim(case_id, staff["id"])
    cases.finish(case_id, staff["id"], "rejected", "", "Escalated to a team lead. No reply was sent.",
                 note=(note or "").strip()[:500])
