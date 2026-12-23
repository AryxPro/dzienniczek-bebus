import pytest
from alembic import command
from sqlalchemy import Engine, inspect, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.session import build_engine, is_production_database_url
from app.models.user import User
from tests.conftest import make_alembic_config


def test_test_database_is_isolated_from_production(temp_db_url: str) -> None:
    assert not is_production_database_url(temp_db_url)
    assert is_production_database_url("sqlite:////app/data/app.db")
    assert not is_production_database_url("sqlite:///:memory:")


def test_sqlite_pragmas_enabled(db_engine: Engine) -> None:
    with db_engine.connect() as conn:
        foreign_keys = conn.execute(text("PRAGMA foreign_keys")).scalar_one()
        journal_mode = conn.execute(text("PRAGMA journal_mode")).scalar_one()

    assert foreign_keys == 1
    assert str(journal_mode).lower() == "wal"


def test_alembic_upgrade_and_downgrade_are_reversible(temp_db_url: str) -> None:
    cfg = make_alembic_config(temp_db_url)

    command.upgrade(cfg, "head")
    engine = build_engine(temp_db_url)
    try:
        inspector = inspect(engine)
        assert "users" in inspector.get_table_names()

        columns = {col["name"] for col in inspector.get_columns("users")}
        assert columns == {
            "id",
            "username",
            "password_hash",
            "display_name",
            "has_health_flag",
            "created_at",
            "updated_at",
            "is_active",
            "is_admin",
        }
        # Brak automatycznie wyliczanych celów zdrowotnych / kalorycznych
        assert "calorie_target" not in columns
        assert "tdee" not in columns
        assert "bmr" not in columns

        indexes = {idx["name"]: idx for idx in inspector.get_indexes("users")}
        assert "ix_users_username" in indexes
        assert bool(indexes["ix_users_username"]["unique"]) is True
        assert "ix_users_is_active" in indexes

        meal_columns = {
            col["name"] for col in inspector.get_columns("meals")
        }
        assert "meal_time" in meal_columns
    finally:
        engine.dispose()

    command.downgrade(cfg, "base")
    engine_after = build_engine(temp_db_url)
    try:
        inspector_after = inspect(engine_after)
        assert "users" not in inspector_after.get_table_names()
    finally:
        engine_after.dispose()


def test_user_username_unique_constraint(db_session: Session) -> None:
    first = User(
        username="anna",
        password_hash="hashed-value-placeholder-1",
    )
    db_session.add(first)
    db_session.commit()

    assert first.id is not None
    assert first.is_active is True
    assert first.is_admin is False
    assert first.has_health_flag is False

    duplicate = User(
        username="anna",
        password_hash="hashed-value-placeholder-2",
    )
    db_session.add(duplicate)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_sqlite_foreign_keys_are_enforced(db_engine: Engine) -> None:
    with db_engine.begin() as conn:
        conn.execute(
            text(
                """
                CREATE TABLE test_child_items (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
                )
                """
            )
        )

    with pytest.raises(IntegrityError):
        with db_engine.begin() as conn:
            conn.execute(text("INSERT INTO test_child_items (user_id) VALUES (999999)"))

    with db_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO users (username, password_hash) VALUES ('fk_user', 'hash')"
            )
        )
        user_id = conn.execute(
            text("SELECT id FROM users WHERE username = 'fk_user'")
        ).scalar_one()
        conn.execute(
            text("INSERT INTO test_child_items (user_id) VALUES (:uid)"),
            {"uid": user_id},
        )
        conn.execute(text("DELETE FROM users WHERE id = :uid"), {"uid": user_id})
        remaining = conn.execute(
            text("SELECT COUNT(*) FROM test_child_items WHERE user_id = :uid"),
            {"uid": user_id},
        ).scalar_one()

    assert remaining == 0
