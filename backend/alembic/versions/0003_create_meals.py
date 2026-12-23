"""create meals and ingredients

Revision ID: 0003_create_meals
Revises: 0002_create_user_sessions
Create Date: 2026-12-23

"""
from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

revision: str = "0003_create_meals"
down_revision: str | Sequence[str] | None = "0002_create_user_sessions"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "meals",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("meal_date", sa.Date(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name="fk_meals_user_id_users", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_meals"),
    )
    op.create_index(
        "ix_meals_user_id_meal_date", "meals", ["user_id", "meal_date"], unique=False
    )
    op.create_table(
        "meal_ingredients",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("meal_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("grams", sa.String(length=64), nullable=False),
        sa.Column("calories_per_100g", sa.String(length=64), nullable=False),
        sa.Column("protein_per_100g", sa.String(length=64), nullable=False),
        sa.Column("fat_per_100g", sa.String(length=64), nullable=False),
        sa.Column("carbohydrates_per_100g", sa.String(length=64), nullable=False),
        sa.ForeignKeyConstraint(
            ["meal_id"],
            ["meals.id"],
            name="fk_meal_ingredients_meal_id_meals",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_meal_ingredients"),
    )
    op.create_index(
        "ix_meal_ingredients_meal_id",
        "meal_ingredients",
        ["meal_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_meal_ingredients_meal_id", table_name="meal_ingredients")
    op.drop_table("meal_ingredients")
    op.drop_index("ix_meals_user_id_meal_date", table_name="meals")
    op.drop_table("meals")
