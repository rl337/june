"""US-KCR-01: knowledge-aware change review (June-incubated offline review)."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Protocol
from uuid import uuid4

from june.knowledge import KnowledgeFact, KnowledgeGraph


class ReviewOutcome(str, Enum):
    CLEAR = "clear"
    FINDINGS = "findings"
    INCONCLUSIVE = "inconclusive"
    FAILED = "failed"


@dataclass
class ReviewFinding:
    knowledge_id: str
    knowledge_version: str
    path: str
    hunk: str
    summary: str
    confidence: float = 1.0
    stale: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class KnowledgeChangeReview:
    event_id: str
    commit_sha: str
    knowledge_snapshot_ids: list[str]
    outcome: ReviewOutcome
    findings: list[ReviewFinding] = field(default_factory=list)
    stale_lessons: list[ReviewFinding] = field(default_factory=list)
    id: str = field(default_factory=lambda: str(uuid4()))
    policy_version: str = "0.1.0"
    published: bool = False
    publication_error: str | None = None
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "event_id": self.event_id,
            "commit_sha": self.commit_sha,
            "knowledge_snapshot_ids": list(self.knowledge_snapshot_ids),
            "outcome": self.outcome.value,
            "findings": [f.to_dict() for f in self.findings],
            "stale_lessons": [f.to_dict() for f in self.stale_lessons],
            "policy_version": self.policy_version,
            "published": self.published,
            "publication_error": self.publication_error,
            "created_at": self.created_at,
        }


class ReviewPublisher(Protocol):
    def publish(self, review: KnowledgeChangeReview) -> None: ...


def _lesson_active(fact: KnowledgeFact, *, now: datetime | None = None) -> bool:
    current = now or datetime.now(timezone.utc)
    if fact.valid_to:
        end = datetime.fromisoformat(fact.valid_to)
        if end.tzinfo is None:
            end = end.replace(tzinfo=timezone.utc)
        if current >= end:
            return False
    return bool(fact.authoritative)


def _pick_path(changed_files: list[str], diff_text: str) -> str:
    for candidate in changed_files:
        if candidate in diff_text:
            return candidate
    return changed_files[0] if changed_files else ""


def _diff_contains_pattern(diff_text: str, pattern: str) -> bool:
    """Match forbid patterns without hitting identifier prefixes (eval vs literal_eval)."""
    if not pattern:
        return False
    return re.search(rf"(?<![A-Za-z0-9_]){re.escape(pattern)}", diff_text) is not None


def review_change(
    *,
    knowledge: KnowledgeGraph,
    event_id: str,
    commit_sha: str,
    diff_text: str,
    changed_files: list[str],
    project_partition: str | None = None,
    allow_publish: bool = False,
    publisher: ReviewPublisher | None = None,
) -> KnowledgeChangeReview:
    """Offline deterministic review: forbid-pattern lessons vs diff text."""
    in_scope = knowledge.query(authoritative_only=True, partition=project_partition)
    snapshot_ids = [f.id for f in in_scope]
    findings: list[ReviewFinding] = []
    stale_lessons: list[ReviewFinding] = []

    candidates = knowledge.query(partition=project_partition)
    for fact in candidates:
        if fact.predicate not in {"forbids_pattern", "lesson_forbids"}:
            continue
        pattern = fact.object
        version = str(fact.provenance.get("version") or fact.id)
        if not _lesson_active(fact):
            stale_lessons.append(
                ReviewFinding(
                    knowledge_id=fact.id,
                    knowledge_version=version,
                    path="",
                    hunk="",
                    summary="stale_or_superseded_lesson",
                    stale=True,
                )
            )
            continue
        if project_partition and fact.partition and fact.partition != project_partition:
            continue
        if _diff_contains_pattern(diff_text, pattern):
            findings.append(
                ReviewFinding(
                    knowledge_id=fact.id,
                    knowledge_version=version,
                    path=_pick_path(changed_files, diff_text),
                    hunk=pattern,
                    summary=f"contradiction:{pattern}",
                )
            )

    outcome = ReviewOutcome.FINDINGS if findings else ReviewOutcome.CLEAR
    review = KnowledgeChangeReview(
        event_id=event_id,
        commit_sha=commit_sha,
        knowledge_snapshot_ids=snapshot_ids,
        outcome=outcome,
        findings=findings,
        stale_lessons=stale_lessons,
    )

    if allow_publish and publisher is not None:
        try:
            publisher.publish(review)
            review.published = True
        except Exception as exc:  # noqa: BLE001 — must not mutate code on publish fail
            review.published = False
            review.publication_error = str(exc)

    return review
