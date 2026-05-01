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

    # Gemini (Phase 1 — required for INF-03; classification pipeline)
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash-lite"

    # Telethon session (Phase 1 — non-interactive auth in containers)
    telegram_session_name: str = "tgmonitor"
    telegram_session_string: str = ""

    # Poller intervals (Phase 1)
    poller_interval_sec: int = 300
    poller_jitter_sec: int = 30
    poller_backfill_default: int = 50
    poller_max_concurrent: int = 1
    flood_sleep_threshold: int = 0  # 0 = surface FloodWait, do not auto-sleep

    # Classification pipeline (Phase 2)
    classification_batch_size: int = 50
    classification_loop_interval_sec: int = 120
    classification_loop_jitter_sec: int = 15
    confidence_reject_threshold: float = 0.5  # below this → status=rejected, fields stored nullable (CLS-04)
    gemini_request_timeout_sec: int = 30

    # Matching loop (Phase 3)
    matching_loop_interval_sec: int = 300
    matching_loop_jitter_sec: int = 15
    matching_batch_size: int = 100

    # Delivery loop (Phase 4)
    delivery_loop_interval_sec: int = 30
    delivery_loop_batch_size: int = 50

    # Dispatcher reliability (Phase 5)
    token_bucket_rate: int = 25                # tokens per second (DEL-03)
    max_delivery_retries: int = 3              # per-item retry cap on 429 (DEL-04)
    digest_check_interval_sec: int = 60        # digest loop tick (DEL-02)
    delivery_rate_limit_per_sec: int = 25
    delivery_retry_max_attempts: int = 5
    delivery_retry_default_after_sec: int = 1
    digest_loop_interval_sec: int = 30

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
