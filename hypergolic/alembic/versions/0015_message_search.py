"""messages: full-text and trigram search over extracted text

Revision ID: 0015
Revises: 0014

"""

from collections.abc import Sequence

import sqlalchemy as sa
import sqlalchemy.exc
from alembic import op
from sqlalchemy.dialects.postgresql import TSVECTOR

revision: str = "0015"
down_revision: str | Sequence[str] | None = "0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FUNCTIONS = r"""
create or replace function history_blocks_v1(content json)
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
        when 'tool_use' then coalesce(b.block->>'name', '') || ' ' || coalesce((b.block->'input')::text, '')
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
      return query select * from history_blocks_v1(cleaned::json);
    exception when others then
      null;
    end;
    return;
  end;
  return query select * from unnest(kinds, bodies, ids);
end
$$;

create or replace function history_text_v1(content json) returns text
language sql immutable parallel safe set search_path from current as $$
  select string_agg(b.body, E'\n' order by b.n)
  from history_blocks_v1(content) with ordinality b(kind, body, tool_use_id, n)
$$;

create or replace function history_tsv_v1(content json) returns tsvector
language sql immutable parallel safe set search_path from current as $$
  select setweight(to_tsvector('english', left(coalesce(string_agg(b.body, E'\n') filter (where b.kind = 'text'), ''), 40000)), 'A')
    || setweight(to_tsvector('english', left(coalesce(string_agg(b.body, E'\n') filter (where b.kind = 'tool_use'), ''), 20000)), 'B')
    || setweight(to_tsvector('english', left(coalesce(string_agg(b.body, E'\n') filter (where b.kind = 'thinking'), ''), 20000)), 'C')
    || setweight(to_tsvector('english', left(coalesce(string_agg(b.body, E'\n') filter (where b.kind not in ('text', 'tool_use', 'thinking')), ''), 20000)), 'D')
  from history_blocks_v1(content) b
$$;
"""


def upgrade() -> None:
    op.execute(FUNCTIONS)
    op.execute("set local maintenance_work_mem = '512MB'")
    op.add_column(
        "messages",
        sa.Column("search_tsv", TSVECTOR(), sa.Computed("history_tsv_v1(content)", persisted=True)),
    )
    op.create_index("ix_messages_search_tsv", "messages", ["search_tsv"], postgresql_using="gin")
    bind = op.get_bind()
    try:
        with bind.begin_nested():
            bind.exec_driver_sql("create extension if not exists pg_trgm")
            bind.exec_driver_sql(
                "create index ix_messages_history_text on messages "
                "using gin (history_text_v1(content) gin_trgm_ops)"
            )
    except sqlalchemy.exc.DBAPIError:
        pass


def downgrade() -> None:
    op.execute("drop index if exists ix_messages_history_text")
    op.drop_index("ix_messages_search_tsv", table_name="messages")
    op.drop_column("messages", "search_tsv")
    op.execute(
        "drop function if exists history_tsv_v1(json); "
        "drop function if exists history_text_v1(json); "
        "drop function if exists history_blocks_v1(json)"
    )
