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
TEN = Decimal("10")


class MealKind(StrEnum):
    BREAKFAST = "sniadanie"
    SECOND_BREAKFAST = "drugie_sniadanie"
    LUNCH = "obiad"
    AFTERNOON_SNACK = "podwieczorek"
    DINNER = "kolacja"
    SNACK = "przekaska"


class MassSource(StrEnum):
    USER = "user"
    USER_PORTION_SPLIT = "user_portion_split"
    AI_ESTIMATE = "ai_estimate"


class NutritionSource(StrEnum):
    USER = "user"
    LABEL = "label"
    PRODUCT_DATA = "product_data"
    AI_ESTIMATE = "ai_estimate"


class IngredientInput(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    grams: Decimal = Field(gt=ZERO, max_digits=40, decimal_places=28)
    calories_per_100g: Decimal = Field(ge=ZERO, max_digits=40, decimal_places=28)
    protein_per_100g: Decimal = Field(ge=ZERO, max_digits=40, decimal_places=28)
    fat_per_100g: Decimal = Field(ge=ZERO, max_digits=40, decimal_places=28)
    carbohydrates_per_100g: Decimal = Field(
        ge=ZERO, max_digits=40, decimal_places=28
    )
    mass_source: MassSource = MassSource.USER
    nutrition_source: NutritionSource = NutritionSource.USER
    mass_confidence_percent: int = Field(default=100, ge=0, le=100)
    nutrition_confidence_percent: int = Field(default=100, ge=0, le=100)
    mass_uncertain: bool = False
    nutrition_uncertain: bool = False
    mass_uncertainty_note: str | None = Field(default=None, max_length=500)
    nutrition_uncertainty_note: str | None = Field(default=None, max_length=500)
    label_basis: str | None = Field(default=None, max_length=32)

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Nazwa składnika nie może być pusta.")
        return cleaned


class MealInput(BaseModel):
    name: str = Field(default="Posiłek", min_length=1, max_length=120)
    kind: MealKind
    meal_date: date
    meal_time: str = Field(default="12:00", pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")
    ingredients: list[IngredientInput] = Field(min_length=1, max_length=100)
    consumed_fraction: Decimal | None = Field(default=None, ge=ZERO, le=Decimal("1"))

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
    ww: Decimal
    wbt: Decimal

    @field_serializer("calories", "protein", "fat", "carbohydrates", "ww", "wbt")
    def serialize_decimal(self, value: Decimal) -> str:
        return str(value)


class IngredientResponse(IngredientInput):
    id: int
    calories: Decimal
    protein: Decimal
    fat: Decimal
    carbohydrates: Decimal
    ww: Decimal
    wbt: Decimal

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
        "ww",
        "wbt",
    )
    def serialize_decimal(self, value: Decimal) -> str:
        return str(value)


class MealResponse(BaseModel):
    id: int
    name: str
    kind: MealKind
    meal_date: date
    meal_time: str
    created_at: datetime
    ingredients: list[IngredientResponse]
    totals: NutritionTotals


class DayResponse(BaseModel):
    date: date
    meals: list[MealResponse]
    totals: NutritionTotals


class MonthEntriesResponse(BaseModel):
    month: str
    dates: list[date]


class CalculationIngredientInput(BaseModel):
    grams: Decimal = Field(gt=ZERO, max_digits=40, decimal_places=28)
    calories_per_100g: Decimal = Field(ge=ZERO, max_digits=40, decimal_places=28)
    protein_per_100g: Decimal = Field(ge=ZERO, max_digits=40, decimal_places=28)
    fat_per_100g: Decimal = Field(ge=ZERO, max_digits=40, decimal_places=28)
    carbohydrates_per_100g: Decimal = Field(
        ge=ZERO, max_digits=40, decimal_places=28
    )


class CalculationRequest(BaseModel):
    ingredients: list[CalculationIngredientInput] = Field(min_length=1, max_length=100)


class CalculationResponse(BaseModel):
    ingredients: list[NutritionTotals]
    totals: NutritionTotals


def calculate_nutrition(
    grams: Decimal,
    calories_per_100g: Decimal,
    protein_per_100g: Decimal,
    fat_per_100g: Decimal,
    carbohydrates_per_100g: Decimal,
) -> NutritionTotals:
    multiplier = grams / HUNDRED
    calories = calories_per_100g * multiplier
    protein = protein_per_100g * multiplier
    fat = fat_per_100g * multiplier
    carbohydrates = carbohydrates_per_100g * multiplier
    return NutritionTotals(
        calories=calories,
        protein=protein,
        fat=fat,
        carbohydrates=carbohydrates,
        ww=carbohydrates / TEN,
        wbt=(protein * Decimal("4") + fat * Decimal("9")) / HUNDRED,
    )


def _ingredient_totals(ingredient: Ingredient) -> NutritionTotals:
    return calculate_nutrition(
        ingredient.grams,
        ingredient.calories_per_100g,
        ingredient.protein_per_100g,
        ingredient.fat_per_100g,
        ingredient.carbohydrates_per_100g,
    )


def _meal_response(meal: Meal) -> MealResponse:
    ingredient_responses: list[IngredientResponse] = []
    totals = {
        "calories": ZERO,
        "protein": ZERO,
        "fat": ZERO,
        "carbohydrates": ZERO,
        "ww": ZERO,
        "wbt": ZERO,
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
                mass_source=ingredient.mass_source,
                nutrition_source=ingredient.nutrition_source,
                mass_confidence_percent=ingredient.mass_confidence_percent,
                nutrition_confidence_percent=ingredient.nutrition_confidence_percent,
                mass_uncertain=ingredient.mass_uncertain,
                nutrition_uncertain=ingredient.nutrition_uncertain,
                mass_uncertainty_note=ingredient.mass_uncertainty_note,
                nutrition_uncertainty_note=ingredient.nutrition_uncertainty_note,
                label_basis=ingredient.label_basis,
                calories=values.calories,
                protein=values.protein,
                fat=values.fat,
                carbohydrates=values.carbohydrates,
                ww=values.ww,
                wbt=values.wbt,
            )
        )
    return MealResponse(
        id=meal.id,
        name=meal.name,
        kind=MealKind(meal.kind),
        meal_date=meal.meal_date,
        meal_time=meal.meal_time,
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
        meal_time=payload.meal_time,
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
                mass_source=item.mass_source.value,
                nutrition_source=item.nutrition_source.value,
                mass_confidence_percent=item.mass_confidence_percent,
                nutrition_confidence_percent=item.nutrition_confidence_percent,
                mass_uncertain=item.mass_uncertain,
                nutrition_uncertain=item.nutrition_uncertain,
                mass_uncertainty_note=item.mass_uncertainty_note,
                nutrition_uncertainty_note=item.nutrition_uncertainty_note,
                label_basis=item.label_basis,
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
        for key in ("calories", "protein", "fat", "carbohydrates", "ww", "wbt")
    }
    return DayResponse(
        date=selected_date, meals=meal_responses, totals=NutritionTotals(**totals)
    )


@router.get("/dates", response_model=MonthEntriesResponse)
def list_entry_dates(
    month: str = Query(pattern=r"^\d{4}-\d{2}$"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MonthEntriesResponse:
    year, month_number = (int(part) for part in month.split("-"))
    if month_number < 1 or month_number > 12:
        raise HTTPException(status_code=422, detail="Nieprawidłowy miesiąc.")
    first = date(year, month_number, 1)
    if month_number == 12:
        next_month = date(year + 1, 1, 1)
    else:
        next_month = date(year, month_number + 1, 1)
    rows = db.scalars(
        select(Meal.meal_date)
        .where(
            Meal.user_id == current_user.id,
            Meal.meal_date >= first,
            Meal.meal_date < next_month,
        )
        .distinct()
        .order_by(Meal.meal_date)
    ).all()
    return MonthEntriesResponse(month=month, dates=list(rows))


@router.post("/calculate", response_model=CalculationResponse)
def calculate_draft(
    payload: CalculationRequest,
    _current_user: User = Depends(get_current_user),
) -> CalculationResponse:
    ingredient_totals = [
        calculate_nutrition(
            ingredient.grams,
            ingredient.calories_per_100g,
            ingredient.protein_per_100g,
            ingredient.fat_per_100g,
            ingredient.carbohydrates_per_100g,
        )
        for ingredient in payload.ingredients
    ]
    totals = {
        key: sum((getattr(item, key) for item in ingredient_totals), ZERO)
        for key in ("calories", "protein", "fat", "carbohydrates", "ww", "wbt")
    }
    return CalculationResponse(
        ingredients=ingredient_totals, totals=NutritionTotals(**totals)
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
    meal.meal_time = payload.meal_time
    meal.name = payload.name.strip()
    meal.kind = payload.kind.value
    fraction = payload.consumed_fraction
    meal.ingredients = [
        Ingredient(
            name=item.name.strip(),
            grams=item.grams * fraction if fraction is not None else item.grams,
            calories_per_100g=item.calories_per_100g,
            protein_per_100g=item.protein_per_100g,
            fat_per_100g=item.fat_per_100g,
            carbohydrates_per_100g=item.carbohydrates_per_100g,
            mass_source="user" if fraction is not None else item.mass_source.value,
            nutrition_source=item.nutrition_source.value,
            mass_confidence_percent=(
                100 if fraction is None or fraction == Decimal("1")
                else min(item.mass_confidence_percent, 60)
            ),
            nutrition_confidence_percent=item.nutrition_confidence_percent,
            mass_uncertain=(
                item.mass_uncertain
                if fraction is None or fraction == Decimal("1")
                else True
            ),
            nutrition_uncertain=item.nutrition_uncertain,
            mass_uncertainty_note=(
                item.mass_uncertainty_note
                if fraction is None or fraction == Decimal("1")
                else f"Użytkownik potwierdził zjedzenie {fraction * HUNDRED}% zapisanej porcji."
            ),
            nutrition_uncertainty_note=item.nutrition_uncertainty_note,
            label_basis=item.label_basis,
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
