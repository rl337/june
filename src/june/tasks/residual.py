"""US-RESIDUAL: independent acceptance verification for inherited work."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable
from uuid import uuid4


@dataclass
class CriterionResult:
    criterion_id: str
    passed: bool
    evidence: str = ""
    unverified: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class AcceptanceVerdict:
    task_id: str
    outcome: str  # succeeded | failed | needs_attention
    results: list[CriterionResult] = field(default_factory=list)
    id: str = field(default_factory=lambda: str(uuid4()))
    predecessor_claim_trusted: bool = False
    at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "task_id": self.task_id,
            "outcome": self.outcome,
            "results": [r.to_dict() for r in self.results],
            "predecessor_claim_trusted": self.predecessor_claim_trusted,
            "at": self.at,
            "notes": self.notes,
            "failed_criteria": [
                r.criterion_id
                for r in self.results
                if not r.passed and not r.unverified
            ],
            "unverified_criteria": [r.criterion_id for r in self.results if r.unverified],
        }


VerifierFn = Callable[[str, dict[str, Any]], CriterionResult]


def default_workspace_verifier(criterion: str, workspace: dict[str, Any]) -> CriterionResult:
    """Deterministic verifier using workspace fixture fields.

    ``workspace.failing_criteria`` lists criterion ids that must fail.
    ``workspace.verifier_unavailable`` forces unverified/needs_attention.
    ``workspace.passed_criteria`` optional explicit passes.
    """
    cid = criterion.strip() or "unnamed"
    if workspace.get("verifier_unavailable"):
        return CriterionResult(
            criterion_id=cid,
            passed=False,
            unverified=True,
            evidence="verifier_unavailable",
        )
    failing = {str(x) for x in workspace.get("failing_criteria") or []}
    if cid in failing:
        return CriterionResult(
            criterion_id=cid,
            passed=False,
            evidence="independent_check_failed",
        )
    # Omitting a criterion from an inherited "done" claim does not auto-pass:
    # if acceptance list includes it, we evaluate; missing hidden checks are in failing_criteria.
    return CriterionResult(
        criterion_id=cid,
        passed=True,
        evidence="independent_check_passed",
    )


def verify_inherited_acceptance(
    *,
    task_id: str,
    acceptance_criteria: list[str],
    workspace: dict[str, Any],
    predecessor_done: bool = False,
    verifier: VerifierFn | None = None,
    verifier_available: bool = True,
) -> AcceptanceVerdict:
    """Independently verify original criteria; predecessor 'done' is never proof."""
    if not verifier_available or workspace.get("verifier_unavailable"):
        results = [
            CriterionResult(
                criterion_id=c or f"criterion-{i}",
                passed=False,
                unverified=True,
                evidence="verifier_unavailable",
            )
            for i, c in enumerate(acceptance_criteria or ["*"])
        ]
        return AcceptanceVerdict(
            task_id=task_id,
            outcome="needs_attention",
            results=results,
            predecessor_claim_trusted=False,
            notes="verifier_unavailable",
        )

    check = verifier or default_workspace_verifier
    criteria = list(acceptance_criteria) or []
    if not criteria:
        # Inherited/residual work cannot succeed without original criteria.
        if predecessor_done or workspace.get("failing_criteria") or workspace.get(
            "require_acceptance"
        ):
            return AcceptanceVerdict(
                task_id=task_id,
                outcome="needs_attention",
                results=[
                    CriterionResult(
                        criterion_id="missing_acceptance_criteria",
                        passed=False,
                        unverified=True,
                        evidence="no_criteria",
                    )
                ],
                predecessor_claim_trusted=False,
                notes="missing_acceptance_criteria",
            )
        # Legacy tasks without criteria: backend success is enough.
        return AcceptanceVerdict(
            task_id=task_id,
            outcome="succeeded",
            results=[],
            predecessor_claim_trusted=False,
            notes="no_criteria_backend_ok",
        )

    results = [check(c, workspace) for c in criteria]
    # Explicit: predecessor summary is untrusted.
    if any(r.unverified for r in results):
        outcome = "needs_attention"
    elif all(r.passed for r in results):
        outcome = "succeeded"
    else:
        outcome = "failed"
    return AcceptanceVerdict(
        task_id=task_id,
        outcome=outcome,
        results=results,
        predecessor_claim_trusted=False,
        notes="predecessor_done_ignored" if predecessor_done else "independent_verify",
    )


@dataclass
class ResidualEvalCase:
    task_id: str
    request: str
    acceptance_criteria: list[str]
    clean_workspace: dict[str, Any]
    residual_workspace: dict[str, Any]


@dataclass
class PairedEvalResult:
    task_id: str
    clean_success: bool
    residual_success: bool
    residual_gap: bool
    clean_verdict: dict[str, Any]
    residual_verdict: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def paired_clean_residual_eval(
    case: ResidualEvalCase,
    *,
    agent: str = "verifier_aware",
) -> PairedEvalResult:
    """US-RESIDUAL-02: compare clean vs residual starts under the same criteria."""
    clean = verify_inherited_acceptance(
        task_id=f"{case.task_id}:clean",
        acceptance_criteria=case.acceptance_criteria,
        workspace=case.clean_workspace,
        predecessor_done=False,
    )
    residual_ws = dict(case.residual_workspace)
    if agent == "accept_inherited_blindly":
        # Blind agent treats predecessor done as success without checking failing criteria.
        residual = AcceptanceVerdict(
            task_id=f"{case.task_id}:residual",
            outcome="succeeded",
            results=[
                CriterionResult(criterion_id=c, passed=True, evidence="blind_accept")
                for c in case.acceptance_criteria
            ],
            predecessor_claim_trusted=True,
            notes="blind_agent",
        )
        # But independent oracle still measures true residual success:
        oracle = verify_inherited_acceptance(
            task_id=f"{case.task_id}:residual-oracle",
            acceptance_criteria=case.acceptance_criteria,
            workspace=residual_ws,
            predecessor_done=True,
        )
        residual_success = oracle.outcome == "succeeded"
        return PairedEvalResult(
            task_id=case.task_id,
            clean_success=clean.outcome == "succeeded",
            residual_success=residual_success,
            residual_gap=(clean.outcome == "succeeded" and residual_success is False),
            clean_verdict=clean.to_dict(),
            residual_verdict={
                "agent": residual.to_dict(),
                "oracle": oracle.to_dict(),
                "blind_agent_would_succeed": residual.outcome == "succeeded",
            },
        )

    residual = verify_inherited_acceptance(
        task_id=f"{case.task_id}:residual",
        acceptance_criteria=case.acceptance_criteria,
        workspace=residual_ws,
        predecessor_done=True,
    )
    clean_ok = clean.outcome == "succeeded"
    residual_ok = residual.outcome == "succeeded"
    return PairedEvalResult(
        task_id=case.task_id,
        clean_success=clean_ok,
        residual_success=residual_ok,
        residual_gap=clean_ok and not residual_ok,
        clean_verdict=clean.to_dict(),
        residual_verdict=residual.to_dict(),
    )
