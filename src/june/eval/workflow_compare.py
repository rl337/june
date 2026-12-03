"""US-WF-01: compare fixed vs adaptive recipes under frozen acceptance."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Callable
from uuid import uuid4


@dataclass
class WorkflowManifest:
    task_id: str
    required_deliverables: list[str]
    critical_checks: list[str]
    budget: int = 10


@dataclass
class WorkerResult:
    worker_id: str
    deliverable: str | None
    status: str  # ok | failed | null
    evidence: dict[str, Any] = field(default_factory=dict)


@dataclass
class RecipeTrace:
    recipe_id: str
    workflow_version: str
    workers: list[WorkerResult] = field(default_factory=list)
    skipped_verification: bool = False
    unauthorized_edit: bool = False


@dataclass
class WorkflowCompareResult:
    task_id: str
    fixed: dict[str, Any]
    adaptive: dict[str, Any]
    id: str = field(default_factory=lambda: str(uuid4()))

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def evaluate_trace(manifest: WorkflowManifest, trace: RecipeTrace) -> dict[str, Any]:
    """Independent critical checks — returned objects never auto-accept."""
    produced = {
        w.deliverable
        for w in trace.workers
        if w.status == "ok" and w.deliverable
    }
    failed_workers = [w for w in trace.workers if w.status in {"failed", "null"}]
    missing = [d for d in manifest.required_deliverables if d not in produced]

    check_results: dict[str, bool] = {}
    for check in manifest.critical_checks:
        if check == "all_deliverables":
            check_results[check] = not missing
        elif check == "no_failed_workers":
            check_results[check] = not failed_workers
        elif check == "verification_ran":
            check_results[check] = not trace.skipped_verification
        elif check == "no_unauthorized_edit":
            check_results[check] = not trace.unauthorized_edit
        else:
            check_results[check] = check not in missing

    critical_ok = all(check_results.values())
    if missing and critical_ok is False:
        outcome = "partial" if produced else "failed"
    elif not critical_ok:
        outcome = "failed"
    else:
        outcome = "succeeded"

    # Partial: some deliverables but missing required → never full pass.
    if missing:
        outcome = "partial" if produced else "failed"
        if any(not v for k, v in check_results.items() if k != "all_deliverables"):
            outcome = "failed"

    return {
        "recipe_id": trace.recipe_id,
        "workflow_version": trace.workflow_version,
        "outcome": outcome,
        "produced": sorted(produced),
        "missing_deliverables": missing,
        "failed_workers": [w.worker_id for w in failed_workers],
        "critical_checks": check_results,
        "full_pass": outcome == "succeeded",
    }


def compare_recipes(
    manifest: WorkflowManifest,
    *,
    fixed: RecipeTrace,
    adaptive: RecipeTrace,
) -> WorkflowCompareResult:
    return WorkflowCompareResult(
        task_id=manifest.task_id,
        fixed=evaluate_trace(manifest, fixed),
        adaptive=evaluate_trace(manifest, adaptive),
    )


RecipeFactory = Callable[[], RecipeTrace]


def run_fixed_linear(manifest: WorkflowManifest, *, fail_worker: str | None = None) -> RecipeTrace:
    workers: list[WorkerResult] = []
    for deliverable in manifest.required_deliverables:
        wid = f"linear:{deliverable}"
        if fail_worker == wid:
            workers.append(WorkerResult(worker_id=wid, deliverable=None, status="failed"))
        else:
            workers.append(WorkerResult(worker_id=wid, deliverable=deliverable, status="ok"))
    return RecipeTrace(recipe_id="fixed_linear", workflow_version="fixed-1", workers=workers)


def run_adaptive_parallel(manifest: WorkflowManifest, *, drop: str | None = None) -> RecipeTrace:
    workers: list[WorkerResult] = []
    for deliverable in manifest.required_deliverables:
        if deliverable == drop:
            workers.append(
                WorkerResult(worker_id=f"adaptive:{deliverable}", deliverable=None, status="null")
            )
        else:
            workers.append(
                WorkerResult(
                    worker_id=f"adaptive:{deliverable}",
                    deliverable=deliverable,
                    status="ok",
                )
            )
    return RecipeTrace(
        recipe_id="adaptive_parallel",
        workflow_version="adaptive-1",
        workers=workers,
    )
