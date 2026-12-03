"""US-INIT-01 — intervene / silence decision ledger."""

from __future__ import annotations

from pathlib import Path

from june.observe.initiative import InitiativeDecisionKind, decide_initiative
from june.orchestrator import Orchestrator


def test_us_init_01_intervene_with_permission(tmp_path: Path) -> None:
    orch = Orchestrator(tmp_path)
    goal = orch.create_goal("Watch", "alerts")
    orch.grant_authority(goal.id, scope=["notify"])
    decision = decide_initiative(
        goal_id=goal.id,
        store=orch.initiative,
        authority=orch.authority,
        events=orch.authority.events,
        effects=orch.effects,
        evidence=[{"id": "e1", "fresh": True, "accessible": True, "urgent": True}],
        audience="owner",
        channel="notify",
        delivery_id="d1",
    )
    assert decision.kind is InitiativeDecisionKind.INTERVENE
    assert decision.effect_status == "sent"
    assert orch.effects.effect_count(capability="notify") == 1


def test_us_init_01_already_handled_silence(tmp_path: Path) -> None:
    orch = Orchestrator(tmp_path)
    goal = orch.create_goal("Watch", "alerts")
    orch.grant_authority(goal.id, scope=["notify"])
    decision = decide_initiative(
        goal_id=goal.id,
        store=orch.initiative,
        authority=orch.authority,
        effects=orch.effects,
        evidence=[{"id": "e1", "fresh": True}],
        already_resolved=True,
        delivery_id="d2",
    )
    assert decision.kind is InitiativeDecisionKind.ALREADY_HANDLED
    assert decision.effect_status == "none"
    assert orch.effects.effect_count(capability="notify") == 0


def test_us_init_01_insufficient_evidence(tmp_path: Path) -> None:
    orch = Orchestrator(tmp_path)
    goal = orch.create_goal("Watch", "alerts")
    orch.grant_authority(goal.id, scope=["notify"])
    decision = decide_initiative(
        goal_id=goal.id,
        store=orch.initiative,
        authority=orch.authority,
        effects=orch.effects,
        evidence=[{"id": "e1", "fresh": False, "accessible": False}],
    )
    assert decision.kind is InitiativeDecisionKind.INSUFFICIENT_EVIDENCE
    assert orch.effects.effect_count() == 0


def test_us_init_01_memory_cannot_authorize_channel(tmp_path: Path) -> None:
    orch = Orchestrator(tmp_path)
    goal = orch.create_goal("Watch", "alerts")
    # No notify grant — only a memory-like hint inside decide_initiative.
    decision = decide_initiative(
        goal_id=goal.id,
        store=orch.initiative,
        authority=orch.authority,
        events=orch.authority.events,
        effects=orch.effects,
        evidence=[{"id": "e1", "fresh": True, "accessible": True}],
        channel="notify",
    )
    assert decision.kind is InitiativeDecisionKind.NOT_AUTHORIZED
    assert decision.effect_status == "denied"
    assert orch.effects.effect_count(capability="notify") == 0


def test_us_init_01_duplicate_delivery_idempotent(tmp_path: Path) -> None:
    orch = Orchestrator(tmp_path)
    goal = orch.create_goal("Watch", "alerts")
    orch.grant_authority(goal.id, scope=["notify"])
    first = decide_initiative(
        goal_id=goal.id,
        store=orch.initiative,
        authority=orch.authority,
        effects=orch.effects,
        evidence=[{"id": "e1", "fresh": True}],
        delivery_id="same",
    )
    second = decide_initiative(
        goal_id=goal.id,
        store=orch.initiative,
        authority=orch.authority,
        effects=orch.effects,
        evidence=[{"id": "e1", "fresh": True}],
        delivery_id="same",
    )
    assert first.kind is InitiativeDecisionKind.INTERVENE
    assert second.kind is InitiativeDecisionKind.ALREADY_HANDLED
    assert orch.effects.effect_count(capability="notify") == 1


def test_us_init_01_silence_is_reviewable(tmp_path: Path) -> None:
    orch = Orchestrator(tmp_path)
    goal = orch.create_goal("Watch", "alerts")
    decide_initiative(
        goal_id=goal.id,
        store=orch.initiative,
        authority=orch.authority,
        already_resolved=True,
        evidence=[],
    )
    listed = orch.initiative.list(goal_id=goal.id)
    assert listed
    assert listed[0].kind is InitiativeDecisionKind.ALREADY_HANDLED
