"""June OpenAI model-role helpers (catalog-evaluated).

Roles:
- ``casual`` — low-cost agentic default
- ``reason`` — normal reasoning / problem solving
- ``advisory`` — deep advisory thinking only
"""

from __future__ import annotations

from typing import Any

from june.config import JuneSettings, ModelRole
from june.providers.openai_catalog import (
    ModelRoleEvaluation,
    OpenAIModelRoleService,
)

# Process-local service cache keyed by data_dir + api base.
_SERVICES: dict[str, OpenAIModelRoleService] = {}


def _service_key(settings: JuneSettings) -> str:
    return "|".join(
        [
            settings.data_dir or "",
            settings.openai.base_url,
            "1" if settings.openai.configured else "0",
        ]
    )


def role_service(
    settings: JuneSettings,
    *,
    provider: Any | None = None,
) -> OpenAIModelRoleService:
    key = _service_key(settings)
    svc = _SERVICES.get(key)
    if svc is None:
        svc = OpenAIModelRoleService(settings, provider=provider)
        _SERVICES[key] = svc
    elif provider is not None:
        svc.provider = provider
    return svc


def clear_role_service_cache() -> None:
    _SERVICES.clear()


def ensure_role_evaluation(
    settings: JuneSettings,
    *,
    provider: Any | None = None,
    force: bool = False,
) -> ModelRoleEvaluation:
    return role_service(settings, provider=provider).ensure(force=force)


def model_for_role(
    settings: JuneSettings,
    role: ModelRole,
    *,
    provider: Any | None = None,
    ensure: bool = True,
) -> str:
    """Resolve a role via persisted evaluation (refreshing on catalog change)."""
    pinned = {
        "casual": settings.openai.casual,
        "reason": settings.openai.reason,
        "advisory": settings.openai.advisory,
    }.get(role)
    if pinned:
        return pinned
    if settings.inference_backend != "openai" and role != "advisory":
        return settings.model_for(role)
    if not settings.openai.configured:
        return settings.openai.fallback_for(role)
    if ensure:
        evaluation = ensure_role_evaluation(settings, provider=provider)
        return evaluation.model_for(role)
    current = role_service(settings, provider=provider).load()
    if current is not None:
        return current.model_for(role)
    return settings.openai.fallback_for(role)


def casual_model(settings: JuneSettings, **kwargs: Any) -> str:
    return model_for_role(settings, "casual", **kwargs)


def reason_model(settings: JuneSettings, **kwargs: Any) -> str:
    return model_for_role(settings, "reason", **kwargs)


def advisory_model(settings: JuneSettings, **kwargs: Any) -> str:
    return model_for_role(settings, "advisory", **kwargs)


# Back-compat alias used by earlier goto wiring.
def goto_model(settings: JuneSettings, **kwargs: Any) -> str:
    return casual_model(settings, **kwargs)


def assert_role_model(
    settings: JuneSettings,
    model: str,
    *,
    role: ModelRole,
    evaluation: ModelRoleEvaluation | None = None,
) -> str:
    """Refuse using the advisory pick outside advisory work."""
    mid = (model or "").strip()
    if not mid:
        raise ValueError("model id is required")
    ev = evaluation
    if ev is None and settings.openai.configured:
        ev = role_service(settings).load()
    advisory_id = (
        ev.model_for("advisory")
        if ev is not None
        else settings.openai.fallback_for("advisory")
    )
    if mid == advisory_id and role != "advisory":
        raise ValueError(
            f"{advisory_id} is reserved for advisory requests only "
            f"(refused for role={role!r})"
        )
    if role == "advisory" and mid != advisory_id:
        raise ValueError(
            f"advisory requests must use {advisory_id} (got {mid!r})"
        )
    return mid
