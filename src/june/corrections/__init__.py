"""Correction capture → backlog (PA-07 / DOTS-08)."""

from __future__ import annotations

from collections import Counter
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any
from uuid import uuid4

from june.issues import Issue, IssueTracker
from june.persist import JsonStore


class CorrectionDisposition(str, Enum):
    OPEN = "open"
    REQUIREMENT = "requirement"
    REGRESSION = "regression"
    BACKLOG = "backlog"
    DISMISSED = "dismissed"


@dataclass
class Correction:
    summary: str
    goal_id: str | None = None
    id: str = field(default_factory=lambda: str(uuid4()))
    channel: str | None = None
    failure_class: str | None = None
    disposition: CorrectionDisposition = CorrectionDisposition.OPEN
    count: int = 1
    evidence: list[dict[str, Any]] = field(default_factory=list)
    issue_id: str | None = None
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["disposition"] = self.disposition.value
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Correction:
        payload = dict(data)
        payload["disposition"] = CorrectionDisposition(
            payload.get("disposition", CorrectionDisposition.OPEN.value)
        )
        return cls(**{k: v for k, v in payload.items() if k in cls.__dataclass_fields__})


class CorrectionStore:
    def __init__(self, store: JsonStore | None = None) -> None:
        self._memory: dict[str, Correction] = {}
        self._store = store

    def put(self, correction: Correction) -> Correction:
        correction.updated_at = datetime.now(timezone.utc).isoformat()
        self._memory[correction.id] = correction
        if self._store is not None:
            self._store.put_item("corrections", correction.id, correction.to_dict())
        return correction

    def list(self, *, disposition: CorrectionDisposition | None = None) -> list[Correction]:
        if self._store is not None:
            for raw in self._store.list_items("corrections"):
                item = Correction.from_dict(raw)
                self._memory.setdefault(item.id, item)
        items = list(self._memory.values())
        if disposition is not None:
            items = [c for c in items if c.disposition is disposition]
        return sorted(items, key=lambda c: c.updated_at, reverse=True)

    def record(
        self,
        summary: str,
        *,
        goal_id: str | None = None,
        channel: str | None = None,
        failure_class: str | None = None,
        evidence: dict[str, Any] | None = None,
    ) -> Correction:
        key = failure_class or summary
        for existing in self.list():
            if (existing.failure_class or existing.summary) == key and existing.disposition is (
                CorrectionDisposition.OPEN
            ):
                existing.count += 1
                if evidence:
                    existing.evidence.append(evidence)
                return self.put(existing)
        return self.put(
            Correction(
                summary=summary,
                goal_id=goal_id,
                channel=channel,
                failure_class=failure_class,
                evidence=[evidence] if evidence else [],
            )
        )

    def promote_to_backlog(
        self,
        correction_id: str,
        *,
        issues: IssueTracker,
        min_count: int = 2,
    ) -> Correction | None:
        items = {c.id: c for c in self.list()}
        correction = items.get(correction_id)
        if correction is None:
            return None
        if correction.count < min_count:
            return correction
        issue = issues.put(
            Issue(
                title=f"Correction backlog: {correction.summary}",
                goal_id=correction.goal_id,
                failure_class=correction.failure_class or "correction",
                provenance={
                    "correction_id": correction.id,
                    "count": correction.count,
                    "kind": "correction_backlog",
                },
            )
        )
        correction.disposition = CorrectionDisposition.BACKLOG
        correction.issue_id = issue.id
        return self.put(correction)

    def frequency(self) -> dict[str, int]:
        counts: Counter[str] = Counter()
        for item in self.list(disposition=None):
            key = item.failure_class or item.summary
            counts[key] += item.count
        return dict(counts)
