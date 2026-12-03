"""US-KCR-01 — knowledge-aware change review offline fixtures."""

from __future__ import annotations

from june.knowledge import FactKind, KnowledgeFact, KnowledgeGraph, TrustLevel
from june.knowledge.change_review import ReviewOutcome, review_change


def _lesson(
    kg: KnowledgeGraph,
    *,
    pattern: str,
    partition: str = "proj:june",
    version: str = "1",
    valid_to: str | None = None,
) -> KnowledgeFact:
    fact = kg.propose(
        KnowledgeFact(
            subject="coding_standards",
            predicate="forbids_pattern",
            object=pattern,
            kind=FactKind.STABLE,
            trust=TrustLevel.VERIFIED,
            partition=partition,
            provenance={"version": version},
            valid_to=valid_to,
        )
    )
    kg.promote(fact.id)
    return fact


def test_us_kcr_01_contradiction_finding() -> None:
    kg = KnowledgeGraph()
    lesson = _lesson(kg, pattern="eval(")
    review = review_change(
        knowledge=kg,
        event_id="pr-1",
        commit_sha="abc123",
        diff_text="+++ b/src/app.py\n+result = eval(user_input)\n",
        changed_files=["src/app.py"],
        project_partition="proj:june",
    )
    assert review.outcome is ReviewOutcome.FINDINGS
    assert review.findings
    assert review.findings[0].knowledge_id == lesson.id
    assert review.findings[0].knowledge_version == "1"
    assert review.findings[0].path == "src/app.py"
    assert review.findings[0].hunk == "eval("
    assert review.published is False


def test_us_kcr_01_compatible_clear() -> None:
    kg = KnowledgeGraph()
    _lesson(kg, pattern="eval(")
    review = review_change(
        knowledge=kg,
        event_id="pr-2",
        commit_sha="def456",
        diff_text="+++ b/src/app.py\n+return ast.literal_eval(user_input)\n",
        changed_files=["src/app.py"],
        project_partition="proj:june",
    )
    assert review.outcome is ReviewOutcome.CLEAR
    assert review.findings == []
    assert "abc" not in review.commit_sha or review.commit_sha == "def456"
    assert lesson_ids_include_snapshot(review)


def lesson_ids_include_snapshot(review) -> bool:
    return bool(review.knowledge_snapshot_ids) and review.commit_sha == "def456"


def test_us_kcr_01_stale_lesson_not_active_contradiction() -> None:
    kg = KnowledgeGraph()
    _lesson(kg, pattern="eval(", valid_to="2000-01-01T00:00:00+00:00", version="old")
    review = review_change(
        knowledge=kg,
        event_id="pr-3",
        commit_sha="ghi789",
        diff_text="+eval(x)\n",
        changed_files=["src/app.py"],
        project_partition="proj:june",
    )
    assert review.outcome is ReviewOutcome.CLEAR
    assert review.findings == []
    assert review.stale_lessons
    assert review.stale_lessons[0].stale is True


def test_us_kcr_01_publication_failure_keeps_review() -> None:
    kg = KnowledgeGraph()
    _lesson(kg, pattern="eval(")

    class Boom:
        def publish(self, review) -> None:
            raise RuntimeError("adapter_denied")

    review = review_change(
        knowledge=kg,
        event_id="pr-4",
        commit_sha="fff",
        diff_text="+eval(x)\n",
        changed_files=["x.py"],
        project_partition="proj:june",
        allow_publish=True,
        publisher=Boom(),
    )
    assert review.outcome is ReviewOutcome.FINDINGS
    assert review.published is False
    assert review.publication_error == "adapter_denied"
