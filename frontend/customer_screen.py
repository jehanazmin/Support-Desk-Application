"""The customer's screens: support chat, my requests, account and privacy.

app.py has already checked the session; st.session_state.account is the signed-in customer.
"""
import json

import streamlit as st

import accounts
import cases
import desk
import harness
import privacy
import sessions
import tools
from words import words

state = st.session_state
ROUTE_ICON = {"chat": ":material/smart_toy:", "auto": ":material/mail:", "ack": ":material/mark_email_read:",
              "staff": ":material/support_agent:", "blocked": ":material/block:"}


def _w() -> dict:
    return words(state.language)


def _order_label(order: dict) -> str:
    return f"{order['order_id']} - {order['item']} ({order['status']})"


def chat() -> None:
    W, account = _w(), state.account
    st.title(W["chat_title"])
    st.caption(W["chat_intro"])
    if not privacy.has_consent(account["id"]):
        st.info(W["ai_off"])

    orders = tools.orders_of(account["email"])
    if orders:
        choices = [None] + [order["order_id"] for order in orders]
        labels = {order["order_id"]: _order_label(order) for order in orders}
        order_id = st.selectbox(W["which_order"], choices, index=1,
                                format_func=lambda key: W["no_order"] if key is None else labels[key])
    else:
        st.caption(W["no_orders"].format(email=account["email"]))
        order_id = None

    state.setdefault("chat_log", [])                 # (who, text, route) shown on screen
    state.setdefault("chat_history", [])             # only chat-box questions and answers, for the model's context
    box = st.container(height=440, border=True)
    with box:
        for who, text, route in state.chat_log:
            with st.chat_message(who, avatar=ROUTE_ICON.get(route) if who == "assistant" else None):
                st.text(text)                        # st.text: shown as it is, never as a page

    typed = st.chat_input(W["type_here"], max_chars=harness.MAX_REQUEST)
    if typed:
        shown = harness.sanitize(typed) or "..."
        state.chat_log.append(("user", shown, None))
        with box:
            with st.chat_message("user"):
                st.text(shown)
            with st.chat_message("assistant"), st.spinner(W["thinking"]):
                result = desk.submit(account, order_id, typed, state.chat_history)
        reply = "\n\n".join(part for part in (result["message"], result["reply"]) if part)
        state.chat_log.append(("assistant", reply, result["route"]))
        if result["route"] == "chat":
            state.chat_history += [{"role": "customer", "content": shown},
                                   {"role": "agent", "content": result["reply"]}]
            state.chat_history = state.chat_history[-12:]
        st.rerun()

    if state.chat_log:
        st.button(W["clear_chat"], on_click=lambda: [state.pop(key, None) for key in ("chat_log", "chat_history")])


def my_requests() -> None:
    W, account = _w(), state.account
    st.title(W["requests_title"])
    rows = cases.of_account(account["id"])
    if not rows:
        st.info(W["requests_none"])
        return
    for row in rows:
        status = W["status"].get(row["status"], row["status"])
        when = row["created_at"].astimezone().strftime("%d %b %Y, %H:%M")
        title = f"#{row['id']}  ·  {when}  ·  {row['order_id'] or '-'}  ·  {status}"
        with st.expander(title):
            st.caption(W["your_message"])
            st.text(row["request"])
            if row["ack_text"]:
                st.caption(W["ack_sent"])
                st.text(row["ack_text"])
            if row["final_reply"]:
                st.caption(W["reply_sent"])
                st.text(row["final_reply"])


def _turn_on() -> None:
    privacy.give_consent(state.account, state.language)
    state.account_flash = _w()["turned_on"]


def _withdraw() -> None:
    privacy.withdraw(state.account)
    state.pop("chat_history", None)
    state.account_flash = _w()["withdrawn"]


def _delete() -> None:
    try:
        accounts.delete(state.account, state.get("delete_password", ""))
    except accounts.AccountError as error:
        state.delete_error = str(error)
        state.delete_password = ""
        return
    message = _w()["deleted"]                        # read before the session is cleared
    sessions.end(state.get("token"))
    for key in [key for key in state.keys() if key != "language_name"]:
        del state[key]
    state.flash = message
    st.query_params.clear()


def account_page() -> None:
    W, account = _w(), state.account
    st.title(W["account_title"])
    st.write(W["signed_in_as"].format(email=account["email"]))
    if message := state.pop("account_flash", None):
        st.success(message)

    with st.container(border=True):
        if privacy.has_consent(account["id"]):
            st.write(W["ai_on_now"])
            st.button(W["withdraw"], on_click=_withdraw)
        else:
            st.write(W["ai_off_now"])
            ticked = st.checkbox(privacy.consent_wording(state.language), key="consent_later")
            st.button(W["turn_on"], on_click=_turn_on, disabled=not ticked, type="primary")

    with st.expander(W["notice"]):
        st.markdown(privacy.notice(state.language))

    with st.container(border=True):
        if st.button(W["prepare_data"]):
            data = privacy.export(account, tools.orders_of(account["email"]))
            state.my_data = json.dumps(data, indent=2, ensure_ascii=False, default=str)
        if state.get("my_data"):
            st.download_button(W["download"], state.my_data, "my_data.json", "application/json",
                               on_click=lambda: state.pop("my_data", None))

    with st.expander(W["delete_title"]):
        st.write(W["delete_intro"])
        if error := state.pop("delete_error", None):
            st.error(error)
        st.text_input(W["password"], type="password", key="delete_password", max_chars=accounts.MAX_PASSWORD)
        sure = st.checkbox(W["delete_sure"], key="delete_sure")
        st.button(W["delete"], type="primary", disabled=not sure, on_click=_delete)
