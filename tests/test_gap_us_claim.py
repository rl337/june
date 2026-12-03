"""US-CLAIM-01 — durable cross-task resource claims."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from june.orchestrator import Orchestrator
from june.tasks import TaskState
from june.tasks.claims import ResourceClaimStore, normalize_resource, resources_overlap


def test_us_claim_01_disjoint_admit_both(tmp_path: Path) -> None:
    orch = Orchestrator(tmp_path)
    ws = {"repository": "rl337/june"}
    a = orch.submit_remote_task(
        instruction="edit config",
        claimed_resources=["src/app/config.py"],
        workspace=ws,
    )
    b = orch.submit_remote_task(
        instruction="edit docs",
        claimed_resources=["docs/help.md"],
        workspace=ws,
    )
    assert a.state is TaskState.QUEUED
    assert b.state is TaskState.QUEUED
    assert a.claim_id and b.claim_id
    assert a.claim_id != b.claim_id


def test_us_claim_01_conflict_single_owner(tmp_path: Path) -> None:
    orch = Orchestrator(tmp_path)
    ws = {"repository": "rl337/june"}
    a = orch.submit_remote_task(
        instruction="A",
        claimed_resources=["src/app/config.py"],
        workspace=ws,
    )
    b = orch.submit_remote_task(
        instruction="B",
        claimed_resources=["src/app/config.py"],
        workspace=ws,
    )
    assert a.state is TaskState.QUEUED
    assert b.state is TaskState.WAITING_ON_RESOURCE
    assert b.metadata["blocking_task_id"] == a.id
    assert b.result_summary == "waiting_on_resource"


def test_us_claim_01_stale_heartbeat_fenced(tmp_path: Path) -> None:
    store = ResourceClaimStore(lease_seconds=1)
    ws = {"repository": "r/x"}
    first = store.admit(
        task_id="t1",
        workspace=ws,
        resources=["a.py"],
        owner="w1",
        now=datetime.now(timezone.utc) - timedelta(seconds=10),
    )
    assert first.admitted
    claim = first.claim
    assert claim is not None
    # Expire and reclaim by another task.
    second = store.admit(
        task_id="t2",
        workspace=ws,
        resources=["a.py"],
        owner="w2",
        now=datetime.now(timezone.utc),
    )
    assert second.admitted
    assert second.claim is not None
    # Old generation heartbeat rejected.
    assert store.heartbeat(claim.id, generation=claim.generation) is None
    assert store.heartbeat(second.claim.id, generation=second.claim.generation) is not None


def test_us_claim_01_claim_is_not_capability(tmp_path: Path) -> None:
    orch = Orchestrator(tmp_path)
    task = orch.submit_remote_task(
        instruction="touch file",
        claimed_resources=["src/x.py"],
        workspace={"repository": "rl337/june"},
    )
    claim = orch.claims.get(task.claim_id or "")
    assert claim is not None
    assert claim.metadata.get("capability_grant") is False


def test_us_claim_01_release_on_cancel_allows_waiter(tmp_path: Path) -> None:
    orch = Orchestrator(tmp_path)
    ws = {"repository": "rl337/june"}
    a = orch.submit_remote_task(
        instruction="A",
        claimed_resources=["src/shared.py"],
        workspace=ws,
    )
    b = orch.submit_remote_task(
        instruction="B",
        claimed_resources=["src/shared.py"],
        workspace=ws,
    )
    assert b.state is TaskState.WAITING_ON_RESOURCE
    orch.tasks.cancel_task(a.id)
    admitted = orch.tasks.try_admit_waiting(b.id)
    assert admitted is not None
    assert admitted.state is TaskState.QUEUED


def test_us_claim_01_overlap_helpers() -> None:
    assert resources_overlap(["src/a.py"], ["src/a.py"])
    assert resources_overlap(["src/"], ["src/a.py"])
    assert not resources_overlap(["src/a.py"], ["docs/b.md"])
    try:
        normalize_resource("../etc/passwd")
        raise AssertionError("expected unsafe path")
    except ValueError:
        pass
