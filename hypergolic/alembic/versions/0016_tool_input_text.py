"""messages: index tool input values, not their JSON encoding

Revision ID: 0016
Revises: 0015

"""

import importlib.util
from collections.abc import Sequence
from pathlib import Path

import sqlalchemy as sa
import sqlalchemy.exc
from alembic import op
from sqlalchemy.dialects.postgresql import TSVECTOR

revision: str = "0016"
down_revision: str | Sequence[str] | None = "0015"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FUNCTIONS = r"""
create or replace function history_blocks_v2(content json)
returns table(kind text, body text, tool_use_id text)
language plpgsql immutable parallel safe set search_path from current as $$
declare
  kinds text[];
  bodies text[];
  ids text[];
  cleaned text;
begin
  if json_typeof(content) is distinct from 'array' then
    return;
  end if;
  begin
    select array_agg(b.block->>'type' order by b.n),
      array_agg(case b.block->>'type'
        when 'text' then b.block->>'text'
        when 'thinking' then b.block->>'thinking'
        when 'tool_use' then concat_ws(E'\n', b.block->>'name', case json_typeof(b.block->'input')
          when 'object' then (select string_agg(case json_typeof(e.v) when 'string' then e.v #>> '{}'
              else e.v::text end, E'\n' order by e.k)
            from json_each(b.block->'input') with ordinality e(key, v, k))
          else b.block->'input' #>> '{}' end)
        when 'tool_result' then case json_typeof(b.block->'content')
          when 'array' then (select string_agg(c.part->>'text', E'\n' order by c.k)
            from json_array_elements(b.block->'content') with ordinality c(part, k))
          else b.block->>'content' end
        else b.block::text end order by b.n),
      array_agg(coalesce(b.block->>'tool_use_id', b.block->>'id') order by b.n)
    into kinds, bodies, ids
    from json_array_elements(content) with ordinality b(block, n)
    where b.block->>'type' is distinct from 'image';
  exception when others then
    cleaned := regexp_replace(content::text, '(?<!\\)((?:\\\\)*)\\u0000', '\1', 'g');
    if cleaned = content::text then
      return;
    end if;
    begin
      return query select * from history_blocks_v2(cleaned::json);
    exception when others then
      null;
    end;
    return;
  end;
  return query select * from unnest(kinds, bodies, ids);
end
$$;

create or replace function history_text_v2(content json) returns text
language sql immutable parallel safe set search_path from current as $$
  select string_agg(b.body, E'\n' order by b.n)
  from history_blocks_v2(content) with ordinality b(kind, body, tool_use_id, n)
$$;

create or replace function history_tsv_v2(content json) returns tsvector
language sql immutable parallel safe set search_path from current as $$
  select setweight(to_tsvector('english', left(coalesce(string_agg(b.body, E'\n') filter (where b.kind = 'text'), ''), 40000)), 'A')
    || setweight(to_tsvector('english', left(coalesce(string_agg(b.body, E'\n') filter (where b.kind = 'tool_use'), ''), 20000)), 'B')
    || setweight(to_tsvector('english', left(coalesce(string_agg(b.body, E'\n') filter (where b.kind = 'thinking'), ''), 20000)), 'C')
    || setweight(to_tsvector('english', left(coalesce(string_agg(b.body, E'\n') filter (where b.kind not in ('text', 'tool_use', 'thinking')), ''), 20000)), 'D')
  from history_blocks_v2(content) b
$$;
"""


def _rebuild(version: str) -> None:
    op.execute("drop index if exists ix_messages_history_text")
    op.drop_index("ix_messages_search_tsv", table_name="messages")
    op.drop_column("messages", "search_tsv")
    op.execute("set local maintenance_work_mem = '512MB'")
    op.add_column(
        "messages",
        sa.Column(
            "search_tsv", TSVECTOR(), sa.Computed(f"history_tsv_{version}(content)", persisted=True)
        ),
    )
    op.create_index("ix_messages_search_tsv", "messages", ["search_tsv"], postgresql_using="gin")
    bind = op.get_bind()
    try:
        with bind.begin_nested():
            bind.exec_driver_sql("create extension if not exists pg_trgm")
            bind.exec_driver_sql(
                "create index ix_messages_history_text on messages "
                f"using gin (history_text_{version}(content) gin_trgm_ops)"
            )
    except sqlalchemy.exc.DBAPIError:
        pass


def _drop_functions(version: str) -> None:
    op.execute(
        f"drop function if exists history_tsv_{version}(json); "
        f"drop function if exists history_text_{version}(json); "
        f"drop function if exists history_blocks_{version}(json)"
    )


def upgrade() -> None:
    op.execute(FUNCTIONS)
    _rebuild("v2")
    _drop_functions("v1")


def downgrade() -> None:
    path = Path(__file__).with_name("0015_message_search.py")
    spec = importlib.util.spec_from_file_location("message_search_0015", path)
    assert spec and spec.loader
    previous = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(previous)
    op.execute(previous.FUNCTIONS)
    _rebuild("v1")
    _drop_functions("v2")
