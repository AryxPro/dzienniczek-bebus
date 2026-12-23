from datetime import date, datetime, time
from decimal import Decimal
import re
from typing import Literal
import unicodedata
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from pydantic import BaseModel, Field, field_serializer
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import get_current_user, require_csrf
from app.api.meals import (
    MassSource,
    NutritionSource,
    NutritionTotals,
    calculate_nutrition,
)
from app.config import Settings, get_settings
from app.models.user import User
from app.models.user_session import UserSession
from app.models.meal import Meal
from app.db.session import get_db
from app.services.groq_recognition import (
    AIIngredient,
    AIProposal,
    GroqRecognitionError,
    GroqRecognitionTimeout,
    GroqRecognitionUnavailable,
    compare_meal_consumption,
    recognize_with_groq,
)
from app.services.image_processing import ImageProcessingError, sanitize_image
from app.services.nutrition_catalog import lookup_nutrition_record

router = APIRouter(prefix="/meals", tags=["meal-recognition"])

MAX_DESCRIPTION_LENGTH = 1500
MAX_IMAGE_COUNT = 3
MAX_TOTAL_IMAGE_BYTES = 12 * 1024 * 1024
USER_WEIGHT_MAX_DIGITS = 40
USER_WEIGHT_MAX_DECIMAL_PLACES = 28
EXPLICIT_MASS_PATTERN = re.compile(
    r"(?P<amount>\d+(?:[.,]\d+)?)\s*(?P<unit>kg|g|gram(?:a|y|ów)?)\b"
    r"(?:\s*(?P<product>[^0-9,;.!?\n]{1,100}))?",
    re.IGNORECASE,
)
SENSITIVE_TEXT_PATTERN = re.compile(
    r"(?iu)\b(?:cukrzyc\w*|diabet\w*|diabetes\w*|insulin\w*|glikemi\w*|"
    r"(?:poziom|wynik|pomiar)\s+(?:glukozy|cukru)|"
    r"(?:glukoza|cukier)\s+we\s+krwi|blood\s+(?:glucose|sugar)|"
    r"dawk\w*\s+(?:lek\w*|medykament\w*)|diagnoz\w*|diagnos\w*|hba1c|"
    r"hemoglobina\s+glikowana|hipoglikemi\w*|hiperglikemi\w*)\b"
)
MASS_STOP_WORDS = {"i", "z", "ze", "oraz", "na", "do", "g", "kg", "gram"}


class LabelValues(BaseModel):
    basis: Literal["per_100g", "per_100ml", "per_serving", "unknown"]
    calories: Decimal | None
    protein: Decimal | None
    fat: Decimal | None
    carbohydrates: Decimal | None
    serving_grams: Decimal | None
    density_g_per_ml: Decimal | None

    @field_serializer(
        "calories",
        "protein",
        "fat",
        "carbohydrates",
        "serving_grams",
        "density_g_per_ml",
    )
    def serialize_decimal(self, value: Decimal | None) -> str | None:
        return str(value) if value is not None else None


class NutritionProvenance(BaseModel):
    source_type: str
    source_name: str
    market: str
    variant: str
    portion_grams: Decimal
    source_date: str | None
    reference_url: str | None
    verified: bool
    calories_min_per_100g: Decimal | None = None
    calories_max_per_100g: Decimal | None = None

    @field_serializer(
        "portion_grams",
        "calories_min_per_100g",
        "calories_max_per_100g",
    )
    def serialize_decimal(self, value: Decimal | None) -> str | None:
        return str(value) if value is not None else None


class RecognitionIngredient(BaseModel):
    name: str
    grams: Decimal | None
    calories_per_100g: Decimal | None
    protein_per_100g: Decimal | None
    fat_per_100g: Decimal | None
    carbohydrates_per_100g: Decimal | None
    mass_source: MassSource
    nutrition_source: NutritionSource
    mass_confidence_percent: int
    nutrition_confidence_percent: int
    mass_uncertain: bool
    nutrition_uncertain: bool
    mass_uncertainty_note: str | None
    nutrition_uncertainty_note: str | None
    label_basis: str | None
    raw_label_values: LabelValues | None
    totals: NutritionTotals | None
    provenance: NutritionProvenance | None = None

    @field_serializer(
        "grams",
        "calories_per_100g",
        "protein_per_100g",
        "fat_per_100g",
        "carbohydrates_per_100g",
    )
    def serialize_decimal(self, value: Decimal | None) -> str | None:
        return str(value) if value is not None else None


class RecognitionResponse(BaseModel):
    meal_name: str
    meal_date: date
    meal_time: str = Field(pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")
    meal_kind: Literal["sniadanie", "drugie_sniadanie", "obiad", "podwieczorek", "kolacja", "przekaska"]
    ingredients: list[RecognitionIngredient]
    label_warning: str | None
    portion_weight_warning: str | None


class ConsumptionComparisonResponse(BaseModel):
    consumed_fraction: Decimal
    confidence_percent: int
    uncertainty_note: str | None

    @field_serializer("consumed_fraction")
    def serialize_consumed_fraction(self, value: Decimal) -> str:
        return str(value)


MEAL_KINDS = (
    "sniadanie",
    "drugie_sniadanie",
    "obiad",
    "podwieczorek",
    "kolacja",
    "przekaska",
)


def _kind_from_time(meal_time: str) -> str:
    hour = int(meal_time[:2])
    if hour < 11:
        return "sniadanie"
    if hour < 14:
        return "obiad"
    if hour < 17:
        return "podwieczorek"
    if hour < 20:
        return "kolacja"
    return "kolacja"


def _parse_meal_time(value: str | None, fallback: str) -> str:
    if value and re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", value):
        return value
    return fallback


def _parse_meal_date(value: str | None, fallback: date) -> date:
    if not value:
        return fallback
    try:
        return date.fromisoformat(value)
    except ValueError:
        return fallback


def _resolve_meal_datetime(
    *,
    now: datetime,
    ai_date: date | None,
    ai_time: str | None,
    photo_datetime: datetime | None,
    manual_date: str | None,
    manual_time: str | None,
) -> tuple[date, str]:
    zone = ZoneInfo("Europe/Warsaw")
    local_now = now.astimezone(zone)
    photo_local = None
    if photo_datetime is not None:
        photo_local = (
            photo_datetime.replace(tzinfo=zone)
            if photo_datetime.tzinfo is None
            else photo_datetime.astimezone(zone)
        )
        if photo_local > local_now:
            photo_local = None

    ai_candidate_date = ai_date or local_now.date()
    ai_candidate_time = ai_time or local_now.strftime("%H:%M")
    if datetime.combine(
        ai_candidate_date,
        time.fromisoformat(ai_candidate_time),
        tzinfo=zone,
    ) > local_now:
        ai_date = None
        ai_time = None

    if manual_date:
        try:
            resolved_date = date.fromisoformat(manual_date)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="Nieprawidłowa data posiłku.") from exc
    else:
        resolved_date = ai_date or (photo_local.date() if photo_local else local_now.date())

    if manual_time:
        if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", manual_time):
            raise HTTPException(status_code=422, detail="Nieprawidłowa godzina posiłku.")
        resolved_time = manual_time
    else:
        resolved_time = ai_time or (
            photo_local.strftime("%H:%M") if photo_local else local_now.strftime("%H:%M")
        )

    return resolved_date, resolved_time


def _normalized_words(value: str) -> set[str]:
    decomposed = unicodedata.normalize("NFKD", value.casefold())
    ascii_text = "".join(char for char in decomposed if not unicodedata.combining(char))
    return {
        word
        for word in re.findall(r"[a-z0-9]+", ascii_text)
        if word not in MASS_STOP_WORDS
    }


def _masses_from_description(
    description: str, items: list[AIIngredient]
) -> dict[int, Decimal]:
    matches = list(EXPLICIT_MASS_PATTERN.finditer(description))
    explicit_masses: dict[int, Decimal] = {}
    for match in matches:
        amount = Decimal(match.group("amount").replace(",", "."))
        if match.group("unit").casefold() == "kg":
            amount *= Decimal("1000")
        product_words = _normalized_words(match.group("product") or "")
        matching_indexes = [
            index
            for index, item in enumerate(items)
            if product_words & _normalized_words(item.name)
        ]
        if not matching_indexes and len(items) == 1 and len(matches) == 1:
            matching_indexes = [0]
        if len(matching_indexes) == 1:
            index = matching_indexes[0]
            explicit_masses[index] = explicit_masses.get(index, Decimal("0")) + amount
    return explicit_masses


def _label_values(item: AIIngredient) -> LabelValues:
    return LabelValues(
        basis=item.nutrition_basis,
        calories=item.calories,
        protein=item.protein,
        fat=item.fat,
        carbohydrates=item.carbohydrates,
        serving_grams=item.serving_grams,
        density_g_per_ml=item.density_g_per_ml,
    )


def _nutrition_per_100g(
    item: AIIngredient,
    *,
    has_label_images: bool,
    label_readable: bool | None,
) -> tuple[dict[str, Decimal | None], NutritionSource, str | None, str | None, int, bool]:
    values: dict[str, Decimal | None] = {
        "calories_per_100g": item.calories,
        "protein_per_100g": item.protein,
        "fat_per_100g": item.fat,
        "carbohydrates_per_100g": item.carbohydrates,
    }
    if not item.label_match:
        if item.nutrition_basis != "per_100g":
            values = {key: None for key in values}
            note = "Brakuje podstawy do bezpiecznego przeliczenia wartości na 100 g."
            return values, NutritionSource.AI_ESTIMATE, None, note, item.nutrition_confidence_percent, True
        return (
            values,
            NutritionSource.AI_ESTIMATE,
            None,
            item.nutrition_uncertainty_note,
            item.nutrition_confidence_percent,
            item.nutrition_uncertain,
        )

    raw_values = (item.calories, item.protein, item.fat, item.carbohydrates)
    if not has_label_images or label_readable is not True:
        note = "Nie udało się pewnie odczytać etykiety. Dodaj wyraźniejsze zdjęcie albo uzupełnij dane ręcznie."
        return (
            {key: None for key in values},
            NutritionSource.LABEL,
            item.nutrition_basis,
            note,
            min(item.nutrition_confidence_percent, 20),
            True,
        )
    if any(value is None for value in raw_values):
        note = "Na etykiecie nie udało się odczytać wszystkich wartości. Uzupełnij brakujące dane ręcznie."
        return (
            values,
            NutritionSource.LABEL,
            item.nutrition_basis,
            note,
            min(item.nutrition_confidence_percent, 50),
            True,
        )

    if item.nutrition_basis == "per_100g":
        return (
            values,
            NutritionSource.LABEL,
            item.nutrition_basis,
            item.nutrition_uncertainty_note,
            item.nutrition_confidence_percent,
            item.nutrition_uncertain,
        )
    if item.nutrition_basis == "per_100ml":
        if item.density_g_per_ml is None:
            note = "Etykieta podaje wartości na 100 ml. Brakuje gęstości do przeliczenia na 100 g."
            return (
                {key: None for key in values},
                NutritionSource.LABEL,
                item.nutrition_basis,
                note,
                min(item.nutrition_confidence_percent, 40),
                True,
            )
        return (
            {
                key: value / item.density_g_per_ml
                for key, value in values.items()
                if value is not None
            },
            NutritionSource.LABEL,
            item.nutrition_basis,
            "Wartości z etykiety na 100 ml przeliczono na 100 g według podanej gęstości.",
            min(item.nutrition_confidence_percent, 60),
            True,
        )
    if item.nutrition_basis == "per_serving":
        if item.serving_grams is None:
            note = "Etykieta podaje wartości na porcję bez jej masy. Uzupełnij wartości na 100 g ręcznie."
            return (
                {key: None for key in values},
                NutritionSource.LABEL,
                item.nutrition_basis,
                note,
                min(item.nutrition_confidence_percent, 40),
                True,
            )
        return (
            {
                key: value * Decimal("100") / item.serving_grams
                for key, value in values.items()
                if value is not None
            },
            NutritionSource.LABEL,
            item.nutrition_basis,
            f"Wartości z etykiety na porcję przeliczono na 100 g; masa porcji {item.serving_grams} g.",
            item.nutrition_confidence_percent,
            item.nutrition_uncertain,
        )
    note = "Nie udało się ustalić jednostki na etykiecie. Uzupełnij wartości na 100 g ręcznie."
    return (
        {key: None for key in values},
        NutritionSource.LABEL,
        item.nutrition_basis,
        note,
        min(item.nutrition_confidence_percent, 20),
        True,
    )


def _distribute_user_weight(
    items: list[AIIngredient], user_weight_g: Decimal
) -> tuple[list[Decimal | None], list[MassSource], list[int], list[bool], list[str | None], str | None]:
    if len(items) == 1:
        return (
            [user_weight_g],
            [MassSource.USER],
            [100],
            [False],
            [None],
            None,
        )

    estimated_weights = [item.grams for item in items]
    if any(weight is None for weight in estimated_weights):
        note = "Masa całej porcji jest podana, ale nie da się jej wiarygodnie rozdzielić. Uzupełnij masy składników."
        return (
            [None for _ in items],
            [MassSource.USER_PORTION_SPLIT for _ in items],
            [0 for _ in items],
            [True for _ in items],
            [note for _ in items],
            note,
        )
    known_weights = [weight for weight in estimated_weights if weight is not None]
    estimated_total = sum(known_weights, Decimal("0"))
    if estimated_total <= 0:
        note = "Masa całej porcji jest podana, ale nie da się jej wiarygodnie rozdzielić. Uzupełnij masy składników."
        return (
            [None for _ in items],
            [MassSource.USER_PORTION_SPLIT for _ in items],
            [0 for _ in items],
            [True for _ in items],
            [note for _ in items],
            note,
        )

    weights: list[Decimal] = []
    for weight in known_weights[:-1]:
        weights.append(user_weight_g * weight / estimated_total)
    weights.append(user_weight_g - sum(weights, Decimal("0")))
    note = "Suma mas odpowiada podanej masie porcji; proporcje składników oszacowano."
    return (
        weights,
        [MassSource.USER_PORTION_SPLIT for _ in items],
        [min(item.mass_confidence_percent, 60) for item in items],
        [True for _ in items],
        [note for _ in items],
        None,
    )


@router.post("/{meal_id}/compare-consumption", response_model=ConsumptionComparisonResponse)
def compare_consumption(
    meal_id: int,
    privacy_confirmed: bool = Form(default=False),
    before_image: UploadFile = File(...),
    after_image: UploadFile = File(...),
    _session_row: UserSession = Depends(require_csrf),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ConsumptionComparisonResponse:
    meal = db.scalar(
        select(Meal)
        .where(Meal.id == meal_id, Meal.user_id == current_user.id)
        .options(selectinload(Meal.ingredients))
    )
    if meal is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Nie znaleziono posiłku.")
    if not privacy_confirmed:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Potwierdź, że zdjęcia nie zawierają danych osobowych ani medycznych.",
        )

    try:
        before_bytes = before_image.file.read(4 * 1024 * 1024 + 1)
        after_bytes = after_image.file.read(4 * 1024 * 1024 + 1)
        if len(before_bytes) > 4 * 1024 * 1024 or len(after_bytes) > 4 * 1024 * 1024:
            raise ImageProcessingError("Każde zdjęcie musi mieć maksymalnie 4 MB.")
        before_clean = sanitize_image(before_bytes)
        after_clean = sanitize_image(after_bytes)
    except ImageProcessingError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    try:
        comparison = compare_meal_consumption(
            settings,
            before_clean,
            after_clean,
            meal.name,
        )
    except GroqRecognitionTimeout as exc:
        raise HTTPException(status_code=status.HTTP_504_GATEWAY_TIMEOUT, detail=str(exc)) from exc
    except GroqRecognitionUnavailable as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except GroqRecognitionError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc

    return ConsumptionComparisonResponse(
        consumed_fraction=comparison.consumed_fraction,
        confidence_percent=comparison.confidence_percent,
        uncertainty_note=comparison.uncertainty_note,
    )


@router.post("/recognize", response_model=RecognitionResponse)
def recognize_meal(
    description: str = Form(default=""),
    user_weight_g: Decimal | None = Form(default=None),
    photo_shows_partial: bool = Form(default=False),
    privacy_confirmed: bool = Form(default=False),
    photo_datetime: datetime | None = Form(default=None),
    manual_meal_date: str | None = Form(default=None),
    manual_meal_time: str | None = Form(default=None),
    manual_meal_kind: str | None = Form(default=None),
    meal_images: list[UploadFile] = File(default=[]),
    label_images: list[UploadFile] = File(default=[]),
    _session_row: UserSession = Depends(require_csrf),
    _current_user: User = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> RecognitionResponse:
    cleaned_description = description.strip()
    if len(cleaned_description) > MAX_DESCRIPTION_LENGTH:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Opis może mieć maksymalnie {MAX_DESCRIPTION_LENGTH} znaków.",
        )
    if SENSITIVE_TEXT_PATTERN.search(cleaned_description):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Usuń z opisu informacje medyczne. Do analizy wysyłaj wyłącznie opis jedzenia.",
        )
    if user_weight_g is not None and (
        not user_weight_g.is_finite()
        or user_weight_g <= 0
        or len(user_weight_g.as_tuple().digits) > USER_WEIGHT_MAX_DIGITS
        or user_weight_g.as_tuple().exponent < -USER_WEIGHT_MAX_DECIMAL_PLACES
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Masa musi być dodatnią liczbą o maksymalnie 28 miejscach po przecinku.",
        )

    if len(meal_images) + len(label_images) > MAX_IMAGE_COUNT:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"Można dodać maksymalnie {MAX_IMAGE_COUNT} zdjęcia.",
        )
    if photo_datetime is not None and not meal_images:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Czas zdjęcia można podać tylko dla zdjęcia posiłku.",
        )
    if not cleaned_description and not meal_images and not label_images:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Dodaj opis jedzenia albo przynajmniej jedno zdjęcie.",
        )
    if (meal_images or label_images) and not privacy_confirmed:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Potwierdź, że zdjęcia nie zawierają danych osobowych ani medycznych.",
        )

    sanitized_images: list[tuple[Literal["meal", "label"], bytes]] = []
    total_image_bytes = 0
    try:
        image_groups: list[tuple[Literal["meal", "label"], list[UploadFile]]] = [
            ("meal", meal_images),
            ("label", label_images),
        ]
        for purpose, uploads in image_groups:
            for upload in uploads:
                original_bytes = upload.file.read(4 * 1024 * 1024 + 1)
                if len(original_bytes) > 4 * 1024 * 1024:
                    raise ImageProcessingError("Każde zdjęcie musi mieć maksymalnie 4 MB.")
                clean_bytes = sanitize_image(original_bytes)
                total_image_bytes += len(clean_bytes)
                if total_image_bytes > MAX_TOTAL_IMAGE_BYTES:
                    raise ImageProcessingError("Łączny rozmiar zdjęć przekracza 12 MB.")
                sanitized_images.append((purpose, clean_bytes))
    except ImageProcessingError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc

    now = datetime.now(ZoneInfo("Europe/Warsaw"))
    catalog_record = lookup_nutrition_record(cleaned_description)
    if catalog_record is not None:
        proposal = AIProposal(
            meal_name=catalog_record.name,
            ingredients=[
                AIIngredient(
                    name=catalog_record.name,
                    grams=catalog_record.portion_grams,
                    calories=catalog_record.calories_per_100g,
                    protein=catalog_record.protein_per_100g,
                    fat=catalog_record.fat_per_100g,
                    carbohydrates=catalog_record.carbohydrates_per_100g,
                    nutrition_basis="per_100g",
                    label_match=False,
                    mass_confidence_percent=100 if not catalog_record.verified else 100,
                    nutrition_confidence_percent=45 if not catalog_record.verified else 95,
                    mass_uncertain=not catalog_record.verified,
                    nutrition_uncertain=not catalog_record.verified,
                    nutrition_uncertainty_note=(
                        "Rekord lokalny pochodzi z niezweryfikowanego przekazu użytkownika."
                        if not catalog_record.verified
                        else None
                    ),
                )
            ],
        )
    else:
        try:
            proposal = recognize_with_groq(
                settings,
                cleaned_description,
                sanitized_images,
                user_weight_g,
                photo_shows_partial,
                now.isoformat(timespec="minutes"),
            )
        except GroqRecognitionTimeout as exc:
            raise HTTPException(
                status_code=status.HTTP_504_GATEWAY_TIMEOUT, detail=str(exc)
            ) from exc
        except GroqRecognitionUnavailable as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
            ) from exc
        except GroqRecognitionError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)
            ) from exc

    has_label_images = bool(label_images)
    preview_items: list[RecognitionIngredient] = []
    if user_weight_g is not None:
        (
            suggested_weights,
            mass_sources,
            mass_confidences,
            mass_uncertainties,
            mass_notes,
            portion_weight_warning,
        ) = _distribute_user_weight(proposal.ingredients, user_weight_g)
    else:
        explicit_masses = _masses_from_description(
            cleaned_description, proposal.ingredients
        )
        suggested_weights = [
            explicit_masses.get(index, item.grams)
            for index, item in enumerate(proposal.ingredients)
        ]
        mass_sources = [
            MassSource.USER if index in explicit_masses else MassSource.AI_ESTIMATE
            for index in range(len(proposal.ingredients))
        ]
        mass_confidences = [
            100 if index in explicit_masses else item.mass_confidence_percent
            for index, item in enumerate(proposal.ingredients)
        ]
        mass_uncertainties = [
            False
            if index in explicit_masses
            else item.mass_uncertain or (photo_shows_partial and item.grams is not None)
            for index, item in enumerate(proposal.ingredients)
        ]
        mass_notes = [
            None
            if index in explicit_masses
            else (
                "Zdjęcie pokazuje tylko część posiłku; masa widocznej porcji jest niepewna."
                if photo_shows_partial and item.grams is not None
                else item.mass_uncertainty_note
            )
            for index, item in enumerate(proposal.ingredients)
        ]
        portion_weight_warning = None

    for index, item in enumerate(proposal.ingredients):
        (
            nutrition_values,
            nutrition_source,
            label_basis,
            nutrition_note,
            nutrition_confidence,
            nutrition_uncertain,
        ) = _nutrition_per_100g(
            item,
            has_label_images=has_label_images,
            label_readable=proposal.label_readable,
        )
        provenance = None
        if catalog_record is not None:
            nutrition_source = NutritionSource.PRODUCT_DATA
            nutrition_confidence = 45 if not catalog_record.verified else 95
            nutrition_uncertain = not catalog_record.verified
            nutrition_note = (
                "Rekord lokalny nie został jeszcze potwierdzony wiarygodnym źródłem producenta/bazy."
                if not catalog_record.verified
                else "Zweryfikowany rekord danych żywieniowych."
            )
            provenance = NutritionProvenance(
                source_type=catalog_record.source_type,
                source_name=catalog_record.source_name,
                market=catalog_record.market,
                variant=catalog_record.variant,
                portion_grams=catalog_record.portion_grams,
                source_date=catalog_record.source_date,
                reference_url=catalog_record.reference_url,
                verified=catalog_record.verified,
                calories_min_per_100g=catalog_record.calories_min_per_100g,
                calories_max_per_100g=catalog_record.calories_max_per_100g,
            )
        grams = suggested_weights[index]
        calories = nutrition_values["calories_per_100g"]
        protein = nutrition_values["protein_per_100g"]
        fat = nutrition_values["fat_per_100g"]
        carbohydrates = nutrition_values["carbohydrates_per_100g"]
        if (
            grams is not None
            and calories is not None
            and protein is not None
            and fat is not None
            and carbohydrates is not None
        ):
            totals = calculate_nutrition(
                grams,
                calories,
                protein,
                fat,
                carbohydrates,
            )
        else:
            totals = None

        preview_items.append(
            RecognitionIngredient(
                name=item.name.strip(),
                grams=grams,
                calories_per_100g=nutrition_values["calories_per_100g"],
                protein_per_100g=nutrition_values["protein_per_100g"],
                fat_per_100g=nutrition_values["fat_per_100g"],
                carbohydrates_per_100g=nutrition_values["carbohydrates_per_100g"],
                mass_source=mass_sources[index],
                nutrition_source=nutrition_source,
                mass_confidence_percent=mass_confidences[index],
                nutrition_confidence_percent=nutrition_confidence,
                mass_uncertain=mass_uncertainties[index],
                nutrition_uncertain=nutrition_uncertain,
                mass_uncertainty_note=mass_notes[index],
                nutrition_uncertainty_note=nutrition_note,
                label_basis=item.nutrition_basis if item.label_match else label_basis,
                raw_label_values=(
                    _label_values(item)
                    if item.label_match
                    and has_label_images
                    and proposal.label_readable is True
                    else None
                ),
                totals=totals,
                provenance=provenance,
            )
        )

    label_warning = proposal.label_warning
    if has_label_images and proposal.label_readable is not True and not label_warning:
        label_warning = (
            "Etykieta jest nieczytelna. Dodaj wyraźniejsze zdjęcie lub uzupełnij wartości ręcznie."
        )

    resolved_date, resolved_time = _resolve_meal_datetime(
        now=now,
        ai_date=proposal.meal_date,
        ai_time=proposal.meal_time,
        photo_datetime=photo_datetime,
        manual_date=manual_meal_date,
        manual_time=manual_meal_time,
    )

    if manual_meal_kind:
        if manual_meal_kind not in MEAL_KINDS:
            raise HTTPException(status_code=422, detail="Nieprawidłowy rodzaj posiłku.")
        resolved_kind = manual_meal_kind
    elif proposal.meal_kind:
        resolved_kind = proposal.meal_kind
    else:
        resolved_kind = _kind_from_time(resolved_time)
    if resolved_kind not in MEAL_KINDS:
        resolved_kind = _kind_from_time(resolved_time)

    return RecognitionResponse(
        meal_name=proposal.meal_name.strip() or "Posiłek",
        meal_date=resolved_date,
        meal_time=resolved_time,
        meal_kind=resolved_kind,
        ingredients=preview_items,
        label_warning=label_warning,
        portion_weight_warning=portion_weight_warning,
    )
