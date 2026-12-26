from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def _parse_bool(value: str | None, default: bool) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _parse_origins(value: str | None) -> list[str]:
    if not value:
        return [
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:4173",
            "http://localhost:8080",
        ]
    return [o.strip() for o in value.split(",") if o.strip()]


@dataclass
class Settings:
    mongodb_url: str = field(default_factory=lambda: os.getenv("MONGODB_URL", "mongodb://localhost:27017"))
    mongodb_db: str = field(default_factory=lambda: os.getenv("MONGODB_DB", "krikbuzz"))
    use_sqlite_fallback: bool = field(default_factory=lambda: _parse_bool(os.getenv("USE_SQLITE_FALLBACK"), True))
    sqlite_path: str = field(
        default_factory=lambda: os.getenv("SQLITE_PATH", str(BASE_DIR / "data" / "krikbuzz.db"))
    )

    jwt_secret: str = field(
        default_factory=lambda: os.getenv("JWT_SECRET", "krikbuzz-dev-secret-change-in-production")
    )
    jwt_expire_hours: int = field(default_factory=lambda: int(os.getenv("JWT_EXPIRE_HOURS", "24")))
    admin_email: str = field(default_factory=lambda: os.getenv("ADMIN_EMAIL", "admin@krikbuzz.live"))
    admin_password: str = field(default_factory=lambda: os.getenv("ADMIN_PASSWORD", "AdminPass123!"))
    admin_name: str = field(default_factory=lambda: os.getenv("ADMIN_NAME", "Match Admin"))

    redis_url: str = field(default_factory=lambda: os.getenv("REDIS_URL", "").strip())

    enable_simulator: bool = field(default_factory=lambda: _parse_bool(os.getenv("ENABLE_SIMULATOR"), True))
    sim_interval_seconds: float = field(default_factory=lambda: float(os.getenv("SIM_INTERVAL_SECONDS", "2.5")))
    demo_match_overs: int = field(default_factory=lambda: int(os.getenv("DEMO_MATCH_OVERS", "5")))
    demo_cycle_pause_seconds: float = field(
        default_factory=lambda: float(os.getenv("DEMO_CYCLE_PAUSE_SECONDS", "5.0"))
    )

    gemini_api_key: str = field(default_factory=lambda: os.getenv("GEMINI_API_KEY", "").strip())
    gemini_model: str = field(default_factory=lambda: os.getenv("GEMINI_MODEL", "gemini-2.0-flash").strip())
    groq_api_key: str = field(default_factory=lambda: os.getenv("GROQ_API_KEY", "").strip())
    groq_model: str = field(default_factory=lambda: os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile").strip())
    openrouter_api_key: str = field(default_factory=lambda: os.getenv("OPENROUTER_API_KEY", "").strip())
    openrouter_model: str = field(
        default_factory=lambda: os.getenv("OPENROUTER_MODEL", "meta-llama/llama-3.3-70b-instruct:free").strip()
    )
    openai_api_key: str = field(default_factory=lambda: os.getenv("OPENAI_API_KEY", "").strip())
    openai_base_url: str = field(
        default_factory=lambda: os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").strip()
    )
    openai_model: str = field(default_factory=lambda: os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip())

    cors_origins: list[str] = field(default_factory=lambda: _parse_origins(os.getenv("CORS_ORIGINS")))
    instance_id: str = field(default_factory=lambda: os.getenv("INSTANCE_ID", f"api-{os.getpid()}"))

    chat_rate_limit_max: int = field(default_factory=lambda: int(os.getenv("CHAT_RATE_LIMIT_MAX", "5")))
    chat_rate_limit_window_seconds: int = field(
        default_factory=lambda: int(os.getenv("CHAT_RATE_LIMIT_WINDOW_SECONDS", "10"))
    )


def get_settings() -> Settings:
    return Settings()
