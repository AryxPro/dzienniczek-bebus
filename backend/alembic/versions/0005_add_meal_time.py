"""add meal time

Revision ID: 0005_add_meal_time
Revises: 0004_add_ingredient_provenance
Create Date: 2026-12-23

"""
from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

revision: str = "0005_add_meal_time"
down_revision: str | Sequence[str] | None = "0004_add_ingredient_provenance"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "meals",
        sa.Column(
            "meal_time",
            sa.String(length=5),
            nullable=False,
            server_default=sa.text("'12:00'"),
        ),
    )


def downgrade() -> None:
    op.drop_column("meals", "meal_time")
