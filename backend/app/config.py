"""Application settings, read from environment variables or backend/.env."""

import os

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Database (PostgreSQL in normal use; SQLite works for quick local tests)
    database_url: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/seo_audit"

    @field_validator("database_url")
    @classmethod
    def use_async_driver(cls, url: str) -> str:
        """Hosting providers give postgres:// or postgresql:// addresses; add the driver."""
        for prefix in ("postgres://", "postgresql://"):
            if url.startswith(prefix):
                return "postgresql+asyncpg://" + url[len(prefix):]
        return url

    # Single-server hosting (the root Dockerfile)
    static_dir: str = ""  # built dashboard to serve; empty when it is served separately
    run_worker_in_api: bool = False  # run audits inside the API process

    # Crawl limits
    max_pages: int = 200
    max_depth: int = 5
    crawl_concurrency: int = 4
    link_concurrency: int = 8  # links checked at once; cheap, as no browser is needed
    request_timeout_seconds: float = 20
    audit_timeout_seconds: int = 1800
    crawl_delay_ms: int = 250
    user_agent: str = "SEOAuditBot/1.0"
    allow_private_networks: bool = False

    # API
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]

    # Accounts
    allow_registration: bool = True
    session_days: int = 14
    cookie_secure: bool = False  # set to true when served over HTTPS
    max_audits_per_hour: int = 30

    # Email alerts (leave smtp_host empty to only log them)
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    smtp_starttls: bool = True
    # Alternative for hosts that block mail ports: send through Brevo's HTTPS API.
    brevo_api_key: str = ""
    # Render sets RENDER_EXTERNAL_URL to the service's public address.
    app_url: str = os.environ.get("RENDER_EXTERNAL_URL", "http://localhost:5173")
    alert_score_drop: int = 5

    # Worker
    worker_poll_seconds: float = 2.0

    # Rule thresholds
    title_min_chars: int = 30
    title_max_chars: int = 60
    description_min_chars: int = 70
    description_max_chars: int = 160
    thin_content_words: int = 200
    slow_ttfb_ms: int = 800
    slow_load_ms: int = 3000
    heavy_page_bytes: int = 3_000_000
    lcp_warn_ms: int = 2500
    lcp_critical_ms: int = 4000
    cls_warn: float = 0.1
    cls_critical: float = 0.25
    tbt_warn_ms: int = 200
    tbt_critical_ms: int = 600


settings = Settings()
