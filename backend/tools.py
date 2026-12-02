"""Plain Python tools for the agent: find a customer's orders and the policy text to quote. No model is used here.

In real life `orders_of` would call the shop's order system and `search_policy` the help-centre search.
"""
import json
import re
from pathlib import Path

DATA = Path(__file__).parent / "data"
RETURN_WINDOWS_DAYS = 30
LEGAL_WORDS = ("lawyer", "legal", "sue ", "chargeback", "tribunal", "police", "peguam", "mahkamah", "saman")

SECTIONS_FOR = {
    "shipping": ["Shipping"],
    "refund": ["Refunds and returns"],
    "product_issue": ["Damaged or faulty items", "Refunds and returns"],
    "account": ["Account and password"],
    "legal": ["Legal threats and chargebacks"],
    "other": [],
}


def all_orders() -> list[dict]:
    return json.loads((DATA / "orders.json").read_text(encoding="utf-8"))


def orders_of(email: str) -> list[dict]:
    """Only the orders placed with this e-mail address, newest first."""
    email = (email or "").strip().lower()
    mine = [order for order in all_orders() if order["customer_email"].lower() == email]
    return sorted(mine, key=lambda order: order["ordered_days_ago"])


def find_order(order_id: str | None, email: str) -> dict | None:
    """An order of THIS customer. A number that belongs to someone else gives None, never their order."""
    mine = orders_of(email)
    if order_id:
        wanted = re.sub(r"\s+", "", order_id).upper()
        return next((order for order in mine if order["order_id"] == wanted), None)
    return mine[0] if mine else None


def describe_order(order: dict | None) -> str:
    """The order facts, without the customer's name or e-mail address."""
    if order is None:
        return "No matching order was found."
    lines = [f"Order {order['order_id']}: {order['item']}, RM {order['amount_rm']:.2f}, status {order['status']}.",
             f"Ordered {order['ordered_days_ago']} days ago."]
    if order.get("tracking"):
        lines.append(f"Tracking number: {order['tracking']}.")
    if order.get("delivered_days_ago") is not None:
        inside = order["delivered_days_ago"] <= RETURN_WINDOWS_DAYS
        lines.append(f"Delivered {order['delivered_days_ago']} days ago. Inside the {RETURN_WINDOWS_DAYS}-day return "
                     f"window: {'yes' if inside else 'no'}.")
    return " ".join(lines)


def greeting(order: dict | None) -> str:
    return f"Hi {order['customer_name'].split()[0]}," if order else "Hi there,"


def search_policy(category: str, ticket: str = "") -> str:
    text = (DATA / "knowledge_base.md").read_text(encoding="utf-8")
    sections = {}
    for block in re.split(r"^## ", text, flags=re.MULTILINE)[1:]:
        title, _, body = block.partition("\n")
        sections[title.strip()] = body.strip()
    wanted = list(SECTIONS_FOR.get(category, []))
    if any(word in ticket.lower() for word in LEGAL_WORDS) and "Legal threats and chargebacks" not in wanted:
        wanted.append("Legal threats and chargebacks")
    return "\n\n".join(f"{name}: \n{sections[name]}" for name in wanted if name in sections)
