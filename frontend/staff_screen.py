"""The agent work page for staff (role 'emp'): dashboard, pending approval, all requests.

app.py has already checked the session; st.session_state.account is the signed-in staff member.
"""
import pandas as pd
import streamlit as st

import cases
import desk
import tools

state = st.session_state
ROUTE_WORDS = {"chat": "Answered in chat", "auto": "E-mailed by the agent", "ack": "Acknowledged, staff follow up",
               "staff": "Staff approval"}


def _staff() -> dict:
    account = state.get("account")
    if not account or account["role"] != "emp":       # app.py only offers these pages to staff; checked again here
        st.error("Staff only.")
        st.stop()
    return account


def _when(value) -> str:
    return value.astimezone().strftime("%d %b, %H:%M") if value else "-"


def dashboard() -> None:
    _staff()
    st.title("Dashboard")
    found = cases.dashboard()
    done, waiting = found["done"], found["waiting"]

    st.subheader("Jobs completed")
    one, two, three = st.columns(3)
    one.metric("Today", done["today"], help=f"{done['today_agent']} by the AI agent, "
                                            f"{done['today'] - done['today_agent']} by staff", border=True)
    two.metric("Yesterday", done["yesterday"], help=f"{done['yesterday_agent']} by the AI agent, "
                                                    f"{done['yesterday'] - done['yesterday_agent']} by staff",
               border=True)
    three.metric("Past 7 days", done["week"], help=f"{done['week_agent']} by the AI agent, "
                                                   f"{done['week'] - done['week_agent']} by staff", border=True)
    st.caption("Completed = answered in the chat, e-mailed by the agent, or sent / closed / escalated by staff. "
               "Hover a number to see who did the work.")

    st.subheader("Pending")
    one, two, three, four = st.columns(4)
    one.metric("Pending now", waiting["now"], border=True)
    two.metric("Received today, still pending", waiting["today"], border=True)
    three.metric("Waiting for approval", waiting["approval"], border=True)
    four.metric("Acknowledged, to follow up", waiting["follow_up"], border=True)
    if waiting["now"]:
        st.caption("Open **Pending approval** in the menu to work on them.")

    left, right = st.columns([2, 1])
    with left:
        st.subheader("Completed per day, past 7 days")
        if found["days"]:
            frame = pd.DataFrame(found["days"]).rename(columns={"by_agent": "AI agent", "by_staff": "Staff"})
            frame["day"] = pd.to_datetime(frame["day"]).dt.strftime("%Y-%m-%d")      # sorts in date order
            st.bar_chart(frame, x="day", y=["AI agent", "Staff"], stack=True, x_label="", y_label="Jobs")
        else:
            st.caption("Nothing completed in the past 7 days.")
    with right:
        st.subheader("Where requests went, past 7 days")
        if found["routes"]:
            st.dataframe([{"Route": ROUTE_WORDS.get(row["route"], row["route"]), "Requests": row["n"]}
                          for row in found["routes"]], hide_index=True, width="stretch")
        else:
            st.caption("No requests yet.")


def _approve(case_id: int, original: str) -> None:
    try:
        delivery = desk.approve(case_id, state.account, state.get(f"edit_{case_id}", original))
    except cases.CaseError as error:
        state.staff_flash = ("error", str(error))
    else:
        state.staff_flash = ("success", f"Request #{case_id}: {delivery}")


def _reject(case_id: int) -> None:
    try:
        desk.reject(case_id, state.account, state.get(f"note_{case_id}", ""))
    except cases.CaseError as error:
        state.staff_flash = ("error", str(error))
    else:
        state.staff_flash = ("warning", f"Request #{case_id} escalated to a team lead. Nothing was sent.")


def _follow_up_template(row: dict) -> str:
    order = tools.find_order(row["order_id"], row["email"]) if row["order_id"] else None
    return f"{tools.greeting(order)}\n\n\n\nRiverside Gadgets Support"


def pending() -> None:
    _staff()
    st.title("Pending approval")
    if flash := state.pop("staff_flash", None):
        getattr(st, flash[0])(flash[1])
    rows = cases.pending()
    if not rows:
        st.success("Nothing is waiting. Well done.")
        return
    approval = [row for row in rows if row["status"] == "pending"]
    follow = [row for row in rows if row["status"] == "follow_up"]
    tab_one, tab_two = st.tabs([f"Waiting for approval ({len(approval)})", f"Acknowledged, to follow up ({len(follow)})"])
    with tab_one:
        st.caption("The agent drafted these replies but may not send them. Edit if needed, then approve and send, or "
                   "reject to escalate to a team lead.")
        for row in approval:
            _case_card(row)
    with tab_two:
        st.caption("The customer already received an automatic acknowledgement (no decision in it). Write the real "
                   "reply and send it.")
        for row in follow:
            _case_card(row)


def _case_card(row: dict) -> None:
    case_id = row["id"]
    with st.container(border=True):
        head, side = st.columns([3, 1])
        head.markdown(f"**#{case_id}** · {row['email']} · order {row['order_id'] or '-'} · {_when(row['created_at'])}")
        side.caption(ROUTE_WORDS.get(row["route"], row["route"]))
        if row["category"]:
            st.caption(f"Category {row['category']} · urgency {row['urgency']} · sentiment {row['sentiment']} · "
                       f"refund asked: {'yes' if row['refund_requested'] else 'no'}"
                       + (f" · {row['summary']}" if row["summary"] else ""))
        st.text(row["request"])
        if row["reasons"]:
            st.warning(" · ".join(row["reasons"]))
        if row["order_id"]:
            st.info(tools.describe_order(tools.find_order(row["order_id"], row["email"])))
        if row["status"] == "follow_up" and row["ack_text"]:
            with st.expander("Acknowledgement already e-mailed"):
                st.text(row["ack_text"])
        original = row["draft"] or _follow_up_template(row)
        label = "Draft reply (edit if you need)" if row["draft"] else "Your reply"
        st.text_area(label, value=original, key=f"edit_{case_id}", height=220)
        st.text_input("Note (kept when rejecting)", key=f"note_{case_id}")
        one, two, _ = st.columns([1, 1, 2])
        one.button("Approve and send" if row["draft"] else "Send reply", key=f"ok_{case_id}", type="primary",
                   on_click=_approve, args=(case_id, original), width="stretch")
        two.button("Reject and escalate", key=f"no_{case_id}", on_click=_reject, args=(case_id,), width="stretch")
        if row["delivery"].startswith("Not sent"):
            st.caption(row["delivery"])
        with st.expander("Agent log"):
            for line in row["agent_log"]:
                st.write("- " + line)


def history() -> None:
    _staff()
    st.title("All requests")
    statuses = [None, "answered", "sent", "follow_up", "pending", "approved", "edited", "closed", "rejected"]
    chosen = st.selectbox("Status", statuses, format_func=lambda value: "All" if value is None else value)
    rows = cases.recent(status=chosen)
    if not rows:
        st.caption("No requests.")
        return
    st.dataframe([{"#": row["id"], "Received": _when(row["created_at"]), "Customer": row["email"],
                   "Order": row["order_id"] or "", "Category": row["category"] or "",
                   "Route": ROUTE_WORDS.get(row["route"], row["route"]), "Status": row["status"],
                   "Done": _when(row["decided_at"]), "By": row["decided_by"] or ("AI agent" if row["decided_at"] else ""),
                   "Request": row["request"][:120]} for row in rows], hide_index=True, width="stretch")
    picked = st.number_input("Show request #", min_value=0, step=1, value=0)
    match = next((row for row in rows if row["id"] == picked), None)
    if match:
        st.text(match["request"])
        if match["final_reply"]:
            st.caption("Reply")
            st.text(match["final_reply"])
