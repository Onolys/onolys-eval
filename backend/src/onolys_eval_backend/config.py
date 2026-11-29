"""Validated eval settings, supplied explicitly by the service environment."""

from collections.abc import Mapping

from onolys_engine import ConfigError
from pydantic import Field, SecretStr, ValidationError, field_validator, model_validator
from pydantic_core import PydanticUseDefault
from pydantic_settings import BaseSettings, PydanticBaseSettingsSource, SettingsConfigDict

from onolys_eval_backend.constants import CELL_TIMEOUT_S, ROUTER_ALLOWED_FAILS, ROUTER_COOLDOWN_S


class EvalConfig(BaseSettings):
    model_config = SettingsConfigDict(
        frozen=True, populate_by_name=True, extra="ignore", str_strip_whitespace=True,
        hide_input_in_errors=True,
    )

    auth_project: str = Field(min_length=1, validation_alias="AUTH_PROJECT")
    allowed_emails: frozenset[str] = Field(min_length=1, validation_alias="EVAL_ALLOWED_EMAILS")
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
    prod_engine: str = Field(default="miti", validation_alias="PROD_ENGINE")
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
    adapters: str = Field(default="real", validation_alias="ADAPTERS")
    fake_blob_dir: str = Field(default="", validation_alias="FAKE_BLOB_DIR")
    fake_blob_base_url: str = Field(default="", validation_alias="FAKE_BLOB_BASE_URL")
    blob_signer_email: str = Field(default="", validation_alias="BLOB_SIGNER_EMAIL")

    @model_validator(mode="after")
    def cloud_requires_audio_bucket(self):
        if self.environment not in {"local", "test"} and not self.audio_bucket:
            raise ValueError("AUDIO_BUCKET is required")
        return self

    @property
    def env(self) -> str:
        return self.environment

    @property
    def gcp_project(self) -> str:
        return self.project

    @classmethod
    def settings_customise_sources(
        cls, settings_cls: type[BaseSettings], init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource, dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        return (init_settings,)

    @field_validator("allowed_emails", mode="before")
    @classmethod
    def parse_allowlist(cls, value):
        if isinstance(value, str):
            return frozenset(e.strip().lower() for e in value.split(",") if e.strip())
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

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> "EvalConfig":
        if env.get("AUTH_MODE", "idp").strip().lower() != "idp":
            raise ConfigError("Eval requires AUTH_MODE=idp")
        if any(name in env for name in ("EVAL_AUTH", "EVAL_AUTH_PROJECT", "EVAL_CORS_ORIGINS")):
            raise ConfigError("Use AUTH_PROJECT/CORS_ORIGINS with EVAL_ALLOWED_EMAILS")
        auth_project = (env.get("AUTH_PROJECT") or env.get("GCP_PROJECT") or "").strip()
        try:
            return cls(**{
                **{name: value for name, value in env.items() if name.isupper()},
                "AUTH_PROJECT": auth_project,
                "GCP_PROJECT": (env.get("GCP_PROJECT") or auth_project).strip(),
                "TASKS_OIDC_AUDIENCE": env.get("TASKS_OIDC_AUDIENCE", "").strip()
                or env.get("WORKER_URL", "").strip(),
            })
        except ValidationError as error:
            raise ConfigError(str(error)) from None
