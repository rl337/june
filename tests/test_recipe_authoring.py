"""Recipe authoring IR, flowchart compile, catalog."""

from __future__ import annotations

from pathlib import Path

from june.persist import JsonStore
from june.recipes.authoring import (
    AuthoringEdge,
    AuthoringNode,
    RecipeCatalogService,
    RecipeCompileService,
    RecipeDocument,
    shape_for_node_kind,
)
from june.templates import TemplateRegistry


def test_shape_heuristics() -> None:
    assert shape_for_node_kind("june.chat.refine_input") == "input"
    assert shape_for_node_kind("june.verify_gate") == "decision"
    assert shape_for_node_kind("june.chat.tool_loop") == "subroutine"
    assert shape_for_node_kind("june.task") == "process"


def test_from_node_kinds_builds_terminators() -> None:
    doc = RecipeDocument.from_node_kinds(
        "demo",
        ["june.chat.refine_input", "june.chat.tool_loop", "june.chat.render_reply"],
    )
    shapes = [n.shape for n in doc.nodes]
    assert shapes[0] == "terminator"
    assert shapes[-1] == "terminator"
    assert "input" in shapes
    assert "subroutine" in shapes
    assert len(doc.edges) == len(doc.nodes) - 1


def test_compile_rejects_decision_without_branches() -> None:
    doc = RecipeDocument(
        name="bad-decision",
        nodes=[
            AuthoringNode("s", "start", "terminator"),
            AuthoringNode("d", "gate", "decision", node_kind="june.gate"),
            AuthoringNode("e", "end", "terminator"),
        ],
        edges=[
            AuthoringEdge("s", "d"),
            AuthoringEdge("d", "e"),
        ],
    )
    result = RecipeCompileService().compile(doc, register=False)
    assert result.ok is False
    assert any(d.code == "decision_outdegree" for d in result.diagnostics)


def test_compile_registers_template(tmp_path: Path) -> None:
    store = JsonStore(tmp_path)
    templates = TemplateRegistry(store)
    catalog = RecipeCatalogService(store, templates=templates)
    doc = catalog.create_from_template("june.chat")
    # Give the decision-free linear draft a valid compile path.
    result = RecipeCompileService(templates).compile(doc, register=True)
    assert result.ok is True
    assert result.template is not None
    assert "june.chat" in result.template.node_kinds[0] or result.template.node_kinds
    assert templates.get(result.template.name) is not None


def test_catalog_roundtrip(tmp_path: Path) -> None:
    store = JsonStore(tmp_path)
    catalog = RecipeCatalogService(store)
    doc = catalog.create_blank("blank")
    doc.nodes = [
        AuthoringNode("s", "start", "terminator"),
        AuthoringNode("p", "work", "process", node_kind="june.task"),
        AuthoringNode("e", "end", "terminator"),
    ]
    doc.edges = [AuthoringEdge("s", "p"), AuthoringEdge("p", "e")]
    catalog.save(doc)
    loaded = catalog.get(doc.id)
    assert loaded is not None
    assert loaded.name == "blank"
    assert len(catalog.list_documents()) >= 1
