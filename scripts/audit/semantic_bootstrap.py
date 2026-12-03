"""Canonical, secret-free configuration for a fresh semantic audit process."""

from __future__ import annotations

import logging
import os
import sys
from contextlib import chdir
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from src.domains.agents.registry.agent_registry import AgentRegistry

_CANONICALIZED = False

_PROCESS_ENVIRONMENT = frozenset(
    {
        "PATH",
        "SYSTEMROOT",
        "WINDIR",
        "COMSPEC",
        "PATHEXT",
        "TEMP",
        "TMP",
        "TMPDIR",
        "HOME",
        "USERPROFILE",
        "APPDATA",
        "LOCALAPPDATA",
        "LANG",
        "LC_ALL",
        "TIKTOKEN_CACHE_DIR",
    }
)


def _deny_network(event: str, arguments: tuple[object, ...]) -> None:
    """An offline inventory must fail before opening a provider connection."""
    if event in {"socket.connect", "socket.getaddrinfo"}:
        raise RuntimeError("Semantic inventory must not access the network")


def canonicalize_settings() -> None:
    """Validate code defaults before any public schema freezes deployment values.

    Only use this in a fresh audit subprocess. The original settings singleton
    remains the cached object's identity; no running API configuration changes.
    """
    global _CANONICALIZED
    if any(name.startswith("src.domains.") for name in sys.modules):
        raise RuntimeError(
            "Canonical semantic audit must start before public schema imports"
        )
    root = Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(root / "apps/api"))
    sys.path.insert(0, str(root))
    import structlog
    from pydantic_settings import BaseSettings, PydanticBaseSettingsSource
    from scripts.install.envgen import generate_secrets

    structlog.configure(
        wrapper_class=structlog.make_filtering_bound_logger(logging.CRITICAL)
    )
    # Keep process paths/cache locations, never deployment settings or keys.
    environment = {
        key: value
        for key, value in os.environ.items()
        if key.upper() in _PROCESS_ENVIRONMENT
    }
    os.environ.clear()
    os.environ.update(environment)
    sys.addaudithook(_deny_network)
    secrets = generate_secrets()
    required = {
        "database_url": "postgresql+asyncpg://semantic:synthetic@127.0.0.1:5432/semantic_audit",
        "redis_url": "redis://127.0.0.1:6379/15",
        "secret_key": secrets["SECRET_KEY"],
        "fernet_key": secrets["FERNET_KEY"],
    }
    os.environ.update({key.upper(): value for key, value in required.items()})
    os.environ["ENVIRONMENT"] = "development"
    os.environ["OTEL_SDK_DISABLED"] = "true"
    # Settings constructs its singleton at import: even that first construction
    # must not read the developer's cwd/.env or inherited malformed values.
    with TemporaryDirectory(prefix="lia-semantic-audit-") as directory, chdir(
        directory
    ):
        from src.core.config import Settings, get_settings, settings

    class CodeDefaults(Settings):
        """Use Pydantic's validators/default factories, with no external sources."""

        @classmethod
        def settings_customise_sources(
            cls,
            settings_cls: type[BaseSettings],
            init_settings: PydanticBaseSettingsSource,
            env_settings: PydanticBaseSettingsSource,
            dotenv_settings: PydanticBaseSettingsSource,
            file_secret_settings: PydanticBaseSettingsSource,
        ) -> tuple[PydanticBaseSettingsSource, ...]:
            return (init_settings,)

    if {
        name for name, field in Settings.model_fields.items() if field.is_required()
    } != required.keys():
        raise ValueError("Required settings changed; supply synthetic audit inputs")
    canonical = CodeDefaults(
        _env_file=None,
        database_url=required["database_url"],
        redis_url=required["redis_url"],
        secret_key=required["secret_key"],
        fernet_key=required["fernet_key"],
    )
    for name in Settings.model_fields:
        setattr(settings, name, getattr(canonical, name))
    if get_settings() is not settings:
        raise RuntimeError("Settings singleton identity changed")
    _CANONICALIZED = True


@lru_cache(maxsize=1)
def native_registry() -> AgentRegistry:
    """Build the all-family catalogue only inside the isolated audit process."""
    if not _CANONICALIZED:
        raise RuntimeError("Native census requires a fresh canonical audit process")
    from src.core.config import settings
    from src.domains.agents.registry.agent_registry import AgentRegistry
    from src.domains.feature_switches.registry import CAPABILITY_SPECS

    flags = {spec.env_flag for spec in CAPABILITY_SPECS.values()}
    flags.add("diagnostics_enabled")
    for flag in flags:
        setattr(settings, flag, True)
    # tools.__init__ freezes diagnostics availability on its first import.
    from src.domains.agents.tools.tool_registry import _FLAG_GATED_TOOL_MODULES

    for flag, _, _ in _FLAG_GATED_TOOL_MODULES:
        setattr(settings, flag, True)
    from src.domains.agents.registry.catalogue_loader import initialize_catalogue

    registry = AgentRegistry()
    initialize_catalogue(registry)
    return registry
