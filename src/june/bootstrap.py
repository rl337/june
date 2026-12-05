"""Assemble the June application graph from settings (used by JuneConfig)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pyiv.http import HttpClient, UrllibHttpClient

from june.channels import ChatService
from june.chat import ChatGraphRunner
from june.config import JuneSettings
from june.orchestrator import Orchestrator
from june.providers.junespark import JunesparkProvider
from june.providers.openai_roles import casual_model, ensure_role_evaluation
from june.tools import ToolRegistry, build_default_tools


def build_inference_provider(
    settings: JuneSettings,
    *,
    http_client: HttpClient | None = None,
) -> JunesparkProvider:
    """Build the OpenAI-compat chat provider for the selected backend."""
    if settings.inference_backend == "openai":
        if not settings.openai.configured:
            raise ValueError(
                "inference_backend=openai requires OPENAI_API_KEY "
                "(source .env/env.sh)"
            )
        client = http_client or UrllibHttpClient(timeout=settings.openai.timeout)
        provider = JunesparkProvider(
            base_url=settings.openai.base_url,
            api_key=settings.openai.api_key,
            model=settings.openai.fallback_casual,
            timeout=settings.openai.timeout,
            client=client,
        )
        # Refresh role map when the OpenAI catalog changes; casual is default.
        try:
            ensure_role_evaluation(settings, provider=provider)
        except Exception:  # noqa: BLE001
            pass
        provider.default_model = casual_model(
            settings, provider=provider, ensure=False
        )
        return provider
    client = http_client or UrllibHttpClient(timeout=settings.junespark.timeout)
    return JunesparkProvider(settings, client=client)


def build_app(
    settings: JuneSettings,
    *,
    http_client: HttpClient | None = None,
) -> dict[type, Any]:
    """Return type→instance map for pyiv ``register_instance``."""
    data_dir = Path(settings.data_dir) if settings.data_dir else None
    orch = Orchestrator(data_dir, settings=settings)
    provider = build_inference_provider(settings, http_client=http_client)
    tools = build_default_tools(
        documents=orch.documents,
        knowledge=orch.knowledge,
        settings=settings,
    )
    chat_runner = ChatGraphRunner(
        provider=provider,
        tools=tools,
        settings=settings,
        documents=orch.documents,
        knowledge=orch.knowledge,
    )
    orch.attach_chat(provider=provider, tools=tools, chat_runner=chat_runner)
    chat_service = ChatService(orch)
    return {
        JuneSettings: settings,
        Orchestrator: orch,
        JunesparkProvider: provider,
        ToolRegistry: tools,
        ChatGraphRunner: chat_runner,
        ChatService: chat_service,
    }
