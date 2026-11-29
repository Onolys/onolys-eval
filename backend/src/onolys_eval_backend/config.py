"""Validated eval settings, read from the service environment."""

from typing import Annotated

from onolys_eval.constants import DEFAULT_EVALUATION
from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_core import PydanticUseDefault
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

from onolys_eval_backend.constants import CELL_TIMEOUT_S, ROUTER_ALLOWED_FAILS, ROUTER_COOLDOWN_S

_FALLBACKS = {
    "AUTH_PROJECT": "GCP_PROJECT", "GCP_PROJECT": "AUTH_PROJECT",
    "TASKS_OIDC_AUDIENCE": "WORKER_URL",
}


class EvalConfig(BaseSettings):
    """Read from the service environment; keyword arguments (tests) win over it.

    Empty environment variables count as unset. `AUTH_PROJECT` and `GCP_PROJECT` fall back to each
    other, and `TASKS_OIDC_AUDIENCE` to `WORKER_URL`.
    """

    model_config = SettingsConfigDict(
        frozen=True, populate_by_name=True, extra="ignore", str_strip_whitespace=True,
        hide_input_in_errors=True, env_ignore_empty=True,
    )

    auth_project: str = Field(min_length=1, validation_alias="AUTH_PROJECT")
    allowed_emails: Annotated[frozenset[str], NoDecode] = Field(
        min_length=1, validation_alias="EVAL_ALLOWED_EMAILS"
    )
    cors_origins: Annotated[tuple[str, ...], NoDecode] = Field(
        default=(), validation_alias="CORS_ORIGINS"
    )
    environment: str = Field(min_length=1, validation_alias="ENV")
    project: str = Field(min_length=1, validation_alias="GCP_PROJECT")
    region: str = Field(min_length=1, validation_alias="REGION")
    datasets_bucket: str = Field(min_length=1, validation_alias="DATASETS_BUCKET")
    audio_bucket: str = Field(default="", validation_alias="AUDIO_BUCKET")
    uid_hmac_key: SecretStr = Field(min_length=1, validation_alias="UID_HMAC_KEY")
    tasks_queue: str = Field(min_length=1, validation_alias="TASKS_QUEUE")
    tasks_sa: str = Field(min_length=1, validation_alias="TASKS_SA")
    service_url: str = Field(min_length=1, validation_alias="SERVICE_URL")
    worker_url: str = Field(min_length=1, validation_alias="WORKER_URL")
    task_audience: str = Field(min_length=1, validation_alias="TASKS_OIDC_AUDIENCE")
    default_preset: str = Field(min_length=1, validation_alias="DEFAULT_PRESET")
    routes_file: str = Field(min_length=1, validation_alias="ROUTES_FILE")
    prod_engine: str = Field(default=DEFAULT_EVALUATION, validation_alias="PROD_ENGINE")
    git_sha: str = Field(default="dev", validation_alias="GIT_SHA")
    max_per_provider: int = Field(default=2, ge=1, validation_alias="EVAL_MAX_PER_PROVIDER")
    internal_retries: int = Field(default=1, ge=0, validation_alias="EVAL_INTERNAL_RETRIES")
    cell_timeout_s: float = Field(
        default=CELL_TIMEOUT_S, gt=0, validation_alias="EVAL_CELL_TIMEOUT_S"
    )
    router_allowed_fails: int = Field(
        default=ROUTER_ALLOWED_FAILS, ge=0, validation_alias="EVAL_ROUTER_ALLOWED_FAILS"
    )
    router_cooldown_s: float = Field(
        default=ROUTER_COOLDOWN_S, ge=0, validation_alias="EVAL_ROUTER_COOLDOWN_S"
    )
    fake_blob_dir: str = Field(default="", validation_alias="FAKE_BLOB_DIR")
    fake_blob_base_url: str = Field(default="", validation_alias="FAKE_BLOB_BASE_URL")
    blob_signer_email: str = Field(default="", validation_alias="BLOB_SIGNER_EMAIL")

    @model_validator(mode="before")
    @classmethod
    def fall_back(cls, data):
        if not isinstance(data, dict):
            return data
        data = dict(data)
        for name, fallback in _FALLBACKS.items():
            if not str(data.get(name) or "").strip() and data.get(fallback) is not None:
                data[name] = data[fallback]
        return data

    @model_validator(mode="after")
    def cloud_requires_audio_bucket(self):
        if not self.is_local and not self.audio_bucket:
            raise ValueError("AUDIO_BUCKET is required")
        return self

    @property
    def is_local(self) -> bool:
        """Local dev and tests use in-process queues and a local blob folder."""
        return self.environment in {"local", "test"}

    @field_validator("allowed_emails", mode="before")
    @classmethod
    def parse_allowlist(cls, value):
        if isinstance(value, str):
            return frozenset(e.strip().lower() for e in value.split(",") if e.strip())
        return value

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, value):
        if isinstance(value, str):
            value = tuple(origin.strip() for origin in value.split(",") if origin.strip())
        if any("*" in origin or origin == "null" for origin in value):
            raise ValueError("CORS_ORIGINS must list exact origins (no wildcards)")
        return value

    @field_validator("max_per_provider", "internal_retries", mode="before")
    @classmethod
    def blank_uses_default(cls, value):
        if isinstance(value, str) and not value.strip():
            raise PydanticUseDefault()
        return value

    @field_validator("service_url", "worker_url", "task_audience")
    @classmethod
    def normalize_url(cls, value):
        return value.rstrip("/")
