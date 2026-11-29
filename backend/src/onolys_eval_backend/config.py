"""Explicit deployment settings; eval always enforces the allowlist."""

from collections.abc import Mapping
from typing import Any

from onolys_api.config import Settings
from onolys_engine_core.errors import ConfigError
from pydantic import Field, ValidationError, ValidationInfo, field_validator
from pydantic_core import PydanticUseDefault
from pydantic_settings import BaseSettings, PydanticBaseSettingsSource, SettingsConfigDict

REMOVED_ENV = (
    "EVAL_AUTH",
    "EVAL_AUTH_PROJECT",
    "EVAL_CORS_ORIGINS",
)


class EvalConfig(BaseSettings):
    model_config = SettingsConfigDict(
        frozen=True,
        populate_by_name=True,
        extra="ignore",
        str_strip_whitespace=True,
        arbitrary_types_allowed=True,
        hide_input_in_errors=True,
    )

    auth_project: str = Field(min_length=1, validation_alias="AUTH_PROJECT")
    allowed_emails: frozenset[str] = Field(min_length=1, validation_alias="EVAL_ALLOWED_EMAILS")
    environment: str
    project: str
    datasets_bucket: str = Field(min_length=1, validation_alias="DATASETS_BUCKET")
    settings: Settings
    tasks_queue: str = Field(min_length=1, validation_alias="TASKS_QUEUE")
    tasks_sa: str = Field(min_length=1, validation_alias="TASKS_SA")
    service_url: str = Field(min_length=1, validation_alias="SERVICE_URL")
    task_audience: str = Field(default="", validation_alias="TASKS_OIDC_AUDIENCE")
    prod_engine: str
    default_preset: str = Field(min_length=1, validation_alias="DEFAULT_PRESET")
    routes_file: str = Field(min_length=1, validation_alias="ROUTES_FILE")
    firestore_database: str = Field(min_length=1, validation_alias="FIRESTORE_DATABASE")
    eval_owner_uid: str = Field(default="eval", validation_alias="EVAL_OWNER_UID")
    max_per_provider: int = Field(default=2, ge=1, validation_alias="EVAL_MAX_PER_PROVIDER")
    provider_fail_limit: int = Field(default=5, ge=1, validation_alias="EVAL_PROVIDER_FAIL_LIMIT")
    overload_max_wait_s: int = Field(default=300, ge=0, validation_alias="EVAL_OVERLOAD_MAX_WAIT_S")
    internal_retries: int = Field(default=1, ge=0, validation_alias="EVAL_INTERNAL_RETRIES")

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        # The app supplies its complete environment; ambient env and dotenv must not fill gaps.
        return (init_settings,)

    @field_validator("allowed_emails", mode="before")
    @classmethod
    def parse_allowlist(cls, value: Any) -> Any:
        if isinstance(value, str):
            return frozenset(email.strip().lower() for email in value.split(",") if email.strip())
        return value

    @field_validator(
        "eval_owner_uid", "max_per_provider", "provider_fail_limit",
        "overload_max_wait_s", "internal_retries", mode="before",
    )
    @classmethod
    def blank_uses_default(cls, value: Any) -> Any:
        if isinstance(value, str) and not value.strip():
            raise PydanticUseDefault()
        return value

    @field_validator("service_url")
    @classmethod
    def normalize_service_url(cls, value: str) -> str:
        return value.rstrip("/")

    @field_validator("task_audience")
    @classmethod
    def default_task_audience(cls, value: str, info: ValidationInfo) -> str:
        return value or info.data.get("service_url", "")

    @property
    def audio_bucket(self) -> str:
        """Return the api upload bucket; fail closed when it is unset."""
        if not self.settings.audio_bucket:
            raise ConfigError("AUDIO_BUCKET is required")
        return self.settings.audio_bucket

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> "EvalConfig":
        stale = [name for name in REMOVED_ENV if name in env]
        if stale:
            raise ConfigError(f"Removed settings, use AUTH_PROJECT/CORS_ORIGINS: {sorted(stale)}")
        if env.get("AUTH_MODE", "idp").strip().lower() != "idp":
            raise ConfigError("Eval requires AUTH_MODE=idp in every environment")
        auth_project = (env.get("AUTH_PROJECT") or env.get("GCP_PROJECT") or "").strip()
        if not auth_project:
            raise ConfigError("AUTH_PROJECT (or GCP_PROJECT) is required")
        # Eval has no voice relay. Compose the api's worker settings even when Terraform
        # sets SERVICE_MODE=api, which would otherwise require VOICE_URL.
        settings = Settings.from_env(
            {**env, "SERVICE_MODE": "worker", "AUTH_PROJECT": auth_project}
        )
        if not settings.eval_mode:
            raise ConfigError("EVAL_MODE=true is required: the eval backend refuses to start")
        try:
            return cls(**{
                **{name: value for name, value in env.items() if name.isupper()},
                "AUTH_PROJECT": auth_project,
                "environment": settings.env,
                "project": (env.get("GCP_PROJECT") or auth_project).strip(),
                "settings": settings,
                "prod_engine": settings.prod_engine,
            })
        except ValidationError as exc:
            raise ConfigError(str(exc)) from None
