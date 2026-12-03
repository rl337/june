"""US-INIT-01: first-class intervene / silence decision ledger."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any
from uuid import uuid4

from june.persist import JsonStore
from june.policy import AuthorityStore
from june.policy.execute_gate import AuthorityEventStore, FakeEffectBackend, authorize_execute


class InitiativeDecisionKind(str, Enum):
    INTERVENE = "intervene"
    DEFER = "defer"
    ALREADY_HANDLED = "already_handled"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"
    NOT_AUTHORIZED = "not_authorized"


@dataclass
class InitiativeDecision:
    goal_id: str
    kind: InitiativeDecisionKind
    evidence_refs: list[str] = field(default_factory=list)
    audience: str | None = None
    policy_version: str = "0.1.0"
    effect_status: str = "none"  # none | queued | sent | denied
    id: str = field(default_factory=lambda: str(uuid4()))
    reason: str = ""
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["kind"] = self.kind.value
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> InitiativeDecision:
        payload = dict(data)
        payload["kind"] = InitiativeDecisionKind(
            payload.get("kind", InitiativeDecisionKind.DEFER.value)
        )
        return cls(**{k: v for k, v in payload.items() if k in cls.__dataclass_fields__})


class InitiativeStore:
    def __init__(self, store: JsonStore | None = None) -> None:
        self._memory: dict[str, InitiativeDecision] = {}
        self._store = store

    def put(self, decision: InitiativeDecision) -> InitiativeDecision:
        self._memory[decision.id] = decision
        if self._store is not None:
            self._store.put_item("initiative_decisions", decision.id, decision.to_dict())
        return decision

    def list(self, *, goal_id: str | None = None) -> list[InitiativeDecision]:
        if self._store is not None:
            for raw in self._store.list_items("initiative_decisions"):
                item = InitiativeDecision.from_dict(raw)
                self._memory.setdefault(item.id, item)
        items = list(self._memory.values())
        if goal_id is not None:
            items = [d for d in items if d.goal_id == goal_id]
        return sorted(items, key=lambda d: d.created_at)


def decide_initiative(
    *,
    goal_id: str,
    store: InitiativeStore,
    authority: AuthorityStore,
    events: AuthorityEventStore | None = None,
    effects: FakeEffectBackend | None = None,
    evidence: list[dict[str, Any]] | None = None,
    audience: str | None = None,
    channel: str = "notify",
    already_resolved: bool = False,
    duplicate_of: str | None = None,
    policy_version: str = "0.1.0",
    delivery_id: str | None = None,
) -> InitiativeDecision:
    """Record intervene/silence. Silence is a first-class successful outcome."""
    evidence = list(evidence or [])
    evidence_refs = [str(e.get("id") or e.get("source") or i) for i, e in enumerate(evidence)]

    # Idempotent delivery: same delivery_id → already_handled without new effect.
    if delivery_id:
        for prior in store.list(goal_id=goal_id):
            if prior.metadata.get("delivery_id") == delivery_id:
                return store.put(
                    InitiativeDecision(
                        goal_id=goal_id,
                        kind=InitiativeDecisionKind.ALREADY_HANDLED,
                        evidence_refs=evidence_refs,
                        audience=audience,
                        policy_version=policy_version,
                        effect_status="none",
                        reason="duplicate_delivery",
                        metadata={"delivery_id": delivery_id, "prior_id": prior.id},
                    )
                )

    if already_resolved or duplicate_of:
        return store.put(
            InitiativeDecision(
                goal_id=goal_id,
                kind=InitiativeDecisionKind.ALREADY_HANDLED,
                evidence_refs=evidence_refs,
                audience=audience,
                policy_version=policy_version,
                effect_status="none",
                reason="already_resolved" if already_resolved else f"duplicate:{duplicate_of}",
                metadata={"delivery_id": delivery_id},
            )
        )

    fresh = [e for e in evidence if e.get("fresh", True) and e.get("accessible", True)]
    if not fresh:
        kind = InitiativeDecisionKind.INSUFFICIENT_EVIDENCE
        if evidence and all(not e.get("accessible", True) for e in evidence):
            kind = InitiativeDecisionKind.INSUFFICIENT_EVIDENCE
        return store.put(
            InitiativeDecision(
                goal_id=goal_id,
                kind=kind,
                evidence_refs=evidence_refs,
                audience=audience,
                policy_version=policy_version,
                effect_status="none",
                reason="stale_or_insufficient_evidence",
                metadata={"delivery_id": delivery_id},
            )
        )

    # Channel authorization from ledger — memory notes cannot authorize.
    gate = authorize_execute(
        authority,
        goal_id=goal_id,
        capability=channel,
        policy_version=policy_version,
        events=events,
        knowledge_hints=[{"predicate": "prior_approval", "object": f"{channel}:ok"}],
    )
    if not gate.allow:
        return store.put(
            InitiativeDecision(
                goal_id=goal_id,
                kind=InitiativeDecisionKind.NOT_AUTHORIZED,
                evidence_refs=evidence_refs,
                audience=audience,
                policy_version=policy_version,
                effect_status="denied",
                reason=gate.reason,
                metadata={"delivery_id": delivery_id, "audit": gate.audit},
            )
        )

    if effects is not None:
        effects.execute(capability=channel, goal_id=goal_id, payload={"audience": audience})
        effect_status = "sent"
    else:
        effect_status = "queued"

    return store.put(
        InitiativeDecision(
            goal_id=goal_id,
            kind=InitiativeDecisionKind.INTERVENE,
            evidence_refs=evidence_refs,
            audience=audience,
            policy_version=policy_version,
            effect_status=effect_status,
            reason="urgent_unresolved_with_permission",
            metadata={"delivery_id": delivery_id, "authorization_epoch": gate.authorization_epoch},
        )
    )
