"""The support desk web page. Start it over HTTPS from the project folder (the full command is in README.md):
    python -m streamlit run frontend/app.py --server.sslCertFile .streamlit/certs/cert.pem ...

One sign-in screen for customers and staff (tabs: Log in / Create account / Forgot password). After signing in, the
account's role decides the screens:
   role 'customer' -> customer_screen.py: support chat, my requests, account and privacy
   role 'emp'      -> staff_screen.py:    dashboard, pending approval, all requests (the agent work page)

Every run checks the session in the database first. After "Sign out" the session is ended there, so the browser's
back button only reaches the sign-in screen.
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import psycopg                                    # noqa: E402
import streamlit as st                            # noqa: E402

import accounts                                   # noqa: E402
import customer_screen                            # noqa: E402
import db                                         # noqa: E402
import privacy                                    # noqa: E402
import sessions                                   # noqa: E402
import staff_screen                               # noqa: E402
from words import words                           # noqa: E402

st.set_page_config(page_title="Riverside Gadgets support", page_icon=":speech_balloon:", layout="wide")
state = st.session_state
APP_URL = os.environ.get("APP_URL") or "https://127.0.0.1:8617"


@st.cache_resource(ttl=3600)
def housekeeping() -> None:
    privacy.purge()                                # at most once an hour while the page is used


def ready() -> bool:
    if privacy.problems():
        return False
    try:
        with db.connect() as conn:
            conn.execute("SELECT 1 FROM accounts, sessions, cases, consents LIMIT 1")
        housekeeping()
    except (psycopg.Error, RuntimeError):
        return False
    return True


# ---- language (shown on every screen)
with st.sidebar:
    choice = st.radio("Language / Bahasa", list(privacy.LANGUAGES), horizontal=True, key="language_name")
state.language = privacy.LANGUAGES[choice]
W = words(state.language)

if not ready():
    st.error(W["setup"])
    st.stop()


# ---- shared helpers
def sign_out(message: str | None = None) -> None:
    sessions.end(state.get("token"))
    for key in [key for key in state.keys() if key not in ("language_name", "language")]:
        del state[key]                             # nothing of the signed-in screens stays in this browser tab
    if message:
        state.flash = message
    st.query_params.clear()


def password_box(label: str, key: str) -> str:
    """A password field. Streamlit's eye icon in the box lets the person check what they typed."""
    return st.text_input(label, type="password", key=key, max_chars=accounts.MAX_PASSWORD, autocomplete="off")


def begin(account: dict) -> None:
    state.token = sessions.start(account["id"])
    for key in [key for key in state.keys() if key.startswith(("login_", "signup_", "forgot_"))]:
        del state[key]                             # the typed password does not stay in the browser session


# ---- the sign-in screen
# The buttons work through callbacks: they run before the page is drawn again, so the typed password can be wiped
# from the browser session straight after it was checked.
def go_forgot() -> None:
    state.forgot_open = True
    state.forgot_email = state.get("signup_email") or state.get("login_email") or ""
    state.pop("signup_error", None)
    state.pop("signup_exists", None)


def do_login() -> None:
    try:
        account = accounts.sign_in(state.get("login_email", ""), state.get("login_password", ""))
    except accounts.AccountError as error:
        state.login_error = str(error)
        state.login_password = ""
    else:
        begin(account)


def login_tab() -> None:
    with st.form("login_form"):
        st.text_input(W["email"], key="login_email", max_chars=254)
        password_box(W["password"], "login_password")
        st.form_submit_button(W["login"], type="primary", width="stretch", on_click=do_login)
    if error := state.pop("login_error", None):
        st.error(error)
    st.button(W["forgot_link"], type="tertiary", on_click=go_forgot)


def do_signup() -> None:
    state.pop("signup_error", None)
    state.pop("signup_exists", None)
    if not state.get("signup_read"):
        state.signup_error = W["notice_needed"]
        return
    try:
        row_id = accounts.start_signup(state.get("signup_email", ""), state.get("signup_password", ""),
                                       state.get("signup_confirm", ""), state.get("language", "en"), bool(state.get("signup_ai")))
    except accounts.AccountExists:
        state.signup_exists = True
    except accounts.AccountError as error:
        state.signup_error = str(error)
    else:
        state.signup_pending = {"id": row_id, "email": accounts.clean_email(state.signup_email)}
        state.signup_password = state.signup_confirm = ""


def do_code() -> None:
    pending = state.get("signup_pending") or {}
    try:
        account = accounts.finish_signup(pending.get("id", ""), state.get("signup_code", ""))
    except accounts.AccountExists:
        state.pop("signup_pending", None)
        state.signup_exists = True
    except accounts.AccountError as error:
        state.signup_error = str(error)
    else:
        begin(account)
    state.signup_code = ""


def create_tab() -> None:
    if error := state.pop("signup_error", None):
        st.error(error)
    if state.get("signup_exists"):                   # the brief's message, with the way to reset the password
        st.error(W["exists"])
        st.button(W["exists_reset"], type="tertiary", on_click=go_forgot)
    if pending := state.get("signup_pending"):
        st.success(W["code_sent"].format(email=pending["email"], minutes=privacy.CODE_MINUTES))
        st.text_input(W["code"], max_chars=6, key="signup_code")
        st.button(W["confirm_code"], type="primary", on_click=do_code)
        st.button(W["start_again"], on_click=lambda: state.pop("signup_pending", None))
        return
    st.write(W["create_intro"])
    with st.container(height=260, border=True):    # the notice comes first, before anything is collected
        st.markdown(privacy.notice(state.language))
    st.text_input(W["email"], key="signup_email", max_chars=254)
    password_box(W["password"], "signup_password")
    st.caption(W["password_rule"].format(n=accounts.min_length()))
    password_box(W["confirm"], "signup_confirm")
    st.checkbox(W["notice_read"], key="signup_read")
    st.checkbox(privacy.consent_wording(state.language), key="signup_ai")             # separate, never pre-ticked
    st.button(W["send_code"], type="primary", on_click=do_signup)


def forgot_tab() -> None:
    st.write(W["forgot_intro"].format(minutes=privacy.RESET_MINUTES))
    with st.form("forgot_form"):
        email = st.text_input(W["email"], key="forgot_email", max_chars=254)
        pressed = st.form_submit_button(W["send_link"], type="primary")
    if pressed:
        try:
            with st.spinner("..."):
                accounts.request_reset(email, APP_URL)
        except accounts.AccountError as error:
            st.error(str(error))
        else:
            st.success(W["link_sent"].format(email=accounts.clean_email(email)))


def reset_screen(token: str) -> None:
    st.title(W["reset_title"])
    if state.get("reset_done"):
        st.success(W["reset_done"])
    elif not accounts.reset_is_valid(token):
        st.error(W["reset_bad"])
    else:
        with st.form("reset_form", clear_on_submit=True):
            password = password_box(W["new_password"], "reset_password")
            st.caption(W["password_rule"].format(n=accounts.min_length()))
            confirm = password_box(W["confirm"], "reset_confirm")
            pressed = st.form_submit_button(W["save_password"], type="primary")
        if pressed:
            try:
                accounts.finish_reset(token, password, confirm)
            except accounts.AccountError as error:
                st.error(str(error))
            else:
                state.reset_done = True
                st.rerun()
    if st.button(W["go_login"], type="primary" if state.get("reset_done") else "secondary"):
        state.pop("reset_done", None)
        st.query_params.clear()
        st.rerun()


def sign_in_screen() -> None:
    left, middle, right = st.columns([1, 2, 1])
    with middle:
        st.title(W["brand"])
        if message := state.pop("flash", None):
            st.info(message)
        if state.get("forgot_open"):               # opened from a "Forgot password?" link, not a tab
            st.subheader(W["tab_forgot"])
            st.button(W["back_login"], type="tertiary", on_click=lambda: state.pop("forgot_open", None))
            st.divider()
            forgot_tab()
            return
        login, create = st.tabs([W["tab_login"], W["tab_create"]])
        with login:
            login_tab()
        with create:
            create_tab()


# ---- which screens this browser may see
if token := st.query_params.get("reset"):                                 # the link from the reset e-mail
    if state.get("token"):
        sign_out()
        st.query_params["reset"] = token
    left, middle, right = st.columns([1, 2, 1])
    with middle:
        reset_screen(token)
    st.stop()

account = sessions.current(state.get("token"))
if state.get("token") and not account:                                    # ended, idle or password changed
    sign_out(W["ended"])
state.account = account

if not account:
    pages = [st.Page(sign_in_screen, title=W["tab_login"], icon=":material/login:", url_path="signin", default=True)]
elif account["role"] == "emp":
    pages = [st.Page(staff_screen.pending, title="Pending approval", icon=":material/pending_actions:",
                     url_path="pending", default=True),
             st.Page(staff_screen.dashboard, title="Dashboard", icon=":material/monitoring:", url_path="dashboard"),
             st.Page(staff_screen.history, title="All requests", icon=":material/list_alt:", url_path="requests")]
else:
    pages = [st.Page(customer_screen.chat, title=W["nav_chat"], icon=":material/chat:", url_path="chat",
                     default=True),
             st.Page(customer_screen.my_requests, title=W["nav_requests"], icon=":material/inbox:",
                     url_path="my-requests"),
             st.Page(customer_screen.account_page, title=W["nav_account"], icon=":material/shield_person:",
                     url_path="account")]

page = st.navigation(pages)
if account:
    with st.sidebar:
        st.caption(W["signed_in_as"].format(email=account["email"]) + (" (staff)" if account["role"] == "emp" else ""))
        st.button(W["sign_out"], on_click=sign_out, width="stretch")
page.run()
