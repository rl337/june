"""US-CLAIM-01: durable cross-task resource claims (reservation, not capability)."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Any
from uuid import uuid4

from june.persist import JsonStore


class ClaimStatus(str, Enum):
    ACTIVE = "active"
    RELEASED = "released"
    EXPIRED = "expired"
    WAITING = "waiting"


@dataclass
class ResourceClaim:
    task_id: str
    workspace_id: str
    resources: list[str]
    owner: str
    id: str = field(default_factory=lambda: str(uuid4()))
    status: ClaimStatus = ClaimStatus.ACTIVE
    generation: int = 1
    expires_at: str = ""
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["status"] = self.status.value
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ResourceClaim:
        payload = dict(data)
        payload["status"] = ClaimStatus(payload.get("status", ClaimStatus.ACTIVE.value))
        return cls(**{k: v for k, v in payload.items() if k in cls.__dataclass_fields__})


@dataclass
class AdmissionResult:
    admitted: bool
    claim: ResourceClaim | None = None
    reason: str = ""
    blocking_claim_id: str | None = None
    blocking_task_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "admitted": self.admitted,
            "reason": self.reason,
            "blocking_claim_id": self.blocking_claim_id,
            "blocking_task_id": self.blocking_task_id,
            "claim": None if self.claim is None else self.claim.to_dict(),
        }


def normalize_resource(path: str) -> str:
    raw = path.strip().replace("\\", "/")
    if not raw or raw in {".", "/"}:
        raise ValueError("empty_resource")
    if ".." in raw.split("/") or raw.startswith("alias:"):
        raise ValueError("unsafe_resource_path")
    while "//" in raw:
        raw = raw.replace("//", "/")
    return raw.lstrip("./")


def resources_overlap(left: list[str], right: list[str]) -> bool:
    left_n = {normalize_resource(p) for p in left}
    right_n = {normalize_resource(p) for p in right}
    for a in left_n:
        for b in right_n:
            if a == b or a.startswith(b.rstrip("/") + "/") or b.startswith(a.rstrip("/") + "/"):
                return True
    return False


def workspace_identity(workspace: dict[str, Any]) -> str:
    repo = str(workspace.get("repository") or workspace.get("repo") or "default")
    root = str(workspace.get("root") or workspace.get("path") or ".")
    return f"{repo}:{root}"


class ResourceClaimStore:
    """Durable claims: reservation priority only — never tool credentials."""

    def __init__(
        self,
        store: JsonStore | None = None,
        *,
        lease_seconds: int = 300,
    ) -> None:
        self._memory: dict[str, ResourceClaim] = {}
        self._store = store
        self.lease_seconds = lease_seconds

    def get(self, claim_id: str) -> ResourceClaim | None:
        self._hydrate()
        return self._memory.get(claim_id)

    def active_for_workspace(self, workspace_id: str) -> list[ResourceClaim]:
        self._expire_stale()
        return [
            c
            for c in self._memory.values()
            if c.workspace_id == workspace_id and c.status is ClaimStatus.ACTIVE
        ]

    def admit(
        self,
        *,
        task_id: str,
        workspace: dict[str, Any],
        resources: list[str],
        owner: str,
        now: datetime | None = None,
    ) -> AdmissionResult:
        try:
            normalized = [normalize_resource(r) for r in resources]
        except ValueError as exc:
            return AdmissionResult(admitted=False, reason=str(exc))
        if not normalized:
            return AdmissionResult(admitted=False, reason="empty_claim_set")

        workspace_id = workspace_identity(workspace)
        current = now or datetime.now(timezone.utc)
        for existing in self.active_for_workspace(workspace_id):
            if existing.task_id == task_id:
                # Refresh same-task claim.
                existing.resources = normalized
                existing.generation += 1
                existing.expires_at = (
                    current + timedelta(seconds=self.lease_seconds)
                ).isoformat()
                existing.updated_at = current.isoformat()
                self._put(existing)
                return AdmissionResult(admitted=True, claim=existing, reason="refreshed")
            if resources_overlap(existing.resources, normalized):
                return AdmissionResult(
                    admitted=False,
                    reason="waiting_on_resource",
                    blocking_claim_id=existing.id,
                    blocking_task_id=existing.task_id,
                )

        claim = ResourceClaim(
            task_id=task_id,
            workspace_id=workspace_id,
            resources=normalized,
            owner=owner,
            expires_at=(current + timedelta(seconds=self.lease_seconds)).isoformat(),
            metadata={"capability_grant": False},
        )
        self._put(claim)
        return AdmissionResult(admitted=True, claim=claim, reason="granted")

    def heartbeat(
        self,
        claim_id: str,
        *,
        generation: int,
        now: datetime | None = None,
    ) -> ResourceClaim | None:
        claim = self.get(claim_id)
        if claim is None or claim.status is not ClaimStatus.ACTIVE:
            return None
        if generation != claim.generation:
            return None  # fenced stale owner
        current = now or datetime.now(timezone.utc)
        claim.expires_at = (current + timedelta(seconds=self.lease_seconds)).isoformat()
        claim.updated_at = current.isoformat()
        return self._put(claim)

    def release(self, claim_id: str, *, reason: str = "released") -> ResourceClaim | None:
        claim = self.get(claim_id)
        if claim is None:
            return None
        claim.status = ClaimStatus.RELEASED
        claim.updated_at = datetime.now(timezone.utc).isoformat()
        claim.metadata["release_reason"] = reason
        return self._put(claim)

    def release_task(self, task_id: str, *, reason: str = "task_done") -> list[ResourceClaim]:
        self._hydrate()
        out: list[ResourceClaim] = []
        for claim in list(self._memory.values()):
            if claim.task_id == task_id and claim.status is ClaimStatus.ACTIVE:
                released = self.release(claim.id, reason=reason)
                if released is not None:
                    out.append(released)
        return out

    def _expire_stale(self, *, now: datetime | None = None) -> None:
        self._hydrate()
        current = now or datetime.now(timezone.utc)
        for claim in list(self._memory.values()):
            if claim.status is not ClaimStatus.ACTIVE or not claim.expires_at:
                continue
            expires = datetime.fromisoformat(claim.expires_at)
            if expires.tzinfo is None:
                expires = expires.replace(tzinfo=timezone.utc)
            if current >= expires:
                claim.status = ClaimStatus.EXPIRED
                claim.updated_at = current.isoformat()
                self._put(claim)

    def _put(self, claim: ResourceClaim) -> ResourceClaim:
        self._memory[claim.id] = claim
        if self._store is not None:
            self._store.put_item("resource_claims", claim.id, claim.to_dict())
        return claim

    def _hydrate(self) -> None:
        if self._store is None:
            return
        for raw in self._store.list_items("resource_claims"):
            claim = ResourceClaim.from_dict(raw)
            self._memory.setdefault(claim.id, claim)
