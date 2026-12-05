"""OpenAI per-generation role map: casual / reason / advisory."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from june.advisor import AdvisorOrchestrator, AdvisorRequest
from june.config import JuneSettings, OpenAISettings, load_settings
from june.persist import JsonStore
from june.providers.junespark import ModelInfo
from june.providers.openai_catalog import (
    OpenAIModelRoleService,
    catalog_fingerprint,
    filter_chat_candidate_ids,
    generation_for_model,
    group_models_by_generation,
)
from june.providers.openai_roles import (
    advisory_model,
    assert_role_model,
    casual_model,
    clear_role_service_cache,
    reason_model,
)


@pytest.fixture(autouse=True)
def _clear_role_cache() -> None:
    clear_role_service_cache()
    yield
    clear_role_service_cache()


def test_generation_bucketing() -> None:
    assert generation_for_model("gpt-6-luna") == "gpt-6"
    assert generation_for_model("gpt-6.2-sol") == "gpt-6.2"
    assert generation_for_model("gpt-5.4-nano") == "gpt-5.4"
    assert generation_for_model("gpt-4o-mini") == "gpt-4o"
    assert generation_for_model("o3") == "o3"
    grouped = group_models_by_generation(
        ["gpt-6-luna", "gpt-6-sol", "gpt-5.5", "gpt-5.5-pro", "whisper-1"]
    )
    assert set(grouped) == {"gpt-6", "gpt-5.5"}
    assert "gpt-6-luna" in grouped["gpt-6"]


def test_filter_chat_candidates() -> None:
    models = [
        ModelInfo(id="gpt-6-luna"),
        ModelInfo(id="whisper-1"),
        ModelInfo(id="text-embedding-3-small"),
        ModelInfo(id="o3"),
    ]
    ids = filter_chat_candidate_ids(models)
    assert "gpt-6-luna" in ids
    assert "o3" in ids
    assert "whisper-1" not in ids


def test_evaluate_per_generation(tmp_path: Path) -> None:
    settings = JuneSettings(
        data_dir=str(tmp_path),
        inference_backend="openai",
        openai=OpenAISettings(
            api_key="sk-test",
            evaluator_model="gpt-6-astra",
            active_generation="gpt-6",
        ),
    )
    catalog = [
        "gpt-6-luna",
        "gpt-6-sol",
        "gpt-6-astra",
        "gpt-5.5",
        "gpt-5.5-pro",
        "gpt-5.4-nano",
    ]

    class FakeProvider:
        def list_models(self) -> list[ModelInfo]:
            return [ModelInfo(id=m) for m in catalog]

        def complete(self, messages, **kwargs):  # noqa: ANN001, ANN003
            del messages, kwargs
            body = {
                "generations": {
                    "gpt-6": {
                        "casual": {"model": "gpt-6-luna", "rationale": "cheap 6"},
                        "reason": {"model": "gpt-6-sol", "rationale": "reason 6"},
                        "advisory": {"model": "gpt-6-astra", "rationale": "advise 6"},
                    },
                    "gpt-5.5": {
                        "casual": {"model": "gpt-5.5", "rationale": "only"},
                        "reason": {"model": "gpt-5.5", "rationale": "only"},
                        "advisory": {"model": "gpt-5.5-pro", "rationale": "pro"},
                    },
                    "gpt-5.4": {
                        "casual": {"model": "gpt-5.4-nano", "rationale": "nano"},
                        "reason": {"model": "gpt-5.4-nano", "rationale": "nano"},
                        "advisory": {"model": "gpt-5.4-nano", "rationale": "nano"},
                    },
                }
            }
            return {
                "choices": [
                    {"message": {"role": "assistant", "content": json.dumps(body)}}
                ],
                "usage": {"total_tokens": 10},
            }

        def extract_assistant(self, response):  # noqa: ANN001
            return response["choices"][0]["message"]

    svc = OpenAIModelRoleService(
        settings, store=JsonStore(tmp_path), provider=FakeProvider()
    )
    evaluation = svc.evaluate(catalog_ids=catalog, force=True)
    assert evaluation.active_generation == "gpt-6"
    assert evaluation.model_for("casual") == "gpt-6-luna"
    assert evaluation.model_for("reason") == "gpt-6-sol"
    assert evaluation.model_for("advisory") == "gpt-6-astra"
    assert evaluation.model_for("casual", generation="gpt-5.5") == "gpt-5.5"
    assert evaluation.model_for("advisory", generation="gpt-5.5") == "gpt-5.5-pro"
    assert set(evaluation.generations) == {"gpt-6", "gpt-5.5", "gpt-5.4"}
    assert evaluation.catalog_fingerprint == catalog_fingerprint(catalog)
    assert svc.needs_reevaluation(catalog) is False
    assert svc.needs_reevaluation(catalog + ["gpt-6.2-sol"]) is True


def test_reeval_on_new_generation(tmp_path: Path) -> None:
    settings = JuneSettings(
        data_dir=str(tmp_path),
        inference_backend="openai",
        openai=OpenAISettings(api_key="sk-test", active_generation="gpt-6"),
    )
    calls = {"n": 0}
    catalog_state = {"ids": ["gpt-6-luna", "gpt-6-sol", "gpt-6-astra"]}

    class FakeProvider:
        def list_models(self) -> list[ModelInfo]:
            return [ModelInfo(id=m) for m in catalog_state["ids"]]

        def complete(self, messages, **kwargs):  # noqa: ANN001, ANN003
            del messages, kwargs
            calls["n"] += 1
            gens: dict[str, dict[str, dict[str, str]]] = {}
            for mid in catalog_state["ids"]:
                from june.providers.openai_catalog import generation_for_model

                gen = generation_for_model(mid) or "unknown"
                gens.setdefault(
                    gen,
                    {
                        "casual": {"model": mid, "rationale": "c"},
                        "reason": {"model": mid, "rationale": "r"},
                        "advisory": {"model": mid, "rationale": "a"},
                    },
                )
                # keep first as casual, overwrite reason/advisory with later ids
                gens[gen]["reason"] = {"model": mid, "rationale": "r"}
                gens[gen]["advisory"] = {"model": mid, "rationale": "a"}
            return {
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": json.dumps({"generations": gens}),
                        }
                    }
                ]
            }

        def extract_assistant(self, response):  # noqa: ANN001
            return response["choices"][0]["message"]

    provider = FakeProvider()
    svc = OpenAIModelRoleService(
        settings, store=JsonStore(tmp_path), provider=provider
    )
    first = svc.ensure()
    assert calls["n"] == 1
    svc.ensure()
    assert calls["n"] == 1
    catalog_state["ids"] = catalog_state["ids"] + ["gpt-6.2-sol", "gpt-6.2-astra"]
    third = svc.ensure()
    assert calls["n"] == 2
    assert "gpt-6.2" in third.generations
    assert third.catalog_fingerprint != first.catalog_fingerprint


def test_advisory_reserved_within_active_generation(tmp_path: Path) -> None:
    settings = JuneSettings(
        data_dir=str(tmp_path),
        inference_backend="openai",
        openai=OpenAISettings(api_key="sk-test", active_generation="gpt-6"),
    )
    catalog = ["gpt-6-luna", "gpt-6-sol", "gpt-6-astra"]

    class FakeProvider:
        def list_models(self) -> list[ModelInfo]:
            return [ModelInfo(id=m) for m in catalog]

        def complete(self, messages, **kwargs):  # noqa: ANN001, ANN003
            del messages, kwargs
            body = {
                "generations": {
                    "gpt-6": {
                        "casual": {"model": "gpt-6-luna", "rationale": "c"},
                        "reason": {"model": "gpt-6-sol", "rationale": "r"},
                        "advisory": {"model": "gpt-6-astra", "rationale": "a"},
                    }
                }
            }
            return {
                "choices": [
                    {"message": {"role": "assistant", "content": json.dumps(body)}}
                ]
            }

        def extract_assistant(self, response):  # noqa: ANN001
            return response["choices"][0]["message"]

    svc = OpenAIModelRoleService(
        settings, store=JsonStore(tmp_path), provider=FakeProvider()
    )
    evaluation = svc.ensure(force=True)
    assert_role_model(
        settings, evaluation.advisory.model, role="advisory", evaluation=evaluation
    )
    with pytest.raises(ValueError, match="advisory"):
        assert_role_model(
            settings, evaluation.advisory.model, role="casual", evaluation=evaluation
        )


def test_load_settings_openai_aliases(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = tmp_path / "config.yaml"
    cfg.write_text("console:\n  port: 8080\n", encoding="utf-8")
    for key in (
        "OPENAI_API_KEY",
        "OPENAI_EVALUATOR_MODEL",
        "OPENAI_ACTIVE_GENERATION",
        "OPENAI_CASUAL_MODEL",
        "OPENAI_REASON_MODEL",
        "OPENAI_ADVISORY_MODEL",
        "OPENAI_LUNA_MODEL",
        "OPENAI_SOL_MODEL",
        "OPENAI_ASTRA_MODEL",
        "JUNE_INFERENCE_BACKEND",
        "JUNESPARK_BASE_URL",
        "JUNESPARK_API_KEY",
        "JUNESPARK_MODEL",
        "COMFY_BASE_URL",
    ):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-from-env")
    monkeypatch.setenv("OPENAI_EVALUATOR_MODEL", "gpt-6-astra")
    monkeypatch.setenv("OPENAI_ACTIVE_GENERATION", "gpt-6")
    monkeypatch.setenv("OPENAI_LUNA_MODEL", "gpt-6-luna")
    monkeypatch.setenv("OPENAI_SOL_MODEL", "gpt-6-sol")
    monkeypatch.setenv("OPENAI_ASTRA_MODEL", "gpt-6-astra")
    monkeypatch.setenv("JUNE_INFERENCE_BACKEND", "openai")
    settings = load_settings(cfg)
    assert settings.inference_backend == "openai"
    assert settings.openai.active_generation == "gpt-6"
    assert settings.openai.fallback_casual == "gpt-6-luna"


def test_advisor_stamps_advisory_role(tmp_path: Path) -> None:
    settings = JuneSettings(
        data_dir=str(tmp_path),
        openai=OpenAISettings(api_key=None),
    )
    orch = AdvisorOrchestrator(settings=settings)
    resp = orch.consult(AdvisorRequest(trigger="goal_mutation", question="ok?"))
    assert resp.model == settings.openai.fallback_advisory
    assert resp.raw["model_role"] == "advisory"


def test_helpers_use_fallback_without_key() -> None:
    settings = JuneSettings(openai=OpenAISettings(api_key=None))
    assert casual_model(settings) == "gpt-6-luna"
    assert reason_model(settings) == "gpt-6-sol"
    assert advisory_model(settings) == "gpt-6-astra"
