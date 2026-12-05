"""Catalog of June recipe authoring documents."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from june.persist import JsonStore
from june.recipes.authoring.document import RecipeDocument
from june.templates import TemplateRegistry

COLLECTION = "recipe_docs"


class RecipeCatalogService:
    """CRUD for flowchart authoring docs; seeds from TemplateRegistry."""

    def __init__(
        self,
        store: JsonStore | None = None,
        *,
        templates: TemplateRegistry | None = None,
    ) -> None:
        self._store = store
        self._templates = templates or TemplateRegistry(store)
        self._memory: dict[str, dict[str, Any]] = {}

    def list_documents(self) -> list[dict[str, Any]]:
        items = self._all()
        return [
            {
                "id": doc["id"],
                "name": doc.get("name"),
                "status": doc.get("status"),
                "revision": doc.get("revision"),
                "template_name": doc.get("template_name"),
                "updated_at": doc.get("updated_at"),
                "node_count": len(doc.get("nodes") or []),
            }
            for doc in sorted(
                items.values(), key=lambda d: str(d.get("updated_at") or ""), reverse=True
            )
        ]

    def list_templates(self) -> list[dict[str, Any]]:
        return [t.to_dict() for t in self._templates.list()]

    def get(self, doc_id: str) -> RecipeDocument | None:
        raw = self._all().get(doc_id)
        if raw is None:
            return None
        return RecipeDocument.from_dict(raw)

    def save(self, document: RecipeDocument) -> RecipeDocument:
        document.updated_at = datetime.now(timezone.utc).isoformat()
        document.revision = int(document.revision or 0) + 1
        payload = document.to_dict()
        if self._store is not None:
            self._store.put_item(COLLECTION, document.id, payload)
        else:
            self._memory[document.id] = payload
        return document

    def create_blank(self, name: str, *, description: str = "") -> RecipeDocument:
        doc = RecipeDocument(
            name=name,
            description=description,
            nodes=[],
            edges=[],
            status="draft",
            provenance={"source": "blank"},
        )
        return self.save(doc)

    def create_from_template(self, template_name: str) -> RecipeDocument:
        spec = self._templates.get(template_name)
        if spec is None:
            raise KeyError(f"unknown template: {template_name}")
        doc = RecipeDocument.from_node_kinds(
            name=f"{spec.name} draft",
            node_kinds=list(spec.node_kinds),
            description=spec.description,
            soft_points=list(spec.soft_points),
            template_name=spec.name,
        )
        doc.provenance = {
            "source": "template",
            "template_id": spec.id,
            "template_name": spec.name,
        }
        return self.save(doc)

    def delete(self, doc_id: str) -> bool:
        if self._store is not None:
            existing = self._store.get_item(COLLECTION, doc_id)
            if existing is None:
                return False
            self._store.delete_item(COLLECTION, doc_id)
            return True
        return self._memory.pop(doc_id, None) is not None

    def _all(self) -> dict[str, dict[str, Any]]:
        if self._store is not None:
            return self._store.load(COLLECTION)
        return dict(self._memory)
