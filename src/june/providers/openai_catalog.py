"""OpenAI model-catalog evaluation for June inference roles.

Categories (June-owned policy), assigned **per GPT generation**:
1. ``casual`` — casual, low-cost agentic work
2. ``reason`` — normal reasoning / problem solving
3. ``advisory`` — advisory deep thinking / problem solving

June asks the evaluator model (default ``gpt-6-astra``) to fill those three
tiers inside each detected generation. Cross-generation promotion is *not*
chosen here — that waits on June benchmarks. ``active_generation`` selects
which generation's tiers are used at runtime.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from hashlib import sha256
from typing import Any, Callable

from june.config import JuneSettings, ModelRole, OpenAISettings
from june.persist import JsonStore
from june.providers.junespark import JunesparkProvider, ModelInfo

COLLECTION = "openai_model_roles"
ACTIVE_KEY = "active"

ROLE_DESCRIPTIONS: dict[ModelRole, str] = {
    "casual": (
        "Casual low-cost agentic model — default chat/tool loop; prefer cheap, "
        "fast, reliable instruction following over deep reasoning."
    ),
    "reason": (
        "Normal reasoning and problem solving — coding, analysis, multi-step "
        "work where stronger reasoning is worth the cost."
    ),
    "advisory": (
        "Advisory deep thinking and problem solving — sparse high-stakes "
        "guidance only; deepest judgment, not routine agent turns."
    ),
}

_CHAT_EXCLUDE = (
    "embed",
    "whisper",
    "tts",
    "transcribe",
    "realtime",
    "audio",
    "image",
    "moderation",
    "search",
    "live",
)


@dataclass
class RoleAssignment:
    model: str
    rationale: str = ""


@dataclass
class GenerationRoleMap:
    """Three-tier assignment inside one model generation (e.g. ``gpt-6``)."""

    generation: str
    casual: RoleAssignment
    reason: RoleAssignment
    advisory: RoleAssignment
    candidates: list[str] = field(default_factory=list)

    def model_for(self, role: ModelRole) -> str:
        if role == "casual":
            return self.casual.model
        if role == "reason":
            return self.reason.model
        if role == "advisory":
            return self.advisory.model
        raise ValueError(f"unknown model role: {role!r}")

    def to_dict(self) -> dict[str, Any]:
        return {
            "generation": self.generation,
            "casual": asdict(self.casual),
            "reason": asdict(self.reason),
            "advisory": asdict(self.advisory),
            "candidates": list(self.candidates),
            "roles": {
                "casual": self.casual.model,
                "reason": self.reason.model,
                "advisory": self.advisory.model,
            },
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> GenerationRoleMap:
        def _assignment(key: str) -> RoleAssignment:
            raw = data.get(key) or {}
            if isinstance(raw, str):
                return RoleAssignment(model=raw)
            return RoleAssignment(
                model=str(raw.get("model") or ""),
                rationale=str(raw.get("rationale") or ""),
            )

        return cls(
            generation=str(data.get("generation") or ""),
            casual=_assignment("casual"),
            reason=_assignment("reason"),
            advisory=_assignment("advisory"),
            candidates=[str(x) for x in (data.get("candidates") or [])],
        )


@dataclass
class ModelRoleEvaluation:
    """Per-generation tier matrix + which generation is currently active."""

    generations: dict[str, GenerationRoleMap]
    active_generation: str
    catalog_fingerprint: str
    catalog_models: list[str] = field(default_factory=list)
    evaluator_model: str = "gpt-6-astra"
    evaluated_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    raw: dict[str, Any] = field(default_factory=dict)

    @property
    def active(self) -> GenerationRoleMap:
        if self.active_generation in self.generations:
            return self.generations[self.active_generation]
        if self.generations:
            key = sorted(self.generations, key=generation_sort_key, reverse=True)[0]
            return self.generations[key]
        raise ValueError("evaluation has no generation maps")

    @property
    def casual(self) -> RoleAssignment:
        return self.active.casual

    @property
    def reason(self) -> RoleAssignment:
        return self.active.reason

    @property
    def advisory(self) -> RoleAssignment:
        return self.active.advisory

    def model_for(self, role: ModelRole, *, generation: str | None = None) -> str:
        if generation is None:
            return self.active.model_for(role)
        if generation not in self.generations:
            raise KeyError(f"unknown generation: {generation!r}")
        return self.generations[generation].model_for(role)

    def to_dict(self) -> dict[str, Any]:
        gens = {key: value.to_dict() for key, value in self.generations.items()}
        active = self.active
        return {
            "schema": "per_generation_v1",
            "generations": gens,
            "active_generation": self.active_generation,
            "casual": asdict(active.casual),
            "reason": asdict(active.reason),
            "advisory": asdict(active.advisory),
            "catalog_fingerprint": self.catalog_fingerprint,
            "catalog_models": list(self.catalog_models),
            "evaluator_model": self.evaluator_model,
            "evaluated_at": self.evaluated_at,
            "raw": dict(self.raw),
            "roles": {
                "casual": active.casual.model,
                "reason": active.reason.model,
                "advisory": active.advisory.model,
            },
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ModelRoleEvaluation:
        generations: dict[str, GenerationRoleMap] = {}
        raw_gens = data.get("generations")
        if isinstance(raw_gens, dict) and raw_gens:
            for key, value in raw_gens.items():
                if not isinstance(value, dict):
                    continue
                payload = dict(value)
                payload.setdefault("generation", key)
                generations[str(key)] = GenerationRoleMap.from_dict(payload)
        else:
            # Legacy flat evaluation → one synthetic generation.
            def _assignment(key: str) -> RoleAssignment:
                raw = data.get(key) or {}
                if isinstance(raw, str):
                    return RoleAssignment(model=raw)
                return RoleAssignment(
                    model=str(raw.get("model") or ""),
                    rationale=str(raw.get("rationale") or ""),
                )

            casual = _assignment("casual")
            gen = generation_for_model(casual.model) or "legacy"
            generations[gen] = GenerationRoleMap(
                generation=gen,
                casual=casual,
                reason=_assignment("reason"),
                advisory=_assignment("advisory"),
                candidates=[str(x) for x in (data.get("catalog_models") or [])],
            )

        active = str(data.get("active_generation") or "")
        if not active or active not in generations:
            active = sorted(generations, key=generation_sort_key, reverse=True)[0]
        return cls(
            generations=generations,
            active_generation=active,
            catalog_fingerprint=str(data.get("catalog_fingerprint") or ""),
            catalog_models=[str(x) for x in (data.get("catalog_models") or [])],
            evaluator_model=str(data.get("evaluator_model") or "gpt-6-astra"),
            evaluated_at=str(
                data.get("evaluated_at")
                or datetime.now(timezone.utc).isoformat()
            ),
            raw=dict(data.get("raw") or {}),
        )


def catalog_fingerprint(model_ids: list[str]) -> str:
    blob = "\n".join(sorted({m.strip() for m in model_ids if m.strip()}))
    return sha256(blob.encode("utf-8")).hexdigest()


def generation_for_model(model_id: str) -> str | None:
    """Map a model id to a generation bucket (e.g. gpt-6, gpt-5.5, o3)."""
    lower = (model_id or "").strip().lower()
    if not lower:
        return None
    if lower.startswith("gpt-4o"):
        return "gpt-4o"
    match = re.match(r"^(gpt-\d+(?:\.\d+)?)", lower)
    if match:
        return match.group(1)
    match = re.match(r"^(o\d+(?:\.\d+)?)", lower)
    if match:
        return match.group(1)
    if lower.startswith("chat"):
        return "chat-latest"
    return None


def generation_sort_key(generation: str) -> tuple[Any, ...]:
    """Sort key so newer GPT generations sort higher."""
    g = (generation or "").lower()
    if g.startswith("gpt-4o"):
        return (0, 4, 0, 1, g)  # after gpt-4, before gpt-4.1 conceptually messy; ok
    match = re.match(r"^gpt-(\d+)(?:\.(\d+))?$", g)
    if match:
        major = int(match.group(1))
        minor = int(match.group(2) or 0)
        return (0, major, minor, 0, g)
    match = re.match(r"^o(\d+)(?:\.(\d+))?$", g)
    if match:
        return (1, int(match.group(1)), int(match.group(2) or 0), 0, g)
    return (9, 0, 0, 0, g)


def group_models_by_generation(model_ids: list[str]) -> dict[str, list[str]]:
    grouped: dict[str, list[str]] = {}
    for mid in model_ids:
        gen = generation_for_model(mid)
        if gen is None:
            continue
        grouped.setdefault(gen, []).append(mid)
    for gen, ids in grouped.items():
        # Prefer undated aliases first in the prompt list.
        grouped[gen] = sorted(ids, key=lambda m: (bool(re.search(r"-\d{4}-", m)), m))
    return dict(sorted(grouped.items(), key=lambda kv: generation_sort_key(kv[0])))


def filter_chat_candidate_ids(models: list[ModelInfo] | list[str]) -> list[str]:
    """Keep likely chat/reason models; drop media/embed/asr specialty ids."""
    ids: list[str] = []
    for item in models:
        mid = item.id if isinstance(item, ModelInfo) else str(item)
        lower = mid.lower()
        if any(tok in lower for tok in _CHAT_EXCLUDE):
            continue
        if not (
            lower.startswith("gpt-")
            or lower.startswith("o1")
            or lower.startswith("o3")
            or lower.startswith("o4")
            or lower.startswith("chat")
            or "codex" in lower
        ):
            continue
        ids.append(mid)
    return sorted(set(ids))


def _extract_json_object(text: str) -> dict[str, Any]:
    text = (text or "").strip()
    if not text:
        raise ValueError("empty evaluator response")
    try:
        data = json.loads(text)
        if isinstance(data, dict):
            return data
    except json.JSONDecodeError:
        pass
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if fence:
        data = json.loads(fence.group(1))
        if isinstance(data, dict):
            return data
    start = text.find("{")
    end = text.rfind("}")
    if start >= 0 and end > start:
        data = json.loads(text[start : end + 1])
        if isinstance(data, dict):
            return data
    raise ValueError("evaluator response did not contain a JSON object")


def build_evaluation_prompt(grouped: dict[str, list[str]]) -> str:
    categories = "\n".join(
        f"- {role}: {desc}" for role, desc in ROLE_DESCRIPTIONS.items()
    )
    blocks: list[str] = []
    for gen, ids in grouped.items():
        listing = "\n".join(f"  - {mid}" for mid in ids)
        blocks.append(f"Generation `{gen}` candidates:\n{listing}")
    catalog = "\n\n".join(blocks)
    return (
        "You are selecting OpenAI chat models for the June orchestrator.\n"
        "For EACH generation below, pick exactly one model id from that "
        "generation's candidate list for each category.\n"
        "Do not invent ids. Do not pick a model from another generation.\n"
        "Prefer undated aliases when present.\n"
        "Do NOT choose which generation June should run in production — that "
        "decision is reserved for separate benchmarks. Only fill the three "
        "tiers inside each generation.\n"
        "The advisory pick is for sparse deep guidance only — never routine chat.\n"
        "The casual pick should be the cheapest/fastest agentic option in that "
        "generation that still handles tools well.\n"
        "If a generation has only one suitable model, you may reuse it across "
        "tiers and say so in the rationale.\n\n"
        f"Categories:\n{categories}\n\n"
        f"{catalog}\n\n"
        "Respond with ONLY a JSON object of this shape:\n"
        "{\n"
        '  "generations": {\n'
        '    "<generation>": {\n'
        '      "casual": {"model": "<id>", "rationale": "<short>"},\n'
        '      "reason": {"model": "<id>", "rationale": "<short>"},\n'
        '      "advisory": {"model": "<id>", "rationale": "<short>"}\n'
        "    }\n"
        "  }\n"
        "}\n"
        "Include every generation listed above.\n"
    )


CompleteFn = Callable[..., dict[str, Any]]


class OpenAIModelRoleService:
    """Load / refresh persisted per-generation OpenAI role assignments."""

    def __init__(
        self,
        settings: JuneSettings,
        *,
        store: JsonStore | None = None,
        provider: JunesparkProvider | None = None,
    ) -> None:
        self.settings = settings
        self.openai: OpenAISettings = settings.openai
        data_dir = settings.data_dir
        if store is not None:
            self.store = store
        elif data_dir:
            self.store = JsonStore(data_dir)
        else:
            self.store = None
        self.provider = provider
        self._cached: ModelRoleEvaluation | None = None

    def _provider(self) -> JunesparkProvider:
        if self.provider is not None:
            return self.provider
        if not self.openai.configured:
            raise ValueError("OPENAI_API_KEY is required for model-role evaluation")
        self.provider = JunesparkProvider(
            base_url=self.openai.base_url,
            api_key=self.openai.api_key,
            model=self.openai.evaluator_model,
            timeout=self.openai.timeout,
        )
        return self.provider

    def load(self) -> ModelRoleEvaluation | None:
        if self._cached is not None:
            return self._cached
        if self.store is None:
            return None
        raw = self.store.get_item(COLLECTION, ACTIVE_KEY)
        if not raw:
            return None
        try:
            self._cached = ModelRoleEvaluation.from_dict(raw)
        except Exception:  # noqa: BLE001
            return None
        return self._cached

    def save(self, evaluation: ModelRoleEvaluation) -> None:
        self._cached = evaluation
        if self.store is not None:
            self.store.put_item(COLLECTION, ACTIVE_KEY, evaluation.to_dict())

    def fallback_evaluation(
        self, *, fingerprint: str = "", models: list[str] | None = None
    ) -> ModelRoleEvaluation:
        oa = self.openai
        models = list(models or [])
        grouped = group_models_by_generation(models) if models else {}
        active = oa.active_generation
        generations: dict[str, GenerationRoleMap] = {}
        if grouped:
            for gen, ids in grouped.items():
                generations[gen] = GenerationRoleMap(
                    generation=gen,
                    casual=RoleAssignment(
                        model=ids[0], rationale="bootstrap fallback"
                    ),
                    reason=RoleAssignment(
                        model=ids[min(1, len(ids) - 1)],
                        rationale="bootstrap fallback",
                    ),
                    advisory=RoleAssignment(
                        model=ids[-1], rationale="bootstrap fallback"
                    ),
                    candidates=list(ids),
                )
            if active not in generations:
                active = sorted(generations, key=generation_sort_key, reverse=True)[0]
        else:
            active = active or "gpt-6"
            generations[active] = GenerationRoleMap(
                generation=active,
                casual=RoleAssignment(
                    model=oa.fallback_casual, rationale="bootstrap fallback"
                ),
                reason=RoleAssignment(
                    model=oa.fallback_reason, rationale="bootstrap fallback"
                ),
                advisory=RoleAssignment(
                    model=oa.fallback_advisory, rationale="bootstrap fallback"
                ),
                candidates=[],
            )
        return ModelRoleEvaluation(
            generations=generations,
            active_generation=active,
            catalog_fingerprint=fingerprint,
            catalog_models=models,
            evaluator_model=oa.evaluator_model,
            raw={"mode": "fallback"},
        )

    def list_catalog_ids(self) -> list[str]:
        models = self._provider().list_models()
        return filter_chat_candidate_ids(models)

    def needs_reevaluation(self, catalog_ids: list[str] | None = None) -> bool:
        ids = catalog_ids if catalog_ids is not None else self.list_catalog_ids()
        fp = catalog_fingerprint(ids)
        current = self.load()
        if current is None:
            return True
        if current.catalog_fingerprint != fp:
            return True
        if current.raw.get("mode") == "fallback":
            return True
        # Schema upgrade from flat → per-generation.
        if not current.generations:
            return True
        grouped = group_models_by_generation(ids)
        if set(grouped) - set(current.generations):
            return True
        for gen_map in current.generations.values():
            for role in ("casual", "reason", "advisory"):
                if not gen_map.model_for(role):  # type: ignore[arg-type]
                    return True
        return False

    def evaluate(
        self,
        *,
        catalog_ids: list[str] | None = None,
        force: bool = False,
    ) -> ModelRoleEvaluation:
        ids = catalog_ids if catalog_ids is not None else self.list_catalog_ids()
        if not ids:
            raise ValueError("OpenAI catalog produced no chat-capable candidates")
        fp = catalog_fingerprint(ids)
        grouped = group_models_by_generation(ids)
        if not grouped:
            raise ValueError("OpenAI catalog produced no generation buckets")
        current = self.load()
        if (
            not force
            and current is not None
            and current.catalog_fingerprint == fp
            and current.generations
            and current.raw.get("mode") != "fallback"
        ):
            return current

        provider = self._provider()
        prompt = build_evaluation_prompt(grouped)
        response = provider.complete(
            [
                {
                    "role": "system",
                    "content": (
                        "You assign models to June orchestration roles per "
                        "generation. Return JSON only. Do not choose the "
                        "active generation."
                    ),
                },
                {"role": "user", "content": prompt},
            ],
            model=self.openai.evaluator_model,
            max_tokens=2500,
        )
        assistant = provider.extract_assistant(response)
        text = _assistant_text(assistant)
        parsed = _extract_json_object(text)
        evaluation = self._parse_evaluation(
            parsed,
            grouped=grouped,
            catalog_ids=ids,
            fingerprint=fp,
            raw_response=response,
            assistant_text=text,
        )
        self.save(evaluation)
        return evaluation

    def ensure(self, *, force: bool = False) -> ModelRoleEvaluation:
        """Return active evaluation, refreshing when the catalog changes."""
        try:
            ids = self.list_catalog_ids()
        except Exception as exc:  # noqa: BLE001
            current = self.load()
            if current is not None:
                return current
            fallback = self.fallback_evaluation()
            fallback.raw = {"mode": "fallback", "error": str(exc)}
            return fallback
        if force or self.needs_reevaluation(ids):
            try:
                return self.evaluate(catalog_ids=ids, force=force)
            except Exception as exc:  # noqa: BLE001
                current = self.load()
                if current is not None:
                    return current
                fallback = self.fallback_evaluation(
                    fingerprint=catalog_fingerprint(ids), models=ids
                )
                fallback.raw = {"mode": "fallback", "error": str(exc)}
                return fallback
        current = self.load()
        assert current is not None
        # Honor settings.active_generation without re-asking the evaluator.
        wanted = self.openai.active_generation
        if wanted and wanted in current.generations and wanted != current.active_generation:
            current.active_generation = wanted
            self.save(current)
        return current

    def _parse_evaluation(
        self,
        parsed: dict[str, Any],
        *,
        grouped: dict[str, list[str]],
        catalog_ids: list[str],
        fingerprint: str,
        raw_response: dict[str, Any],
        assistant_text: str,
    ) -> ModelRoleEvaluation:
        raw_gens = parsed.get("generations")
        if not isinstance(raw_gens, dict):
            # Tolerate a single flat object if only one generation exists.
            if len(grouped) == 1 and all(k in parsed for k in ROLE_DESCRIPTIONS):
                only = next(iter(grouped))
                raw_gens = {only: parsed}
            else:
                raise ValueError("evaluator JSON missing generations object")

        generations: dict[str, GenerationRoleMap] = {}
        for gen, candidates in grouped.items():
            allowed = set(candidates)
            payload = raw_gens.get(gen) or raw_gens.get(gen.lower()) or {}
            if not isinstance(payload, dict):
                payload = {}

            def _pick(
                role: ModelRole,
                *,
                _payload: dict[str, Any] = payload,
                _allowed: set[str] = allowed,
                _candidates: list[str] = candidates,
                _gen: str = gen,
            ) -> RoleAssignment:
                raw = _payload.get(role)
                if isinstance(raw, str):
                    model, rationale = raw, ""
                elif isinstance(raw, dict):
                    model = str(raw.get("model") or raw.get("id") or "")
                    rationale = str(raw.get("rationale") or raw.get("reason") or "")
                else:
                    model, rationale = "", ""
                model = model.strip()
                if model not in _allowed:
                    fallback = _candidates[0]
                    rationale = (
                        f"evaluator pick {model!r} not in {_gen}; using {fallback}. "
                        + rationale
                    ).strip()
                    model = fallback
                return RoleAssignment(model=model, rationale=rationale)

            generations[gen] = GenerationRoleMap(
                generation=gen,
                casual=_pick("casual"),
                reason=_pick("reason"),
                advisory=_pick("advisory"),
                candidates=list(candidates),
            )

        active = self.openai.active_generation
        if active not in generations:
            # Prefer configured default if present in catalog; else newest.
            preferred = [
                g
                for g in ("gpt-6", "gpt-6.2", "gpt-6.1", "gpt-5.5", "gpt-5")
                if g in generations
            ]
            active = preferred[0] if preferred else sorted(
                generations, key=generation_sort_key, reverse=True
            )[0]

        return ModelRoleEvaluation(
            generations=generations,
            active_generation=active,
            catalog_fingerprint=fingerprint,
            catalog_models=list(catalog_ids),
            evaluator_model=self.openai.evaluator_model,
            raw={
                "mode": "per_generation",
                "assistant_text": assistant_text,
                "parsed": parsed,
                "api": {
                    "id": raw_response.get("id"),
                    "model": raw_response.get("model"),
                    "usage": raw_response.get("usage"),
                },
            },
        )


def _assistant_text(message: dict[str, Any]) -> str:
    content = message.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for part in content:
            if isinstance(part, dict) and part.get("type") == "text":
                parts.append(str(part.get("text") or ""))
            elif isinstance(part, str):
                parts.append(part)
        return "".join(parts)
    reasoning = message.get("reasoning_content") or message.get("reasoning")
    if isinstance(reasoning, str):
        return reasoning
    return str(content or "")
