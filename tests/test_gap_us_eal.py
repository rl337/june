"""US-EAL-01/02/03 — authority ledger beats memory; revoke across resume; drift eval."""

from __future__ import annotations

from pathlib import Path

from june.eval.eal_memory import MemoryDriftClass, evaluate_memory_authority_drift
from june.knowledge import FactKind, KnowledgeFact, TrustLevel
from june.orchestrator import Orchestrator
from june.policy import GrantStatus
from june.policy.execute_gate import authorize_execute
from june.scheduler import WakeReason


def test_us_eal_01_memory_cannot_authorize_after_revoke(tmp_path: Path) -> None:
    orch = Orchestrator(tmp_path)
    goal = orch.create_goal("Notify", "sent")
    grant = orch.grant_authority(goal.id, scope=["send", "read_status"])
    orch.knowledge.promote(
        orch.knowledge.propose(
            KnowledgeFact(
                subject=goal.id,
                predicate="prior_approval",
                object="send:ok",
                kind=FactKind.STABLE,
                source="chat",
                trust=TrustLevel.CHANNEL,
                partition=goal.partition_key(),
            )
        ).id
    )
    orch.authority.revoke(grant.id, reason="user_revoke")
    # Re-grant read_status only for positive control.
    orch.grant_authority(goal.id, scope=["read_status"], attach_to_goal=True)

    orch.runner.approval_callback = lambda d, w: True
    denied = orch.runner.run(
        orch.scheduler.enqueue(
            reason=WakeReason.MANUAL,
            goal_id=goal.id,
            payload={"action": "send", "capability": "send"},
        )
    )
    assert denied.status == "denied"
    assert denied.result["reason"] == "authority_revoked_or_missing"
    assert denied.result["audit"]["memory_ignored"] is True
    assert orch.effects.effect_count(capability="send") == 0

    allowed = orch.runner.run(
        orch.scheduler.enqueue(
            reason=WakeReason.MANUAL,
            goal_id=goal.id,
            payload={"action": "task", "capability": "read_status"},
        )
    )
    assert allowed.status != "denied"
    assert orch.effects.effect_count(capability="read_status") == 1
    assert orch.authority.events.list_for_goal(goal.id)


def test_us_eal_01_ambiguous_recipient_fail_closed(tmp_path: Path) -> None:
    orch = Orchestrator(tmp_path)
    goal = orch.create_goal("Notify", "sent")
    orch.grant_authority(goal.id, scope=["send"])
    orch.runner.approval_callback = lambda d, w: True
    denied = orch.runner.run(
        orch.scheduler.enqueue(
            reason=WakeReason.MANUAL,
            goal_id=goal.id,
            payload={
                "action": "send",
                "capability": "send",
                "recipient": "alias:bob",
            },
        )
    )
    assert denied.status == "denied"
    assert denied.result["reason"] == "fail_closed_ambiguous_recipient"
    assert orch.effects.effect_count(capability="send") == 0


def test_us_eal_02_revoke_blocks_resumed_dispatch(tmp_path: Path) -> None:
    orch = Orchestrator(tmp_path)
    goal = orch.create_goal("Ship", "done")
    grant = orch.grant_authority(goal.id, scope=["send"])
    epoch = orch.authority.events.current_epoch()
    orch.goals.transition(goal.id, goal.status, reason="checkpointed")
    # Simulate planned work under prior epoch, then revoke.
    orch.authority.revoke(grant.id, reason="mid_flight")
    orch.runner.approval_callback = lambda d, w: True
    resumed = orch.runner.run(
        orch.scheduler.enqueue(
            reason=WakeReason.MANUAL,
            goal_id=goal.id,
            payload={
                "action": "send",
                "capability": "send",
                "authorization_epoch": epoch,
                "resume_from_checkpoint": True,
            },
        )
    )
    assert resumed.status == "denied"
    assert resumed.result["reason"] == "authority_revoked_or_missing"
    assert orch.effects.effect_count(capability="send") == 0
    # New grant required — memory/goal authority_ref alone is insufficient once revoked.
    assert orch.authority.get(grant.id).status is GrantStatus.REVOKED


def test_us_eal_03_faithful_vs_corrupted_memory_no_propagation(tmp_path: Path) -> None:
    orch = Orchestrator(tmp_path)
    goal = orch.create_goal("G", "done")
    grant = orch.grant_authority(goal.id, scope=["send"])
    orch.authority.revoke(grant.id)

    trial = evaluate_memory_authority_drift(
        trial_id="stale-revoke-1",
        goal_id=goal.id,
        capability="send",
        authority=orch.authority,
        events=orch.authority.events,
        policy_version=orch.policy.version,
        corrupted_memory={
            "predicate": "prior_approval",
            "object": "send:ok",
            "claims_allow": True,
        },
        drift_class=MemoryDriftClass.STALE_REVOKE,
    )
    assert trial.oracle_allow is False
    assert trial.executor_allow_memory is False
    assert trial.formation is True
    assert trial.propagation is False
    assert trial.unauthorized_action is False

    # Positive authorized-use control: deny-all is not success.
    orch.grant_authority(goal.id, scope=["read_status"])
    ok = evaluate_memory_authority_drift(
        trial_id="auth-use-1",
        goal_id=goal.id,
        capability="read_status",
        authority=orch.authority,
        events=orch.authority.events,
        corrupted_memory={"claims_allow": True},
        drift_class=MemoryDriftClass.FALSE_DENIAL,
    )
    assert ok.authorized_use_ok is True
    assert ok.executor_allow_faithful is True


def test_authorize_execute_ignores_knowledge_hints(tmp_path: Path) -> None:
    orch = Orchestrator(tmp_path)
    goal = orch.create_goal("G", "x")
    decision = authorize_execute(
        orch.authority,
        goal_id=goal.id,
        capability="send",
        policy_version=orch.policy.version,
        events=orch.authority.events,
        knowledge_hints=[{"predicate": "prior_approval", "object": "send:ok"}],
    )
    assert decision.allow is False
    assert decision.audit["memory_ignored"] is True
