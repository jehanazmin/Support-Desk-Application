"""The chat-box answer: what the model is told when the decide step says "answer directly in the chat".

graph.answer() calls these helpers. Every text given here is already private (see graph.private): no name, no
e-mail address, order and tracking numbers as ORDER_1 / TRACKING_1.
"""
import re

ANY_ORDER = re.compile(r"\b[A-Z]{2}-\d{3,10}\b", re.IGNORECASE)
HISTORY = 6

RULES = (
    "You answer a customer's question in the chat of Riverside Gadgets, an online gadgets shop in Malaysia "
    "(prices in RM).\n"
    "Use ONLY the order facts and the policy below. Never invent dates, tracking numbers, products or promises.\n"
    "Order and tracking numbers appear as codes such as ORDER_1 and TRACKING_1: copy them exactly as written.\n"
    "You cannot change, cancel or refund anything: say that the support team handles that by e-mail.\n"
    "If the answer is not in the facts or policy, say you do not have that information and that the support team "
    "can help.\n"
    "Never ask for personal details such as a name, IC number, address, phone, card number or password.\n"
    "Answer in the language of the question (English or Bahasa Malaysia), in plain text, at most 80 words.")


def order_numbers(text: str) -> set[str]:
    return {found.upper() for found in ANY_ORDER.findall(text or "")}


def foreign_orders(text: str, mine: set[str]) -> set[str]:
    """Order numbers in the text that are not the customer's own."""
    return order_numbers(text) - mine


def not_yours(mine: set[str]) -> str:
    own = ", ".join(sorted(mine)) or "none"
    return ("I can only help with orders placed with the e-mail address of your account "
            f"(yours: {own}). For any other order, please sign in with the account that placed it.")


def messages(facts: str, policy: str, history: list[tuple[str, str]], question: str) -> list[tuple[str, str]]:
    """facts, policy, history and question must already be private."""
    found = [("system", f"{RULES}\n\nORDER FACTS:\n{facts}\n\nPOLICY:\n{policy}")]
    found += [("human" if role == "customer" else "ai", text) for role, text in history[-HISTORY:]]
    return found + [("human", question)]
