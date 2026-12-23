from io import BytesIO
from decimal import Decimal
from types import SimpleNamespace
from typing import Any

from fastapi.testclient import TestClient
from PIL import Image

from app.api import recognition as recognition_api
from app.config import Settings
from app.services import groq_recognition
from app.services.groq_recognition import AIIngredient, AIProposal
from app.services.image_processing import sanitize_image


def log_in(api_client: TestClient) -> str:
    setup = api_client.post(
        "/api/auth/setup",
        json={
            "setup_token": "test-setup-token-12345",
            "password": "BezpieczneHaslo123!",
        },
    )
    assert setup.status_code == 201
    login = api_client.post(
        "/api/auth/login",
        json={"username": "bebus", "password": "BezpieczneHaslo123!"},
    )
    assert login.status_code == 200
    csrf = api_client.cookies.get("bebus_csrf")
    assert csrf
    return csrf


def make_ai_item(
    name: str = "Banan",
    grams: str = "80",
    **overrides: Any,
) -> AIIngredient:
    values: dict[str, Any] = {
        "name": name,
        "grams": grams,
        "calories": "89",
        "protein": "1.1",
        "fat": "0.3",
        "carbohydrates": "22.8",
        "nutrition_basis": "per_100g",
        "mass_confidence_percent": 62,
        "nutrition_confidence_percent": 73,
        "mass_uncertain": True,
        "nutrition_uncertain": True,
        "mass_uncertainty_note": "Nie widać całej porcji.",
        "nutrition_uncertainty_note": "Wartości są szacowane.",
    }
    values.update(overrides)
    return AIIngredient(**values)


def make_label_photo() -> bytes:
    image = Image.new("RGB", (240, 120), "white")
    exif = Image.Exif()
    exif[271] = "test-camera"
    exif[274] = 6
    output = BytesIO()
    image.save(output, format="JPEG", exif=exif)
    return output.getvalue()


def test_user_weight_overrides_model_and_description_mass(
    api_client: TestClient, monkeypatch
) -> None:
    csrf = log_in(api_client)
    proposal = AIProposal(ingredients=[make_ai_item(grams="70")])
    monkeypatch.setattr(recognition_api, "recognize_with_groq", lambda *args: proposal)

    response = api_client.post(
        "/api/meals/recognize",
        data={"description": "150 g banana", "user_weight_g": "125"},
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 200
    ingredient = response.json()["ingredients"][0]
    assert ingredient["grams"] == "125"
    assert ingredient["mass_source"] == "user"
    assert ingredient["mass_confidence_percent"] == 100
    assert ingredient["mass_uncertain"] is False
    assert api_client.get("/api/meals").json()["meals"] == []


def test_mass_written_in_description_is_not_replaced_by_ai(
    api_client: TestClient, monkeypatch
) -> None:
    csrf = log_in(api_client)
    proposal = AIProposal(ingredients=[make_ai_item(grams="93")])
    monkeypatch.setattr(recognition_api, "recognize_with_groq", lambda *args: proposal)

    response = api_client.post(
        "/api/meals/recognize",
        data={"description": "200 g banana"},
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 200
    ingredient = response.json()["ingredients"][0]
    assert ingredient["grams"] == "200"
    assert ingredient["mass_source"] == "user"


def test_portion_weight_is_preserved_across_multiple_ingredients(
    api_client: TestClient, monkeypatch
) -> None:
    csrf = log_in(api_client)
    proposal = AIProposal(
        ingredients=[
            make_ai_item("Banan", grams="80"),
            make_ai_item("Jogurt", grams="40"),
        ]
    )
    monkeypatch.setattr(recognition_api, "recognize_with_groq", lambda *args: proposal)

    response = api_client.post(
        "/api/meals/recognize",
        data={"description": "Banan z jogurtem", "user_weight_g": "200"},
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 200
    ingredients = response.json()["ingredients"]
    assert sum((Decimal(item["grams"]) for item in ingredients), Decimal("0")) == Decimal(
        "200"
    )
    assert all(item["mass_source"] == "user_portion_split" for item in ingredients)
    assert all(item["mass_uncertain"] for item in ingredients)


def test_label_values_are_converted_deterministically_from_serving(
    api_client: TestClient, monkeypatch
) -> None:
    csrf = log_in(api_client)
    proposal = AIProposal(
        ingredients=[
            make_ai_item(
                name="Jogurt",
                grams="25",
                calories="50",
                protein="2",
                fat="1",
                carbohydrates="10",
                nutrition_basis="per_serving",
                serving_grams="25",
                label_match=True,
                nutrition_confidence_percent=98,
                nutrition_uncertain=False,
                nutrition_uncertainty_note=None,
            )
        ],
        label_readable=True,
    )
    seen_images: list[tuple[str, bytes]] = []

    def fake_groq(
        settings,
        description,
        images,
        user_weight_g,
        photo_shows_partial,
        current_time="",
    ):
        seen_images.extend(images)
        return proposal

    monkeypatch.setattr(recognition_api, "recognize_with_groq", fake_groq)
    response = api_client.post(
        "/api/meals/recognize",
        data={
            "description": "jogurt naturalny",
            "privacy_confirmed": "true",
        },
        files=[("label_images", ("label.jpg", make_label_photo(), "image/jpeg"))],
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 200
    ingredient = response.json()["ingredients"][0]
    assert ingredient["nutrition_source"] == "label"
    assert ingredient["label_basis"] == "per_serving"
    assert ingredient["raw_label_values"]["calories"] == "50"
    assert ingredient["calories_per_100g"] == "200"
    assert ingredient["protein_per_100g"] == "8"
    assert ingredient["totals"]["ww"] == "1.00"
    assert ingredient["totals"]["wbt"] == "0.17"
    assert len(seen_images) == 1
    assert Image.open(BytesIO(seen_images[0][1])).getexif() == {}


def test_unreadable_label_does_not_get_filled_with_ai_values(
    api_client: TestClient, monkeypatch
) -> None:
    csrf = log_in(api_client)
    proposal = AIProposal(
        ingredients=[
            make_ai_item(name="Produkt z etykiety", label_match=True)
        ],
        label_readable=False,
    )
    monkeypatch.setattr(recognition_api, "recognize_with_groq", lambda *args: proposal)

    response = api_client.post(
        "/api/meals/recognize",
        data={
            "description": "produkt spożywczy",
            "privacy_confirmed": "true",
        },
        files=[("label_images", ("label.jpg", make_label_photo(), "image/jpeg"))],
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 200
    ingredient = response.json()["ingredients"][0]
    assert ingredient["calories_per_100g"] is None
    assert ingredient["nutrition_source"] == "label"
    assert ingredient["nutrition_uncertain"] is True
    assert response.json()["label_warning"]
    assert ingredient["raw_label_values"] is None


def test_missing_nutrition_basis_does_not_assume_values_are_per_100g(
    api_client: TestClient, monkeypatch
) -> None:
    csrf = log_in(api_client)
    item_values = make_ai_item().model_dump()
    item_values.pop("nutrition_basis")
    proposal = AIProposal(ingredients=[AIIngredient(**item_values)])
    monkeypatch.setattr(recognition_api, "recognize_with_groq", lambda *args: proposal)

    response = api_client.post(
        "/api/meals/recognize",
        data={"description": "banan"},
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 200
    ingredient = response.json()["ingredients"][0]
    assert ingredient["calories_per_100g"] is None
    assert ingredient["nutrition_uncertain"] is True


def test_image_sanitization_removes_metadata_and_reduces_dimensions() -> None:
    original = Image.new("RGB", (2000, 1000), "white")
    exif = Image.Exif()
    exif[271] = "private-camera"
    exif[274] = 6
    encoded = BytesIO()
    original.save(encoded, format="JPEG", exif=exif)

    sanitized = sanitize_image(encoded.getvalue())
    with Image.open(BytesIO(sanitized)) as result:
        assert max(result.size) <= 1600
        assert len(result.getexif()) == 0


def test_sensitive_description_and_unconfirmed_photo_are_rejected(
    api_client: TestClient, monkeypatch
) -> None:
    csrf = log_in(api_client)
    monkeypatch.setattr(
        recognition_api,
        "recognize_with_groq",
        lambda *args: (_ for _ in ()).throw(AssertionError("Groq must not be called")),
    )

    sensitive = api_client.post(
        "/api/meals/recognize",
        data={"description": "kanapka przed dawką insuliny"},
        headers={"X-CSRF-Token": csrf},
    )
    assert sensitive.status_code == 422

    unconfirmed_photo = api_client.post(
        "/api/meals/recognize",
        data={"description": "kanapka"},
        files=[("meal_images", ("meal.jpg", make_label_photo(), "image/jpeg"))],
        headers={"X-CSRF-Token": csrf},
    )
    assert unconfirmed_photo.status_code == 422


def test_food_glucose_syrup_is_not_mistaken_for_medical_data(
    api_client: TestClient, monkeypatch
) -> None:
    csrf = log_in(api_client)
    proposal = AIProposal(
        ingredients=[make_ai_item(name="Syrop glukozowy")]
    )
    monkeypatch.setattr(recognition_api, "recognize_with_groq", lambda *args: proposal)

    response = api_client.post(
        "/api/meals/recognize",
        data={"description": "syrop glukozowy 20 g"},
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 200
    assert response.json()["ingredients"][0]["grams"] == "20"


def test_recognition_requires_login_csrf_and_configured_groq(
    api_client: TestClient,
) -> None:
    unauthenticated = api_client.post(
        "/api/meals/recognize", data={"description": "jabłko"}
    )
    assert unauthenticated.status_code == 401

    csrf = log_in(api_client)
    no_csrf = api_client.post(
        "/api/meals/recognize", data={"description": "jabłko"}
    )
    assert no_csrf.status_code == 403

    unavailable = api_client.post(
        "/api/meals/recognize",
        data={"description": "jabłko"},
        headers={"X-CSRF-Token": csrf},
    )
    assert unavailable.status_code == 503
    assert "GROQ_API_KEY" in unavailable.json()["detail"]


def test_backend_calculates_ww_and_wbt(api_client: TestClient) -> None:
    csrf = log_in(api_client)
    request = {
        "ingredients": [
            {
                "grams": "150",
                "calories_per_100g": "101.7",
                "protein_per_100g": "4.1",
                "fat_per_100g": "2.3",
                "carbohydrates_per_100g": "13.7",
            }
        ]
    }
    response = api_client.post(
        "/api/meals/calculate",
        json=request,
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 200
    assert response.json()["ingredients"][0] == {
        "calories": "152.55",
        "protein": "6.15",
        "fat": "3.45",
        "carbohydrates": "20.55",
        "ww": "2.055",
        "wbt": "0.5565",
    }


def test_burger_fixture_uses_deterministic_per_100g_and_preserves_320g(
    api_client: TestClient,
    monkeypatch,
) -> None:
    csrf = log_in(api_client)
    monkeypatch.setattr(
        recognition_api,
        "recognize_with_groq",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            AssertionError("Verified fixture must be resolved without Groq")
        ),
    )

    response = api_client.post(
        "/api/meals/recognize",
        data={"description": "Burger Drwala z żurawiną"},
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 200
    ingredient = response.json()["ingredients"][0]
    assert ingredient["grams"] == "320"
    assert ingredient["calories_per_100g"] == "293.75"
    assert ingredient["protein_per_100g"] == "12.1875"
    assert ingredient["fat_per_100g"] == "15.9375"
    assert ingredient["carbohydrates_per_100g"] == "24.0625"
    assert ingredient["nutrition_source"] == "product_data"
    assert ingredient["provenance"]["verified"] is False
    assert Decimal(ingredient["totals"]["calories"]) == Decimal("940")
    assert Decimal(ingredient["totals"]["ww"]) == Decimal("7.7")
    assert Decimal(ingredient["totals"]["wbt"]) == Decimal("6.15")


def test_golabek_fixture_exposes_uncertain_calorie_range(
    api_client: TestClient,
    monkeypatch,
) -> None:
    csrf = log_in(api_client)
    response = api_client.post(
        "/api/meals/recognize",
        data={"description": "Gołąbek w sosie pomidorowym"},
        headers={"X-CSRF-Token": csrf},
    )
    assert response.status_code == 200
    ingredient = response.json()["ingredients"][0]
    assert ingredient["grams"] == "130"
    provenance = ingredient["provenance"]
    assert provenance["calories_min_per_100g"] == "140"
    assert provenance["calories_max_per_100g"] == "170"
    assert ingredient["nutrition_source"] == "product_data"
    assert ingredient["nutrition_uncertain"] is True


def test_compare_consumption_requires_owned_meal_and_returns_ai_fraction(
    api_client: TestClient,
    monkeypatch,
) -> None:
    csrf = log_in(api_client)
    created = api_client.post(
        "/api/meals",
        json={
            "name": "Burger",
            "kind": "obiad",
            "meal_date": "2026-12-23",
            "meal_time": "13:00",
            "ingredients": [{
                "name": "Burger",
                "grams": "300",
                "calories_per_100g": "300",
                "protein_per_100g": "20",
                "fat_per_100g": "15",
                "carbohydrates_per_100g": "25",
            }],
        },
        headers={"X-CSRF-Token": csrf},
    )
    meal_id = created.json()["id"]

    from app.services.groq_recognition import AIConsumptionComparison
    monkeypatch.setattr(
        recognition_api,
        "compare_meal_consumption",
        lambda *args: AIConsumptionComparison(
            consumed_fraction="0.5",
            confidence_percent=72,
            uncertainty_note="Kadr po jedzeniu jest częściowo zakryty.",
        ),
    )

    response = api_client.post(
        f"/api/meals/{meal_id}/compare-consumption",
        data={"privacy_confirmed": "true"},
        files=[
            ("before_image", ("before.jpg", make_label_photo(), "image/jpeg")),
            ("after_image", ("after.jpg", make_label_photo(), "image/jpeg")),
        ],
        headers={"X-CSRF-Token": csrf},
    )
    assert response.status_code == 200
    assert Decimal(response.json()["consumed_fraction"]) == Decimal("0.5")
    assert response.json()["confidence_percent"] == 72


def test_groq_client_sends_sanitized_images_and_parses_json(monkeypatch) -> None:
    expected = AIProposal(ingredients=[make_ai_item()])
    captured: dict[str, Any] = {}

    def fake_post(url, *, headers, json, timeout):
        captured.update({"url": url, "headers": headers, "body": json})
        return SimpleNamespace(
            status_code=200,
            json=lambda: {
                "choices": [
                    {
                        "message": {
                            "content": expected.model_dump_json(),
                        }
                    }
                ]
            },
        )

    monkeypatch.setattr(groq_recognition.httpx, "post", fake_post)
    settings = Settings(
        environment="test",
        secret_key="test-secret-key-at-least-32-characters-long!",
        groq_api_key="test-key-not-a-real-secret",
        groq_vision_model="qwen/qwen3.8-27b",
    )

    result = groq_recognition.recognize_with_groq(
        settings,
        "jabłko",
        [("meal", b"sanitized-jpeg"), ("label", b"sanitized-label-jpeg")],
        Decimal("120"),
        False,
    )

    assert result.ingredients[0].name == "Banan"
    assert captured["url"] == "https://api.groq.com/openai/v1/chat/completions"
    assert captured["body"]["model"] == "qwen/qwen3.8-27b"
    assert captured["body"]["temperature"] == 0
    assert captured["body"]["top_p"] == 1
    user_content = captured["body"]["messages"][1]["content"]
    assert any(
        block.get("image_url", {}).get("url", "").endswith(
            "c2FuaXRpemVkLWpwZWc="
        )
        for block in user_content
        if block["type"] == "image_url"
    )
    assert any(
        "dokładną masę 120 g" in block["text"]
        for block in user_content
        if block["type"] == "text"
    )


def test_meal_time_and_kind_parsing() -> None:
    from datetime import date

    assert recognition_api._parse_meal_time("19:30", "14:20") == "19:30"
    assert recognition_api._parse_meal_time("25:99", "14:20") == "14:20"
    assert recognition_api._parse_meal_date("2026-12-22", date(2026, 12, 23)) == date(2026, 12, 22)
    assert recognition_api._parse_meal_date("invalid", date(2026, 12, 23)) == date(2026, 12, 23)
    assert recognition_api._kind_from_time("08:30") == "sniadanie"
    assert recognition_api._kind_from_time("19:30") == "kolacja"


def test_meal_datetime_priority_and_future_photo_is_ignored() -> None:
    from datetime import date, datetime
    from zoneinfo import ZoneInfo

    now = datetime(2026, 12, 23, 15, 0, tzinfo=ZoneInfo("Europe/Warsaw"))
    photo = datetime(2026, 12, 22, 19, 30)
    assert recognition_api._resolve_meal_datetime(
        now=now,
        ai_date=date(2026, 12, 21),
        ai_time="18:00",
        photo_datetime=photo,
        manual_date=None,
        manual_time=None,
    ) == (date(2026, 12, 21), "18:00")

    assert recognition_api._resolve_meal_datetime(
        now=now,
        ai_date=None,
        ai_time=None,
        photo_datetime=photo,
        manual_date=None,
        manual_time=None,
    ) == (date(2026, 12, 22), "19:30")

    assert recognition_api._resolve_meal_datetime(
        now=now,
        ai_date=None,
        ai_time=None,
        photo_datetime=datetime(2026, 12, 24, 19, 30),
        manual_date="2026-12-20",
        manual_time="08:15",
    ) == (date(2026, 12, 20), "08:15")

    assert recognition_api._resolve_meal_datetime(
        now=now,
        ai_date=None,
        ai_time=None,
        photo_datetime=datetime(2026, 12, 24, 19, 30),
        manual_date=None,
        manual_time=None,
    ) == (now.date(), "15:00")


def test_label_photo_cannot_supply_meal_datetime(
    api_client: TestClient, monkeypatch
) -> None:
    csrf = log_in(api_client)
    monkeypatch.setattr(
        recognition_api,
        "recognize_with_groq",
        lambda *args: (_ for _ in ()).throw(AssertionError("Groq must not be called")),
    )
    response = api_client.post(
        "/api/meals/recognize",
        data={
            "description": "jogurt",
            "privacy_confirmed": "true",
            "photo_datetime": "2026-12-23T10:00",
        },
        files=[("label_images", ("label.jpg", make_label_photo(), "image/jpeg"))],
        headers={"X-CSRF-Token": csrf},
    )
    assert response.status_code == 422
