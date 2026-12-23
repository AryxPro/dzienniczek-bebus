from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, Field, field_serializer, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import get_current_user, require_csrf
from app.config import Settings, get_settings
from app.db.session import get_db
from app.models.meal import Ingredient, Meal
from app.models.user import User
from app.models.user_session import UserSession

router = APIRouter(prefix="/meals", tags=["meals"])

ZERO = Decimal("0")
HUNDRED = Decimal("100")


class MealKind(StrEnum):
    BREAKFAST = "sniadanie"
    SECOND_BREAKFAST = "drugie_sniadanie"
    LUNCH = "obiad"
    AFTERNOON_SNACK = "podwieczorek"
    DINNER = "kolacja"
    SNACK = "przekaska"


class IngredientInput(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    grams: Decimal = Field(gt=ZERO, max_digits=16, decimal_places=8)
    calories_per_100g: Decimal = Field(ge=ZERO, max_digits=16, decimal_places=8)
    protein_per_100g: Decimal = Field(ge=ZERO, max_digits=16, decimal_places=8)
    fat_per_100g: Decimal = Field(ge=ZERO, max_digits=16, decimal_places=8)
    carbohydrates_per_100g: Decimal = Field(
        ge=ZERO, max_digits=16, decimal_places=8
    )

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Nazwa składnika nie może być pusta.")
        return cleaned


class MealInput(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    kind: MealKind
    meal_date: date
    ingredients: list[IngredientInput] = Field(min_length=1, max_length=100)

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Nazwa posiłku nie może być pusta.")
        return cleaned


class NutritionTotals(BaseModel):
    calories: Decimal
    protein: Decimal
    fat: Decimal
    carbohydrates: Decimal

    @field_serializer("calories", "protein", "fat", "carbohydrates")
    def serialize_decimal(self, value: Decimal) -> str:
        return str(value)


class IngredientResponse(IngredientInput):
    id: int
    calories: Decimal
    protein: Decimal
    fat: Decimal
    carbohydrates: Decimal

    @field_serializer(
        "grams",
        "calories_per_100g",
        "protein_per_100g",
        "fat_per_100g",
        "carbohydrates_per_100g",
        "calories",
        "protein",
        "fat",
        "carbohydrates",
    )
    def serialize_decimal(self, value: Decimal) -> str:
        return str(value)


class MealResponse(BaseModel):
    id: int
    name: str
    kind: MealKind
    meal_date: date
    created_at: datetime
    ingredients: list[IngredientResponse]
    totals: NutritionTotals


class DayResponse(BaseModel):
    date: date
    meals: list[MealResponse]
    totals: NutritionTotals


def _ingredient_totals(ingredient: Ingredient) -> NutritionTotals:
    multiplier = ingredient.grams / HUNDRED
    return NutritionTotals(
        calories=ingredient.calories_per_100g * multiplier,
        protein=ingredient.protein_per_100g * multiplier,
        fat=ingredient.fat_per_100g * multiplier,
        carbohydrates=ingredient.carbohydrates_per_100g * multiplier,
    )


def _meal_response(meal: Meal) -> MealResponse:
    ingredient_responses: list[IngredientResponse] = []
    totals = {
        "calories": ZERO,
        "protein": ZERO,
        "fat": ZERO,
        "carbohydrates": ZERO,
    }
    for ingredient in meal.ingredients:
        values = _ingredient_totals(ingredient)
        for key in totals:
            totals[key] += getattr(values, key)
        ingredient_responses.append(
            IngredientResponse(
                id=ingredient.id,
                name=ingredient.name,
                grams=ingredient.grams,
                calories_per_100g=ingredient.calories_per_100g,
                protein_per_100g=ingredient.protein_per_100g,
                fat_per_100g=ingredient.fat_per_100g,
                carbohydrates_per_100g=ingredient.carbohydrates_per_100g,
                calories=values.calories,
                protein=values.protein,
                fat=values.fat,
                carbohydrates=values.carbohydrates,
            )
        )
    return MealResponse(
        id=meal.id,
        name=meal.name,
        kind=MealKind(meal.kind),
        meal_date=meal.meal_date,
        created_at=meal.created_at,
        ingredients=ingredient_responses,
        totals=NutritionTotals(**totals),
    )


def _today(settings: Settings) -> date:
    try:
        return datetime.now(ZoneInfo(settings.tz)).date()
    except (ValueError, ZoneInfoNotFoundError) as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Nieprawidłowa strefa czasowa aplikacji.",
        ) from exc


def _get_owned_meal(db: Session, meal_id: int, user_id: int) -> Meal:
    meal = db.scalar(
        select(Meal)
        .where(Meal.id == meal_id, Meal.user_id == user_id)
        .options(selectinload(Meal.ingredients))
    )
    if meal is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Nie znaleziono posiłku.")
    return meal


def _make_meal(payload: MealInput, user_id: int) -> Meal:
    return Meal(
        user_id=user_id,
        meal_date=payload.meal_date,
        name=payload.name.strip(),
        kind=payload.kind.value,
        ingredients=[
            Ingredient(
                name=item.name.strip(),
                grams=item.grams,
                calories_per_100g=item.calories_per_100g,
                protein_per_100g=item.protein_per_100g,
                fat_per_100g=item.fat_per_100g,
                carbohydrates_per_100g=item.carbohydrates_per_100g,
            )
            for item in payload.ingredients
        ],
    )


@router.get("", response_model=DayResponse)
def list_meals(
    meal_date: date | None = Query(default=None, alias="date"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> DayResponse:
    selected_date = meal_date or _today(settings)
    meals = db.scalars(
        select(Meal)
        .where(Meal.user_id == current_user.id, Meal.meal_date == selected_date)
        .options(selectinload(Meal.ingredients))
        .order_by(Meal.created_at, Meal.id)
    ).all()
    meal_responses = [_meal_response(meal) for meal in meals]
    totals = {
        key: sum((getattr(meal.totals, key) for meal in meal_responses), ZERO)
        for key in ("calories", "protein", "fat", "carbohydrates")
    }
    return DayResponse(
        date=selected_date, meals=meal_responses, totals=NutritionTotals(**totals)
    )


@router.get("/{meal_id}", response_model=MealResponse)
def get_meal(
    meal_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MealResponse:
    return _meal_response(_get_owned_meal(db, meal_id, current_user.id))


@router.post("", response_model=MealResponse, status_code=status.HTTP_201_CREATED)
def create_meal(
    payload: MealInput,
    _session_row: UserSession = Depends(require_csrf),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MealResponse:
    meal = _make_meal(payload, current_user.id)
    db.add(meal)
    db.commit()
    db.refresh(meal)
    return _meal_response(_get_owned_meal(db, meal.id, current_user.id))


@router.put("/{meal_id}", response_model=MealResponse)
def update_meal(
    meal_id: int,
    payload: MealInput,
    _session_row: UserSession = Depends(require_csrf),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MealResponse:
    meal = _get_owned_meal(db, meal_id, current_user.id)
    meal.meal_date = payload.meal_date
    meal.name = payload.name.strip()
    meal.kind = payload.kind.value
    meal.ingredients = [
        Ingredient(
            name=item.name.strip(),
            grams=item.grams,
            calories_per_100g=item.calories_per_100g,
            protein_per_100g=item.protein_per_100g,
            fat_per_100g=item.fat_per_100g,
            carbohydrates_per_100g=item.carbohydrates_per_100g,
        )
        for item in payload.ingredients
    ]
    db.commit()
    return _meal_response(_get_owned_meal(db, meal.id, current_user.id))


@router.delete("/{meal_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_meal(
    meal_id: int,
    _session_row: UserSession = Depends(require_csrf),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    meal = _get_owned_meal(db, meal_id, current_user.id)
    db.delete(meal)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
