from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # Database
    database_url: str
    postgres_db: str = "tgmonitor"
    postgres_user: str = "postgres"
    postgres_password: str = "changeme"

    # Redis
    redis_url: str = "redis://redis:6379/0"

    # Telegram API (Telethon — Phase 1)
    telegram_api_id: int = 0
    telegram_api_hash: str = ""

    # Bot
    telegram_bot_token: str = ""

    # Admins — comma-separated Telegram user IDs
    admin_user_ids: str = ""

    # Operator error alerts
    operator_chat_id: int | None = None
    env: str = "development"

    # Gemini (Phase 1)
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash-lite"

    # Service identifier (set per-process: "backend" or "bot")
    service_name: str = "backend"

    # Log level
    log_level: str = "INFO"

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    @property
    def admin_ids(self) -> list[int]:
        return [int(x.strip()) for x in self.admin_user_ids.split(",") if x.strip()]

    @property
    def is_production(self) -> bool:
        return self.env.lower() == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()
