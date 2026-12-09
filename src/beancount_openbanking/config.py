"""Importer configuration models and YAML loading."""

from __future__ import annotations

import os
import re
from enum import Enum
from pathlib import Path
from typing import Annotated, Any, Literal

import yaml
from pydantic import AliasChoices, BaseModel, ConfigDict, Field, TypeAdapter

from .providers.base import BookingStatus, Provider
from .providers.enablebanking import EnableBankingProvider
from .providers.gocardless import GoCardlessProvider
from .utils import find_dotenv, read_dotenv

# Non-blank string: whitespace is stripped, empty (or all-whitespace)
# values are rejected by pydantic.
_NonBlankStr = Annotated[str, Field(min_length=1)]


class ProviderName(str, Enum):
    """Supported bank data providers."""

    GOCARDLESS = "gocardless"
    ENABLEBANKING = "enablebanking"


class ImportTarget(BaseModel):
    """Configuration for importing a single bank account into Beancount."""

    model_config = ConfigDict(str_strip_whitespace=True)

    id: str
    asset_account: str
    metadata: dict[str, object] = Field(default_factory=dict)
    # ``transaction_types`` is the pre-0.2 config key, kept as an alias so
    # existing YAML files keep their meaning instead of being ignored.
    booking_statuses: Annotated[
        list[BookingStatus],
        Field(
            min_length=1,
            validation_alias=AliasChoices("booking_statuses", "transaction_types"),
        ),
    ] = Field(default_factory=lambda: [BookingStatus.BOOKED, BookingStatus.PENDING])
    preferred_balance_type: str | None = None
    exclude_default_metadata: list[str] = Field(default_factory=list)
    metadata_fields: dict[str, str] | None = None
    days_back: int = 180


class ImportConfigBase(BaseModel):
    """Shared fields for importer configuration."""

    model_config = ConfigDict(str_strip_whitespace=True)

    provider: ProviderName
    currency: str = "EUR"
    accounts: Annotated[list[ImportTarget], Field(min_length=1)]


class GoCardlessConfig(ImportConfigBase):
    """Configuration for the GoCardless provider."""

    provider: Literal[ProviderName.GOCARDLESS] = ProviderName.GOCARDLESS
    secret_id: _NonBlankStr
    secret_key: _NonBlankStr
    cache_options: dict[str, object] = Field(default_factory=dict)


class EnableBankingConfig(ImportConfigBase):
    """Configuration for the Enable Banking provider."""

    provider: Literal[ProviderName.ENABLEBANKING] = ProviderName.ENABLEBANKING
    application_id: _NonBlankStr
    private_key_path: _NonBlankStr
    redirect_url: str = "http://127.0.0.1:8765/callback"
    session_store_path: str | None = None
    cache_options: dict[str, object] = Field(default_factory=dict)


ImportConfig = Annotated[
    GoCardlessConfig | EnableBankingConfig,
    Field(discriminator="provider"),
]

CONFIG_ADAPTER = TypeAdapter(ImportConfig)


def build_provider(config: ImportConfig) -> Provider:
    """Build a provider instance from a parsed ``ImportConfig``."""
    if isinstance(config, GoCardlessConfig):
        return GoCardlessProvider(
            secret_id=config.secret_id,
            secret_key=config.secret_key,
            cache_options=config.cache_options,
        )
    if isinstance(config, EnableBankingConfig):
        return EnableBankingProvider(
            application_id=config.application_id,
            private_key_path=config.private_key_path,
            redirect_url=config.redirect_url,
            session_store_path=config.session_store_path,
            cache_options=config.cache_options,
        )
    raise ValueError(f"unknown provider configuration: {type(config).__name__}")


ENV_VAR_PATTERN = re.compile(r"\$(\w+)|\$\{([^}]+)\}")


def _expand_env_vars(value: str, env: dict[str, str]) -> str:
    def replace(match: re.Match[str]) -> str:
        key = match.group(1) or match.group(2)
        return env.get(key, match.group(0))

    return ENV_VAR_PATTERN.sub(replace, value)


def _expand_config_values(value: object, env: dict[str, str]) -> Any:
    if isinstance(value, str):
        return _expand_env_vars(value, env)
    if isinstance(value, list):
        return [_expand_config_values(item, env) for item in value]
    if isinstance(value, dict):
        return {key: _expand_config_values(item, env) for key, item in value.items()}
    return value


def _resolve_env_path(config_path: Path, candidate: str) -> Path:
    path = Path(candidate).expanduser()
    if path.is_absolute():
        return path
    return (config_path.parent / path).resolve()


def _resolve_relative_path(config_path: Path, value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    if not stripped:
        return stripped
    return str(_resolve_env_path(config_path, stripped))


def _resolve_paths(config: ImportConfig, config_path: Path) -> ImportConfig:
    if isinstance(config, EnableBankingConfig):
        return config.model_copy(
            update={
                "private_key_path": _resolve_relative_path(
                    config_path,
                    config.private_key_path,
                ),
                "session_store_path": _resolve_relative_path(
                    config_path,
                    config.session_store_path,
                ),
            }
        )
    return config


def _build_env(
    config_path: Path,
    config_dict: dict[str, object],
    env_files: list[str] | None = None,
) -> dict[str, str]:
    env: dict[str, str] = {}

    default_dotenv = find_dotenv(config_path.parent)
    if default_dotenv is not None:
        env.update(read_dotenv(default_dotenv))

    configured_files = config_dict.get("env_files")
    configured_paths: list[str] = (
        [str(item) for item in configured_files]
        if isinstance(configured_files, list)
        else []
    )
    for candidate in [*configured_paths, *(env_files or [])]:
        env.update(read_dotenv(_resolve_env_path(config_path, candidate)))

    inline_env = config_dict.get("env")
    if isinstance(inline_env, dict):
        expanded_inline_env = {
            str(key): _expand_env_vars(str(value), {**env, **os.environ})
            for key, value in inline_env.items()
        }
        env.update(expanded_inline_env)

    env.update(os.environ)
    return env


def load_config(
    filepath: str,
    env_files: list[str] | None = None,
    default_provider: str | None = None,
) -> ImportConfig:
    """Load YAML config, expanding $VAR refs (.env files, inline env, os.environ).

    ``default_provider`` fills in a missing ``provider`` field.
    """
    config_path = Path(filepath)
    try:
        text = config_path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise FileNotFoundError(f"config file not found: {config_path}") from None
    try:
        raw = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        context = getattr(exc, "context", None)
        problem = getattr(exc, "problem", None) or "invalid YAML"
        detail = f"{context}: {problem}" if context else problem
        mark = getattr(exc, "problem_mark", None)
        where = f" (line {mark.line + 1}, column {mark.column + 1})" if mark else ""
        raise ValueError(f"invalid YAML in {config_path}: {detail}{where}") from exc
    if not isinstance(raw, dict):
        raise ValueError("config file must contain a YAML mapping")

    env = _build_env(config_path, raw, env_files=env_files)
    expanded: dict[str, object] = _expand_config_values(raw, env)
    expanded.pop("env", None)
    expanded.pop("env_files", None)
    if "provider" not in expanded and default_provider is not None:
        expanded["provider"] = default_provider

    config = CONFIG_ADAPTER.validate_python(expanded)
    return _resolve_paths(config, config_path)
