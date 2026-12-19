from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


PROJECT_ROOT = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    """Centralized EnterpriseIQ application configuration."""

    app_name: str = "EnterpriseIQ"
    app_version: str = "0.1.0"
    app_env: str = "development"
    api_access_profile: Literal["local_demo", "private_staging"] = "local_demo"
    staging_username: SecretStr | None = None
    staging_password: SecretStr | None = None

    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "gemma2:2b"

    llm_temperature: float = Field(
        default=0.0, ge=0.0, le=2.0
    )
    llm_timeout_seconds: int = Field(
        default=120, gt=0
    )

    database_path: Path = Path(
        "data/processed/enterprise.db"
    )
    sql_max_rows: int = Field(
        default=1000, gt=0, le=10000
    )

    embedding_model: str = (
        "sentence-transformers/all-MiniLM-L6-v2"
    )
    rag_top_k: int = Field(default=5, gt=0)

    api_host: str = "127.0.0.1"
    api_port: int = Field(
        default=8000, ge=1, le=65535
    )

    log_level: str = "INFO"

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    @property
    def resolved_database_path(self) -> Path:
        """Return an absolute database path."""
        if self.database_path.is_absolute():
            return self.database_path

        return PROJECT_ROOT / self.database_path


settings = Settings()
