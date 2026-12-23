from collections.abc import Generator
from pathlib import Path

from fastapi.testclient import TestClient
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from app.api.auth import login_rate_limiter
from app.config import Settings, get_settings
from app.db.session import (
    build_engine,
    create_session_factory,
    get_db,
    is_production_database_url,
    normalize_database_url,
)
from app.main import app

BACKEND_DIR = Path(__file__).resolve().parent.parent
ALEMBIC_INI_PATH = BACKEND_DIR / "alembic.ini"


def make_alembic_config(database_url: str) -> Config:
    assert not is_production_database_url(database_url), (
        "Tests must never run Alembic against the production database."
    )
    cfg = Config(str(ALEMBIC_INI_PATH))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.set_main_option("sqlalchemy.url", normalize_database_url(database_url))
    return cfg


@pytest.fixture()
def temp_db_url(tmp_path: Path) -> str:
    db_file = tmp_path / "test_app.db"
    url = normalize_database_url(f"sqlite:///{db_file.as_posix()}")
    assert not is_production_database_url(url)
    return url


@pytest.fixture()
def migrated_db_url(temp_db_url: str) -> str:
    cfg = make_alembic_config(temp_db_url)
    command.upgrade(cfg, "head")
    return temp_db_url


@pytest.fixture()
def db_engine(migrated_db_url: str) -> Generator[Engine, None, None]:
    engine = build_engine(migrated_db_url)
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture()
def db_session(db_engine: Engine) -> Generator[Session, None, None]:
    session_factory = create_session_factory(db_engine)
    session = session_factory()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


@pytest.fixture()
def test_settings(migrated_db_url: str) -> Settings:
    return Settings(
        environment="test",
        secret_key="test-secret-key-at-least-32-characters-long!",
        setup_token="test-setup-token-12345",
        database_url=migrated_db_url,
        cookie_secure=True,
        groq_api_key="",
    )


@pytest.fixture()
def api_client(
    db_engine: Engine, test_settings: Settings
) -> Generator[TestClient, None, None]:
    session_factory = create_session_factory(db_engine)

    def _override_get_db() -> Generator[Session, None, None]:
        session = session_factory()
        try:
            yield session
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_settings] = lambda: test_settings
    login_rate_limiter.clear_all()
    try:
        with TestClient(app, base_url="https://testserver") as client:
            yield client
    finally:
        app.dependency_overrides.clear()
        login_rate_limiter.clear_all()
