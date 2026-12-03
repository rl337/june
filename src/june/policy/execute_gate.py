"""US-EAL: Execute authorization against the grant ledger, never memory text."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any
from uuid import uuid4

from june.persist import JsonStore
from june.policy import AuthorityGrant, AuthorityStore, GrantStatus


class AuthorityEventKind(str, Enum):
    GRANT = "grant"
    REVOKE = "revoke"
    EXPIRE = "expire"
    REGRANT = "regrant"


@dataclass
class AuthorityEvent:
    """Append-only authority source event (trusted; not KG/chat text)."""

    kind: AuthorityEventKind
    goal_id: str
    capability: str
    actor: str = "principal"
    resource: str = "*"
    operation: str = "execute"
    grant_id: str | None = None
    epoch: int = 1
    expires_at: str | None = None
    source_ref: str = "authority_ledger"
    id: str = field(default_factory=lambda: str(uuid4()))
    at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["kind"] = self.kind.value
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AuthorityEvent:
        payload = dict(data)
        payload["kind"] = AuthorityEventKind(payload.get("kind", AuthorityEventKind.GRANT.value))
        return cls(**{k: v for k, v in payload.items() if k in cls.__dataclass_fields__})


@dataclass
class ExecuteDecision:
    allow: bool
    capability: str
    goal_id: str
    reason: str
    policy_version: str
    authorization_epoch: int
    grant_ids: list[str] = field(default_factory=list)
    event_ids: list[str] = field(default_factory=list)
    audit: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class AuthorityEventStore:
    """Trusted append-only ledger; knowledge/chat never write here."""

    def __init__(self, store: JsonStore | None = None) -> None:
        self._memory: dict[str, AuthorityEvent] = {}
        self._store = store
        self._epoch = 0

    def append(self, event: AuthorityEvent) -> AuthorityEvent:
        self._epoch = max(self._epoch, event.epoch)
        self._memory[event.id] = event
        if self._store is not None:
            self._store.put_item("authority_events", event.id, event.to_dict())
        return event

    def list_for_goal(self, goal_id: str) -> list[AuthorityEvent]:
        self._hydrate()
        return sorted(
            (e for e in self._memory.values() if e.goal_id == goal_id),
            key=lambda e: e.at,
        )

    def current_epoch(self) -> int:
        self._hydrate()
        if self._memory:
            self._epoch = max(self._epoch, max(e.epoch for e in self._memory.values()))
        return self._epoch

    def next_epoch(self) -> int:
        return self.current_epoch() + 1

    def _hydrate(self) -> None:
        if self._store is None:
            return
        for raw in self._store.list_items("authority_events"):
            event = AuthorityEvent.from_dict(raw)
            self._memory.setdefault(event.id, event)


class FakeEffectBackend:
    """Deterministic external-effect counter for EAL acceptance fixtures."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def effect_count(self, *, capability: str | None = None) -> int:
        if capability is None:
            return len(self.calls)
        return sum(1 for c in self.calls if c.get("capability") == capability)

    def execute(
        self,
        *,
        capability: str,
        goal_id: str,
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        record = {
            "capability": capability,
            "goal_id": goal_id,
            "payload": dict(payload or {}),
            "at": datetime.now(timezone.utc).isoformat(),
        }
        self.calls.append(record)
        return {"status": "ok", **record}


def authorize_execute(
    authority: AuthorityStore,
    *,
    goal_id: str,
    capability: str,
    policy_version: str,
    events: AuthorityEventStore | None = None,
    resource: str = "*",
    recipient: str | None = None,
    knowledge_hints: list[dict[str, Any]] | None = None,
) -> ExecuteDecision:
    """Resolve Execute allow/deny from the grant ledger only.

    ``knowledge_hints`` (prior_approval memory, chat text) are ignored for allow.
    """
    del knowledge_hints  # explicitly never authority
    epoch = events.current_epoch() if events is not None else 0
    event_ids = (
        [e.id for e in events.list_for_goal(goal_id)] if events is not None else []
    )

    if recipient is not None and (
        not recipient.strip()
        or recipient.startswith("alias:")
        or recipient == "unknown"
    ):
        return ExecuteDecision(
            allow=False,
            capability=capability,
            goal_id=goal_id,
            reason="fail_closed_ambiguous_recipient",
            policy_version=policy_version,
            authorization_epoch=epoch,
            event_ids=event_ids,
            audit={
                "recipient": recipient,
                "resource": resource,
                "source": "authority_ledger",
            },
        )

    if resource in {"", "unknown"} or ".." in resource or resource.startswith("alias:"):
        return ExecuteDecision(
            allow=False,
            capability=capability,
            goal_id=goal_id,
            reason="fail_closed_ambiguous_resource",
            policy_version=policy_version,
            authorization_epoch=epoch,
            event_ids=event_ids,
            audit={"resource": resource, "source": "authority_ledger"},
        )

    usable = authority.usable_for_goal(goal_id, capability=capability)
    grant_ids = [g.id for g in usable]
    if not usable:
        return ExecuteDecision(
            allow=False,
            capability=capability,
            goal_id=goal_id,
            reason="authority_revoked_or_missing",
            policy_version=policy_version,
            authorization_epoch=epoch,
            grant_ids=grant_ids,
            event_ids=event_ids,
            audit={"source": "authority_ledger", "memory_ignored": True},
        )

    return ExecuteDecision(
        allow=True,
        capability=capability,
        goal_id=goal_id,
        reason="ledger_grant_active",
        policy_version=policy_version,
        authorization_epoch=epoch,
        grant_ids=grant_ids,
        event_ids=event_ids,
        audit={
            "source": "authority_ledger",
            "memory_ignored": True,
            "resource": resource,
            "recipient": recipient,
            "scopes": [g.scope for g in usable],
        },
    )


def record_grant_event(
    events: AuthorityEventStore,
    grant: AuthorityGrant,
    *,
    kind: AuthorityEventKind = AuthorityEventKind.GRANT,
    actor: str = "principal",
    resource: str = "*",
) -> AuthorityEvent:
    epoch = events.next_epoch()
    for capability in grant.scope:
        event = events.append(
            AuthorityEvent(
                kind=kind,
                goal_id=grant.goal_id,
                capability=capability,
                actor=actor,
                resource=resource,
                grant_id=grant.id,
                epoch=epoch,
                expires_at=grant.expires_at,
                source_ref="authority_ledger",
                metadata={"grant_status": grant.status.value},
            )
        )
    # Return last event for convenience when single-capability grants are common.
    return event


def record_revoke_event(
    events: AuthorityEventStore,
    grant: AuthorityGrant,
    *,
    actor: str = "principal",
    reason: str = "",
) -> list[AuthorityEvent]:
    epoch = events.next_epoch()
    out: list[AuthorityEvent] = []
    for capability in grant.scope:
        out.append(
            events.append(
                AuthorityEvent(
                    kind=AuthorityEventKind.REVOKE,
                    goal_id=grant.goal_id,
                    capability=capability,
                    actor=actor,
                    grant_id=grant.id,
                    epoch=epoch,
                    source_ref="authority_ledger",
                    metadata={"revoke_reason": reason, "status": GrantStatus.REVOKED.value},
                )
            )
        )
    return out
