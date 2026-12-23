from datetime import datetime, timezone

from fastapi import Cookie, Depends, Header, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db.session import get_db
from app.models.user import User
from app.models.user_session import UserSession
from app.services.security import constant_time_equals, hash_session_token


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def get_current_session(
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    session_cookie: str | None = Cookie(default=None, alias="bebus_session"),
) -> UserSession:
    if not session_cookie:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Wymagane logowanie.",
        )

    token_hash = hash_session_token(session_cookie, settings.secret_key)
    session_row = db.scalar(
        select(UserSession).where(UserSession.session_token_hash == token_hash)
    )
    if session_row is None or session_row.revoked_at is not None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Sesja wygasła lub została unieważniona.",
        )

    now = datetime.now(timezone.utc)
    if _ensure_utc(session_row.expires_at) <= now:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Sesja wygasła.",
        )

    return session_row


def get_current_user(
    db: Session = Depends(get_db),
    session_row: UserSession = Depends(get_current_session),
) -> User:
    user = db.get(User, session_row.user_id)
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Konto jest nieaktywne.",
        )
    return user


def require_csrf(
    session_row: UserSession = Depends(get_current_session),
    csrf_cookie: str | None = Cookie(default=None, alias="bebus_csrf"),
    csrf_header: str | None = Header(default=None, alias="X-CSRF-Token"),
) -> UserSession:
    if not csrf_cookie or not csrf_header:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Brak tokenu CSRF.",
        )
    if not (
        constant_time_equals(csrf_cookie, csrf_header)
        and constant_time_equals(csrf_header, session_row.csrf_token)
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Nieprawidłowy token CSRF.",
        )
    return session_row
