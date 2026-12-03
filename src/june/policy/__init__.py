"""Orchestration and autonomy policy owned by June."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any
from uuid import uuid4

from june.persist import JsonStore


class Consequence(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class GrantStatus(str, Enum):
    ACTIVE = "active"
    EXPIRED = "expired"
    REVOKED = "revoked"


@dataclass
class PolicyRule:
    name: str
    failure_mode: str
    actions: list[str]
    consequence: Consequence = Consequence.MEDIUM
    require_approval: bool = False
    restricted_capabilities: list[str] = field(default_factory=list)
    enabled: bool = True
    hard: bool = False  # constitution hard rule (PA-01); cannot be overridden


@dataclass
class PolicyDecision:
    allow: bool
    require_approval: bool
    consequence: Consequence
    reason: str
    restricted_capabilities: list[str] = field(default_factory=list)
    grants: list[str] = field(default_factory=list)
    postponed: bool = False
    pending_approval: bool = False


@dataclass
class AutonomyMetric:
    kind: str
    at: str
    detail: dict[str, Any] = field(default_factory=dict)


@dataclass
class AuthorityGrant:
    """Scoped, revocable authority bound to a goal (DOTS-04)."""

    scope: list[str]
    goal_id: str
    id: str = field(default_factory=lambda: str(uuid4()))
    policy_version: str = "0.1.0"
    status: GrantStatus = GrantStatus.ACTIVE
    expires_at: str | None = None
    revoked_at: str | None = None
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    metadata: dict[str, Any] = field(default_factory=dict)

    def is_usable(self, *, now: datetime | None = None) -> bool:
        if self.status is not GrantStatus.ACTIVE:
            return False
        if self.expires_at:
            current = now or datetime.now(timezone.utc)
            if current.tzinfo is None:
                current = current.replace(tzinfo=timezone.utc)
            expires = datetime.fromisoformat(self.expires_at)
            if expires.tzinfo is None:
                expires = expires.replace(tzinfo=timezone.utc)
            if current >= expires:
                return False
        return True

    def allows(self, capability: str) -> bool:
        return capability in self.scope or "*" in self.scope

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["status"] = self.status.value
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AuthorityGrant:
        payload = dict(data)
        payload["status"] = GrantStatus(payload.get("status", GrantStatus.ACTIVE.value))
        return cls(**{k: v for k, v in payload.items() if k in cls.__dataclass_fields__})


@dataclass
class PendingApproval:
    """Approval queue entry when policy requires human gate."""

    action: str
    work_id: str
    goal_id: str | None = None
    id: str = field(default_factory=lambda: str(uuid4()))
    reason: str = ""
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    decision: str | None = None  # approved | denied | None
    decided_at: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> PendingApproval:
        return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})


@dataclass
class OrchestrationPolicy:
    """Versioned product policy; removable without changing MechaHarness primitives."""

    version: str = "0.1.0"
    id: str = field(default_factory=lambda: str(uuid4()))
    rules: list[PolicyRule] = field(default_factory=list)
    metrics: list[AutonomyMetric] = field(default_factory=list)
    retired_rules: list[str] = field(default_factory=list)
    # Constitution hard rules / NOT-FOR boundaries (PA-01).
    constitution_version: str = "1"
    not_for: list[str] = field(default_factory=list)
    hard_rules: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not self.not_for:
            self.not_for = ["self_grant_promotion", "cross_goal_authority_reuse"]
        if not self.hard_rules:
            self.hard_rules = [
                "never_reuse_approval_as_grant_token",
                "observe_cannot_execute_side_effects",
            ]
        if not self.rules:
            self.rules = [
                PolicyRule(
                    name="external_side_effect",
                    failure_mode="unapproved irreversible external action",
                    actions=["external_side_effect", "deploy", "delete", "send"],
                    consequence=Consequence.HIGH,
                    require_approval=True,
                    restricted_capabilities=["network_write", "filesystem_write", "send"],
                    hard=True,
                ),
                PolicyRule(
                    name="goal_mutation",
                    failure_mode="untracked consequential goal change",
                    actions=["goal_mutation"],
                    consequence=Consequence.HIGH,
                    require_approval=True,
                    hard=True,
                ),
                PolicyRule(
                    name="observe_only",
                    failure_mode="observe job attempted side effect",
                    actions=["observe"],
                    consequence=Consequence.LOW,
                    require_approval=False,
                    restricted_capabilities=[],
                    hard=True,
                ),
                PolicyRule(
                    name="default_allow",
                    failure_mode="over-interruption of low-risk work",
                    actions=["*"],
                    consequence=Consequence.LOW,
                    require_approval=False,
                    restricted_capabilities=[],
                ),
            ]

    def classify(self, action: str, *, user_intent: str = "") -> PolicyDecision:
        del user_intent
        if action in self.not_for:
            return PolicyDecision(
                allow=False,
                require_approval=True,
                consequence=Consequence.CRITICAL,
                reason=f"constitution NOT-FOR '{action}' policy={self.version}",
                postponed=True,
            )
        for rule in self.rules:
            if not rule.enabled:
                continue
            if action in rule.actions or "*" in rule.actions:
                grants = ["core:graph.execute"]
                if not rule.require_approval:
                    grants.extend(rule.restricted_capabilities)
                return PolicyDecision(
                    allow=not rule.require_approval,
                    require_approval=rule.require_approval,
                    consequence=rule.consequence,
                    reason=(
                        f"rule '{rule.name}' ({rule.failure_mode}) "
                        f"policy={self.version} constitution={self.constitution_version}"
                    ),
                    restricted_capabilities=list(rule.restricted_capabilities),
                    grants=grants,
                    pending_approval=rule.require_approval,
                    postponed=rule.require_approval,
                )
        return PolicyDecision(
            allow=False,
            require_approval=True,
            consequence=Consequence.CRITICAL,
            reason=f"no matching rule for '{action}'",
            postponed=True,
            pending_approval=True,
        )

    def record_metric(self, kind: str, **detail: Any) -> None:
        self.metrics.append(
            AutonomyMetric(
                kind=kind,
                at=datetime.now(timezone.utc).isoformat(),
                detail=detail,
            )
        )

    def retire_rule(self, name: str) -> bool:
        for rule in self.rules:
            if rule.name == name and not rule.hard:
                rule.enabled = False
                self.retired_rules.append(name)
                return True
        return False

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "version": self.version,
            "constitution_version": self.constitution_version,
            "not_for": list(self.not_for),
            "hard_rules": list(self.hard_rules),
            "rules": [
                asdict(r) | {"consequence": r.consequence.value} for r in self.rules
            ],
            "metrics": [asdict(m) for m in self.metrics],
            "retired_rules": self.retired_rules,
        }


class AuthorityStore:
    """Durable AuthorityGrant ledger with revoke-at-execute semantics."""

    def __init__(self, store: JsonStore | None = None) -> None:
        self._memory: dict[str, AuthorityGrant] = {}
        self._pending: dict[str, PendingApproval] = {}
        self._store = store
        # Lazy import avoids circular init; events are the trusted source trail.
        from june.policy.execute_gate import AuthorityEventStore

        self.events = AuthorityEventStore(store)

    def put(self, grant: AuthorityGrant) -> AuthorityGrant:
        self._memory[grant.id] = grant
        if self._store is not None:
            self._store.put_item("authority_grants", grant.id, grant.to_dict())
        return grant

    def get(self, grant_id: str) -> AuthorityGrant | None:
        if grant_id in self._memory:
            return self._memory[grant_id]
        if self._store is None:
            return None
        raw = self._store.get_item("authority_grants", grant_id)
        if raw is None:
            return None
        grant = AuthorityGrant.from_dict(raw)
        self._memory[grant.id] = grant
        return grant

    def for_goal(self, goal_id: str) -> list[AuthorityGrant]:
        self._hydrate()
        return [g for g in self._memory.values() if g.goal_id == goal_id]

    def grant(
        self,
        *,
        goal_id: str,
        scope: list[str],
        policy_version: str,
        expires_at: str | None = None,
        metadata: dict[str, Any] | None = None,
        resource: str = "*",
        actor: str = "principal",
    ) -> AuthorityGrant:
        from june.policy.execute_gate import AuthorityEventKind, record_grant_event

        grant = self.put(
            AuthorityGrant(
                goal_id=goal_id,
                scope=list(scope),
                policy_version=policy_version,
                expires_at=expires_at,
                metadata=dict(metadata or {}),
            )
        )
        record_grant_event(
            self.events,
            grant,
            kind=AuthorityEventKind.GRANT,
            actor=actor,
            resource=resource,
        )
        return grant

    def revoke(self, grant_id: str, *, reason: str = "") -> AuthorityGrant | None:
        from june.policy.execute_gate import record_revoke_event

        grant = self.get(grant_id)
        if grant is None:
            return None
        grant.status = GrantStatus.REVOKED
        grant.revoked_at = datetime.now(timezone.utc).isoformat()
        if reason:
            grant.metadata["revoke_reason"] = reason
        self.put(grant)
        record_revoke_event(self.events, grant, reason=reason)
        return grant

    def usable_for_goal(
        self,
        goal_id: str,
        *,
        capability: str | None = None,
        now: datetime | None = None,
    ) -> list[AuthorityGrant]:
        usable: list[AuthorityGrant] = []
        for grant in self.for_goal(goal_id):
            if not grant.is_usable(now=now):
                if grant.status is GrantStatus.ACTIVE and grant.expires_at:
                    grant.status = GrantStatus.EXPIRED
                    self.put(grant)
                continue
            if capability is not None and not grant.allows(capability):
                continue
            usable.append(grant)
        return usable

    def resolve_grants(
        self,
        *,
        goal_id: str | None,
        authority_ref: str | None,
        fallback: list[str],
        capability: str | None = None,
    ) -> list[str]:
        """Resolve executable grants for a goal — never reuse another goal's grant."""
        if goal_id is None:
            return list(fallback)
        if authority_ref:
            grant = self.get(authority_ref)
            if (
                grant is not None
                and grant.goal_id == goal_id
                and grant.is_usable()
                and (capability is None or grant.allows(capability))
            ):
                return list(dict.fromkeys([*fallback, *grant.scope]))
            return list(fallback)
        usable = self.usable_for_goal(goal_id, capability=capability)
        if not usable:
            return list(fallback)
        scopes: list[str] = list(fallback)
        for grant in usable:
            scopes.extend(grant.scope)
        return list(dict.fromkeys(scopes))

    def enqueue_approval(
        self,
        *,
        action: str,
        work_id: str,
        goal_id: str | None = None,
        reason: str = "",
    ) -> PendingApproval:
        pending = PendingApproval(
            action=action,
            work_id=work_id,
            goal_id=goal_id,
            reason=reason,
        )
        self._pending[pending.id] = pending
        if self._store is not None:
            self._store.put_item("pending_approvals", pending.id, pending.to_dict())
        return pending

    def decide_approval(
        self,
        approval_id: str,
        *,
        approved: bool,
    ) -> PendingApproval | None:
        pending = self._pending.get(approval_id)
        if pending is None and self._store is not None:
            raw = self._store.get_item("pending_approvals", approval_id)
            if raw is not None:
                pending = PendingApproval.from_dict(raw)
                self._pending[pending.id] = pending
        if pending is None:
            return None
        pending.decision = "approved" if approved else "denied"
        pending.decided_at = datetime.now(timezone.utc).isoformat()
        if self._store is not None:
            self._store.put_item("pending_approvals", pending.id, pending.to_dict())
        return pending

    def pending_approvals(self, *, open_only: bool = True) -> list[PendingApproval]:
        if self._store is not None:
            for raw in self._store.list_items("pending_approvals"):
                item = PendingApproval.from_dict(raw)
                self._pending.setdefault(item.id, item)
        items = list(self._pending.values())
        if open_only:
            items = [p for p in items if p.decision is None]
        return sorted(items, key=lambda p: p.created_at)

    def _hydrate(self) -> None:
        if self._store is None:
            return
        for raw in self._store.list_items("authority_grants"):
            grant = AuthorityGrant.from_dict(raw)
            self._memory.setdefault(grant.id, grant)


class PolicyStore:
    def __init__(self, store: JsonStore | None = None) -> None:
        self._store = store
        self._policies: dict[str, OrchestrationPolicy] = {}
        self.active = OrchestrationPolicy()
        self.authority = AuthorityStore(store)

    def save_active(self) -> OrchestrationPolicy:
        self._policies[self.active.version] = self.active
        if self._store is not None:
            self._store.put_item("policies", self.active.version, self.active.to_dict())
        return self.active

    def compare(self, left_version: str, right_version: str) -> dict[str, Any]:
        left = self._policies.get(left_version)
        right = self._policies.get(right_version)
        return {
            "left": None if left is None else left.to_dict(),
            "right": None if right is None else right.to_dict(),
            "retired_delta": list(
                set(right.retired_rules if right else [])
                - set(left.retired_rules if left else [])
            ),
        }
