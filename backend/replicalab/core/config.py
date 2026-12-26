"""Runtime configuration. Every value can be set with a REPLICALAB_ environment variable."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="REPLICALAB_", env_file=ROOT / ".env", extra="ignore", frozen=True
    )

    environment: Literal["development", "testing", "staging", "production"] = "development"
    database_url: str = f"sqlite:///{ROOT / 'var' / 'replicalab.db'}"
    storage_dir: Path = ROOT / "var" / "storage"
    runtime_dir: Path = ROOT / "var" / "runtime"
    allowed_origins: list[str] = ["http://localhost:3000"]

    # Sessions
    session_hours: int = Field(default=72, ge=1, le=24 * 30)
    cookie_secure: bool = False
    registration_open: bool = True

    # Limits
    max_paper_bytes: int = 25 * 1024 * 1024
    max_dataset_bytes: int = 50 * 1024 * 1024
    max_archive_bytes: int = 50 * 1024 * 1024
    max_archive_unpacked_bytes: int = 200 * 1024 * 1024
    max_archive_files: int = 5000
    max_paper_pages: int = 120
    pdf_timeout_seconds: int = 120
    pdf_memory_mb: int = 1024
    rate_limit_per_minute: int = 600
    auth_rate_limit_per_minute: int = 20

    # Sandbox. "docker" is the supported isolation boundary. "process" runs only the
    # built-in templates in a child process and exists for development without Docker.
    sandbox: Literal["docker", "process"] = "docker"
    docker_binary: str = "docker"
    runner_image: str = "replicalab/runner-sklearn:1.2.0"
    torch_runner_image: str = "replicalab/runner-torch:1.2.0"
    worker_cpu: float = Field(default=2.0, gt=0)
    worker_memory_mb: int = Field(default=4096, ge=256)
    worker_concurrency: int = Field(default=1, ge=1, le=16)
    worker_poll_seconds: float = 1.0
    lease_seconds: int = Field(default=60, ge=5)

    # Default quotas, copied to each new organization
    default_max_concurrent_runs: int = 2
    default_monthly_cpu_seconds: int = 36_000
    default_monthly_llm_tokens: int = 1_000_000

    # Research providers. The contact address is sent to polite API pools when present.
    contact_email: str = ""
    github_token: SecretStr = SecretStr("")
    kaggle_username: str = ""
    kaggle_key: SecretStr = SecretStr("")
    http_timeout_seconds: float = 20.0

    # Optional language model, any server that implements POST /chat/completions
    llm_base_url: str = ""
    llm_model: str = ""
    llm_api_key: SecretStr = SecretStr("")
    llm_timeout_seconds: float = 90.0
    llm_pricing_file: Path = ROOT / "config" / "llm_pricing.yaml"

    @model_validator(mode="after")
    def _production_rules(self) -> Settings:
        if self.environment in {"staging", "production"}:
            if self.sandbox != "docker":
                raise ValueError("The process sandbox is for development only; use docker.")
            if not self.cookie_secure:
                raise ValueError("REPLICALAB_COOKIE_SECURE must be true outside development.")
            if self.database_url.startswith("sqlite"):
                raise ValueError("Use PostgreSQL outside development.")
        return self

    @property
    def llm_configured(self) -> bool:
        return bool(self.llm_base_url and self.llm_model)


@lru_cache
def get_settings() -> Settings:
    return Settings()
