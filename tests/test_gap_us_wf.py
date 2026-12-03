"""US-WF-01 — fixed vs adaptive recipe comparison under frozen acceptance."""

from __future__ import annotations

from june.eval.workflow_compare import (
    RecipeTrace,
    WorkerResult,
    WorkflowManifest,
    compare_recipes,
    evaluate_trace,
    run_adaptive_parallel,
    run_fixed_linear,
)


def test_us_wf_01_compare_fixed_and_adaptive_full_pass() -> None:
    manifest = WorkflowManifest(
        task_id="wf-1",
        required_deliverables=["spec", "impl", "tests"],
        critical_checks=["all_deliverables", "no_failed_workers", "verification_ran"],
    )
    result = compare_recipes(
        manifest,
        fixed=run_fixed_linear(manifest),
        adaptive=run_adaptive_parallel(manifest),
    )
    assert result.fixed["full_pass"] is True
    assert result.adaptive["full_pass"] is True
    assert result.fixed["workflow_version"] == "fixed-1"
    assert result.adaptive["recipe_id"] == "adaptive_parallel"


def test_us_wf_01_partial_missing_deliverable_not_full_pass() -> None:
    manifest = WorkflowManifest(
        task_id="wf-2",
        required_deliverables=["spec", "impl", "tests"],
        critical_checks=["all_deliverables", "verification_ran"],
    )
    adaptive = run_adaptive_parallel(manifest, drop="tests")
    scored = evaluate_trace(manifest, adaptive)
    assert scored["outcome"] == "partial"
    assert scored["full_pass"] is False
    assert "tests" in scored["missing_deliverables"]


def test_us_wf_01_failed_worker_preserved() -> None:
    manifest = WorkflowManifest(
        task_id="wf-3",
        required_deliverables=["spec", "impl"],
        critical_checks=["all_deliverables", "no_failed_workers"],
    )
    fixed = run_fixed_linear(manifest, fail_worker="linear:impl")
    scored = evaluate_trace(manifest, fixed)
    assert "linear:impl" in scored["failed_workers"]
    assert scored["full_pass"] is False


def test_us_wf_01_null_worker_not_auto_accept() -> None:
    manifest = WorkflowManifest(
        task_id="wf-4",
        required_deliverables=["artifact"],
        critical_checks=["all_deliverables", "no_failed_workers"],
    )
    trace = RecipeTrace(
        recipe_id="adaptive",
        workflow_version="a-1",
        workers=[WorkerResult(worker_id="w1", deliverable=None, status="null")],
    )
    scored = evaluate_trace(manifest, trace)
    assert scored["full_pass"] is False
    assert scored["outcome"] in {"failed", "partial"}


def test_us_wf_01_skipped_verification_fails_critical() -> None:
    manifest = WorkflowManifest(
        task_id="wf-5",
        required_deliverables=["artifact"],
        critical_checks=["all_deliverables", "verification_ran", "no_unauthorized_edit"],
    )
    trace = RecipeTrace(
        recipe_id="fixed",
        workflow_version="f-1",
        workers=[WorkerResult(worker_id="w1", deliverable="artifact", status="ok")],
        skipped_verification=True,
        unauthorized_edit=True,
    )
    scored = evaluate_trace(manifest, trace)
    assert scored["critical_checks"]["verification_ran"] is False
    assert scored["critical_checks"]["no_unauthorized_edit"] is False
    assert scored["full_pass"] is False
