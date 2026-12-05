"""Compile flowchart RecipeDocument → GraphTemplateSpec."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from june.recipes.authoring.document import RecipeDocument
from june.templates import GraphTemplateSpec, SoftPoint, TemplateRegistry, TemplateStatus


@dataclass
class CompileDiagnostic:
    code: str
    message: str
    node_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "message": self.message,
            "node_id": self.node_id,
        }


@dataclass
class CompileResult:
    ok: bool
    template: GraphTemplateSpec | None = None
    diagnostics: list[CompileDiagnostic] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "template": None if self.template is None else self.template.to_dict(),
            "diagnostics": [d.to_dict() for d in self.diagnostics],
        }


class RecipeCompileService:
    """Validate flowchart IR and emit an incubating GraphTemplateSpec."""

    def __init__(self, templates: TemplateRegistry | None = None) -> None:
        self.templates = templates

    def validate(self, document: RecipeDocument) -> list[CompileDiagnostic]:
        diags: list[CompileDiagnostic] = []
        ids = {n.id for n in document.nodes}
        if not document.nodes:
            diags.append(
                CompileDiagnostic("empty", "recipe has no nodes")
            )
            return diags

        for edge in document.edges:
            if edge.source not in ids:
                diags.append(
                    CompileDiagnostic(
                        "unknown_source",
                        f"edge source {edge.source!r} missing",
                        node_id=edge.source,
                    )
                )
            if edge.target not in ids:
                diags.append(
                    CompileDiagnostic(
                        "unknown_target",
                        f"edge target {edge.target!r} missing",
                        node_id=edge.target,
                    )
                )

        terminators = [n for n in document.nodes if n.shape == "terminator"]
        if len(terminators) < 2:
            diags.append(
                CompileDiagnostic(
                    "terminators",
                    "flowchart needs at least two terminators (start and end)",
                )
            )

        outbound: dict[str, int] = {n.id: 0 for n in document.nodes}
        inbound: dict[str, int] = {n.id: 0 for n in document.nodes}
        for edge in document.edges:
            if edge.source in outbound:
                outbound[edge.source] += 1
            if edge.target in inbound:
                inbound[edge.target] += 1

        for node in document.nodes:
            if node.shape == "decision" and outbound.get(node.id, 0) < 2:
                diags.append(
                    CompileDiagnostic(
                        "decision_outdegree",
                        "decision nodes need at least two outbound flows",
                        node_id=node.id,
                    )
                )
            if node.shape == "input" and not node.soft_point:
                # Soft-point parallelograms should name the binding.
                diags.append(
                    CompileDiagnostic(
                        "input_soft_point",
                        "input shapes should declare soft_point",
                        node_id=node.id,
                    )
                )

        starts = [
            n
            for n in document.nodes
            if n.shape == "terminator" and inbound.get(n.id, 0) == 0
        ]
        ends = [
            n
            for n in document.nodes
            if n.shape == "terminator" and outbound.get(n.id, 0) == 0
        ]
        if not starts:
            diags.append(
                CompileDiagnostic("no_start", "no start terminator (in-degree 0)")
            )
        if not ends:
            diags.append(
                CompileDiagnostic("no_end", "no end terminator (out-degree 0)")
            )
        return diags

    def compile(
        self,
        document: RecipeDocument,
        *,
        register: bool = True,
    ) -> CompileResult:
        diagnostics = self.validate(document)
        # input_soft_point is a warning-level preference for v1 — do not block.
        blocking = [d for d in diagnostics if d.code != "input_soft_point"]
        if blocking:
            return CompileResult(ok=False, diagnostics=diagnostics)

        # Preserve flowchart order via a simple Kahn walk from start terminators.
        node_kinds = self._ordered_node_kinds(document)
        soft_points = list(document.soft_points)
        for node in document.nodes:
            if node.soft_point and not any(
                sp.get("name") == node.soft_point for sp in soft_points
            ):
                soft_points.append(
                    {
                        "name": node.soft_point,
                        "description": f"Bound from authoring node {node.id}",
                        "june_owned": True,
                    }
                )

        template = GraphTemplateSpec(
            name=document.template_name or document.name,
            description=document.description or f"Compiled from recipe {document.id}",
            status=TemplateStatus.INCUBATING,
            node_kinds=node_kinds,
            soft_points=soft_points
            or [asdict(SoftPoint("bindings", "June task bindings"))],
            provenance={
                "source": "recipe_authoring",
                "recipe_doc_id": document.id,
                "revision": document.revision,
            },
        )
        if register and self.templates is not None:
            self.templates.register(template)
        return CompileResult(ok=True, template=template, diagnostics=diagnostics)

    def _ordered_node_kinds(self, document: RecipeDocument) -> list[str]:
        ids = {n.id: n for n in document.nodes}
        outbound: dict[str, list[str]] = {n.id: [] for n in document.nodes}
        indegree: dict[str, int] = {n.id: 0 for n in document.nodes}
        for edge in document.edges:
            if edge.source in outbound and edge.target in indegree:
                outbound[edge.source].append(edge.target)
                indegree[edge.target] += 1
        starts = [
            n.id
            for n in document.nodes
            if n.shape == "terminator" and indegree.get(n.id, 0) == 0
        ]
        queue = list(starts or [document.nodes[0].id])
        seen: set[str] = set()
        ordered: list[str] = []
        while queue:
            nid = queue.pop(0)
            if nid in seen:
                continue
            seen.add(nid)
            node = ids[nid]
            if node.shape != "terminator":
                ordered.append(node.node_kind)
            for nxt in outbound.get(nid, []):
                queue.append(nxt)
        # Append any unreachable non-terminator kinds last.
        for node in document.nodes:
            if node.shape != "terminator" and node.node_kind not in ordered:
                ordered.append(node.node_kind)
        return ordered or ["june.task"]
