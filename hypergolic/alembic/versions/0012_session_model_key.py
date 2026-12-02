"""sessions.model_tier -> sessions.model: sessions store a configured model key

Revision ID: 0012
Revises: 0011

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0012"
down_revision: str | Sequence[str] | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TIER_TO_MODEL = {"Low": "haiku", "Medium": "sonnet", "High": "opus", "Extra High": "fable"}


def _remap(column: str, mapping: dict[str, str]) -> None:
    for old, new in mapping.items():
        op.execute(
            sa.text(f"UPDATE sessions SET {column} = :new WHERE {column} = :old").bindparams(old=old, new=new)
        )


def upgrade() -> None:
    op.alter_column("sessions", "model_tier", new_column_name="model")
    _remap("model", _TIER_TO_MODEL)


def downgrade() -> None:
    _remap("model", {v: k for k, v in _TIER_TO_MODEL.items()})
    op.alter_column("sessions", "model", new_column_name="model_tier")
