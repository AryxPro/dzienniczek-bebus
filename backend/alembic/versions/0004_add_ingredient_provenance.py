"""add ingredient recognition provenance

Revision ID: 0004_add_ingredient_provenance
Revises: 0003_create_meals
Create Date: 2026-12-23

"""
from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

revision: str = "0004_add_ingredient_provenance"
down_revision: str | Sequence[str] | None = "0003_create_meals"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "meal_ingredients",
        sa.Column(
            "mass_source",
            sa.String(length=32),
            server_default=sa.text("'user'"),
            nullable=False,
        ),
    )
    op.add_column(
        "meal_ingredients",
        sa.Column(
            "nutrition_source",
            sa.String(length=32),
            server_default=sa.text("'user'"),
            nullable=False,
        ),
    )
    op.add_column(
        "meal_ingredients",
        sa.Column(
            "mass_confidence_percent",
            sa.Integer(),
            server_default=sa.text("100"),
            nullable=False,
        ),
    )
    op.add_column(
        "meal_ingredients",
        sa.Column(
            "nutrition_confidence_percent",
            sa.Integer(),
            server_default=sa.text("100"),
            nullable=False,
        ),
    )
    op.add_column(
        "meal_ingredients",
        sa.Column(
            "mass_uncertain",
            sa.Boolean(),
            server_default=sa.text("0"),
            nullable=False,
        ),
    )
    op.add_column(
        "meal_ingredients",
        sa.Column(
            "nutrition_uncertain",
            sa.Boolean(),
            server_default=sa.text("0"),
            nullable=False,
        ),
    )
    op.add_column(
        "meal_ingredients",
        sa.Column("mass_uncertainty_note", sa.String(length=500), nullable=True),
    )
    op.add_column(
        "meal_ingredients",
        sa.Column("nutrition_uncertainty_note", sa.String(length=500), nullable=True),
    )
    op.add_column(
        "meal_ingredients",
        sa.Column("label_basis", sa.String(length=32), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("meal_ingredients", "label_basis")
    op.drop_column("meal_ingredients", "nutrition_uncertainty_note")
    op.drop_column("meal_ingredients", "mass_uncertainty_note")
    op.drop_column("meal_ingredients", "nutrition_uncertain")
    op.drop_column("meal_ingredients", "mass_uncertain")
    op.drop_column("meal_ingredients", "nutrition_confidence_percent")
    op.drop_column("meal_ingredients", "mass_confidence_percent")
    op.drop_column("meal_ingredients", "nutrition_source")
    op.drop_column("meal_ingredients", "mass_source")
