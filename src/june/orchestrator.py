"""Top-level June orchestrator composing durable subsystems."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any
from uuid import uuid4

from june.advisor import AdvisorOrchestrator
from june.channels import ChannelMessage, ChannelReply, ContentPart
from june.chat import CHAT_TEMPLATE
from june.config import JuneSettings
from june.control import ControlGraph, WorkQueue
from june.corrections import CorrectionStore
from june.documents import DocumentStore
from june.dreaming import DreamingService
from june.goals import Goal, GoalStatus, GoalStore
from june.harness import MechaHarnessClient
from june.issues import Issue, IssueTracker
from june.knowledge import KnowledgeGraph
from june.observe import ObservationStore, SideEffectAttempted, observe_goal_id
from june.observe.initiative import InitiativeStore
from june.outcomes import OutcomeLedger
from june.persist import JsonStore
from june.policy import PolicyStore
from june.policy.execute_gate import FakeEffectBackend
from june.runner import TaskOutcome, TaskRunner
from june.scheduler import RunnableWork, Scheduler, ScheduleSpec, WakeReason
from june.tasks import RemoteTask, RemoteTaskService, TaskState, TaskStore
from june.tasks.backend import ExecutionBackend, FakeExecutionBackend
from june.tasks.claims import ResourceClaimStore
from june.tasks.dispatch import (
    bound_run_for_task,
    build_remote_task_graph,
    make_coding_job_runner,
)
from june.tasks.worker import BackgroundGraphWorker
from june.templates import GraphTemplateSpec, SoftPoint, TemplateRegistry, TemplateStatus

if TYPE_CHECKING:
    from june.chat import ChatGraphRunner
    from june.providers.junespark import JunesparkProvider
    from june.tools import ToolRegistry


class Orchestrator:
    """Application brain: goals, schedule, issues, policy, MechaHarness binding."""

    def __init__(
        self,
        data_dir: Path | str | None = None,
        *,
        settings: JuneSettings | None = None,
        execution_backend: ExecutionBackend | None = None,
    ) -> None:
        self.data_dir = Path(data_dir) if data_dir is not None else None
        store = JsonStore(self.data_dir) if self.data_dir is not None else None
        self.store = store
        self.settings = settings
        self.goals = GoalStore(store)
        self.issues = IssueTracker(store)
        self.documents = DocumentStore(store)
        self.knowledge = KnowledgeGraph(store)
        self.observations = ObservationStore(store)
        self.corrections = CorrectionStore(store)
        self.templates = TemplateRegistry(store)
        self.scheduler = Scheduler(store)
        self.policy_store = PolicyStore(store)
        self.policy = self.policy_store.active
        self.authority = self.policy_store.authority
        self.advisor = AdvisorOrchestrator(store, settings=settings or JuneSettings())
        self.dreaming = DreamingService(store)
        self.outcomes = OutcomeLedger(store)
        self.client = MechaHarnessClient()
        self.provider: JunesparkProvider | None = None
        self.tools: ToolRegistry | None = None
        self.chat_runner: ChatGraphRunner | None = None
        self.execution_backend: ExecutionBackend = execution_backend or FakeExecutionBackend()
        self.remote_worker = BackgroundGraphWorker()
        self.claims = ResourceClaimStore(store)
        self.effects = FakeEffectBackend()
        self.initiative = InitiativeStore(store)
        self.tasks = RemoteTaskService(
            TaskStore(store),
            backend=self.execution_backend,
            on_queued=self._on_remote_task_queued,
            claims=self.claims,
        )
        self.runner = TaskRunner(
            client=self.client,
            goals=self.goals,
            issues=self.issues,
            documents=self.documents,
            knowledge=self.knowledge,
            templates=self.templates,
            policy=self.policy,
            authority=self.authority,
            scheduler=self.scheduler,
            advisor=self.advisor,
            outcomes=self.outcomes,
            chat_runner=None,
            effects=self.effects,
        )
        self.control = ControlGraph(
            queue=WorkQueue(store),
            store=store,
            on_cron_tick=self._on_cron_tick,
            on_execute_work=self._on_execute_work,
            on_observe_goal=self._on_observe_goal,
            on_dispatch_remote_task=self._on_dispatch_remote_task,
            on_observe_remote_task=self._on_observe_remote_task,
            on_reconcile_remote_tasks=self._on_reconcile_remote_tasks,
        )
        self._ensure_control_template()
        self._ensure_remote_task_template()
        self._ensure_codegen_template()
        self._ensure_imagegen_template()

    def attach_chat(
        self,
        *,
        provider: JunesparkProvider,
        tools: ToolRegistry,
        chat_runner: ChatGraphRunner,
    ) -> None:
        self.provider = provider
        self.tools = tools
        self.chat_runner = chat_runner
        self.runner.chat_runner = chat_runner

    def handle_chat_detailed(
        self,
        message: ChannelMessage,
        *,
        on_phase: Any | None = None,
        on_event: Any | None = None,
        run_id: str | None = None,
        checkpoint_path: str | None = None,
    ) -> Any:
        """Run ``june.chat`` and return the full recipe result (graph + events)."""
        from june.recipes.chat.run import ChatRecipeResult

        if self.chat_runner is None:
            reply = ChannelReply(
                parts=[ContentPart.text_part("chat_runner_not_configured")],
                notes=["chat_runner_not_configured"],
            )
            return ChatRecipeResult(
                status="failed",
                reply=reply,
                run_id=run_id or "",
                error="chat_runner_not_configured",
            )
        self.templates.record_use(CHAT_TEMPLATE)
        return self.chat_runner.run_detailed(
            message,
            on_phase=on_phase,
            on_event=on_event,
            run_id=run_id,
            checkpoint_path=checkpoint_path,
        )

    def handle_chat(
        self,
        message: ChannelMessage,
        *,
        on_phase: Any | None = None,
        on_event: Any | None = None,
        run_id: str | None = None,
        checkpoint_path: str | None = None,
    ) -> ChannelReply:
        """Process a channel message through the incubating june.chat recipe."""
        return self.handle_chat_detailed(
            message,
            on_phase=on_phase,
            on_event=on_event,
            run_id=run_id,
            checkpoint_path=checkpoint_path,
        ).reply

    def _ensure_control_template(self) -> None:
        if self.templates.get(ControlGraph.GRAPH_NAME) is not None:
            return
        self.templates.register(
            GraphTemplateSpec(
                name=ControlGraph.GRAPH_NAME,
                description=(
                    "June control loop: cron tick, channel polls, and due work "
                    "with a max 100ms tick"
                ),
                status=TemplateStatus.INCUBATING,
                node_kinds=list(ControlGraph.NODE_KINDS),
                soft_points=[
                    asdict(SoftPoint("pollers", "Telegram/Discord/webapp adapters")),
                    asdict(SoftPoint("cron", "June ScheduleSpec materialization")),
                    asdict(SoftPoint("execute_work", "TaskRunner / MechaHarness binding")),
                    asdict(SoftPoint("observe_goal", "Standing-goal observe-only jobs")),
                    asdict(SoftPoint("remote_tasks", "Durable remote task dispatch/observe")),
                ],
                provenance={"owns": "june", "entry": "june run"},
            )
        )

    def _ensure_remote_task_template(self) -> None:
        if self.templates.get("june.remote_task") is not None:
            return
        self.templates.register(
            GraphTemplateSpec(
                name="june.remote_task",
                description=(
                    "Remote task bootstrap graph: validate, resolve workspace, "
                    "effectful coding-job dispatch, collect, verify, persist"
                ),
                status=TemplateStatus.INCUBATING,
                node_kinds=[
                    "june.task",
                    "june.task",
                    "june.coding_job",
                    "june.task",
                    "june.task",
                    "june.task",
                ],
                soft_points=[
                    asdict(SoftPoint("backend", "ExecutionBackend implementation")),
                    asdict(SoftPoint("verify", "Acceptance criteria verification")),
                ],
                provenance={"owns": "june", "slice": "remote-task-orchestration"},
            )
        )

    def _ensure_codegen_template(self) -> None:
        if self.templates.get("june.codegen") is not None:
            return
        self.templates.register(
            GraphTemplateSpec(
                name="june.codegen",
                description=(
                    "Incubating code-generation recipe: prompt → generate → "
                    "extract → execute → verify against fixed fixtures"
                ),
                status=TemplateStatus.INCUBATING,
                node_kinds=[
                    "june.codegen.prompt",
                    "june.codegen.generate",
                    "june.codegen.extract",
                    "june.codegen.execute",
                    "june.codegen.verify",
                ],
                soft_points=[
                    asdict(SoftPoint("completer", "CodegenCompleter / JuneSpark model")),
                    asdict(SoftPoint("problem", "CodingProblem fixtures and statement")),
                ],
                provenance={"owns": "june", "suite": "integration/codegen"},
            )
        )

    def _ensure_imagegen_template(self) -> None:
        if self.templates.get("june.imagegen") is not None:
            return
        self.templates.register(
            GraphTemplateSpec(
                name="june.imagegen",
                description=(
                    "Incubating image-generation recipe: prompt → Comfy generate → "
                    "persist → verify (Flux2 / Qwen Image backends)"
                ),
                status=TemplateStatus.INCUBATING,
                node_kinds=[
                    "june.imagegen.prompt",
                    "june.imagegen.generate",
                    "june.imagegen.persist",
                    "june.imagegen.verify",
                ],
                soft_points=[
                    asdict(SoftPoint("generator", "ImageGenerator / ComfyUI workflow")),
                    asdict(SoftPoint("backend", "flux2 or qwen_image workflow binding")),
                    asdict(SoftPoint("problem", "ImageProblem prompt and verify bounds")),
                ],
                provenance={"owns": "june", "suite": "integration/imagegen"},
            )
        )
        if self.templates.get("june.imagegen.critique_refine") is None:
            self.templates.register(
                GraphTemplateSpec(
                    name="june.imagegen.critique_refine",
                    description=(
                        "Incubating image critique-refine: craft prompt → Comfy "
                        "generate → VL critique → optional repair → verify"
                    ),
                    status=TemplateStatus.INCUBATING,
                    node_kinds=[
                        "june.imagegen.goal",
                        "june.imagegen.craft_prompt",
                        "june.imagegen.generate",
                        "june.imagegen.persist",
                        "june.imagegen.critique",
                        "june.imagegen.diagnose",
                        "june.imagegen.refine_prompt",
                        "june.imagegen.repair_generate",
                        "june.imagegen.repair_persist",
                        "june.imagegen.verify_critique",
                    ],
                    soft_points=[
                        asdict(SoftPoint("generator", "ComfyImageGenerator")),
                        asdict(SoftPoint("crafter", "text LLM prompt crafter")),
                        asdict(SoftPoint("critic", "multimodal VL vision critic")),
                        asdict(SoftPoint("problem", "ImageProblem + acceptance checklist")),
                    ],
                    provenance={"owns": "june", "suite": "integration/imagegen"},
                )
            )
        if self.templates.get("june.imagegen.evaluate_criteria") is None:
            self.templates.register(
                GraphTemplateSpec(
                    name="june.imagegen.evaluate_criteria",
                    description=(
                        "Incubating evaluate-criteria: expand acceptance spec → "
                        "VL score each criterion → summarize"
                    ),
                    status=TemplateStatus.INCUBATING,
                    node_kinds=[
                        "june.imagegen.expand_spec",
                        "june.imagegen.score_criteria",
                        "june.imagegen.summarize_eval",
                    ],
                    soft_points=[
                        asdict(SoftPoint("spec_crafter", "AcceptanceSpecCrafter")),
                        asdict(SoftPoint("criteria_scorer", "CriteriaScorer / VL")),
                        asdict(SoftPoint("problem", "ImageProblem + image bytes")),
                    ],
                    provenance={"owns": "june", "suite": "integration/imagegen"},
                )
            )
        if self.templates.get("june.imagegen.criteria_refine") is None:
            self.templates.register(
                GraphTemplateSpec(
                    name="june.imagegen.criteria_refine",
                    description=(
                        "Host compose loop: craft → (generate → bind "
                        "evaluate_criteria → refine?)×max_retries → verify"
                    ),
                    status=TemplateStatus.INCUBATING,
                    node_kinds=[
                        "june.imagegen.craft_prompt",
                        "june.imagegen.generate",
                        "june.imagegen.evaluate",
                        "june.imagegen.refine_prompt",
                        "june.imagegen.verify",
                    ],
                    soft_points=[
                        asdict(SoftPoint("generator", "ComfyImageGenerator")),
                        asdict(SoftPoint("crafter", "text LLM prompt crafter")),
                        asdict(
                            SoftPoint(
                                "evaluator",
                                "ImageEvaluator → run_evaluate_criteria_recipe",
                            )
                        ),
                        asdict(SoftPoint("max_retries", "int repair attempts after first")),
                        asdict(SoftPoint("problem", "ImageProblem")),
                    ],
                    provenance={
                        "owns": "june",
                        "suite": "integration/imagegen",
                        "compose": "binds june.imagegen.evaluate_criteria",
                        "hf": "HF-03 no MH tile; June host loop",
                    },
                )
            )

    def _on_remote_task_queued(self, task: RemoteTask) -> None:
        self.control.schedule_remote_dispatch(task.id)

    def _checkpoint_path(self) -> str | None:
        if self.data_dir is None:
            return None
        path = self.data_dir / "checkpoints.sqlite"
        path.parent.mkdir(parents=True, exist_ok=True)
        return str(path)

    def _on_dispatch_remote_task(self, payload: dict[str, Any]) -> dict[str, Any]:
        task_id = str(payload.get("task_id") or "")
        if not task_id:
            return {"status": "error", "error": "missing_task_id"}
        task = self.tasks.get_task(task_id)
        if task is None:
            return {"status": "error", "error": "not_found", "task_id": task_id}
        if task.is_terminal:
            return {"status": task.state.value, "task_id": task_id}
        if task.external_run_id:
            # Already dispatched — observe only; never duplicate.
            self.control.schedule_remote_observe(task_id, delay_seconds=0.0)
            return {
                "status": "already_dispatched",
                "task_id": task_id,
                "external_run_id": task.external_run_id,
            }
        self.tasks.mark_dispatching(task_id)
        submitted = self.remote_worker.submit(
            f"dispatch:{task_id}",
            lambda: self._run_remote_dispatch(task_id),
        )
        return {
            "status": "dispatch_submitted" if submitted else "dispatch_inflight",
            "task_id": task_id,
        }

    def _run_remote_dispatch(self, task_id: str) -> dict[str, Any]:
        task = self.tasks.get_task(task_id)
        if task is None or task.is_terminal:
            return {"status": "skipped", "task_id": task_id}
        if task.external_run_id:
            self.control.schedule_remote_observe(task_id, delay_seconds=0.0)
            return {"status": "already_dispatched", "task_id": task_id}

        import asyncio

        from mechaharness.host_kit import effectful_external_handle, host_graph_executor

        from june.harness.execution import _june_runner_registry

        bound = bound_run_for_task(task_id)
        payload = {
            "task_id": task.id,
            "instruction": task.instruction,
            "acceptance_criteria": list(task.acceptance_criteria),
            "workspace": dict(task.workspace),
            "metadata": dict(task.metadata),
            "backend": task.backend,
        }
        # Incubating june.remote_task recipe bind + run (HF-03 still open).
        graph = build_remote_task_graph(payload, run_id=bound.run_id)
        self.tasks.record_mechaharness_run(task_id, bound.run_id)

        registry = _june_runner_registry()
        registry.register(make_coding_job_runner(self.execution_backend))
        # Prefer MH host_kit over hand-wired GraphExecutor (HF-01/HF-02/HF-04).
        executor = host_graph_executor(
            runners=registry,
            checkpoint_path=self._checkpoint_path(),
            agent_id="june",
        )
        budget_policy = bound.budget.to_mechaharness()
        try:
            result = asyncio.run(
                executor.run(
                    graph,
                    budget_policy=budget_policy,
                    run_id=bound.run_id,
                    resume=False,
                )
            )
        except Exception as exc:  # noqa: BLE001
            self.tasks.mark_needs_attention(
                task_id,
                error=str(exc),
                reason="dispatch_exception",
                failure_class="dispatch_error",
            )
            return {"status": "error", "task_id": task_id, "error": str(exc)}

        external_run_id = effectful_external_handle(result, "coding_job")

        if result.status == "ok" and external_run_id:
            self.tasks.mark_running(
                task_id,
                external_run_id=str(external_run_id),
                mechaharness_run_id=bound.run_id,
            )
            self.control.schedule_remote_observe(
                task_id,
                delay_seconds=self.tasks.observe_backoff_seconds,
            )
            return {
                "status": "running",
                "task_id": task_id,
                "external_run_id": external_run_id,
                "mechaharness_run_id": bound.run_id,
            }

        self.tasks.mark_needs_attention(
            task_id,
            error=getattr(result, "error", None) or "dispatch_graph_failed",
            reason="dispatch_graph_failed",
            failure_class="dispatch_graph_failed",
        )
        return {
            "status": "needs_attention",
            "task_id": task_id,
            "graph_status": getattr(result, "status", None),
            "error": getattr(result, "error", None),
        }

    def _on_observe_remote_task(self, payload: dict[str, Any]) -> dict[str, Any]:
        task_id = str(payload.get("task_id") or "")
        task = self.tasks.observe_task(task_id)
        if task is None:
            return {"status": "not_found", "task_id": task_id}
        if not task.is_terminal and task.state is TaskState.RUNNING:
            # Backoff between observes; 0 means schedule immediately (tests).
            base = max(0.0, float(self.tasks.observe_backoff_seconds))
            delay = 0.0 if base == 0.0 else min(1.0, base * 2)
            self.control.schedule_remote_observe(task_id, delay_seconds=delay)
        return {
            "status": task.state.value,
            "task_id": task_id,
            "external_run_id": task.external_run_id,
            "result_summary": task.result_summary,
        }

    def _on_reconcile_remote_tasks(self, payload: dict[str, Any]) -> dict[str, Any]:
        del payload
        reconciled = self.tasks.reconcile_all()
        for task in reconciled:
            if task.state is TaskState.QUEUED and not task.external_run_id:
                self.control.schedule_remote_dispatch(task.id)
            elif task.state is TaskState.RUNNING and task.external_run_id:
                self.control.schedule_remote_observe(task.id, delay_seconds=0.0)
        return {
            "status": "reconciled",
            "count": len(reconciled),
            "task_ids": [t.id for t in reconciled],
        }

    def submit_remote_task(
        self,
        *,
        instruction: str,
        acceptance_criteria: list[str] | None = None,
        workspace: dict[str, Any] | None = None,
        backend: str | None = None,
        goal_id: str | None = None,
        issue_id: str | None = None,
        metadata: dict[str, Any] | None = None,
        claimed_resources: list[str] | None = None,
    ) -> RemoteTask:
        return self.tasks.submit_task(
            instruction=instruction,
            acceptance_criteria=acceptance_criteria,
            workspace=workspace,
            backend=backend,
            goal_id=goal_id,
            issue_id=issue_id,
            metadata=metadata,
            claimed_resources=claimed_resources,
        )

    def _enqueue_control_work(self, work: RunnableWork) -> None:
        self.control.schedule_work(
            {
                "goal_id": work.goal_id,
                "issue_id": work.issue_id,
                "reason": work.reason.value,
                "payload": work.payload,
                "work_id": work.id,
            }
        )

    def _on_cron_tick(self) -> list[dict[str, Any]]:
        woken = self.scheduler.tick()
        events: list[dict[str, Any]] = []
        for work in woken:
            self._enqueue_control_work(work)
            events.append({"type": "schedule_wake", "work_id": work.id})
        while True:
            work = self.scheduler.next()
            if work is None:
                break
            self._enqueue_control_work(work)
            events.append({"type": "runnable", "work_id": work.id})
        return events

    def _on_execute_work(self, payload: dict[str, Any]) -> dict[str, Any]:
        work = RunnableWork(
            id=str(payload.get("work_id") or ""),
            goal_id=payload.get("goal_id"),
            issue_id=payload.get("issue_id"),
            reason=WakeReason(payload.get("reason", WakeReason.MANUAL.value)),
            payload=dict(payload.get("payload") or payload),
        )
        if not work.id:
            work.id = str(uuid4())
        outcome = self.runner.run(work)
        return {
            "work_id": outcome.work_id,
            "status": outcome.status,
            "decision": outcome.decision,
            "run_id": outcome.run_id,
        }

    def _on_observe_goal(self, payload: dict[str, Any]) -> dict[str, Any]:
        goal_id = str(payload.get("goal_id") or "")
        if not goal_id:
            return {"status": "error", "error": "missing_goal_id"}
        sources = dict(payload.get("sources") or {})
        action = str(payload.get("action") or "observe")
        try:
            observation = observe_goal_id(
                goal_id,
                goals=self.goals,
                store=self.observations,
                sources=sources,
                action=action,
            )
        except SideEffectAttempted as exc:
            self.policy.record_metric(
                "observe_side_effect_blocked",
                goal_id=goal_id,
                action=action,
                error=str(exc),
            )
            return {
                "status": "denied",
                "goal_id": goal_id,
                "error": str(exc),
                "reason": "observe_cannot_execute_side_effects",
            }
        except KeyError as exc:
            return {"status": "error", "error": str(exc), "goal_id": goal_id}
        cursor = observation.created_at
        self.goals.advance_cursor(goal_id, cursor)
        return {
            "status": "observed",
            "goal_id": goal_id,
            "observation_id": observation.id,
            "summary": observation.summary,
            "evidence_count": len(observation.evidence),
            "proposed_next_action": observation.proposed_next_action,
        }

    def create_goal(
        self,
        title: str,
        completion_criteria: str,
        *,
        priority: int = 0,
        owner: str = "principal",
        purpose: str = "",
        allowed_sources: list[str] | None = None,
        authority_ref: str | None = None,
        budget_policy: dict[str, Any] | None = None,
        context_partition: str | None = None,
    ) -> Goal:
        return self.goals.put(
            Goal(
                title=title,
                completion_criteria=completion_criteria,
                priority=priority,
                owner=owner,
                purpose=purpose or title,
                allowed_sources=list(allowed_sources or []),
                authority_ref=authority_ref,
                budget_policy=dict(budget_policy or {}),
                context_partition=context_partition,
            )
        )

    def schedule_goal_observe(
        self,
        goal_id: str,
        *,
        sources: dict[str, Any] | None = None,
        recurring_every_seconds: float | None = None,
        run_at: datetime | None = None,
    ) -> Any:
        return self.control.schedule_goal_observe(
            goal_id,
            sources=sources,
            recurring_every_seconds=recurring_every_seconds,
            run_at=run_at,
        )

    def grant_authority(
        self,
        goal_id: str,
        *,
        scope: list[str],
        expires_at: str | None = None,
        attach_to_goal: bool = True,
    ) -> Any:
        grant = self.authority.grant(
            goal_id=goal_id,
            scope=scope,
            policy_version=self.policy.version,
            expires_at=expires_at,
        )
        if attach_to_goal:
            goal = self.goals.get(goal_id)
            if goal is not None:
                goal.authority_ref = grant.id
                self.goals.put(goal)
        return grant

    def record_correction(
        self,
        summary: str,
        *,
        goal_id: str | None = None,
        failure_class: str | None = None,
        evidence: dict[str, Any] | None = None,
        promote: bool = False,
    ) -> Any:
        correction = self.corrections.record(
            summary,
            goal_id=goal_id,
            failure_class=failure_class,
            evidence=evidence,
        )
        if promote:
            self.corrections.promote_to_backlog(
                correction.id,
                issues=self.issues,
                min_count=1,
            )
        return correction

    def create_issue(self, title: str, *, goal_id: str | None = None) -> Issue:
        return self.issues.put(Issue(title=title, goal_id=goal_id))

    def wake_goal(
        self,
        goal_id: str,
        *,
        reason: WakeReason = WakeReason.MANUAL,
        payload: dict[str, Any] | None = None,
        run_at: datetime | None = None,
    ) -> TaskOutcome:
        """Enqueue goal work onto the control queue and execute it synchronously.

        Long-lived operation uses `june run`, which drains the same queue on the
        ≤100ms tick. This path is for interactive CLI wakes.
        """
        work = self.scheduler.enqueue(reason=reason, goal_id=goal_id, payload=payload)
        self.control.schedule_work(
            {
                "goal_id": work.goal_id,
                "issue_id": work.issue_id,
                "reason": work.reason.value,
                "payload": work.payload,
                "work_id": work.id,
            },
            run_at=run_at or datetime.now(timezone.utc),
        )
        return self.runner.run(work)

    def schedule_goal(self, goal_id: str, *, interval_seconds: int = 3600) -> ScheduleSpec:
        return self.scheduler.add_schedule(
            ScheduleSpec(goal_id=goal_id, interval_seconds=interval_seconds)
        )

    def tick(self) -> list[TaskOutcome]:
        """One control-graph step (cron/polls/due work), returning execute outcomes."""
        step = self.control.step()
        return [
            TaskOutcome(
                work_id=str(raw.get("work_id", "")),
                status=str(raw.get("status", "unknown")),
                result=raw,
                run_id=raw.get("run_id"),
                decision=str(raw.get("decision", "complete")),
            )
            for raw in step.work_outcomes
        ]

    def run(
        self,
        *,
        max_steps: int | None = None,
        should_stop: Any = None,
    ) -> list[Any]:
        """Single entrypoint: run the June control graph loop."""
        return self.control.run(max_steps=max_steps, should_stop=should_stop)

    def dream(self) -> list[Any]:
        return self.dreaming.mine(
            issues=self.issues.list(),
            outcomes=[r.to_dict() for r in self.outcomes.list()],
        )

    def status(self) -> dict[str, Any]:
        junespark: dict[str, Any] = {}
        if self.settings is not None:
            junespark = {
                "base_url": self.settings.junespark.base_url,
                "model": self.settings.junespark.model,
                "configured": bool(self.settings.junespark.base_url),
            }
        remote = self.tasks.get_status()
        recent = [
            {
                "task_id": t.id,
                "state": t.state.value,
                "backend": t.backend,
                "external_run_id": t.external_run_id,
                "updated_at": t.updated_at,
                "error": t.error,
                "mechaharness_run_ids": list(t.mechaharness_run_ids),
                "result_summary": t.result_summary,
            }
            for t in self.tasks.list_tasks()[:20]
        ]
        waiting_goals = [
            {"id": g.id, "title": g.title, "status": g.status.value}
            for g in self.goals.list(status=GoalStatus.WAITING)
        ]
        paused_goals = [
            {"id": g.id, "title": g.title, "status": g.status.value}
            for g in self.goals.list(status=GoalStatus.PAUSED)
        ]
        pending_approvals = [
            {
                "id": p.id,
                "action": p.action,
                "work_id": p.work_id,
                "goal_id": p.goal_id,
                "reason": p.reason,
                "created_at": p.created_at,
            }
            for p in self.authority.pending_approvals(open_only=True)
        ]
        observations = self.observations.list()[:20]
        missed_schedules = self._missed_schedules()
        return {
            "goals": len(self.goals.list()),
            "active_goals": len(self.goals.list(status=GoalStatus.ACTIVE)),
            "waiting_goals": waiting_goals,
            "paused_goals": paused_goals,
            "issues": len(self.issues.list()),
            "pending_work": len(self.scheduler.pending()),
            "pending_approvals": pending_approvals,
            "observations": {
                "count": len(self.observations.list()),
                "recent": [
                    {
                        "id": o.id,
                        "goal_id": o.goal_id,
                        "kind": o.kind.value,
                        "summary": o.summary,
                        "created_at": o.created_at,
                    }
                    for o in observations
                ],
            },
            "missed_schedules": missed_schedules,
            "corrections": {
                "open": len(self.corrections.list()),
                "frequency": self.corrections.frequency(),
            },
            "control": self.control.describe(),
            "templates": [spec.name for spec in self.templates.list()],
            "promotion_candidates": [
                spec.name for spec in self.templates.candidates_for_promotion()
            ],
            "outcomes": self.outcomes.summary(),
            "policy_version": self.policy.version,
            "constitution_version": self.policy.constitution_version,
            "mechaharness": self.client.connect(),
            "junespark": junespark,
            "remote_tasks": remote,
            "remote_task_recent": recent,
        }

    def _missed_schedules(self) -> list[dict[str, Any]]:
        """Schedules whose next_run_at is in the past (ops visibility, DOTS-07)."""
        now = datetime.now(timezone.utc)
        missed: list[dict[str, Any]] = []
        for spec in self.scheduler.list_schedules():
            if not spec.enabled:
                continue
            try:
                next_at = datetime.fromisoformat(spec.next_run_at)
            except ValueError:
                continue
            if next_at.tzinfo is None:
                next_at = next_at.replace(tzinfo=timezone.utc)
            if next_at < now:
                missed.append(
                    {
                        "schedule_id": spec.id,
                        "goal_id": spec.goal_id,
                        "next_run_at": spec.next_run_at,
                        "overdue_seconds": (now - next_at).total_seconds(),
                    }
                )
        return missed
