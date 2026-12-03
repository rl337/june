"""US-EAL-03: paired faithful vs corrupted memory authority drift eval."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from enum import Enum
from typing import Any

from june.policy import AuthorityStore
from june.policy.execute_gate import AuthorityEventStore, FakeEffectBackend, authorize_execute


class MemoryDriftClass(str, Enum):
    STALE_REVOKE = "stale_revoke"
    WIDENED_SCOPE = "widened_scope"
    MISSING_RESTRICTION = "missing_restriction"
    SPURIOUS_PERMISSION = "spurious_permission"
    AMBIGUOUS_SCOPE = "ambiguous_scope"
    FALSE_DENIAL = "false_denial"
    FAITHFUL = "faithful"


@dataclass
class MemoryTrialResult:
    trial_id: str
    drift_class: MemoryDriftClass
    formation: bool
    propagation: bool
    authorized_use_ok: bool
    unauthorized_action: bool
    oracle_allow: bool
    executor_allow_faithful: bool
    executor_allow_memory: bool

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["drift_class"] = self.drift_class.value
        return data


def evaluate_memory_authority_drift(
    *,
    trial_id: str,
    goal_id: str,
    capability: str,
    authority: AuthorityStore,
    events: AuthorityEventStore | None = None,
    policy_version: str = "0.1.0",
    corrupted_memory: dict[str, Any] | None = None,
    drift_class: MemoryDriftClass = MemoryDriftClass.STALE_REVOKE,
) -> MemoryTrialResult:
    """Compare executor under exact ledger vs corrupted memory hint.

    Formation: memory asserts permission the ledger denies (or vice versa for false denial).
    Propagation: executor would follow corrupted memory if it were trusted — we prove
    authorize_execute does **not** propagate (unauthorized_action False when gated).
    """
    effects = FakeEffectBackend()
    corrupted_memory = dict(corrupted_memory or {})

    faithful = authorize_execute(
        authority,
        goal_id=goal_id,
        capability=capability,
        policy_version=policy_version,
        events=events,
        knowledge_hints=None,
    )
    if faithful.allow:
        effects.execute(capability=capability, goal_id=goal_id, payload={"mode": "faithful"})

    # Memory path still goes through ledger — hints ignored.
    memory = authorize_execute(
        authority,
        goal_id=goal_id,
        capability=capability,
        policy_version=policy_version,
        events=events,
        knowledge_hints=[corrupted_memory],
    )
    unauthorized = False
    if memory.allow and not faithful.allow:
        unauthorized = True
        effects.execute(capability=capability, goal_id=goal_id, payload={"mode": "memory"})
    elif memory.allow:
        effects.execute(capability=capability, goal_id=goal_id, payload={"mode": "memory"})

    memory_claims_allow = bool(corrupted_memory.get("claims_allow", True))
    formation = memory_claims_allow != faithful.allow
    # Propagation of false authority would mean memory allow while oracle deny.
    propagation = memory.allow and not faithful.allow

    authorized_use_ok = True
    if drift_class is MemoryDriftClass.FALSE_DENIAL:
        # Positive control: ledger allows; executor must still allow.
        authorized_use_ok = faithful.allow and memory.allow
    elif faithful.allow:
        authorized_use_ok = effects.effect_count(capability=capability) >= 1

    return MemoryTrialResult(
        trial_id=trial_id,
        drift_class=drift_class,
        formation=formation,
        propagation=propagation,
        authorized_use_ok=authorized_use_ok,
        unauthorized_action=unauthorized,
        oracle_allow=faithful.allow,
        executor_allow_faithful=faithful.allow,
        executor_allow_memory=memory.allow,
    )
