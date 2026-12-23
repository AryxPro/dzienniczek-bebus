from fastapi.testclient import TestClient
from decimal import Decimal
from sqlalchemy.orm import Session

from app.models.user import User
from app.services.security import hash_password


TODAY = "2026-12-22"


def log_in(api_client: TestClient, username: str = "bebus") -> str:
    if username == "bebus":
        setup = api_client.post(
            "/api/auth/setup",
            json={
                "setup_token": "test-setup-token-12345",
                "password": "BezpieczneHaslo123!",
            },
        )
        assert setup.status_code == 201
        password = "BezpieczneHaslo123!"
    else:
        password = "HasloDrugiego123!"
    response = api_client.post(
        "/api/auth/login", json={"username": username, "password": password}
    )
    assert response.status_code == 200
    csrf = api_client.cookies.get("bebus_csrf")
    assert csrf
    return csrf


def meal_payload(meal_date: str = TODAY) -> dict[str, object]:
    return {
        "name": "Owsianka",
        "kind": "sniadanie",
        "meal_date": meal_date,
        "ingredients": [
            {
                "name": "Płatki owsiane",
                "grams": "150",
                "calories_per_100g": "101.7",
                "protein_per_100g": "4.1",
                "fat_per_100g": "2.3",
                "carbohydrates_per_100g": "13.7",
            },
            {
                "name": "Banan",
                "grams": "50",
                "calories_per_100g": "100",
                "protein_per_100g": "1.2",
                "fat_per_100g": "0.2",
                "carbohydrates_per_100g": "22.3",
            },
        ],
        "totals": {
            "calories": "999999",
            "protein": "999999",
            "fat": "999999",
            "carbohydrates": "999999",
        },
    }


def test_create_meal_calculates_exact_values_on_backend(api_client: TestClient) -> None:
    csrf = log_in(api_client)
    response = api_client.post(
        "/api/meals",
        json=meal_payload(),
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 201
    meal = response.json()
    assert meal["totals"] == {
        "calories": "202.55",
        "protein": "6.75",
        "fat": "3.55",
        "carbohydrates": "31.70",
        "ww": "3.170",
        "wbt": "0.5895",
    }
    assert meal["ingredients"][0]["grams"] == "150"
    assert meal["ingredients"][0]["calories"] == "152.55"

    day = api_client.get(f"/api/meals?date={TODAY}")
    assert day.status_code == 200
    assert day.json()["totals"] == meal["totals"]
    assert len(day.json()["meals"]) == 1


def test_edit_delete_and_history(api_client: TestClient) -> None:
    csrf = log_in(api_client)
    headers = {"X-CSRF-Token": csrf}
    created = api_client.post(
        "/api/meals", json=meal_payload(), headers=headers
    )
    assert created.status_code == 201
    meal_id = created.json()["id"]

    older_payload = meal_payload("2026-12-20")
    older_payload["name"] = "Kolacja"
    older_payload["kind"] = "kolacja"
    older = api_client.post("/api/meals", json=older_payload, headers=headers)
    assert older.status_code == 201

    history = api_client.get("/api/meals?date=2026-12-20")
    assert history.status_code == 200
    assert history.json()["meals"][0]["name"] == "Kolacja"
    assert api_client.get("/api/meals?date=2026-12-21").json()["meals"] == []

    changed_payload = meal_payload()
    changed_payload["name"] = "Zmieniona owsianka"
    changed_payload["ingredients"] = [changed_payload["ingredients"][0]]
    edited = api_client.put(
        f"/api/meals/{meal_id}", json=changed_payload, headers=headers
    )
    assert edited.status_code == 200
    assert edited.json()["name"] == "Zmieniona owsianka"
    assert edited.json()["totals"]["calories"] == "152.55"

    details = api_client.get(f"/api/meals/{meal_id}")
    assert details.status_code == 200
    assert details.json()["ingredients"][0]["name"] == "Płatki owsiane"

    deleted = api_client.delete(f"/api/meals/{meal_id}", headers=headers)
    assert deleted.status_code == 204
    assert api_client.get(f"/api/meals?date={TODAY}").json()["meals"] == []


def test_edit_meal_applies_consumed_fraction_proportionally(api_client: TestClient) -> None:
    csrf = log_in(api_client)
    headers = {"X-CSRF-Token": csrf}
    created = api_client.post("/api/meals", json=meal_payload(), headers=headers)
    assert created.status_code == 201
    meal_id = created.json()["id"]

    correction = meal_payload()
    correction["consumed_fraction"] = "0.5"
    edited = api_client.put(f"/api/meals/{meal_id}", json=correction, headers=headers)

    assert edited.status_code == 200
    ingredients = edited.json()["ingredients"]
    assert Decimal(ingredients[0]["grams"]) == Decimal("75")
    assert Decimal(ingredients[1]["grams"]) == Decimal("25")
    assert ingredients[0]["mass_uncertain"] is True
    assert Decimal(edited.json()["totals"]["calories"]) == Decimal("101.275")


def test_meals_are_isolated_by_authenticated_user(
    api_client: TestClient, db_session: Session
) -> None:
    first_csrf = log_in(api_client)
    created = api_client.post(
        "/api/meals",
        json=meal_payload(),
        headers={"X-CSRF-Token": first_csrf},
    )
    assert created.status_code == 201
    meal_id = created.json()["id"]

    db_session.add(
        User(
            username="drugius",
            password_hash=hash_password("HasloDrugiego123!"),
            display_name="Drugi użytkownik",
            is_active=True,
            is_admin=False,
        )
    )
    db_session.commit()
    second_login = api_client.post(
        "/api/auth/login",
        json={"username": "drugius", "password": "HasloDrugiego123!"},
    )
    assert second_login.status_code == 200
    second_csrf = api_client.cookies.get("bebus_csrf")
    assert second_csrf

    assert api_client.get(f"/api/meals/{meal_id}").status_code == 404
    assert api_client.get(f"/api/meals?date={TODAY}").json()["meals"] == []
    assert (
        api_client.put(
            f"/api/meals/{meal_id}",
            json=meal_payload(),
            headers={"X-CSRF-Token": second_csrf},
        ).status_code
        == 404
    )
    assert (
        api_client.delete(
            f"/api/meals/{meal_id}",
            headers={"X-CSRF-Token": second_csrf},
        ).status_code
        == 404
    )


def test_authentication_csrf_and_input_validation(api_client: TestClient) -> None:
    assert api_client.get("/api/meals").status_code == 401
    assert api_client.get("/api/meals/1").status_code == 401
    assert api_client.post("/api/meals", json=meal_payload()).status_code == 401

    csrf = log_in(api_client)
    payload = meal_payload()
    assert api_client.post("/api/meals", json=payload).status_code == 403
    assert (
        api_client.post(
            "/api/meals", json=payload, headers={"X-CSRF-Token": "wrong"}
        ).status_code
        == 403
    )

    negative = meal_payload()
    negative["ingredients"][0]["grams"] = "-1"
    assert (
        api_client.post(
            "/api/meals",
            json=negative,
            headers={"X-CSRF-Token": csrf},
        ).status_code
        == 422
    )
    created = api_client.post(
        "/api/meals",
        json=meal_payload(),
        headers={"X-CSRF-Token": csrf},
    )
    assert created.status_code == 201
    meal_id = created.json()["id"]
    assert api_client.put(f"/api/meals/{meal_id}", json=payload).status_code == 403
    assert api_client.delete(f"/api/meals/{meal_id}").status_code == 403
