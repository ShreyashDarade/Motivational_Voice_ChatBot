"""Server settings. Provider keys are deliberately absent: each visitor brings their own."""
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="APP_", env_file=".env", extra="ignore")

    allowed_origins: str = ""  # comma separated; the app's own host is always allowed
    trust_proxy: bool = False  # read X-Forwarded-For; only behind a proxy that sets it
    redis_url: str = ""  # shared limits across instances; in-memory when empty
    metrics_token: str = ""  # when empty, /metrics answers loopback only

    requests_per_minute: int = 30
    live_per_visitor: int = 3
    live_per_instance: int = 20  # measured: a call takes about 2.7% of a core

    start_timeout_s: float = 10
    connect_timeout_s: float = 15
    max_call_s: int = 3600
    model_cache_s: int = 300

    max_history_turns: int = 40
    max_history_chars: int = 12_000
    max_message_chars: int = 4_000

    @property
    def origins(self) -> set[str]:
        return {o.strip().rstrip("/") for o in self.allowed_origins.split(",") if o.strip()}


settings = Settings()
