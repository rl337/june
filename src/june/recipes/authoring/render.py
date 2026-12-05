"""Render recipe flowcharts through Unchartable."""

from __future__ import annotations

from june.recipes.authoring.diagram import RecipeDiagramService
from june.recipes.authoring.document import RecipeDocument


class RecipeRenderService:
    """SVG (and optional PNG) rendering for authoring documents."""

    def __init__(self, diagrams: RecipeDiagramService | None = None) -> None:
        self.diagrams = diagrams or RecipeDiagramService()

    def render_svg(self, document: RecipeDocument) -> bytes:
        try:
            from unchartable import render
        except ImportError as exc:  # pragma: no cover
            raise RuntimeError(
                "unchartable is required for recipe SVG render "
                "(pip install 'june[authoring]' on Python ≥ 3.11)"
            ) from exc
        model = self.diagrams.to_typed_diagram(document)
        rendered = render(model)
        data = getattr(rendered, "data", None)
        if not isinstance(data, (bytes, bytearray)):
            raise RuntimeError("unchartable render() did not return image bytes")
        return bytes(data)
