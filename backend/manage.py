"""One-time setup and housekeeping, run by the shop owner in a terminal, from the project folder.

   python backend/manage.py new-key          print a new PRIVACY_KEY to paste into .env
   python backend/manage.py setup-db         create the database user, the database and the tables
   python backend/manage.py check-db         check the connection, the tables and the privacy settings
   python backend/manage.py make-cert        make a self-signed HTTPS certificate in .streamlit/certs/
   python backend/manage.py seed             create the test users below (safe to run again)
   python backend/manage.py remove-seed      delete the test users (do this before real use)
   python backend/manage.py add-staff        create a real staff account (role 'emp'); asks for e-mail and password
   python backend/manage.py purge            delete records that are past their keeping time
   python backend/manage.py use-my-address   give the sample customers addresses that reach your own Gmail
   python backend/manage.py use-test-addresses   put the sample addresses back to @example.test (before a commit)
   python backend/manage.py versions         pin requirements.txt to the installed versions; fill the README table
"""
import getpass
import importlib.metadata
import os
import platform
import re
import secrets
import ssl
import sys

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

import accounts
import db
import privacy
import tools

TABLES = {"accounts", "signups", "login_attempts", "password_resets", "sessions", "notices", "acknowledgements",
          "consents", "cases", "access_log"}


def new_key() -> None:
    print("Add this line to .env, once. Keep it secret; if it changes, old records cannot be matched.\n")
    print(f"PRIVACY_KEY={secrets.token_hex(32)}")


def setup_db() -> None:
    wanted = conninfo_to_dict(db.conninfo())
    try:
        db.create_tables()
        print(f"Tables are ready in database '{wanted['dbname']}'.")
        return
    except psycopg.OperationalError:
        print("The database user or database does not exist yet. PostgreSQL's admin sign-in is needed once.")
    admin = input("PostgreSQL admin user [postgres]: ").strip() or "postgres"
    password = getpass.getpass("Password of that admin user (not shown, not saved): ")
    server = make_conninfo(host=wanted["host"], port=wanted["port"], dbname="postgres", user=admin, password=password,
                           connect_timeout=5)
    with psycopg.connect(server, autocommit=True) as conn:
        if not conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (wanted["user"],)).fetchone():
            conn.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
                sql.Identifier(wanted["user"]), sql.Literal(wanted["password"])))
            print(f"Created database user '{wanted['user']}'.")
        else:
            print(f"Database user '{wanted['user']}' exists. Its password was not changed.")
        if not conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (wanted["dbname"],)).fetchone():
            conn.execute(sql.SQL("CREATE DATABASE {} OWNER {}").format(
                sql.Identifier(wanted["dbname"]), sql.Identifier(wanted["user"])))
            print(f"Created database '{wanted['dbname']}'.")
        conn.execute(sql.SQL("REVOKE CONNECT ON DATABASE {} FROM PUBLIC").format(sql.Identifier(wanted["dbname"])))
    db.create_tables()
    print("Tables are ready.")


def check_db() -> None:
    """Can the app reach your PostgreSQL server, and is everything set? Changes nothing."""
    wanted = conninfo_to_dict(db.conninfo())
    print(f"Server {wanted['host']}:{wanted['port']}, database '{wanted['dbname']}', user '{wanted['user']}'")
    try:
        with db.connect() as conn:
            version = conn.execute("SHOW server_version").fetchone()["server_version"]
            found = {row["table_name"] for row in conn.execute(
                "SELECT table_name FROM information_schema.tables WHERE table_schema = current_schema()")}
            staff = conn.execute("SELECT count(*) AS n FROM accounts WHERE role = 'emp'").fetchone()["n"] \
                if "accounts" in found else 0
    except psycopg.OperationalError as error:
        sys.exit(f"No connection: {str(error).strip()}")
    print(f"Connected: PostgreSQL {version}")
    if missing := TABLES - found:
        sys.exit(f"Missing tables: {', '.join(sorted(missing))}. Run: python backend/manage.py setup-db")
    if unset := privacy.problems():
        sys.exit(f"Missing settings in .env: {', '.join(unset)}")
    print("Tables and privacy settings are there.")
    print(f"Staff accounts: {staff}." + ("" if staff else " Create one: python backend/manage.py add-staff"))
    print("Ready.")


CERTS = db.ROOT / ".streamlit" / "certs"


def make_cert() -> None:
    """A self-signed certificate for 127.0.0.1 and localhost, so passwords never cross the network as plain text."""
    import datetime
    import ipaddress

    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    cert, key = CERTS / "cert.pem", CERTS / "key.pem"
    if cert.exists() and key.exists():
        print(f"The certificate is already there: {cert}")
        return
    private = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Support desk (local)")])
    now = datetime.datetime.now(datetime.timezone.utc)
    certificate = (
        x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(private.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(minutes=5)).not_valid_after(now + datetime.timedelta(days=397))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost"),
                                                    x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]), critical=False)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .sign(private, hashes.SHA256()))
    CERTS.mkdir(parents=True, exist_ok=True)
    key.write_bytes(private.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                          serialization.NoEncryption()))
    try:
        key.chmod(0o600)                           # only you may read the private key
    except OSError:
        pass
    cert.write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
    print(f"Made a self-signed certificate in {CERTS} (valid 397 days). Never commit key.pem.")


def add_staff() -> None:
    email = input("Staff e-mail address: ").strip()
    password = getpass.getpass(f"Staff password, at least {accounts.min_length()} characters (not shown): ")
    if password != getpass.getpass("Type it again: "):
        sys.exit("The two passwords are not the same.")
    print(f"Staff account {accounts.create_staff(email, password)}. It signs in on the same page as customers.")


# ---- test users: for local testing only, never on a real server
SEED = (("customer@example.test", "TestCustomer#2026", "customer"),
        ("staff@example.test", "TestStaff#2026", "emp"))
KEEP_SAMPLE = ("customer", "staff")             # use-my-address leaves these test addresses alone


def seed() -> None:
    """Creates the test users, already verified. Running it again resets their passwords and changes nothing else."""
    with db.connect() as conn:
        for email, password, role in SEED:
            row = conn.execute(
                """INSERT INTO accounts (email, password_hash, role) VALUES (%s, %s, %s)
                   ON CONFLICT (email) DO UPDATE SET password_hash = EXCLUDED.password_hash, role = EXCLUDED.role,
                                                     password_changed_at = now()
                   RETURNING id, (xmax = 0) AS created""", (email, accounts.hash_password(password), role)).fetchone()
            if role == "customer" and not conn.execute(
                    "SELECT 1 FROM consents WHERE account_id = %s", (row["id"],)).fetchone():
                privacy.record_signup(conn, row["id"], "en", True)          # notice seen, AI chat agreed
            privacy.record(conn, email, "seed_user")
            print(f"{'created' if row['created'] else 'reset  '}  {role:<8}  {email:<24}  password {password}")
    orders = ", ".join(order["order_id"] for order in tools.orders_of(SEED[0][0]))
    print(f"\nThe customer's orders: {orders or 'none (check backend/data/orders.json)'}")
    print("WARNING: test accounts with published passwords. Run 'python backend/manage.py remove-seed' before real use.")


def remove_seed() -> None:
    with db.connect() as conn:
        for email, _, _ in SEED:
            gone = conn.execute("DELETE FROM accounts WHERE email = %s", (email,)).rowcount
            print(f"{email}: {'deleted' if gone else 'not there'}")


def purge() -> None:
    for what, count in privacy.purge().items():
        print(f"Deleted {count} {what}.")


def _rewrite_addresses(pattern: str, replace) -> None:
    for file in ("orders.json", "sample_tickets.json"):
        path = db.HERE / "data" / file
        text, count = re.subn(pattern, replace, path.read_text(encoding="utf-8"))
        path.write_text(text, encoding="utf-8")
        print(f"backend/data/{file}: {count} addresses changed")


def _gmail_name() -> str:
    name, _, domain = os.environ.get("GMAIL_ADDRESS", "").strip().lower().partition("@")
    if domain != "gmail.com" or not name or "+" in name:
        sys.exit("Set GMAIL_ADDRESS in .env to a plain @gmail.com address first.")
    return name


def use_my_address() -> None:
    """mei@example.test becomes yourname+mei@gmail.com, which arrives in your own inbox."""
    name = _gmail_name()
    _rewrite_addresses(r"\b(?!(?:%s)@)([a-z]+)@example\.test" % "|".join(KEEP_SAMPLE),
                       lambda m: f"{name}+{m.group(1)}@gmail.com")


def use_test_addresses() -> None:
    """The opposite of use-my-address: never commit your own address."""
    name = _gmail_name()
    _rewrite_addresses(rf"\b{re.escape(name)}\+([a-z]+)@gmail\.com", lambda m: f"{m.group(1)}@example.test")


# ---- exact versions, for requirements.txt and the README
PACKAGES = (("streamlit", "Web framework: the pages in frontend/"),
            ("langgraph", "The agent workflow (backend/graph.py)"),
            ("langchain", "init_chat_model: one way to call any model provider"),
            ("langchain-core", "Messages, usage counting"),
            ("langchain-openai", "The OpenAI model library for LangChain"),
            ("openai", "OpenAI's own client, used by langchain-openai"),
            ("psycopg", "PostgreSQL driver (psycopg 3)"),
            ("python-dotenv", "Reads .env"),
            ("pydantic", "The triage answer's shape (structured output)"),
            ("pandas", "Dashboard chart data"),
            ("cryptography", "Makes the local HTTPS certificate (manage.py make-cert)"),
            ("langfuse", "Optional quality copy of agent steps"))


def versions() -> None:
    found = {}
    for package, _ in PACKAGES:
        try:
            found[package] = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            found[package] = None
    lines = [f"{'psycopg[binary]' if package == 'psycopg' else package}=={version}"
             for package, version in found.items() if version]
    (db.ROOT / "requirements.txt").write_text(
        "# exact versions this project was tested with (python backend/manage.py versions)\n" + "\n".join(lines) + "\n",
        encoding="utf-8")
    print("requirements.txt pinned:\n  " + "\n  ".join(lines))
    try:
        with db.connect() as conn:
            server = "PostgreSQL " + conn.execute("SHOW server_version").fetchone()["server_version"].split()[0]
    except Exception:
        server = "PostgreSQL (not reached: fill in by hand)"
    rows = [("Python", platform.python_version(), "Runs everything"),
            *[(package, found[package] or "not installed", use) for package, use in PACKAGES],
            ("PostgreSQL server", server.replace("PostgreSQL ", ""), "Accounts, requests, consents, security log"),
            ("OpenSSL (Python's)", ssl.OPENSSL_VERSION.split()[1], "scrypt password hashes (hashlib), HTTPS"),
            ("Model", f"{os.environ.get('LLM_PROVIDER', '?')} / {os.environ.get('LLM_MODEL', '?')}",
             "Triage, chat answers, e-mail drafts")]
    table = "| Tool | Version | Used for |\n|---|---|---|\n" + "\n".join(f"| {a} | {b} | {c} |" for a, b, c in rows)
    readme = db.ROOT / "README.md"
    text = readme.read_text(encoding="utf-8")
    start, end = "<!-- versions:start -->", "<!-- versions:end -->"
    if start in text and end in text:
        text = text.split(start)[0] + f"{start}\n{table}\n{end}" + text.split(end, 1)[1]
        readme.write_text(text, encoding="utf-8")
        print("\nREADME.md: the tech stack table is filled in.")
    else:
        print("\n" + table)


if __name__ == "__main__":
    commands = {"new-key": new_key, "setup-db": setup_db, "check-db": check_db, "make-cert": make_cert, "seed": seed,
                "remove-seed": remove_seed, "add-staff": add_staff, "purge": purge, "use-my-address": use_my_address,
                "use-test-addresses": use_test_addresses, "versions": versions}
    if len(sys.argv) != 2 or sys.argv[1] not in commands:
        sys.exit(__doc__)
    try:
        commands[sys.argv[1]]()
    except (RuntimeError, psycopg.Error, accounts.AccountError) as error:
        sys.exit(f"Failed: {str(error).strip()}")
