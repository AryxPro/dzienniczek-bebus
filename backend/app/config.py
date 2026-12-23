from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Dzienniczek Bebuś"
    environment: str = "production"
    groq_api_key: str = ""
    groq_vision_model: str = "qwen/qwen3.8-27b"
    groq_text_model: str = "openai/gpt-oss-20b"
    secret_key: str = ""
    setup_token: str = ""
    database_url: str = "sqlite:////app/data/app.db"
    tz: str = "Europe/Warsaw"
    static_dir: str = ""
    session_cookie_name: str = "bebus_session"
    csrf_cookie_name: str = "bebus_csrf"
    session_ttl_seconds: int = 60 * 60 * 24 * 14
    cookie_secure: bool = True
    login_rate_limit_attempts: int = 5
    login_rate_limit_window_seconds: int = 300

    def validate_runtime_secrets(self) -> None:
        if self.environment.lower() == "production":
            if not self.secret_key or len(self.secret_key.strip()) < 32:
                raise ValueError(
                    "SECRET_KEY must be set and at least 32 characters long in production."
                )


@lru_cache
def get_settings() -> Settings:
    return Settings()
