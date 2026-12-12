from __future__ import annotations

import contextlib
import hashlib

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from hypergolic.config.settings import settings

READER_PREFIX = "hypergolic_reader"
READER_PASSWORD = "hypergolic_reader"


def conninfo(url: str, **overrides: str) -> str:
    scheme, sep, rest = url.partition("://")
    return make_conninfo(f"{scheme.split('+', 1)[0]}{sep}{rest}", **overrides)


def reader_role(url: str) -> str:
    dbname = str(conninfo_to_dict(conninfo(url)).get("dbname", ""))
    role = f"{READER_PREFIX}_{dbname}"
    if len(role) <= 63:
        return role
    return f"{role[:54]}_{hashlib.sha256(dbname.encode()).hexdigest()[:8]}"


def ensure_reader_role(owner_url: str) -> bool:
    try:
        return _ensure_reader_role(owner_url)
    except psycopg.errors.InsufficientPrivilege:
        return False


def _ensure_reader_role(owner_url: str) -> bool:
    role = sql.Identifier(reader_role(owner_url))
    with psycopg.connect(conninfo(owner_url), autocommit=True) as conn:
        row = conn.execute(
            "select (rolsuper or rolcreaterole) and current_setting('server_version_num')::int"
            " >= 150000 from pg_roles where rolname = current_user"
        ).fetchone()
        if not (row and row[0]):
            return False
        with contextlib.suppress(psycopg.errors.DuplicateObject):
            conn.execute(sql.SQL("create role {} login").format(role))
        conn.execute(
            sql.SQL(
                "alter role {} with login nosuperuser nocreatedb nocreaterole noinherit "
                "noreplication nobypassrls connection limit 16 password {}"
            ).format(role, sql.Literal(READER_PASSWORD))
        )
        database = sql.Identifier(conn.info.dbname)
        for statement in (
            "grant connect on database {db} to {role}",
            "grant usage on schema public to {role}",
            "grant select on all tables in schema public to {role}",
            "alter default privileges in schema public grant select on tables to {role}",
        ):
            conn.execute(sql.SQL(statement).format(db=database, role=role))
    return True


def reader_url() -> str:
    if settings.HYPERGOLIC_HISTORY_DATABASE_URL:
        return conninfo(settings.HYPERGOLIC_HISTORY_DATABASE_URL)
    url = settings.HYPERGOLIC_DATABASE_URL
    return conninfo(url, user=reader_role(url), password=READER_PASSWORD)
