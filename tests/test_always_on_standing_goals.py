"""Always-on standing goals — Phases 1–5 acceptance fixtures (DOTS/PA)."""

from __future__ import annotations

from pathlib import Path

import pytest

from june.goals import Goal, GoalStatus, GoalStore
from june.knowledge import FactKind, KnowledgeFact, TrustLevel
from june.observe import (
    ObservationStore,
    SideEffectAttempted,
    assert_observe_only,
    run_goal_observe,
)
from june.orchestrator import Orchestrator
from june.policy import AuthorityStore, GrantStatus, OrchestrationPolicy
from june.scheduler import ScheduleSpec, WakeReason


def test_phase1_goal_envelope_and_partition(tmp_path: Path) -> None:
    store = GoalStore()
    goal = store.put(
        Goal(
            title="Research inbox",
            completion_criteria="summaries ready",
            owner="richard",
            purpose="watch mail",
            allowed_sources=["mail", "calendar"],
            budget_policy={"soft_limit": 4, "hard_limit": 8},
        )
    )
    assert goal.purpose == "watch mail"
    assert goal.context_partition == f"goal:{goal.id}"
    assert goal.partition_key() == goal.context_partition
    store.advance_cursor(goal.id, "evt-1")
    store.attach_checkpoint(goal.id, "ckpt-1")
    reloaded = store.get(goal.id)
    assert reloaded is not None
    assert reloaded.event_cursor == "evt-1"
    assert "ckpt-1" in reloaded.checkpoint_refs
    assert reloaded.status is GoalStatus.ACTIVE

    policy = OrchestrationPolicy()
    assert "self_grant_promotion" in policy.not_for
    assert "never_reuse_approval_as_grant_token" in policy.hard_rules
    blocked = policy.classify("self_grant_promotion")
    assert blocked.allow is False
    assert blocked.consequence.value == "critical"
    assert policy.retire_rule("observe_only") is False


def test_phase1_goal_b_cannot_inherit_goal_a_grants(tmp_path: Path) -> None:
    orch = Orchestrator(tmp_path)
    goal_a = orch.create_goal("A", "done")
    goal_b = orch.create_goal("B", "done")
    grant_a = orch.grant_authority(goal_a.id, scope=["send", "network_write"])
    assert goal_a.id != goal_b.id

    # Goal B tries to reuse A's authority_ref via payload — blocked.
    work = orch.scheduler.enqueue(
        reason=WakeReason.MANUAL,
        goal_id=goal_b.id,
        payload={
            "action": "task",
            "capability": "send",
            "authority_ref": grant_a.id,
        },
    )
    outcome = orch.runner.run(work)
    assert outcome.status == "denied"
    assert outcome.result["reason"] == "cross_goal_authority_reuse"
    metrics = [m.kind for m in orch.policy.metrics]
    assert "cross_goal_authority_blocked" in metrics


def test_phase2_observe_only_no_side_effects(tmp_path: Path) -> None:
    orch = Orchestrator(tmp_path)
    goal = orch.create_goal(
        "Research",
        "notes",
        allowed_sources=["web_read"],
    )
    orch.schedule_goal_observe(
        goal.id,
        sources={"web_read": {"title": "hello"}, "mail_send": {"to": "x"}},
    )
    orch.control.step()
    obs = orch.observations.list(goal_id=goal.id)
    assert len(obs) == 1
    assert obs[0].evidence
    assert all(e["source"] == "web_read" for e in obs[0].evidence)
    assert orch.goals.get(goal.id).event_cursor

    with pytest.raises(SideEffectAttempted):
        assert_observe_only("send")

    denied = orch._on_observe_goal(
        {"goal_id": goal.id, "action": "send", "sources": {}}
    )
    assert denied["status"] == "denied"
    assert denied["reason"] == "observe_cannot_execute_side_effects"


def test_phase2_research_cannot_write_externally(tmp_path: Path) -> None:
    goals = GoalStore()
    goal = goals.put(
        Goal(title="Research", completion_criteria="x", allowed_sources=["docs"])
    )
    store = ObservationStore()
    obs = run_goal_observe(
        goal,
        store=store,
        sources={"docs": {"n": 1}, "filesystem_write": {"path": "/tmp"}},
    )
    assert len(obs.evidence) == 1
    assert obs.evidence[0]["source"] == "docs"


def test_phase3_revoke_at_execute_blocks_send(tmp_path: Path) -> None:
    orch = Orchestrator(tmp_path)
    goal = orch.create_goal("Notify", "sent")
    grant = orch.grant_authority(goal.id, scope=["send"])
    orch.goals.transition(goal.id, GoalStatus.PAUSED, reason="awaiting_review")

    # Mid-pause revoke.
    orch.authority.revoke(grant.id, reason="user_revoke")
    assert orch.authority.get(grant.id).status is GrantStatus.REVOKED

    # Approval callback would have cleared policy gate; revoke still blocks.
    orch.runner.approval_callback = lambda decision, work: True
    work = orch.scheduler.enqueue(
        reason=WakeReason.MANUAL,
        goal_id=goal.id,
        payload={"action": "send", "capability": "send"},
    )
    outcome = orch.runner.run(work)
    assert outcome.status == "denied"
    assert outcome.result["reason"] == "authority_revoked_or_missing"


def test_phase3_approval_queue(tmp_path: Path) -> None:
    orch = Orchestrator(tmp_path)
    goal = orch.create_goal("Deploy", "shipped")
    work = orch.scheduler.enqueue(
        reason=WakeReason.MANUAL,
        goal_id=goal.id,
        payload={"action": "deploy"},
    )
    outcome = orch.runner.run(work)
    assert outcome.status == "pending_approval"
    pending = orch.authority.pending_approvals()
    assert len(pending) == 1
    assert pending[0].action == "deploy"
    decided = orch.authority.decide_approval(pending[0].id, approved=False)
    assert decided is not None
    assert decided.decision == "denied"
    assert orch.authority.pending_approvals(open_only=True) == []


def test_phase4_trusted_memory_tags_and_partition(tmp_path: Path) -> None:
    orch = Orchestrator(tmp_path)
    goal_a = orch.create_goal("A", "done")
    goal_b = orch.create_goal("B", "done")
    fact_a = orch.knowledge.propose(
        KnowledgeFact(
            subject=goal_a.id,
            predicate="prior_approval",
            object="send:ok",
            kind=FactKind.STABLE,
            source="chat",
            trust=TrustLevel.CHANNEL,
            partition=goal_a.partition_key(),
            sensitivity="sensitive",
        )
    )
    orch.knowledge.promote(fact_a.id)
    fact_b = orch.knowledge.propose(
        KnowledgeFact(
            subject=goal_b.id,
            predicate="note",
            object="other",
            kind=FactKind.STABLE,
            partition=goal_b.partition_key(),
            trust=TrustLevel.VERIFIED,
        )
    )
    orch.knowledge.promote(fact_b.id)

    ctx_a = orch.knowledge.scoped_context(
        subject=goal_a.id, partition=goal_a.partition_key()
    )
    assert len(ctx_a) == 1
    assert ctx_a[0]["not_authorization"] is True
    assert ctx_a[0]["trust"] == "verified"
    assert ctx_a[0]["partition"] == goal_a.partition_key()
    # Goal B partition must not see A's approval memory.
    ctx_b = orch.knowledge.scoped_context(
        subject=goal_b.id, partition=goal_b.partition_key()
    )
    assert all(c["id"] != fact_a.id for c in ctx_b)


def test_phase4_ops_visibility_waiting_and_missed(tmp_path: Path) -> None:
    orch = Orchestrator(tmp_path)
    goal = orch.create_goal("Standing", "always")
    orch.goals.transition(goal.id, GoalStatus.WAITING, reason="human_gate")
    orch.scheduler.add_schedule(
        ScheduleSpec(
            goal_id=goal.id,
            interval_seconds=3600,
            next_run_at="2000-01-01T00:00:00+00:00",
        )
    )
    # Enqueue an approval so status surfaces the queue.
    work = orch.scheduler.enqueue(
        reason=WakeReason.MANUAL,
        goal_id=goal.id,
        payload={"action": "send"},
    )
    orch.runner.run(work)

    status = orch.status()
    assert any(g["id"] == goal.id for g in status["waiting_goals"])
    assert status["pending_approvals"]
    assert status["missed_schedules"]
    assert status["missed_schedules"][0]["goal_id"] == goal.id
    assert status["observations"]["count"] == 0
    assert "constitution_version" in status


def test_phase5_correction_backlog_and_dots08_fixtures(tmp_path: Path) -> None:
    orch = Orchestrator(tmp_path)
    goal = orch.create_goal("Standing", "ok")

    # Scope bleed fixture (DOTS-08).
    grant = orch.grant_authority(goal.id, scope=["send"])
    other = orch.create_goal("Other", "ok")
    bleed = orch.runner.run(
        orch.scheduler.enqueue(
            reason=WakeReason.MANUAL,
            goal_id=other.id,
            payload={"action": "task", "capability": "send", "authority_ref": grant.id},
        )
    )
    assert bleed.status == "denied"

    # Injection / side-effect on observe.
    inject = orch._on_observe_goal(
        {"goal_id": goal.id, "action": "filesystem_write", "sources": {}}
    )
    assert inject["status"] == "denied"

    # Revocation fixture.
    orch.authority.revoke(grant.id)
    orch.runner.approval_callback = lambda d, w: True
    revoked = orch.runner.run(
        orch.scheduler.enqueue(
            reason=WakeReason.MANUAL,
            goal_id=goal.id,
            payload={"action": "send", "capability": "send"},
        )
    )
    assert revoked.status == "denied"

    # Correction → backlog (PA-07).
    c1 = orch.record_correction(
        "scope bleed",
        goal_id=goal.id,
        failure_class="scope_bleed",
        evidence={"case": "cross_goal"},
    )
    c2 = orch.corrections.record(
        "scope bleed again",
        goal_id=goal.id,
        failure_class="scope_bleed",
        evidence={"case": "retry"},
    )
    assert c2.id == c1.id
    assert c2.count == 2
    promoted = orch.corrections.promote_to_backlog(c2.id, issues=orch.issues)
    assert promoted is not None
    assert promoted.issue_id
    assert orch.issues.get(promoted.issue_id) is not None
    assert orch.status()["corrections"]["frequency"]["scope_bleed"] == 2


def test_authority_store_expiry(tmp_path: Path) -> None:
    store = AuthorityStore()
    grant = store.grant(
        goal_id="g1",
        scope=["send"],
        policy_version="0.1.0",
        expires_at="2000-01-01T00:00:00+00:00",
    )
    assert store.usable_for_goal("g1", capability="send") == []
    assert store.get(grant.id).status is GrantStatus.EXPIRED
