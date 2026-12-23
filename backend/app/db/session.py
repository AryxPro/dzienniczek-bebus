from collections.abc import Generator
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings

PRODUCTION_DB_PATH = Path("/app/data/app.db")


def _is_sqlite_memory(database_url: str) -> bool:
    url = make_url(database_url)
    return url.get_backend_name() == "sqlite" and (
        not url.database or url.database == ":memory:"
    )


def normalize_database_url(database_url: str) -> str:
    """Ensure file-based SQLite URLs use an explicit absolute path."""
    url = make_url(database_url)
    if url.get_backend_name() != "sqlite" or _is_sqlite_memory(database_url):
        return database_url

    db_path = Path(url.database)
    if not db_path.is_absolute():
        db_path = db_path.resolve()
    return f"sqlite:///{db_path.as_posix()}"


def is_production_database_url(database_url: str) -> bool:
    """Return True if database_url points to the production SQLite file."""
    url = make_url(database_url)
    if url.get_backend_name() != "sqlite" or _is_sqlite_memory(database_url):
        return False
    db_path = Path(url.database)
    normalized = db_path.as_posix()
    return normalized == PRODUCTION_DB_PATH.as_posix() or (
        db_path.is_absolute() and db_path.resolve() == PRODUCTION_DB_PATH.resolve()
    )


def build_engine(database_url: str, *, enable_wal: bool = True) -> Engine:
    """Create a SQLAlchemy 2.x engine configured for SQLite integrity and concurrency."""
    resolved_url = normalize_database_url(database_url)
    url = make_url(resolved_url)
    is_sqlite = url.get_backend_name() == "sqlite"
    is_memory = _is_sqlite_memory(resolved_url)

    connect_args: dict[str, Any] = {}
    if is_sqlite:
        connect_args["check_same_thread"] = False
        connect_args["timeout"] = 5.0

    engine = create_engine(
        resolved_url,
        connect_args=connect_args,
        future=True,
    )

    if is_sqlite:

        @event.listens_for(engine, "connect")
        def _set_sqlite_pragmas(dbapi_connection: Any, _connection_record: Any) -> None:
            cursor = dbapi_connection.cursor()
            try:
                cursor.execute("PRAGMA foreign_keys=ON")
                cursor.execute("PRAGMA busy_timeout=5000")
                if enable_wal and not is_memory:
                    cursor.execute("PRAGMA journal_mode=WAL")
                    cursor.execute("PRAGMA synchronous=NORMAL")
            finally:
                cursor.close()

    return engine


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(
        bind=engine,
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
        class_=Session,
    )


_engine: Engine | None = None
_session_factory: sessionmaker[Session] | None = None


def get_engine() -> Engine:
    global _engine
    if _engine is None:
        settings = get_settings()
        _engine = build_engine(settings.database_url)
    return _engine


def get_session_factory() -> sessionmaker[Session]:
    global _session_factory
    if _session_factory is None:
        _session_factory = create_session_factory(get_engine())
    return _session_factory


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a transactional SQLAlchemy session."""
    session = get_session_factory()()
    try:
        yield session
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
