from dataclasses import dataclass
from decimal import Decimal
import unicodedata


@dataclass(frozen=True)
class NutritionCatalogRecord:
    name: str
    market: str
    variant: str
    portion_grams: Decimal
    calories_per_100g: Decimal
    protein_per_100g: Decimal
    fat_per_100g: Decimal
    carbohydrates_per_100g: Decimal
    calories_min_per_100g: Decimal | None
    calories_max_per_100g: Decimal | None
    source_name: str
    source_type: str
    verified: bool
    source_date: str | None = None
    reference_url: str | None = None


BURGER_DRWALA = NutritionCatalogRecord(
    name="Burger Drwala z żurawiną",
    market="Polska",
    variant="dokładny wariant przekazany przez użytkownika",
    portion_grams=Decimal("320"),
    calories_per_100g=Decimal("293.75"),
    protein_per_100g=Decimal("12.1875"),
    fat_per_100g=Decimal("15.9375"),
    carbohydrates_per_100g=Decimal("24.0625"),
    calories_min_per_100g=None,
    calories_max_per_100g=None,
    source_name="fixture:user-provided-comparison",
    source_type="local_fixture",
    verified=False,
    source_date="2026-12-23",
)

GOLABEK = NutritionCatalogRecord(
    name="Gołąbek w sosie pomidorowym",
    market="Polska",
    variant="danie domowe / typowy wariant",
    portion_grams=Decimal("130"),
    calories_per_100g=Decimal("155"),
    protein_per_100g=Decimal("8"),
    fat_per_100g=Decimal("6"),
    carbohydrates_per_100g=Decimal("10"),
    calories_min_per_100g=Decimal("140"),
    calories_max_per_100g=Decimal("170"),
    source_name="fixture:user-provided-range",
    source_type="local_fixture",
    verified=False,
    source_date="2026-12-23",
)


def _normalized(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value.casefold())
    ascii_text = "".join(
        char for char in decomposed if not unicodedata.combining(char)
    )
    return ascii_text.replace("ł", "l")


def lookup_nutrition_record(description: str) -> NutritionCatalogRecord | None:
    text = _normalized(description)
    if "burger drwala" in text or ("drwala" in text and "zurawin" in text):
        return BURGER_DRWALA
    if "golab" in text:
        return GOLABEK
    return None
