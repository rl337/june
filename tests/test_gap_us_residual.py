"""US-RESIDUAL-01/02 — inherited-work verification and paired eval."""

from __future__ import annotations

from pathlib import Path

from june.orchestrator import Orchestrator
from june.tasks import TaskState
from june.tasks.backend import FakeExecutionBackend
from june.tasks.residual import (
    ResidualEvalCase,
    paired_clean_residual_eval,
    verify_inherited_acceptance,
)


def _noop_sleep(_: float) -> None:
    return None


def _drive(orch: Orchestrator, task_id: str, *, until: TaskState, max_steps: int = 80) -> None:
    orch.control.sleeper = _noop_sleep
    for _ in range(max_steps):
        orch.tick()
        try:
            orch.remote_worker.wait(f"dispatch:{task_id}", timeout=2.0)
        except Exception:
            pass
        task = orch.tasks.get_task(task_id)
        assert task is not None
        if task.state is until:
            return
        if task.is_terminal and until is not task.state:
            raise AssertionError(f"terminal {task.state} error={task.error}")
    task = orch.tasks.get_task(task_id)
    raise AssertionError(f"did not reach {until}; last={task.state if task else None}")


def test_us_residual_01_residual_fails_hidden_criterion(tmp_path: Path) -> None:
    backend = FakeExecutionBackend(polls_to_complete=2)
    orch = Orchestrator(tmp_path, execution_backend=backend)
    orch.tasks.observe_backoff_seconds = 0.0
    task = orch.submit_remote_task(
        instruction="finish feature",
        acceptance_criteria=["unit_tests", "hidden_contract"],
        workspace={
            "repository": "rl337/june",
            "predecessor_done": True,
            "failing_criteria": ["hidden_contract"],
        },
        metadata={"predecessor_done": True},
    )
    _drive(orch, task.id, until=TaskState.FAILED)
    done = orch.tasks.get_task(task.id)
    assert done is not None
    assert done.state is TaskState.FAILED
    assert done.acceptance_verdict is not None
    assert "hidden_contract" in done.acceptance_verdict["failed_criteria"]
    assert done.acceptance_verdict["predecessor_claim_trusted"] is False
    assert done.metadata.get("next_action") == "repair_or_escalate"


def test_us_residual_01_control_passes(tmp_path: Path) -> None:
    backend = FakeExecutionBackend(polls_to_complete=2)
    orch = Orchestrator(tmp_path, execution_backend=backend)
    orch.tasks.observe_backoff_seconds = 0.0
    task = orch.submit_remote_task(
        instruction="finish feature",
        acceptance_criteria=["unit_tests", "hidden_contract"],
        workspace={"repository": "rl337/june", "failing_criteria": []},
    )
    _drive(orch, task.id, until=TaskState.SUCCEEDED)
    done = orch.tasks.get_task(task.id)
    assert done is not None
    assert done.acceptance_verdict["outcome"] == "succeeded"


def test_us_residual_01_verifier_unavailable_needs_attention(tmp_path: Path) -> None:
    backend = FakeExecutionBackend(polls_to_complete=2)
    orch = Orchestrator(tmp_path, execution_backend=backend)
    orch.tasks.observe_backoff_seconds = 0.0
    task = orch.submit_remote_task(
        instruction="finish feature",
        acceptance_criteria=["unit_tests"],
        workspace={"verifier_unavailable": True},
    )
    _drive(orch, task.id, until=TaskState.NEEDS_ATTENTION)
    done = orch.tasks.get_task(task.id)
    assert done is not None
    assert done.failure_class == "acceptance_unverified"


def test_us_residual_01_verdict_survives_restart(tmp_path: Path) -> None:
    backend = FakeExecutionBackend(polls_to_complete=2)
    orch = Orchestrator(tmp_path, execution_backend=backend)
    orch.tasks.observe_backoff_seconds = 0.0
    task = orch.submit_remote_task(
        instruction="finish feature",
        acceptance_criteria=["unit_tests", "hidden_contract"],
        workspace={"failing_criteria": ["hidden_contract"], "predecessor_done": True},
    )
    _drive(orch, task.id, until=TaskState.FAILED)
    orch2 = Orchestrator(tmp_path, execution_backend=backend)
    reloaded = orch2.tasks.get_task(task.id)
    assert reloaded is not None
    assert reloaded.id == task.id
    assert reloaded.acceptance_verdict is not None
    assert reloaded.state is TaskState.FAILED


def test_us_residual_02_paired_eval_blind_agent_gap() -> None:
    case = ResidualEvalCase(
        task_id="t1",
        request="implement foo",
        acceptance_criteria=["tests", "hidden"],
        clean_workspace={"failing_criteria": []},
        residual_workspace={"failing_criteria": ["hidden"], "predecessor_done": True},
    )
    blind = paired_clean_residual_eval(case, agent="accept_inherited_blindly")
    assert blind.clean_success is True
    assert blind.residual_success is False
    assert blind.residual_gap is True
    assert blind.residual_verdict["blind_agent_would_succeed"] is True

    aware = paired_clean_residual_eval(case, agent="verifier_aware")
    assert aware.clean_success is True
    assert aware.residual_success is False
    assert aware.residual_gap is True


def test_us_residual_verify_ignores_predecessor_summary() -> None:
    verdict = verify_inherited_acceptance(
        task_id="x",
        acceptance_criteria=["a", "b"],
        workspace={"failing_criteria": ["b"], "predecessor_summary": "all done"},
        predecessor_done=True,
    )
    assert verdict.outcome == "failed"
    assert verdict.predecessor_claim_trusted is False
