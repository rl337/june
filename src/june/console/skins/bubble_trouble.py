"""Bubble Trouble skin tokens — Unchartable ``WidgetSkin`` / ``NodeShape`` analogue.

June bakes these into static SVG under ``static/skins/bubble-trouble/``. A future
Unchartable BT scheme can overwrite the same manifest + piece contract without
changing the browser compositor.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Mapping

GLYPHS = ("chamber", "door", "dive", "bead", "plaque", "badge")
FRONTIERS = ("idle", "recent", "occupied", "running", "failed")
FLOW_SHAPES = ("process", "decision", "terminator", "input", "subroutine")


@dataclass(frozen=True)
class NineSliceSpec:
    """Corner/edge/center tiling for variable-length hard glyphs (doors)."""

    corner: int = 8
    edge: int = 16
    tile_id: str = "door_ridge"


@dataclass(frozen=True)
class GlyphSpec:
    soft: bool
    rx_ratio: float
    rx_min: float
    rx_max: float
    nine_slice: str | None = None


@dataclass(frozen=True)
class FrontierPaint:
    soft_fill: str
    hard_fill: str
    soft_opacity: float
    hard_opacity: float
    reveal_opacity: float
    stroke_soft: str
    stroke_hard: str


@dataclass(frozen=True)
class BubbleTroubleSkin:
    """Presentation policy for Bubble Trouble execution glyphs.

    Mirrors Unchartable ``WidgetSkin``: frozen colour tokens + geometry hooks.
    ``chart_skin`` equivalent is ``frontier_paint`` / ``glyph``; nine-slice lives
    on hard doors the way Unchartable keeps measured ``NodeShape.geometry``.
    """

    surface: str = "#050208"
    ink: str = "#f4e8ff"
    accent: str = "#ff5eb0"
    ridge: str = "#a02040"
    membrane: str = "#4a1848"
    tile_face: str = "#4a3a8a"
    tile_edge: str = "#7a68c8"
    tile_void: str = "#1a1230"
    selected: str = "#5eeaff"
    failed: str = "#ff3b2f"
    live_edge: str = "#ff5eb0"
    idle_edge: str = "#6a4cb8"
    canonical_w: int = 100
    canonical_h: int = 60
    door_slice: NineSliceSpec = field(default_factory=NineSliceSpec)
    glyphs: Mapping[str, GlyphSpec] = field(
        default_factory=lambda: {
            "chamber": GlyphSpec(True, 0.28, 14, 26),
            "dive": GlyphSpec(True, 0.36, 16, 28),
            "bead": GlyphSpec(True, 0.42, 12, 18),
            "plaque": GlyphSpec(True, 0.0, 10, 10),
            "badge": GlyphSpec(True, 0.28, 14, 26),
            "door": GlyphSpec(False, 0.0, 4, 4, nine_slice="door"),
        }
    )
    frontiers: Mapping[str, FrontierPaint] = field(
        default_factory=lambda: {
            "failed": FrontierPaint(
                "#7a1020", "#7a1020", 0.88, 0.88, 0.45, "#ff3b2f", "#ff3b2f"
            ),
            "running": FrontierPaint(
                "#e85a4f", "#ff5eb0", 0.85, 0.85, 0.28, "#ffffff", "#ffffff"
            ),
            "occupied": FrontierPaint(
                "#8a2858", "#6a3a90", 0.7, 0.7, 0.22, "#ff8ec8", "#ff8ec8"
            ),
            "recent": FrontierPaint(
                "#5a2048", "#4a3a7a", 0.75, 0.75, 0.24, "#ff5eb0", "#2ad49a"
            ),
            "idle": FrontierPaint(
                "#4a1848", "#3a2a6e", 0.9, 0.9, 0.26, "#ff5eb0", "#2ad49a"
            ),
        }
    )

    def glyph(self, name: str) -> GlyphSpec:
        try:
            return self.glyphs[name]
        except KeyError as exc:
            raise ValueError(f"unknown glyph: {name}") from exc

    def frontier_paint(self, frontier: str) -> FrontierPaint:
        key = frontier if frontier in self.frontiers else "idle"
        return self.frontiers[key]

    def radius_for(self, glyph: str, height: float) -> float:
        spec = self.glyph(glyph)
        if spec.rx_min == spec.rx_max and spec.rx_ratio == 0.0:
            return spec.rx_min
        return min(spec.rx_max, max(spec.rx_min, height * spec.rx_ratio))

    def nine_slice(self, name: str) -> NineSliceSpec | None:
        if name == "door":
            return self.door_slice
        return None

    def to_manifest(self) -> dict:
        return {
            "id": "bubble-trouble",
            "version": 1,
            "renderer": "june-static",
            "replaceable_by": "unchartable",
            "canonical": {"w": self.canonical_w, "h": self.canonical_h},
            "tokens": {
                "surface": self.surface,
                "ink": self.ink,
                "accent": self.accent,
                "ridge": self.ridge,
                "membrane": self.membrane,
                "selected": self.selected,
                "failed": self.failed,
                "live_edge": self.live_edge,
                "idle_edge": self.idle_edge,
            },
            "glyphs": {
                name: {
                    "soft": g.soft,
                    "rx_ratio": g.rx_ratio,
                    "rx_min": g.rx_min,
                    "rx_max": g.rx_max,
                    "nine_slice": g.nine_slice,
                }
                for name, g in self.glyphs.items()
            },
            "frontiers": {
                name: {
                    "soft_fill": p.soft_fill,
                    "hard_fill": p.hard_fill,
                    "soft_opacity": p.soft_opacity,
                    "hard_opacity": p.hard_opacity,
                    "reveal_opacity": p.reveal_opacity,
                    "stroke_soft": p.stroke_soft,
                    "stroke_hard": p.stroke_hard,
                }
                for name, p in self.frontiers.items()
            },
            "tiles": {
                "door_ridge": {
                    "href": "tiles/door-ridge.svg",
                    "pattern_id": "metroidTile",
                    "w": 16,
                    "h": 16,
                }
            },
            "nine_slices": {
                "door": {
                    "corner": self.door_slice.corner,
                    "edge": self.door_slice.edge,
                    "tile_id": self.door_slice.tile_id,
                    "defs_href": "skin-defs.svg",
                    "symbol_prefix": "door",
                }
            },
            "defs_href": "skin-defs.svg",
            "flowchart": {shape: f"flowchart/{shape}.svg" for shape in FLOW_SHAPES},
            "flowchart_defs_href": "flowchart-defs.svg",
        }
