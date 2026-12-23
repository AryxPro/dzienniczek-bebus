from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_csrf
from app.config import Settings, get_settings
from app.db.session import get_db
from app.models.user import User
from app.models.user_session import UserSession
from app.services.rate_limit import LoginRateLimiter
from app.services.security import (
    constant_time_equals,
    generate_csrf_token,
    generate_session_token,
    hash_password,
    hash_session_token,
    normalize_username,
    verify_password,
)

router = APIRouter(prefix="/auth", tags=["auth"])

login_rate_limiter = LoginRateLimiter(max_attempts=5, window_seconds=300)


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


class SetupRequest(BaseModel):
    setup_token: str = Field(min_length=1, max_length=256)
    password: str = Field(min_length=10, max_length=256)


class UserResponse(BaseModel):
    id: int
    username: str
    display_name: str | None
    is_admin: bool
    has_health_flag: bool


class SetupStatusResponse(BaseModel):
    needs_setup: bool


def _user_to_response(user: User) -> UserResponse:
    return UserResponse(
        id=user.id,
        username=user.username,
        display_name=user.display_name,
        is_admin=user.is_admin,
        has_health_flag=user.has_health_flag,
    )


def _set_auth_cookies(
    response: Response,
    *,
    settings: Settings,
    raw_session_token: str,
    csrf_token: str,
) -> None:
    response.set_cookie(
        key=settings.session_cookie_name,
        value=raw_session_token,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
        path="/",
        max_age=settings.session_ttl_seconds,
    )
    response.set_cookie(
        key=settings.csrf_cookie_name,
        value=csrf_token,
        httponly=False,
        samesite="lax",
        secure=settings.cookie_secure,
        path="/",
        max_age=settings.session_ttl_seconds,
    )


def _clear_auth_cookies(response: Response, *, settings: Settings) -> None:
    response.delete_cookie(
        key=settings.session_cookie_name,
        path="/",
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
    )
    response.delete_cookie(
        key=settings.csrf_cookie_name,
        path="/",
        httponly=False,
        samesite="lax",
        secure=settings.cookie_secure,
    )


@router.get("/setup-status", response_model=SetupStatusResponse)
def get_setup_status(db: Session = Depends(get_db)) -> SetupStatusResponse:
    admin_count = db.scalar(
        select(func.count()).select_from(User).where(User.is_admin.is_(True))
    )
    return SetupStatusResponse(needs_setup=(admin_count == 0))


@router.post("/setup", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def setup_first_admin(
    payload: SetupRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> UserResponse:
    if not settings.setup_token:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="SETUP_TOKEN nie jest skonfigurowany.",
        )

    admin_count = db.scalar(
        select(func.count()).select_from(User).where(User.is_admin.is_(True))
    )
    if admin_count and admin_count > 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Konfiguracja początkowa została już zakończona.",
        )

    if not constant_time_equals(payload.setup_token, settings.setup_token):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Nieprawidłowy token konfiguracji.",
        )

    admin_user = User(
        username=normalize_username("Bebus"),
        display_name="Bebus",
        password_hash=hash_password(payload.password),
        is_admin=True,
        is_active=True,
    )
    db.add(admin_user)
    db.commit()
    db.refresh(admin_user)
    return _user_to_response(admin_user)


@router.post("/login", response_model=UserResponse)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> UserResponse:
    try:
        normalized_username = normalize_username(payload.username)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    client_ip = request.client.host if request.client else "unknown"
    rate_key = f"{client_ip}:{normalized_username}"

    if login_rate_limiter.is_limited(rate_key):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Zbyt wiele nieudanych prób logowania. Spróbuj ponownie później.",
        )

    user = db.scalar(select(User).where(User.username == normalized_username))
    if user is None or not user.is_active or not verify_password(payload.password, user.password_hash):
        login_rate_limiter.record_failure(rate_key)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Nieprawidłowy login lub hasło.",
        )

    login_rate_limiter.reset(rate_key)

    raw_session_token = generate_session_token()
    csrf_token = generate_csrf_token()
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(seconds=settings.session_ttl_seconds)

    session_row = UserSession(
        session_token_hash=hash_session_token(raw_session_token, settings.secret_key),
        user_id=user.id,
        csrf_token=csrf_token,
        expires_at=expires_at,
    )
    db.add(session_row)
    db.commit()

    _set_auth_cookies(
        response,
        settings=settings,
        raw_session_token=raw_session_token,
        csrf_token=csrf_token,
    )
    return _user_to_response(user)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    response: Response,
    session_row: UserSession = Depends(require_csrf),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> None:
    session_row.revoked_at = datetime.now(timezone.utc)
    db.add(session_row)
    db.commit()
    _clear_auth_cookies(response, settings=settings)


@router.get("/me", response_model=UserResponse)
def get_me(current_user: User = Depends(get_current_user)) -> UserResponse:
    return _user_to_response(current_user)
