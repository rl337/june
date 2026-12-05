"""Authoring IR for June recipes (flowchart-shaped, Unchartable-compatible)."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Literal
from uuid import uuid4

FlowchartShape = Literal[
    "process", "decision", "terminator", "input", "subroutine"
]

FLOWCHART_SHAPES: tuple[FlowchartShape, ...] = (
    "process",
    "decision",
    "terminator",
    "input",
    "subroutine",
)

# Heuristic defaults when importing linear node_kind lists.
_KIND_SHAPE_HINTS: tuple[tuple[str, FlowchartShape], ...] = (
    ("start", "terminator"),
    ("end", "terminator"),
    ("accept", "terminator"),
    ("verify", "decision"),
    ("gate", "decision"),
    ("branch", "decision"),
    ("decide", "decision"),
    ("soft", "input"),
    ("context", "input"),
    ("input", "input"),
    ("refine", "input"),
    ("nested", "subroutine"),
    ("child", "subroutine"),
    ("recipe", "subroutine"),
    ("tile", "subroutine"),
    ("tool_loop", "subroutine"),
)


def shape_for_node_kind(node_kind: str) -> FlowchartShape:
    lower = (node_kind or "").lower()
    for needle, shape in _KIND_SHAPE_HINTS:
        if needle in lower:
            return shape
    return "process"


@dataclass
class AuthoringNode:
    id: str
    label: str
    shape: FlowchartShape = "process"
    node_kind: str = "june.task"
    soft_point: str | None = None
    x: float | None = None
    y: float | None = None
    meta: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        if self.x is None:
            data.pop("x", None)
        if self.y is None:
            data.pop("y", None)
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AuthoringNode:
        shape = str(data.get("shape") or "process")
        if shape not in FLOWCHART_SHAPES:
            raise ValueError(f"unsupported flowchart shape: {shape!r}")
        return cls(
            id=str(data["id"]),
            label=str(data.get("label") or data["id"]),
            shape=shape,  # type: ignore[arg-type]
            node_kind=str(data.get("node_kind") or "june.task"),
            soft_point=(
                str(data["soft_point"]) if data.get("soft_point") is not None else None
            ),
            x=float(data["x"]) if data.get("x") is not None else None,
            y=float(data["y"]) if data.get("y") is not None else None,
            meta=dict(data.get("meta") or {}),
        )


@dataclass
class AuthoringEdge:
    source: str
    target: str
    label: str = ""
    reason: str = "flow"
    id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        if not self.id:
            data.pop("id", None)
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AuthoringEdge:
        return cls(
            source=str(data["source"]),
            target=str(data["target"]),
            label=str(data.get("label") or ""),
            reason=str(data.get("reason") or "flow"),
            id=str(data["id"]) if data.get("id") is not None else None,
        )


@dataclass
class AuthoringGroup:
    id: str
    label: str
    nodes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AuthoringGroup:
        return cls(
            id=str(data["id"]),
            label=str(data.get("label") or data["id"]),
            nodes=[str(n) for n in (data.get("nodes") or [])],
        )


@dataclass
class RecipeDocument:
    """June-owned editable recipe graph (flowchart IR)."""

    name: str
    description: str = ""
    id: str = field(default_factory=lambda: str(uuid4()))
    status: str = "draft"
    nodes: list[AuthoringNode] = field(default_factory=list)
    edges: list[AuthoringEdge] = field(default_factory=list)
    groups: list[AuthoringGroup] = field(default_factory=list)
    soft_points: list[dict[str, Any]] = field(default_factory=list)
    mechaharness_recipe: str | None = None
    template_name: str | None = None
    revision: int = 1
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    updated_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    provenance: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "status": self.status,
            "nodes": [n.to_dict() for n in self.nodes],
            "edges": [e.to_dict() for e in self.edges],
            "groups": [g.to_dict() for g in self.groups],
            "soft_points": list(self.soft_points),
            "mechaharness_recipe": self.mechaharness_recipe,
            "template_name": self.template_name,
            "revision": self.revision,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "provenance": dict(self.provenance),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RecipeDocument:
        return cls(
            id=str(data.get("id") or uuid4()),
            name=str(data.get("name") or "untitled"),
            description=str(data.get("description") or ""),
            status=str(data.get("status") or "draft"),
            nodes=[AuthoringNode.from_dict(n) for n in (data.get("nodes") or [])],
            edges=[AuthoringEdge.from_dict(e) for e in (data.get("edges") or [])],
            groups=[AuthoringGroup.from_dict(g) for g in (data.get("groups") or [])],
            soft_points=[dict(s) for s in (data.get("soft_points") or [])],
            mechaharness_recipe=(
                str(data["mechaharness_recipe"])
                if data.get("mechaharness_recipe") is not None
                else None
            ),
            template_name=(
                str(data["template_name"]) if data.get("template_name") is not None else None
            ),
            revision=int(data.get("revision") or 1),
            created_at=str(
                data.get("created_at") or datetime.now(timezone.utc).isoformat()
            ),
            updated_at=str(
                data.get("updated_at") or datetime.now(timezone.utc).isoformat()
            ),
            provenance=dict(data.get("provenance") or {}),
        )

    @classmethod
    def from_node_kinds(
        cls,
        name: str,
        node_kinds: list[str],
        *,
        description: str = "",
        soft_points: list[dict[str, Any]] | None = None,
        template_name: str | None = None,
    ) -> RecipeDocument:
        """Build a linear flowchart draft from a template node_kind list."""
        nodes: list[AuthoringNode] = [
            AuthoringNode(
                id="start",
                label="start",
                shape="terminator",
                node_kind="june.boundary.start",
            )
        ]
        edges: list[AuthoringEdge] = []
        prev = "start"
        for idx, kind in enumerate(node_kinds):
            nid = f"n{idx}"
            nodes.append(
                AuthoringNode(
                    id=nid,
                    label=kind.split(".")[-1].replace("_", " "),
                    shape=shape_for_node_kind(kind),
                    node_kind=kind,
                )
            )
            edges.append(AuthoringEdge(source=prev, target=nid))
            prev = nid
        nodes.append(
            AuthoringNode(
                id="end",
                label="end",
                shape="terminator",
                node_kind="june.boundary.end",
            )
        )
        edges.append(AuthoringEdge(source=prev, target="end"))
        return cls(
            name=name,
            description=description,
            nodes=nodes,
            edges=edges,
            soft_points=list(soft_points or []),
            template_name=template_name or name,
            status="draft",
            provenance={"source": "node_kinds"},
        )
