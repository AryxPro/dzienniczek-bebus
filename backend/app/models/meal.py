from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.types import DecimalString


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Meal(Base):
    __tablename__ = "meals"
    __table_args__ = (Index("ix_meals_user_id_meal_date", "user_id", "meal_date"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    meal_date: Mapped[date] = mapped_column(Date, nullable=False)
    meal_time: Mapped[str] = mapped_column(
        String(5), nullable=False, default="12:00", server_default=text("'12:00'")
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utcnow,
        server_default=text("CURRENT_TIMESTAMP"),
    )
    ingredients: Mapped[list["Ingredient"]] = relationship(
        back_populates="meal",
        cascade="all, delete-orphan",
        order_by="Ingredient.id",
        passive_deletes=True,
    )


class Ingredient(Base):
    __tablename__ = "meal_ingredients"
    __table_args__ = (Index("ix_meal_ingredients_meal_id", "meal_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    meal_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("meals.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    grams: Mapped[Decimal] = mapped_column(DecimalString(), nullable=False)
    calories_per_100g: Mapped[Decimal] = mapped_column(DecimalString(), nullable=False)
    protein_per_100g: Mapped[Decimal] = mapped_column(DecimalString(), nullable=False)
    fat_per_100g: Mapped[Decimal] = mapped_column(DecimalString(), nullable=False)
    carbohydrates_per_100g: Mapped[Decimal] = mapped_column(
        DecimalString(), nullable=False
    )
    mass_source: Mapped[str] = mapped_column(
        String(32), nullable=False, default="user", server_default=text("'user'")
    )
    nutrition_source: Mapped[str] = mapped_column(
        String(32), nullable=False, default="user", server_default=text("'user'")
    )
    mass_confidence_percent: Mapped[int] = mapped_column(
        Integer, nullable=False, default=100, server_default=text("100")
    )
    nutrition_confidence_percent: Mapped[int] = mapped_column(
        Integer, nullable=False, default=100, server_default=text("100")
    )
    mass_uncertain: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("0")
    )
    nutrition_uncertain: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("0")
    )
    mass_uncertainty_note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    nutrition_uncertainty_note: Mapped[str | None] = mapped_column(
        String(500), nullable=True
    )
    label_basis: Mapped[str | None] = mapped_column(String(32), nullable=True)
    meal: Mapped[Meal] = relationship(back_populates="ingredients")
