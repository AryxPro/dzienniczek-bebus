from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Dzienniczek Bebuś"
    groq_api_key: str = ""
    groq_vision_model: str = "qwen/qwen3.8-27b"
    groq_text_model: str = "openai/gpt-oss-20b"
    secret_key: str = ""
    setup_token: str = ""
    database_url: str = "sqlite:///./data/app.db"
    tz: str = "Europe/Warsaw"
    static_dir: str = ""


@lru_cache
def get_settings() -> Settings:
    return Settings()
