"""Settings and the connection to your PostgreSQL server.

Every query in this project passes values separately from the SQL (%s), so typed text can never become a command.
"""
import os
from pathlib import Path

import psycopg
from dotenv import load_dotenv
from psycopg.conninfo import make_conninfo
from psycopg.rows import dict_row

HERE = Path(__file__).resolve().parent              # backend/
ROOT = HERE.parent                                  # the project folder, where .env lives
load_dotenv(ROOT / ".env")                          # values already set in the terminal win over the file
TIMEZONE = os.environ.get("TIMEZONE") or "Asia/Kuala_Lumpur"


def conninfo() -> str:
    if not os.environ.get("DB_PASSWORD"):
        raise RuntimeError(f"DB_PASSWORD is not set. Copy .env.example to {ROOT / '.env'} and fill it in.")
    return make_conninfo(host=os.environ.get("DB_HOST", "127.0.0.1"), port=os.environ.get("DB_PORT", "5432"),
                         dbname=os.environ.get("DB_NAME", "supportdesk"),
                         user=os.environ.get("DB_USER", "supportdesk"), password=os.environ["DB_PASSWORD"],
                         connect_timeout=5)


def connect():
    """One connection for one piece of work: `with db.connect() as conn:` saves on success, undoes on an error."""
    return psycopg.connect(conninfo(), row_factory=dict_row)


def create_tables() -> None:
    with connect() as conn:
        conn.execute((HERE / "schema.sql").read_text(encoding="utf-8"))
