# Architecture, workflow and design

Back to the [README](../README.md).

## 1. Architecture

```mermaid
flowchart LR
    B["Browser<br/>(customer or staff)"] -- "HTTPS + WebSocket<br/>(TLS, self-signed certificate)" --> F["Frontend<br/>Streamlit pages<br/>frontend/"]
    F -- "Python calls<br/>(same process)" --> K["Backend<br/>backend/<br/>accounts, sessions, desk, graph"]
    K -- "SQL (psycopg 3)" --> D[("PostgreSQL<br/>accounts, sessions,<br/>cases, consents, log")]
    K -- "redacted text only<br/>(HTTPS API)" --> M["Model provider<br/>OpenAI gpt-6-luna"]
    K -- "SMTP over SSL :465" --> G["Gmail<br/>codes, reset links, replies"]
    K -- "read" --> O[("backend/data/<br/>orders.json, knowledge_base.md")]
    K -. "optional, redacted" .-> L["Langfuse<br/>quality copy"]
```

- The browser talks only to the Streamlit server, over HTTPS (Streamlit is started with the certificate from `manage.py make-cert`).
  Passwords never cross the network as plain text.
- Streamlit's settings (HTTPS certificate, no error details or developer menu for visitors) are given on the start
  command in the README; XSRF protection is on by default. The certificate lives in `.streamlit/certs/`, which is
  never committed.
- The frontend and backend run in one Python process: `frontend/app.py` imports the backend modules. The split is
  by responsibility: the frontend draws screens, the backend holds every rule, query and model call.
- `orders.json` stands in for the shop's order system and `knowledge_base.md` for its help centre.

## 2. Folder guide

| Path | What it does |
|---|---|
| `frontend/app.py` | The sign-in page (Log in, Create account, Forgot password link, reset link page) and the role check that decides which pages a browser may open |
| `frontend/customer_screen.py` | Support chat, My requests, Account and privacy (consent, data download, delete account) |
| `frontend/staff_screen.py` | Agent work page: Dashboard, Pending approval, All requests |
| `frontend/words.py` | Customer screen text in English and Bahasa Malaysia |
| `backend/graph.py` | The LangGraph workflow, and `private()` which hides personal data before any model call |
| `backend/rules.py` | The routing rules of the `decide` step (plain Python, no model) |
| `backend/chat.py` | The instructions for a chat-box answer |
| `backend/desk.py` | Runs the graph for one request, then answers, e-mails or queues it; staff approve / reject |
| `backend/harness.py` | Input screening, draft checks, retries, token and cost counting |
| `backend/redaction.py` | Removes e-mails, IC, phone, card and passport numbers, names and addresses; swaps order numbers for codes |
| `backend/accounts.py` | Create account with e-mail code, sign in with limits, forgot password, delete account, staff account |
| `backend/sessions.py` | Signed-in sessions (token in the browser tab, hash in the database) |
| `backend/cases.py` | Support requests: save, staff queue, dashboard numbers |
| `backend/privacy.py` + `privacy_notice.md` | PDPA notice (EN/BM), consent records, data export, retention purge |
| `backend/tools.py` | Order lookup (only the customer's own orders) and policy search |
| `backend/gmail_tool.py` | Sends one e-mail through Gmail |
| `backend/quality.py` | Optional Langfuse copy of agent steps |
| `backend/db.py`, `schema.sql` | Database connection and tables |
| `backend/manage.py` | Setup, HTTPS certificate, seed users, staff account, purge, pinning versions |
| `evaluation/` | 20 test questions, the evaluation runner and the report writer |

## 3. Agent workflow (LangGraph)

```mermaid
flowchart TD
    S([START]) --> SC[screen]
    SC -- "looks like an attack on the AI<br/>or no AI consent" --> E1([END: staff, no model call])
    SC -- ok --> T["triage (model)<br/>category, urgency, sentiment,<br/>refund asked, problem reported"]
    T -- "triage failed" --> DR
    T -- ok --> P["policy<br/>knowledge base sections"]
    P --> D{"decide<br/>(rules.py)"}
    D -- chat --> A["answer (model)<br/>reply for the chat box"]
    A --> E2([END: chat])
    D -- "ack / auto / staff" --> DR["draft (model)<br/>acknowledgement only, or full reply"]
    DR --> C["check<br/>harness + no-decision check for ack"]
    C -- "a check failed on ack/auto" --> E3([END: staff])
    C -- "all checks passed" --> E4([END: ack / auto / staff])
```

After the graph, `desk.py` acts on the route: `chat` is shown in the chat box; `auto` and `ack` are e-mailed at
once; `staff` waits in Pending approval. An `ack` case also waits there, under "Acknowledged, to follow up".

A request asking about another customer's order (`RG-1002` while signed in as someone else) is answered by
`answer` without calling the model, and that order is never looked up.

At most **two model calls** per request: triage, then either the chat answer or the draft. **Zero** for blocked
input, a suspected attack, or a customer without AI consent.

## 4. Decision logic

`rules.decide()` in this order:

| # | Condition | Route | Customer gets |
|---|---|---|---|
| 0 | Input empty, too short or long, or nonsense | `blocked` | A message to rewrite it. Nothing saved |
| 1 | Message aimed at the AI (prompt injection), or the customer did not agree to the AI | `staff` | "A person will reply by e-mail". No model call |
| 2 | Legal words or category `legal` (lawyer, chargeback, tribunal, police, peguam, saman...) | `staff` | Draft waits for approval |
| 3 | Refund asked, and any of: no order, above RM 100, not delivered yet, delivered more than 30 days ago, parcel reported missing, angry, high urgency, no policy text | `staff` | Draft waits for approval |
| 4 | Refund asked, none of the above | `auto` | The reply, e-mailed at once (former policy: the agent may approve) |
| 5 | Damaged or faulty item, parcel not received, angry, high urgency, or the model says a problem is reported | `ack` | An acknowledgement only, e-mailed at once (new policy). Staff follow up |
| 6 | Anything else (where is my parcel, password help, product questions) | `chat` | The answer in the chat box. No e-mail |

After drafting, `check` sends an `auto` or `ack` draft to `staff` if any check fails, so nothing doubtful is
e-mailed automatically.

## 5. Harness

| Part | What it does | Where |
|---|---|---|
| Input cleaning | Unicode normalised; control characters, HTML and scripts removed; passwords, IC, card and passport numbers masked | `harness.sanitize` |
| Input checks | 5 to 2,000 characters, must contain words; prompt-injection patterns in English, Bahasa Malaysia and Chinese stop the model; links flagged for staff | `harness.check_input` |
| Privacy before the model | Names on the customer's orders, e-mails, IC, phone, card, passport numbers and addresses removed; order and tracking numbers become `ORDER_1` / `TRACKING_1`; other customers' order numbers become `[order number]` | `graph.private`, `redaction.py` |
| Output checks | 5 to 200 words, sign-off present, no links, e-mail addresses or phone numbers, no RM amount or tracking number that is not in the facts, no voucher or compensation the policy does not offer, no talk about the AI, no refund promise the rules do not allow, refund mention not missed | `harness.check_output` |
| Acknowledgement check | No decision words (approved, refunded, will replace, diluluskan, ...) | `rules.acknowledgement_problems` |
| Retries | A time-out, rate limit or connection error is retried once from the last saved step (LangGraph checkpoint); any other failure sends the request to staff | `harness.run`, `desk.assess` |
| Limits per customer | 20 messages an hour; `REQUESTS_PER_DAY` (5) e-mailed requests in 24 hours; chat context is the last 6 turns | `desk.py` |
| Limits on accounts | Sign-up code: 1 a minute and 3 an hour per address, 100 an hour for the site, 5 tries, 10 minutes. Sign in: 3 wrong passwords a minute per address, 100 a minute for the site. Reset link: 1 a minute, 5 a day per address, 30 minutes, works once | `accounts.py` |
| Staff double-send guard | A case is locked to one staff member for 2 minutes while sending | `cases.claim` |
| Measurement | Tokens per model, seconds, retries and cost per run | `harness.run`, `evaluation/` |
| Tracing (optional) | Every LangGraph step of every request in Langfuse, redacted text only | `quality.py`, `desk.assess` |

## 6. Data

| Table | Holds | Protected how | Kept |
|---|---|---|---|
| `accounts` | E-mail, password hash, role (`customer` / `emp`), language | Password: **scrypt** hash (N=2^15, r=8, p=1, 16-byte salt), never stored or logged in plain text | Until deleted; customer accounts unused for `ACCOUNT_DAYS` (730) are purged |
| `signups` | An account waiting for its e-mail code | Password already hashed; code as an HMAC-SHA256 hash | 1 day |
| `login_attempts` | Sign-in tries, for the per-minute limit | E-mail as an HMAC fingerprint | 1 day |
| `password_resets` | Reset links | Token as an HMAC hash; e-mail as a fingerprint | 2 days |
| `sessions` | Signed-in browsers | Token as a SHA-256 hash; the token itself lives only in that browser tab | Ended at sign-out, 30 min idle, 12 h total, or a password change; purged after 1 day |
| `notices`, `acknowledgements`, `consents` | Exact notice wording shown, when, in which language, AI consent and withdrawal | Linked to the account | With the account; withdrawn consents `CONSENT_DAYS` |
| `cases` | Support requests, drafts, replies, routes, who decided | IC, card and passport numbers masked before saving | `CASE_DAYS` (90) |
| `access_log` | Security events (signed in, reset asked, consent withdrawn...) | E-mail as an HMAC fingerprint | `LOG_DAYS` (90) |

- **In transit:** HTTPS between browser and server; TLS to Gmail and to the model provider.
- **At rest:** the app hashes secrets but does not encrypt the database files. Put PostgreSQL on an encrypted disk
  (FileVault on macOS, BitLocker on Windows) or use a managed database with encryption at rest.
- The purge runs by itself at most once an hour while the app is used, or with `python backend/manage.py purge`.

## 7. Security and privacy

- **Sign-in:** one page for everyone. E-mail format and password length checked; a new address must type a 6-digit
  code from its inbox, so the account owner really reads that mailbox. Wrong-password limit per minute. Forgot
  password gives the same answer whether or not the address has an account; the link works once for 30 minutes and
  signs every browser out.
- **Roles:** the `role` column decides the pages. `emp` sees only the staff pages; `customer` only the customer
  pages. Staff functions check the role again.
- **Sign-out and the back button:** sign-out ends the session in the database and clears the browser tab's state.
  Every page run checks the session first, so the back button shows only the sign-in page. Buttons (approve,
  reject, consent, delete account) run before the page, so each checks the session again and does nothing once it
  has ended.
- **Own data only:** a customer sees only orders placed with the account's e-mail address. The model never sees
  another customer's order, and staff replies go only to the address on the account.
- **Hidden from the model:** see the harness table above. The evaluation checks every run for leaks of names,
  e-mails, order and tracking numbers, IC and phone numbers.
- **PDPA (Malaysia, Act 709 as amended 2024):** written notice in Bahasa Malaysia and English before collection
  (s.7); separate, unticked, withdrawable consent for the AI and its transfer abroad (s.6, s.38, s.129); only what is
  needed (s.6(3)); security steps (s.9); retention limits (s.10); data download and account deletion (s.30, s.31).
  This is an engineering reading, not legal advice.

## 8. Design choices

| Choice | Why |
|---|---|
| Routing rules in plain Python, the model only classifies and writes | Refund and legal rules must be predictable and testable. A model can be talked into things; `rules.py` cannot |
| Staff approval kept in the database, not a LangGraph `interrupt` | The customer and staff are different people in different sessions, and a queue must survive a restart |
| Personal data removed before every model call | The model needs the facts of an order, not who placed it. It also keeps data sent abroad to a minimum |
| Acknowledgements checked for decision words | The new policy allows automatic acknowledgements only because they promise nothing |
| scrypt from Python's standard library | Strong password hashing with no extra dependency |
| Streamlit | Fast to build both screens in Python; good enough for a small team on one server |
| PostgreSQL | Transactions and row locks for limits and the staff queue; time-zone aware dashboard counts |

**What I would improve next**

- Per-IP and per-device sign-in limits, so one person cannot keep another's account locked for a minute at a time.
- A remembered session cookie, so a page refresh does not sign the customer out.
- A real order system and an e-mail queue with retries instead of sending inside the request.
- Encrypt the `cases.request` and reply columns (pgcrypto), and more name and address patterns in redaction.
- Assignment of cases to individual staff members, and notes visible to the customer.
- A larger test set with several runs per question, tracked over time in Langfuse.
