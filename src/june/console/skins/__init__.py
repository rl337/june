"""Console skin packs — static assets replaceable by Unchartable schemes.

``BubbleTroubleSkin`` mirrors Unchartable's ``WidgetSkin`` / ``NodeShape``
pattern: tokens + geometry hooks. Bake to SVG under ``static/skins/`` so the
browser composites instead of drawing glyphs. A future Unchartable BT scheme
can overwrite the same asset contract (manifest + 9-slice pieces).
"""

from june.console.skins.bake import bake_bubble_trouble_skin
from june.console.skins.bubble_trouble import (
    FLOW_SHAPES,
    FRONTIERS,
    GLYPHS,
    BubbleTroubleSkin,
    NineSliceSpec,
)
from june.console.skins.tiling import plan_nine_slice, nine_slice_svg_fragment

__all__ = [
    "FLOW_SHAPES",
    "FRONTIERS",
    "GLYPHS",
    "BubbleTroubleSkin",
    "NineSliceSpec",
    "bake_bubble_trouble_skin",
    "plan_nine_slice",
    "nine_slice_svg_fragment",
]
