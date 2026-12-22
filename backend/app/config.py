from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application configuration loaded from environment variables."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Twiggy Genie"
    database_url: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/twiggy"
    secret_key: str = "dev-secret-key-change-in-production"
    access_token_expire_minutes: int = 60

    llm_provider: str = "gemini"
    llm_model: str = "gemini-2.5-flash"
    gemini_api_key: str = ""
    groq_api_key: str = ""
    daily_llm_spend_cap_usd: float = 2.0

    avg_delivery_speed_kmph: float = 24.0
    high_value_threshold_paise: int = 200_000
    confirmation_ttl_seconds: int = 300


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
