from collections.abc import Callable, Generator
from contextlib import contextmanager
from datetime import date, datetime
from decimal import Decimal
from functools import partial
from typing import Any, LiteralString

import psycopg
from psycopg import sql

from hypergolic.db.reader import reader_url

ROW_CAP = 2000


class ReaderError(Exception):
    pass


_UNAVAILABLE = (
    "history has no read-only database login. Restart Hypergolic so it can create the "
    "hypergolic_reader role, or set HYPERGOLIC_HISTORY_DATABASE_URL to a SELECT-only role."
)

_PRIVILEGED = """\
select r.rolsuper or exists (
  select 1 from pg_tables t
  where t.schemaname not in ('pg_catalog', 'information_schema')
    and (t.tableowner = current_user
      or has_table_privilege(
        quote_ident(t.schemaname) || '.' || quote_ident(t.tablename),
        'INSERT, UPDATE, DELETE, TRUNCATE'))
) or exists (
  select 1 from pg_namespace n
  where n.nspname not like 'pg\\_%' and n.nspname <> 'information_schema'
    and has_schema_privilege(n.oid, 'CREATE')
) from pg_roles r where r.rolname = current_user"""


Read = Callable[..., dict[str, Any]]


@contextmanager
def connect() -> Generator[Read]:
    try:
        conn = psycopg.connect(reader_url(), autocommit=True, connect_timeout=10)
    except psycopg.OperationalError as e:
        raise ReaderError(f"{_UNAVAILABLE}\n{e}") from e
    with conn:
        conn.execute("begin read only")
        conn.execute("set local statement_timeout = '30s'")
        row = conn.execute(_PRIVILEGED).fetchone()
        if row is None or row[0]:
            raise ReaderError(
                "Refusing to run: the history login can write or is a superuser. "
                "Point HYPERGOLIC_HISTORY_DATABASE_URL at a SELECT-only role."
            )
        yield partial(_read, conn)


def _read(
    conn: psycopg.Connection, query: LiteralString | sql.Composed,
    params: dict[str, Any] | None = None,
) -> dict[str, Any]:
    cur = conn.cursor()
    cur.execute(query, params, prepare=True)
    if cur.description is None:
        return {"rowcount": cur.rowcount}
    columns = [c.name for c in cur.description]
    fetched = cur.fetchmany(ROW_CAP + 1)
    rows = [
        {col: jsonable(val) for col, val in zip(columns, r, strict=True)}
        for r in fetched[:ROW_CAP]
    ]
    payload: dict[str, Any] = {"columns": columns, "rows": rows}
    if "_total" in columns:
        payload["columns"] = [c for c in columns if c != "_total"]
        payload["total"] = rows[0]["_total"] if rows else 0
        for r in rows:
            del r["_total"]
    elif len(fetched) > ROW_CAP:
        payload["capped"] = ROW_CAP
    return payload


def jsonable(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.isoformat(timespec="seconds")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, bytes):
        try:
            return value.decode("utf-8")
        except UnicodeDecodeError:
            return value.hex()
    return value
