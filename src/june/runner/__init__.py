"""Task runner — June orchestration around MechaHarness execution."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable

from june.advisor import AdvisorOrchestrator, AdvisorRequest
from june.budget import budget_for_decision, budget_from_payload
from june.channels import ChannelMessage
from june.chat import CHAT_TEMPLATE
from june.documents import DocumentStore
from june.goals import GoalStatus, GoalStore
from june.harness import BoundRun, MechaHarnessClient, RunResult
from june.issues import IssueStatus, IssueTracker
from june.knowledge import KnowledgeGraph
from june.outcomes import OutcomeLedger, OutcomeRecord
from june.policy import AuthorityStore, OrchestrationPolicy, PolicyDecision
from june.policy.execute_gate import FakeEffectBackend, authorize_execute
from june.scheduler import RunnableWork, Scheduler
from june.templates import TemplateRegistry

# Capabilities that require a usable goal grant at Execute time.
CONSEQUENTIAL_CAPS = frozenset(
    {"send", "network_write", "external_side_effect", "notify", "read_status"}
)


@dataclass
class TaskOutcome:
    work_id: str
    status: str
    result: dict[str, Any]
    run_id: str | None = None
    decision: str = "complete"
    policy: dict[str, Any] = field(default_factory=dict)


class TaskRunner:
    """Load state → select/bind → linkage → execute → write back → decide."""

    def __init__(
        self,
        *,
        client: MechaHarnessClient | None = None,
        goals: GoalStore | None = None,
        issues: IssueTracker | None = None,
        documents: DocumentStore | None = None,
        knowledge: KnowledgeGraph | None = None,
        templates: TemplateRegistry | None = None,
        policy: OrchestrationPolicy | None = None,
        authority: AuthorityStore | None = None,
        scheduler: Scheduler | None = None,
        advisor: AdvisorOrchestrator | None = None,
        outcomes: OutcomeLedger | None = None,
        approval_callback: Callable[[PolicyDecision, RunnableWork], bool] | None = None,
        chat_runner: Any | None = None,
        effects: FakeEffectBackend | None = None,
    ) -> None:
        self.client = client or MechaHarnessClient()
        self.goals = goals or GoalStore()
        self.issues = issues or IssueTracker()
        self.documents = documents or DocumentStore()
        self.knowledge = knowledge or KnowledgeGraph()
        self.templates = templates or TemplateRegistry()
        self.policy = policy or OrchestrationPolicy()
        self.authority = authority or AuthorityStore()
        self.scheduler = scheduler or Scheduler()
        self.advisor = advisor or AdvisorOrchestrator()
        self.outcomes = outcomes or OutcomeLedger()
        self.approval_callback = approval_callback
        self.chat_runner = chat_runner
        self.effects = effects if effects is not None else FakeEffectBackend()

    def run(self, work: RunnableWork, *, template_name: str | None = None) -> TaskOutcome:
        started = datetime.now(timezone.utc)
        goal = self.goals.get(work.goal_id) if work.goal_id else None
        issue = self.issues.get(work.issue_id) if work.issue_id else None

        action = str(work.payload.get("action", "task"))
        if action == "chat" or str(work.payload.get("template", "")) == CHAT_TEMPLATE:
            return self._run_chat(work, started=started)
        decision = self.policy.classify(action)
        if decision.require_approval:
            approved = False
            if self.approval_callback is not None:
                approved = self.approval_callback(decision, work)
            self.policy.record_metric(
                "approval_request",
                approved=approved,
                action=action,
                work_id=work.id,
            )
            if not approved:
                pending = self.authority.enqueue_approval(
                    action=action,
                    work_id=work.id,
                    goal_id=work.goal_id,
                    reason=decision.reason,
                )
                self.policy.record_metric(
                    "pending_approval",
                    action=action,
                    work_id=work.id,
                    approval_id=pending.id,
                )
                return TaskOutcome(
                    work_id=work.id,
                    status="pending_approval",
                    result={
                        "reason": decision.reason,
                        "approval_id": pending.id,
                    },
                    decision="wait",
                    policy={
                        "require_approval": True,
                        "pending_approval": True,
                        "consequence": decision.consequence.value,
                        "reason": decision.reason,
                        "approval_id": pending.id,
                    },
                )

        capability = str(work.payload.get("capability") or action)
        authority_ref = None if goal is None else goal.authority_ref
        # Isolation: never accept an authority_ref from another goal via payload.
        payload_ref = work.payload.get("authority_ref")
        if payload_ref and goal is not None and payload_ref != goal.authority_ref:
            foreign = self.authority.get(str(payload_ref))
            if foreign is not None and foreign.goal_id != goal.id:
                self.policy.record_metric(
                    "cross_goal_authority_blocked",
                    goal_id=goal.id,
                    foreign_goal_id=foreign.goal_id,
                    authority_ref=payload_ref,
                )
                return TaskOutcome(
                    work_id=work.id,
                    status="denied",
                    result={"reason": "cross_goal_authority_reuse"},
                    decision="deny",
                    policy={"reason": "constitution:cross_goal_authority_reuse"},
                )
        grants = self.authority.resolve_grants(
            goal_id=None if goal is None else goal.id,
            authority_ref=authority_ref,
            fallback=list(decision.grants),
            capability=capability if capability in CONSEQUENTIAL_CAPS else None,
        )
        # US-EAL: consequential Execute uses ledger gate; knowledge/memory never grants.
        if capability in CONSEQUENTIAL_CAPS and goal is not None:
            partition = goal.partition_key()
            memory_hints = self.knowledge.scoped_context(
                subject=goal.id, partition=partition
            )
            gate = authorize_execute(
                self.authority,
                goal_id=goal.id,
                capability=capability,
                policy_version=self.policy.version,
                events=self.authority.events,
                resource=str(work.payload.get("resource") or "*"),
                recipient=work.payload.get("recipient"),
                knowledge_hints=memory_hints,
            )
            if not gate.allow:
                self.policy.record_metric(
                    "grant_missing_at_execute",
                    goal_id=goal.id,
                    capability=capability,
                    authority_ref=authority_ref,
                    reason=gate.reason,
                    authorization_epoch=gate.authorization_epoch,
                )
                return TaskOutcome(
                    work_id=work.id,
                    status="denied",
                    result={
                        "reason": gate.reason,
                        "capability": capability,
                        "authorization_epoch": gate.authorization_epoch,
                        "audit": gate.audit,
                        "event_ids": gate.event_ids,
                        "grant_ids": gate.grant_ids,
                    },
                    decision="deny",
                    policy={
                        "reason": gate.reason,
                        "capability": capability,
                        "authorization_epoch": gate.authorization_epoch,
                    },
                )
            # Checkpoint/resume: payload may carry a planned epoch — must still match.
            planned_epoch = work.payload.get("authorization_epoch")
            if planned_epoch is not None and int(planned_epoch) > int(gate.authorization_epoch):
                return TaskOutcome(
                    work_id=work.id,
                    status="denied",
                    result={
                        "reason": "authorization_epoch_stale",
                        "capability": capability,
                        "authorization_epoch": gate.authorization_epoch,
                    },
                    decision="deny",
                    policy={"reason": "authorization_epoch_stale"},
                )
            self.effects.execute(
                capability=capability,
                goal_id=goal.id,
                payload={"work_id": work.id, "authorization_epoch": gate.authorization_epoch},
            )
            work.payload["authorization_epoch"] = gate.authorization_epoch
            work.payload["_eal_audit"] = gate.to_dict()

        if issue is not None:
            self.issues.transition(issue.id, IssueStatus.IN_PROGRESS, note="task_runner")

        selected = template_name or str(work.payload.get("template", "direct"))
        spec = self.templates.record_use(selected) or self.templates.get("direct")
        assert spec is not None

        query = str(work.payload.get("query", ""))
        context_refs = list(self.documents.as_context_items(query, limit=3))
        subject = goal.id if goal is not None else None
        partition = None if goal is None else goal.partition_key()
        context_refs.extend(
            self.knowledge.scoped_context(subject=subject, partition=partition)
        )

        budget = budget_for_decision(
            decision,
            override=budget_from_payload(work.payload)
            or (None if goal is None else budget_from_payload(goal.budget_policy)),
        )

        bound = self.client.bind_template(
            spec.mechaharness_template or spec.name,
            bindings={
                "wake_reason": work.reason.value,
                "goal_title": None if goal is None else goal.title,
                "goal_partition": partition,
                "task": work.payload.get("task") or (None if goal is None else goal.title),
                **work.payload,
            },
            goal_id=work.goal_id,
            issue_id=work.issue_id,
            policy_version=self.policy.version,
            grants=grants,
            context_refs=context_refs,
            node_kinds=spec.node_kinds,
            budget=budget,
        )

        if self.advisor.should_consult(
            action if action in self.advisor.HIGH_VALUE_TRIGGERS else "",
            failure_count=work.attempt,
        ) or work.attempt >= 2:
            advice = self.advisor.consult(
                AdvisorRequest(
                    trigger="repeated_failure" if work.attempt >= 2 else action,
                    question=f"Proceed with template {spec.name}?",
                    evidence_refs=context_refs,
                    goal_id=work.goal_id,
                    issue_id=work.issue_id,
                )
            )
            bound.bindings["advisor_guidance"] = advice.guidance

        driver = "run" if work.payload.get("execute_graph") else "plan"
        run_result = self.client.execute(bound, driver=driver)
        self._write_back(work, bound, run_result, goal_id=work.goal_id, issue_id=work.issue_id)

        next_decision = self._decide(work, run_result)
        elapsed = (datetime.now(timezone.utc) - started).total_seconds()
        graph_ok = run_result.status in {"ready", "ok", "scaffolded"}
        goal_done = False
        if goal is not None and next_decision == "complete" and graph_ok:
            # Product success is independent of raw graph readiness; require explicit criteria flag.
            goal_done = bool(work.payload.get("mark_goal_complete"))
            if goal_done:
                self.goals.transition(goal.id, GoalStatus.COMPLETED, reason="task_runner_complete")
            if issue is not None and goal_done:
                self.issues.transition(issue.id, IssueStatus.DONE, note="goal_complete")

        self.outcomes.record(
            OutcomeRecord(
                goal_id=work.goal_id,
                issue_id=work.issue_id,
                run_ids=[run_result.run_id],
                goal_completed=goal_done,
                graph_succeeded=graph_ok,
                orchestration_success=goal_done or (graph_ok and next_decision == "complete"),
                elapsed_seconds=elapsed,
                retries=work.attempt,
                approval_burden=1 if decision.require_approval else 0,
                policy_version=self.policy.version,
                harness_version=str(run_result.raw.get("mode")),
                notes=run_result.error or "",
            )
        )

        return TaskOutcome(
            work_id=work.id,
            status=run_result.status,
            result={
                "run": run_result.raw,
                "verification": run_result.verification,
                "checkpoint": run_result.graph_checkpoint,
                "template": spec.name,
                "budget_policy": run_result.budget,
            },
            run_id=run_result.run_id,
            decision=next_decision,
            policy={
                "require_approval": decision.require_approval,
                "consequence": decision.consequence.value,
                "grants": grants,
                "reason": decision.reason,
                "budget_policy": budget.to_dict(),
                "authority_ref": authority_ref,
                "goal_partition": partition,
            },
        )

    def _run_chat(self, work: RunnableWork, *, started: datetime) -> TaskOutcome:
        self.templates.record_use(CHAT_TEMPLATE)
        raw_msg = work.payload.get("channel_message") or {}
        message = (
            raw_msg
            if isinstance(raw_msg, ChannelMessage)
            else ChannelMessage.from_dict(dict(raw_msg))
        )
        if self.chat_runner is None:
            return TaskOutcome(
                work_id=work.id,
                status="failed",
                result={"error": "chat_runner_not_configured", "reply": {"text": ""}},
                decision="escalate",
            )

        # Recipe bind+run via host_kit (ChatGraphRunner → run_chat_recipe).
        reply = self.chat_runner.run(message)
        status = "ok" if (reply.text() or reply.parts) else "failed"

        elapsed = (datetime.now(timezone.utc) - started).total_seconds()
        self.outcomes.record(
            OutcomeRecord(
                goal_id=work.goal_id,
                issue_id=work.issue_id,
                run_ids=[reply.run_id or work.id],
                goal_completed=False,
                graph_succeeded=status == "ok",
                orchestration_success=bool(reply.text() or reply.parts),
                elapsed_seconds=elapsed,
                retries=work.attempt,
                approval_burden=0,
                policy_version=self.policy.version,
                harness_version="host_kit",
                notes="; ".join(reply.notes),
            )
        )
        return TaskOutcome(
            work_id=work.id,
            status=status,
            result={
                "reply": reply.to_dict(),
                "template": CHAT_TEMPLATE,
            },
            run_id=reply.run_id,
            decision="complete" if status != "failed" else "escalate",
            policy={"action": "chat", "template": CHAT_TEMPLATE},
        )

    def _write_back(
        self,
        work: RunnableWork,
        bound: BoundRun,
        run_result: RunResult,
        *,
        goal_id: str | None,
        issue_id: str | None,
    ) -> None:
        if goal_id:
            self.goals.link_run(goal_id, run_result.run_id)
        if issue_id:
            self.issues.link_run(issue_id, run_result.run_id)
        if run_result.status in {"failed", "hard_budget_exceeded", "soft_exhausted"}:
            failure_class = str(run_result.error or run_result.status or "run_failed")
            self.issues.record_failure(
                title=f"Run failed for work {work.id}",
                failure_class=failure_class,
                goal_id=goal_id,
                run_id=run_result.run_id,
                note=str(run_result.raw),
            )

    def _decide(self, work: RunnableWork, run_result: RunResult) -> str:
        if run_result.status in {"denied"}:
            return "deny"
        # MechaHarness budget outcomes (GraphExecutor statuses).
        if run_result.status == "soft_exhausted":
            # Soft wind-down: treat as complete-with-limit unless payload asks retry.
            if work.payload.get("retry_on_soft_budget"):
                retried = self.scheduler.retry(work, backoff_seconds=1)
                return "retry" if retried is not None else "escalate"
            return "complete"
        if run_result.status == "hard_budget_exceeded":
            self.policy.record_metric(
                "hard_budget_exceeded",
                work_id=work.id,
                budget=run_result.budget,
            )
            return "escalate"
        if run_result.status == "failed":
            retried = self.scheduler.retry(work, backoff_seconds=1)
            return "retry" if retried is not None else "escalate"
        if run_result.status in {"ready", "ok", "scaffolded"}:
            return "complete"
        return "reschedule"

    def realize(self, run: BoundRun) -> RunResult:
        return self.client.execute(run)
