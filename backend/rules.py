"""The business rules that decide where a customer request goes. Plain Python, no model: easy to read and to test.

Four routes (the "decide" step of the LangGraph in graph.py):

  chat   An everyday question (where is my parcel, how do I reset my password, do you sell X).
         The agent answers straight in the chat box. No e-mail.
  ack    An important matter that needs the team (a damaged item, a parcel marked delivered but not received,
         an angry customer). NEW POLICY: an e-mail that only ACKNOWLEDGES the request, without stating any decision
         or outcome, is sent automatically. Staff then follow up.
  auto   A refund the agent may decide by itself (former policy: RM 100 or less, delivered, inside the return window,
         no other risk). The reply is e-mailed automatically.
  staff  Everything the former policy gives to a person: a refund above the limit or outside the rules, a legal or
         chargeback threat, a refund for a parcel reported missing, a request that looks like an attack on the AI,
         or a customer who did not agree to the AI. The draft waits in "Pending approval".
"""
import re

import tools

REFUND_LIMIT_RM = 100
ROUTES = ("chat", "ack", "auto", "staff")

# "never received", "not arrived", "belum terima", "tak sampai" ...: a parcel reported missing
NOT_RECEIVED = re.compile(
    r"(?i)\b(?:never|not|haven't|have not|didn't|did not|hasn't|has not|still not|yet to)\s+(?:yet\s+)?"
    r"(?:received?|receiving|arrived?|come|came|reach(?:ed)?)\b"
    r"|\b(?:never|not|haven't|have not|didn't|did not)\s+(?:got(?:ten)?|get)\s+(?:my|the|it|any)\b(?!\s+tracking)"
    r"|\bmissing\s+(?:parcel|package|item|order)\b|\b(?:parcel|package|item|order)\s+(?:is\s+|was\s+)?missing\b"
    r"|\b(?:belum|tidak|tak|tiada|x)\s+(?:lagi\s+)?(?:terima|menerima|diterima|sampai|tiba|dapat)\b"
    r"|\bhilang\b")

# words that state an outcome. An acknowledgement must not contain them.
DECISION = re.compile(
    r"(?i)\b(?:approved?|approving|declined?|denied|rejected|reject|refunded|reimbursed|compensat\w*|voucher)\b"
    r"|\bwill\s+(?:be\s+)?(?:refund|replace|repair|send\s+(?:you\s+)?(?:a\s+)?(?:new|replacement)|credit)\w*"
    r"|\b(?:diluluskan|meluluskan|ditolak|dipulangkan|diganti|pampasan|baucar)\b")


def not_received(text: str) -> bool:
    return bool(NOT_RECEIVED.search(text or ""))


def legal(category: str | None, text: str) -> bool:
    return category == "legal" or any(word in (text or "").lower() for word in tools.LEGAL_WORDS)


def refund_problems(order: dict | None) -> list[str]:
    """Why the agent may NOT decide this refund by itself. An empty list means it may."""
    if order is None:
        return ["Refund requested but no matching order"]
    found = []
    if order["amount_rm"] > REFUND_LIMIT_RM:
        found.append(f"Refund of RM {order['amount_rm']:.2f} is above the RM {REFUND_LIMIT_RM} agent limit")
    if order.get("delivered_days_ago") is None:
        found.append(f"Refund asked for an order that is still {order['status']}")
    elif order["delivered_days_ago"] > tools.RETURN_WINDOWS_DAYS:
        found.append(f"Delivered {order['delivered_days_ago']} days ago: outside the "
                     f"{tools.RETURN_WINDOWS_DAYS}-day return window")
    return found


def decide(*, text: str, order: dict | None, category: str, urgency: str, sentiment: str,
           refund_requested: bool, reports_problem: bool, policy: str) -> tuple[str, list[str]]:
    """Returns (route, reasons). For 'staff' the reasons say why a person must approve; for 'ack' what to follow up."""
    if legal(category, text):
        reasons = ["Legal or chargeback threat"]
        if refund_requested:
            reasons += refund_problems(order)
        return "staff", reasons

    if refund_requested:                                  # a reply with a decision: the former policy applies
        reasons = refund_problems(order)
        if order and order.get("delivered_days_ago") is not None and not_received(text):
            reasons.append("Refund asked for a parcel marked delivered but reported missing: check with the courier")
        if sentiment == "angry":
            reasons.append("Angry customer")
        if urgency == "high":
            reasons.append("High urgency")
        if not policy:
            reasons.append("No policy text found for this question")
        return ("staff", reasons) if reasons else ("auto", [])

    follow_up = []                                        # important, but no decision in the e-mail: acknowledge
    if category == "product_issue":
        follow_up.append("Damaged or faulty item reported")
    if not_received(text):
        follow_up.append("Parcel reported not received" +
                         (" although marked delivered" if order and order.get("status") == "delivered" else ""))
    if sentiment == "angry":
        follow_up.append("Angry customer")
    if urgency == "high":
        follow_up.append("High urgency")
    if reports_problem and not follow_up:
        follow_up.append("The customer reports a problem")
    if follow_up:
        return "ack", follow_up
    return "chat", []


def acknowledgement_problems(draft: str) -> list[str]:
    """The new policy allows an automatic e-mail only when it states no decision."""
    found = DECISION.search(draft or "")
    return [f"The acknowledgement seems to state a decision ('{found.group()}')"] if found else []
