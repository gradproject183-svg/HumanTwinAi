"""Application settings, read from environment variables (see the repository's .env.example)."""

from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# services/api/app/core/config.py -> repository root (in Docker the KG and data paths come from the environment)
_parents = Path(__file__).resolve().parents
REPO_ROOT = _parents[4] if len(_parents) > 4 else Path("/")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=None, extra="ignore")

    app_env: Literal["development", "test", "production"] = "development"
    database_url: str = "postgresql+asyncpg://humantwin:humantwin@localhost:5432/humantwin"
    redis_url: str = "redis://localhost:6379/0"

    s3_endpoint: str = "http://localhost:9000"
    s3_public_endpoint: str | None = None  # endpoint the phone uses for signed URLs; defaults to s3_endpoint
    s3_access_key: str = "change-me"
    s3_secret_key: str = "change-me"  # noqa: S105 - placeholder, real value only in .env
    s3_bucket: str = "humantwin-photos"
    s3_region: str = "us-east-1"
    signed_url_seconds: int = Field(default=300, ge=30, le=3600)

    jwt_secret: str = "change-me"  # noqa: S105 - placeholder, real value only in .env
    access_token_minutes: int = Field(default=15, ge=1, le=60)
    refresh_token_days: int = Field(default=30, ge=1, le=90)
    # Rate limits on the auth endpoints (per client address, per minute) and failed sign-ins per email (15 min)
    auth_rate_limit_per_minute: int = Field(default=20, ge=1)
    login_failures_per_email: int = Field(default=10, ge=1)

    kg_path: Path = REPO_ROOT / "services" / "kg"
    kg_enabled: bool = True
    fdc_data_dir: Path = REPO_ROOT / "data" / "fdc"
    science_data_dir: Path = REPO_ROOT / "data" / "science"  # Dietary Reference Intake values (INC-04)

    meal_analyzer: Literal["ollama", "groq", "none"] = "none"
    groq_api_key: str | None = None
    groq_model: str = "qwen/qwen3.8-27b"  # Groq preview model (checked 2026-12-18); may be withdrawn at short notice
    groq_base_url: str = "https://api.groq.com/openai/v1"
    ollama_url: str | None = None
    ollama_model: str = "qwen3.5:9b"  # chosen by the INC-03 evaluation (docs/evaluation)
    analysis_timeout_s: int = Field(default=30, ge=5, le=300)  # NFR02: photo analysis budget
    recommendation_timeout_s: int = Field(default=60, ge=5, le=300)  # NFR02: recommendation budget
    draft_photo_hours: int = Field(default=24, ge=1)  # photos of abandoned drafts are deleted after this
    # Reads quick-add sentences the fixed rules cannot (INC-05). It proposes; the user confirms. Never used for safety
    llm_provider: Literal["ollama", "groq"] | None = None
    llm_model: str | None = None  # defaults to the photo model of the same provider
    assistant_timeout_s: int = Field(default=12, ge=2, le=60)
    llm_api_key: str | None = None
    llm_enabled: bool = False
    simulation_enabled: bool = True

    privacy_contact: str | None = None  # shown in the privacy notice (NFR09); blank = the notice says it is not set

    job_default_timeout_s: int = 60
    cors_origins: list[str] = ["*"]

    @field_validator(
        "kg_path",
        "fdc_data_dir",
        "science_data_dir",
        "s3_public_endpoint",
        "groq_api_key",
        "ollama_url",
        "llm_provider",
        "llm_model",
        "llm_api_key",
        "privacy_contact",
        mode="before",
    )
    @classmethod
    def _blank_means_default(cls, value: Any, info: Any) -> Any:
        """A blank line in .env (KG_PATH=) means "use the default", not an empty path."""
        if isinstance(value, str) and not value.strip():
            return cls.model_fields[info.field_name].get_default(call_default_factory=True)
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()
