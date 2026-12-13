from functools import lru_cache
from pathlib import Path
from typing import List, Optional

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Environment (or backend/.env). The Gemini key is read here and never logged or returned."""

    ENGINE_DIR: Path = REPO / "engine"
    MIRA_DATA: Path = REPO / "kit" / "Mira" / "data"
    RENEWAL_DIR: Path = REPO / "renewal"
    RENEWAL_DATA: Path = REPO / "kit" / "Renewal" / "data"
    GEMINI_API_KEY: Optional[str] = Field(default=None, repr=False)
    GEMINI_MODEL: Optional[str] = None
    CORS_ORIGINS: List[str] = ["http://localhost:3000"]
    CHIEF_LOG_TURNS: bool = False
    CHIEF_LOG_DIR: Path = REPO / "backend" / "logs"

    model_config = SettingsConfigDict(env_file=REPO / "backend" / ".env", extra="ignore")

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        """Allow a comma-separated list in the environment as well as JSON."""
        if isinstance(value, str) and not value.strip().startswith("["):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()
