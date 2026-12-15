"""Engine discovery and construction.

WHY the environment is passed in: reading ``os.environ`` inside helpers would be
hidden global state. Taking a mapping keeps these functions pure and lets tests
describe any configuration without touching the real environment.

Credentials are read from environment variables only. They are never written to
the database, never placed in the trace and never rendered in a page.
"""

from __future__ import annotations

import importlib.util
from collections.abc import Mapping

from pydantic import BaseModel

from ailab.config import (
    DEFAULT_ANTHROPIC_MODEL,
    DEFAULT_OPENAI_BASE_URL,
    REAL_ENGINE_TIMEOUT_SECONDS,
)
from ailab.engines.base import Engine, EngineError
from ailab.engines.openai_compat import OpenAICompatEngine, endpoint_is_local
from ailab.engines.simulated import SimulatedEngine

DEFAULT_ENGINE = "simulated"

# Names of the environment variables the engines read (names only, no values).
ENV_VARS: Mapping[str, str] = {
    "anthropic_model": "AILAB_ANTHROPIC_MODEL",
    "anthropic_fallbacks": "AILAB_ANTHROPIC_FALLBACKS",
    "openai_base_url": "AILAB_OPENAI_BASE_URL",
    "openai_model": "AILAB_OPENAI_MODEL",
    "openai_credential": "AILAB_OPENAI_API_KEY",
}


class EngineInfo(BaseModel):
    """What the settings page shows for one engine."""

    name: str
    label: str
    deterministic: bool
    available: bool
    detail: str
    leaves_machine: bool


def _installed(module: str) -> bool:
    return importlib.util.find_spec(module) is not None


def _env(env: Mapping[str, str], setting: str, default: str = "") -> str:
    """Read one engine setting from the supplied environment mapping."""
    return env.get(ENV_VARS[setting], default)


def describe_engines(env: Mapping[str, str]) -> list[EngineInfo]:
    """List every engine with whether it can be used right now, and why not."""
    anthropic_installed = _installed("anthropic")
    anthropic_model = _env(env, "anthropic_model", DEFAULT_ANTHROPIC_MODEL)
    has_credential = bool(env.get("ANTHROPIC_API_KEY") or env.get("ANTHROPIC_AUTH_TOKEN"))
    if not anthropic_installed:
        anthropic_detail = "Not installed. Run: pip install 'ailab[anthropic]'"
    elif has_credential:
        anthropic_detail = f"Ready. Model: {anthropic_model}. Credential found in environment."
    else:
        anthropic_detail = (
            f"Installed. Model: {anthropic_model}. No ANTHROPIC_API_KEY in the environment; "
            f"the SDK will try a saved login profile."
        )

    base_url = _env(env, "openai_base_url", DEFAULT_OPENAI_BASE_URL)
    openai_model = _env(env, "openai_model")
    httpx_installed = _installed("httpx")
    if not httpx_installed:
        openai_detail = "Not installed. Run: pip install 'ailab[openai-compat]'"
    elif not openai_model:
        openai_detail = (
            f"Set {ENV_VARS['openai_model']} (for example 'llama3.2') to use {base_url}."
        )
    else:
        openai_detail = f"Ready. Model: {openai_model} at {base_url}."

    return [
        EngineInfo(
            name="simulated",
            label="Simulated Model",
            deterministic=True,
            available=True,
            detail="Built in. Offline, no key, same result every run.",
            leaves_machine=False,
        ),
        EngineInfo(
            name="anthropic",
            label="Anthropic API",
            deterministic=False,
            available=anthropic_installed,
            detail=anthropic_detail,
            leaves_machine=True,
        ),
        EngineInfo(
            name="openai-compat",
            label="OpenAI-compatible endpoint",
            deterministic=False,
            available=httpx_installed and bool(openai_model),
            detail=openai_detail,
            leaves_machine=not endpoint_is_local(base_url),
        ),
    ]


def build_engine(name: str, env: Mapping[str, str]) -> Engine:
    """Construct the named engine or raise :class:`EngineError` explaining why not."""
    if name == "simulated":
        return SimulatedEngine()
    if name == "anthropic":
        if not _installed("anthropic"):
            raise EngineError("Anthropic engine is not installed: pip install 'ailab[anthropic]'")
        from ailab.engines.anthropic_engine import AnthropicEngine

        return AnthropicEngine(
            model=_env(env, "anthropic_model", DEFAULT_ANTHROPIC_MODEL),
            timeout=REAL_ENGINE_TIMEOUT_SECONDS,
            use_fallbacks=_env(env, "anthropic_fallbacks", "on").lower() != "off",
        )
    if name == "openai-compat":
        model = _env(env, "openai_model")
        if not model:
            raise EngineError(
                f"Set {ENV_VARS['openai_model']} to choose a model for the endpoint."
            )
        return OpenAICompatEngine(
            base_url=_env(env, "openai_base_url", DEFAULT_OPENAI_BASE_URL),
            model=model,
            api_key=_env(env, "openai_credential") or None,
            timeout=REAL_ENGINE_TIMEOUT_SECONDS,
        )
    raise EngineError(f"Unknown engine {name!r}. Choose simulated, anthropic or openai-compat.")
