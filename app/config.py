"""Application settings, loaded from .env (never from the frontend)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def _bool(name: str, default: bool) -> bool:
    val = os.getenv(name)
    if val is None:
        return default
    return val.strip().lower() in {"1", "true", "yes", "on"}


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except ValueError:
        return default


@dataclass
class Settings:
    # LLM (OpenAI-compatible)
    tera_base_url: str = field(default_factory=lambda: os.getenv("TERA_BASE_URL", "https://api.tera.gw/v1").rstrip("/"))
    tera_api_key: str = field(default_factory=lambda: os.getenv("TERA_API_KEY", ""))
    tera_model: str = field(default_factory=lambda: os.getenv("TERA_MODEL", ""))
    llm_timeout: int = field(default_factory=lambda: _int("LLM_TIMEOUT_SECONDS", 90))
    agent_max_steps: int = field(default_factory=lambda: _int("AGENT_MAX_STEPS", 8))

    # Connector keys (all optional)
    hibp_api_key: str = field(default_factory=lambda: os.getenv("HIBP_API_KEY", ""))
    brave_api_key: str = field(default_factory=lambda: os.getenv("BRAVE_SEARCH_API_KEY", ""))
    github_token: str = field(default_factory=lambda: os.getenv("GITHUB_TOKEN", ""))
    user_agent: str = field(default_factory=lambda: os.getenv("HTTP_USER_AGENT", "OSINT-Agent-SelfAudit/1.0"))
    http_timeout: int = field(default_factory=lambda: _int("HTTP_TIMEOUT_SECONDS", 20))

    # App / security
    host: str = field(default_factory=lambda: os.getenv("APP_HOST", "127.0.0.1"))
    port: int = field(default_factory=lambda: _int("APP_PORT", 8000))
    access_token: str = field(default_factory=lambda: os.getenv("APP_ACCESS_TOKEN", ""))
    db_path: Path = field(default_factory=lambda: Path(os.getenv("DB_PATH", str(BASE_DIR / "data" / "osint.db"))))
    retention_days: int = field(default_factory=lambda: _int("RETENTION_DAYS", 30))
    store_raw_responses: bool = field(default_factory=lambda: _bool("STORE_RAW_RESPONSES", False))

    @property
    def llm_configured(self) -> bool:
        return bool(self.tera_api_key and self.tera_model)


settings = Settings()
