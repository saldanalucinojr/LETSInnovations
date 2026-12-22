"""Create the PostgreSQL role and database for LETS Innovations, write backend/.env, and test the connection.

Run from backend/:  uv run python scripts/create_database.py

Admin login (the account that may create databases, usually "postgres") is read from:
  PGADMIN_USER (default postgres), PGADMIN_PASSWORD, PGHOST (default localhost), PGPORT (default 5432).
If PGADMIN_PASSWORD is not set, a passwordless login is tried first, then you are prompted for it.
Safe to run again: existing role and database are reused.
"""
import getpass
import os
import secrets
import sys
from pathlib import Path
from urllib.parse import quote, urlsplit

import psycopg
from psycopg import sql

BACKEND = Path(__file__).resolve().parent.parent
ENV_FILE = BACKEND / ".env"
DB_NAME = os.environ.get("APP_DB_NAME", "letsolution")
DB_USER = os.environ.get("APP_DB_USER", "letsolution")
HOST = os.environ.get("PGHOST", "localhost")
PORT = int(os.environ.get("PGPORT", "5432"))


def existing_app_password():
    """Reuse the password already stored in .env so re-running does not break a working setup."""
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            if line.startswith("DATABASE_URL="):
                return urlsplit(line.split("=", 1)[1].strip()).password
    return None


def admin_connection():
    user = os.environ.get("PGADMIN_USER", "postgres")
    password = os.environ.get("PGADMIN_PASSWORD")
    attempts = [password] if password is not None else [None]
    for attempt in range(2):
        try:
            return psycopg.connect(host=HOST, port=PORT, user=user, password=attempts[-1], dbname="postgres", autocommit=True, connect_timeout=5)
        except psycopg.OperationalError as exc:
            if password is not None or attempt == 1 or not sys.stdin.isatty():
                sys.exit(f"Could not log in to PostgreSQL as '{user}' on {HOST}:{PORT}.\n{exc}\n"
                         "Set PGADMIN_PASSWORD (and PGADMIN_USER if not postgres) and run again.")
            attempts.append(getpass.getpass(f"PostgreSQL password for '{user}': "))


def main():
    app_password = existing_app_password() or secrets.token_urlsafe(24)
    with admin_connection() as conn:
        role_exists = conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (DB_USER,)).fetchone()
        verb = "ALTER" if role_exists else "CREATE"
        conn.execute(sql.SQL("{} ROLE {} WITH LOGIN CREATEDB PASSWORD {}").format(sql.SQL(verb), sql.Identifier(DB_USER), sql.Literal(app_password)))
        print(f"{'Updated' if role_exists else 'Created'} role '{DB_USER}'")
        if conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (DB_NAME,)).fetchone():
            print(f"Database '{DB_NAME}' already exists")
        else:
            conn.execute(sql.SQL("CREATE DATABASE {} OWNER {} ENCODING 'UTF8'").format(sql.Identifier(DB_NAME), sql.Identifier(DB_USER)))
            print(f"Created database '{DB_NAME}'")

    url = f"postgres://{quote(DB_USER)}:{quote(app_password, safe='')}@{HOST}:{PORT}/{DB_NAME}"
    if not ENV_FILE.exists() or "DATABASE_URL=" not in ENV_FILE.read_text(encoding="utf-8"):
        with ENV_FILE.open("a", encoding="utf-8") as f:
            f.write(f"DATABASE_URL={url}\n")
        print(f"Wrote DATABASE_URL to {ENV_FILE}")

    with psycopg.connect(url, connect_timeout=5) as conn:
        db, user, version = conn.execute("SELECT current_database(), current_user, version()").fetchone()
    print(f"Connected as '{user}' to '{db}'\n{version}")


if __name__ == "__main__":
    main()
