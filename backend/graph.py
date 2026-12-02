"""The LangGraph of the support desk.

  START -> screen --(looks like an attack on the AI, or no AI consent)----------------------------------> END (staff)
             |
             +--> triage -> policy -> decide --chat--> answer --------------------------------------------> END
                                        |
                                        +--ack / auto / staff--> draft -> check ---------------------------> END

`decide` is the extra step of the final wrap-up: it chooses between a direct answer in the chat box and an e-mail
(rules.py). The graph never sends anything itself: desk.py sends the auto and ack e-mails, and staff approve the rest.

Privacy: every text that goes to the model passes `private()` first. The customer's name, e-mail address, IC, phone
and card numbers are removed, and their order and tracking numbers become ORDER_1 / TRACKING_1. The real numbers
are put back into the answer afterwards.
"""
import operator
import os
import uuid
from pathlib import Path
from typing import Annotated, Literal, TypedDict

from dotenv import load_dotenv
from langchain.chat_models import init_chat_model
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field

import chat
import harness
import redaction
import rules
import tools

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

REFUND_LIMIT_RM = rules.REFUND_LIMIT_RM
NAME_SLOT = "Hi [customer],"                      # the model writes this; the real first name is put in afterwards

NODE_TITLES = {
    "screen": "Screen the request", "triage": "Triage the request", "policy": "Find the policy",
    "decide": "Decide: chat or e-mail", "answer": "Answer in the chat", "draft": "Draft the e-mail",
    "check": "Check the draft",
}

def get_llm():
    return init_chat_model(model=os.environ["LLM_MODEL"], model_provider=os.environ["LLM_PROVIDER"])


class SupportState(TypedDict, total=False):
    request: str                 # the screened request (what staff read)
    customer_email: str
    order: dict | None           # the order the request is about, if any
    orders: list[dict]           # all orders of this customer: their numbers are hidden from the model
    history: list[dict]          # earlier chat turns: {"role": "customer" | "agent", "content": ...}
    stop: list[str]              # reasons from harness.check_input that keep the model out
    review: list[str]            # notes for staff from harness.check_input
    ai_allowed: bool             # the customer agreed to the AI chat
    category: str
    urgency: str
    sentiment: str
    summary: str
    refund_requested: bool
    reports_problem: bool
    order_id: str | None
    policy: str
    route: str
    risk_reasons: list[str]
    draft: str
    answer: str
    log: Annotated[list[str], operator.add]


class Triage(BaseModel):
    category: Literal["shipping", "refund", "product_issue", "account", "legal", "other"]
    urgency: Literal["low", "medium", "high"]
    sentiment: Literal["positive", "neutral", "negative", "angry"]
    order_id: str | None = Field(default=None, description="An order code such as ORDER_1 if one is written, else null")
    refund_requested: bool = Field(description="True only if the customer asks for money back")
    reports_problem: bool = Field(default=False, description=(
        "True only if the customer reports that something went wrong and the team must check it: a damaged or faulty "
        "item, a parcel marked delivered but not received, a wrong item, a complaint. False for a simple question "
        "such as where a parcel is, how to reset a password, or whether a product is sold."))
    summary: str = Field(description="One short sentence: what the customer wants")


def private(text: str, state: SupportState) -> str:
    """The text as the model may see it."""
    orders = state.get("orders") or ([state["order"]] if state.get("order") else [])
    hidden = redaction.hide_numbers(text or "", orders)
    return redaction.redact(hidden, redaction.names_of(orders))


def shown(text: str, state: SupportState) -> str:
    """The model's text with the customer's real order and tracking numbers put back."""
    orders = state.get("orders") or ([state["order"]] if state.get("order") else [])
    return redaction.show_numbers(text or "", orders)


def facts(state: SupportState) -> str:
    order = state.get("order")
    if order:
        return tools.describe_order(order)
    mine = state.get("orders") or []
    if not mine:
        return "No matching order was found."
    return ("The customer did not pick an order. Their orders:\n" +
            "\n".join(f"- {tools.describe_order(each)}" for each in mine))


# ---- nodes
def screen(state: SupportState):
    if state.get("stop"):
        return {"route": "staff", "risk_reasons": list(state["stop"]),
                "log": ["Not sent to the model: " + "; ".join(state["stop"]) + "."]}
    if not state.get("ai_allowed", True):
        return {"route": "staff", "risk_reasons": ["The customer did not agree to the AI: a person handles this"],
                "log": ["No AI consent: sent to staff without calling the model."]}
    return {"log": ["Request screened."]}


def triage(state: SupportState):
    try:
        result = get_llm().with_structured_output(Triage).invoke(
            "You triage customer-support requests for an online electronics shop. Classify this request.\n\n"
            f"Ticket: \n{private(state['request'], state)}")
        info = result.model_dump()
    except Exception as err:
        info = {"category": "other", "urgency": "medium", "sentiment": "neutral", "order_id": None,
                "refund_requested": False, "reports_problem": False,
                "summary": "(triage failed, a person must read this request)"}
        return {**info, "route": "staff", "risk_reasons": ["The AI could not classify the request"],
                "log": [f"Triage failed ({type(err).__name__}); sent to a person."]}
    return {**info, "log": [f"Category {info['category']}, urgency {info['urgency']}, sentiment {info['sentiment']}"
                            f"{', refund asked' if info['refund_requested'] else ''}."]}


def policy(state: SupportState):
    text = tools.search_policy(state["category"], state["request"])
    return {"policy": text, "log": ["Policy found." if text else "No policy text matches this request."]}


def decide(state: SupportState):
    route, reasons = rules.decide(
        text=state["request"], order=state.get("order"), category=state["category"], urgency=state["urgency"],
        sentiment=state["sentiment"], refund_requested=state["refund_requested"],
        reports_problem=state.get("reports_problem", False), policy=state.get("policy", ""))
    reasons = reasons + list(state.get("review") or [])
    words = {"chat": "answer directly in the chat box", "ack": "e-mail an acknowledgement now, staff follow up",
             "auto": "e-mail the reply automatically", "staff": "draft a reply for staff approval"}
    return {"route": route, "risk_reasons": reasons,
            "log": [f"Decision: {words[route]}." + (f" ({'; '.join(reasons)})" if reasons else "")]}


def answer(state: SupportState):
    mine = {order["order_id"] for order in state.get("orders") or []}
    if chat.foreign_orders(state["request"], mine):          # someone else's order: no model, nothing can leak
        return {"answer": chat.not_yours(mine),
                "log": ["Asked about an order of another customer: answered without the model."]}
    history = [(turn["role"], private(turn["content"], state)) for turn in state.get("history") or []]
    messages = chat.messages(private(facts(state), state), state.get("policy") or tools.search_policy("shipping"),
                             history, private(state["request"], state))
    reply = shown(get_llm().invoke(messages).content.strip(), state)
    if chat.foreign_orders(reply, mine):
        reply = "Here is what our records show:\n" + facts(state)
    return {"answer": reply, "log": ["Answered in the chat."]}


def draft(state: SupportState):
    route = state["route"]
    head = ("You are a polite support agent for Riverside Gadgets, an online gadgets shop in Malaysia "
            "(prices always in RM).\n")
    if route == "ack":
        task = ("Write ONLY an acknowledgement e-mail of 40-80 words. Rules:\n"
                "- Thank the customer, say in one sentence what the message is about, and say that the support team "
                "will check it and reply by e-mail.\n"
                "- Do NOT state any decision or outcome: no refund, no replacement, no repair, no compensation, no "
                "cause, no date or deadline, no blame.\n"
                "- Do not ask for anything the request already contains.\n")
    else:
        task = ("Write a reply e-mail of 80-120 words. Rules:\n"
                "- Use ONLY the order facts and the policy below. Never invent facts, dates, tracking numbers or "
                "promises.\n"
                "- Order and tracking numbers appear as codes such as ORDER_1: copy them exactly as written.\n"
                "- You may approve a refund ONLY IF the policy allows it for the amount and the order is still "
                "inside the return window.\n"
                "- Do not ask for anything the request or the order facts already contain.\n"
                "- If the request mentions a lawyer, legal action or a chargeback, DO NOT argue and DO NOT promise "
                "anything: say a team will contact them.\n")
    prompt = (f"{head}{task}"
              f"- Start the e-mail with exactly: {NAME_SLOT}\n"
              f"- Sign off '{harness.SIGN_OFF}'.\n\n"
              f"Ticket:\n{private(state['request'], state)}\n\nWhat the customer wants: {state.get('summary', '')}\n\n"
              f"Order facts:\n{private(facts(state), state)}\n\nPolicy:\n{state.get('policy') or '(none)'}")
    text = shown(get_llm().invoke(prompt).content.strip(), state)
    text = text.replace(NAME_SLOT, tools.greeting(state.get("order")), 1)
    return {"draft": text, "log": ["Acknowledgement drafted." if route == "ack" else "Reply drafted."]}


def check(state: SupportState):
    problems = harness.check_output(state, REFUND_LIMIT_RM)
    if state["route"] == "ack":
        problems += rules.acknowledgement_problems(state["draft"])
    if not problems:
        return {"log": ["Draft checked: no problem found."]}
    reasons = list(state.get("risk_reasons") or []) + problems
    if state["route"] in ("auto", "ack"):
        return {"route": "staff", "risk_reasons": reasons,
                "log": ["The draft failed a check, so staff must approve it: " + "; ".join(problems) + "."]}
    return {"risk_reasons": reasons, "log": ["Notes for staff: " + "; ".join(problems) + "."]}


# ---- edges
def after_screen(state: SupportState):
    return END if state.get("route") == "staff" else "triage"


def after_triage(state: SupportState):
    return "draft" if state.get("route") == "staff" else "policy"


def after_decide(state: SupportState):
    return "answer" if state["route"] == "chat" else "draft"


def build_graph():
    builder = StateGraph(SupportState)
    for name, function in [("screen", screen), ("triage", triage), ("policy", policy), ("decide", decide),
                           ("answer", answer), ("draft", draft), ("check", check)]:
        builder.add_node(name, function)
    builder.add_edge(START, "screen")
    builder.add_conditional_edges("screen", after_screen, ["triage", END])
    builder.add_conditional_edges("triage", after_triage, ["policy", "draft"])
    builder.add_edge("policy", "decide")
    builder.add_conditional_edges("decide", after_decide, ["answer", "draft"])
    builder.add_edge("answer", END)
    builder.add_edge("draft", "check")
    builder.add_edge("check", END)
    # the checkpointer lets harness.run retry a step after a time-out; desk.py deletes each thread when done
    return builder.compile(checkpointer=InMemorySaver())


def new_thread_id() -> str:
    return uuid.uuid4().hex
