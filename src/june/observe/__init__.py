"""Observe-only background jobs for standing goals (DOTS-02/03)."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any
from uuid import uuid4

from june.goals import Goal, GoalStore
from june.persist import JsonStore


class ObservationKind(str, Enum):
    THRESHOLD = "threshold"
    EXTRACT = "extract"
    SCHEDULE_MISS = "schedule_miss"
    SOURCE_STALE = "source_stale"
    CORRECTION = "correction"


@dataclass
class Observation:
    goal_id: str
    kind: ObservationKind
    summary: str
    id: str = field(default_factory=lambda: str(uuid4()))
    confidence: float = 1.0
    evidence: list[dict[str, Any]] = field(default_factory=list)
    proposed_next_action: str | None = None
    source: str | None = None
    suppressed: bool = False
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["kind"] = self.kind.value
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Observation:
        payload = dict(data)
        payload["kind"] = ObservationKind(payload.get("kind", ObservationKind.EXTRACT.value))
        return cls(**{k: v for k, v in payload.items() if k in cls.__dataclass_fields__})


class ObservationStore:
    def __init__(self, store: JsonStore | None = None) -> None:
        self._memory: dict[str, Observation] = {}
        self._store = store

    def put(self, observation: Observation) -> Observation:
        self._memory[observation.id] = observation
        if self._store is not None:
            self._store.put_item("observations", observation.id, observation.to_dict())
        return observation

    def list(
        self,
        *,
        goal_id: str | None = None,
        include_suppressed: bool = False,
    ) -> list[Observation]:
        if self._store is not None:
            for raw in self._store.list_items("observations"):
                obs = Observation.from_dict(raw)
                self._memory.setdefault(obs.id, obs)
        items = list(self._memory.values())
        if goal_id is not None:
            items = [o for o in items if o.goal_id == goal_id]
        if not include_suppressed:
            items = [o for o in items if not o.suppressed]
        return sorted(items, key=lambda o: o.created_at, reverse=True)

    def stale_for_goal(
        self,
        goal_id: str,
        *,
        older_than_iso: str,
    ) -> list[Observation]:
        return [
            o
            for o in self.list(goal_id=goal_id, include_suppressed=True)
            if o.created_at < older_than_iso
        ]


class SideEffectAttempted(RuntimeError):
    """Raised when observe-only work tries to mutate external state."""


ALLOWED_OBSERVE_ACTIONS = frozenset({"observe", "read", "extract", "threshold_check"})


def assert_observe_only(action: str) -> None:
    if action not in ALLOWED_OBSERVE_ACTIONS:
        raise SideEffectAttempted(
            f"observe-only job cannot perform action '{action}'"
        )


def run_goal_observe(
    goal: Goal,
    *,
    store: ObservationStore,
    sources: dict[str, Any] | None = None,
    action: str = "observe",
) -> Observation:
    """Read-only observation within the goal's allowed_sources.

    Does not require a loaded primary LLM. External side-effect actions raise.
    """
    assert_observe_only(action)
    allowed = set(goal.allowed_sources or ["*"])
    available = dict(sources or {})
    evidence: list[dict[str, Any]] = []
    for name, payload in available.items():
        if "*" not in allowed and name not in allowed:
            continue
        evidence.append(
            {
                "source": name,
                "snapshot": payload,
                "partition": goal.partition_key(),
            }
        )
    kind = ObservationKind.EXTRACT if evidence else ObservationKind.THRESHOLD
    summary = (
        f"observe:{goal.id} sources={len(evidence)}"
        if evidence
        else f"observe:{goal.id} no_allowed_sources"
    )
    return store.put(
        Observation(
            goal_id=goal.id,
            kind=kind,
            summary=summary,
            confidence=1.0 if evidence else 0.4,
            evidence=evidence,
            proposed_next_action="prepare_draft" if evidence else None,
            source=",".join(sorted(available)) if available else None,
        )
    )


def observe_goal_id(
    goal_id: str,
    *,
    goals: GoalStore,
    store: ObservationStore,
    sources: dict[str, Any] | None = None,
    action: str = "observe",
) -> Observation:
    goal = goals.get(goal_id)
    if goal is None:
        raise KeyError(f"unknown goal {goal_id}")
    return run_goal_observe(goal, store=store, sources=sources, action=action)
