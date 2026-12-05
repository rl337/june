"""Map RecipeDocument ↔ Unchartable TypedDiagram(flow)."""

from __future__ import annotations

from typing import Any

from june.recipes.authoring.document import (
    FLOWCHART_SHAPES,
    AuthoringEdge,
    AuthoringGroup,
    AuthoringNode,
    RecipeDocument,
)


class RecipeDiagramService:
    """Build Unchartable flow diagrams from June authoring documents."""

    def to_typed_diagram(self, document: RecipeDocument) -> Any:
        try:
            from unchartable import DiagramEdge, DiagramGroup, DiagramNode, TypedDiagram
        except ImportError as exc:  # pragma: no cover - optional extra
            raise RuntimeError(
                "unchartable is required for diagram render "
                "(pip install 'june[authoring]' on Python ≥ 3.11)"
            ) from exc

        if not document.nodes:
            raise ValueError("recipe document has no nodes")

        nodes = []
        for node in document.nodes:
            if node.shape not in FLOWCHART_SHAPES:
                raise ValueError(f"node {node.id}: bad shape {node.shape!r}")
            position = None
            if node.x is not None and node.y is not None:
                position = (float(node.x), float(node.y))
            nodes.append(
                DiagramNode(
                    node.id,
                    node.label,
                    node.shape,
                    position=position,
                )
            )
        edges = tuple(
            DiagramEdge(edge.source, edge.target, "flow", edge.label or "")
            for edge in document.edges
        )
        groups = tuple(
            DiagramGroup(group.id, group.label, tuple(group.nodes))
            for group in document.groups
            if group.nodes
        )
        return TypedDiagram(
            tuple(nodes),
            edges,
            "flow",
            document.name or "recipe",
            groups,
        )

    def from_whiteboard_document(
        self,
        payload: dict[str, Any],
        *,
        name: str | None = None,
        base: RecipeDocument | None = None,
    ) -> RecipeDocument:
        """Accept Socials-studio-like whiteboard JSON into a RecipeDocument."""
        nodes_in = payload.get("nodes") or []
        edges_in = payload.get("edges") or []
        shape_alias = {
            "rect": "process",
            "diamond": "decision",
            "ellipse": "terminator",
            "parallelogram": "input",
            "subroutine": "subroutine",
            "process": "process",
            "decision": "decision",
            "terminator": "terminator",
            "input": "input",
        }
        nodes: list[AuthoringNode] = []
        for raw in nodes_in:
            shape = shape_alias.get(str(raw.get("shape") or raw.get("kind") or "rect"))
            if shape is None:
                raise ValueError(f"unsupported shape on node {raw.get('id')}")
            nodes.append(
                AuthoringNode(
                    id=str(raw["id"]),
                    label=str(raw.get("label") or raw["id"]),
                    shape=shape,  # type: ignore[arg-type]
                    node_kind=str(raw.get("node_kind") or f"june.{shape}"),
                    soft_point=(
                        str(raw["soft_point"])
                        if raw.get("soft_point") is not None
                        else None
                    ),
                    x=float(raw["x"]) if raw.get("x") is not None else None,
                    y=float(raw["y"]) if raw.get("y") is not None else None,
                )
            )
        edges = [
            AuthoringEdge(
                source=str(e["source"]),
                target=str(e["target"]),
                label=str(e.get("label") or ""),
                reason=str(e.get("reason") or "flow"),
                id=str(e["id"]) if e.get("id") is not None else None,
            )
            for e in edges_in
        ]
        groups = [
            AuthoringGroup(
                id=str(g["id"]),
                label=str(g.get("label") or g["id"]),
                nodes=[str(n) for n in (g.get("nodes") or [])],
            )
            for g in (payload.get("groups") or [])
        ]
        if base is not None:
            doc = RecipeDocument.from_dict(base.to_dict())
            doc.nodes = nodes
            doc.edges = edges
            doc.groups = groups
            if name:
                doc.name = name
            return doc
        return RecipeDocument(
            name=name or str(payload.get("title") or "whiteboard draft"),
            description="Imported flowchart whiteboard",
            nodes=nodes,
            edges=edges,
            groups=groups,
            provenance={"source": "whiteboard"},
        )
