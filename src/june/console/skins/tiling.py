"""Nine-slice / edge-tile composition for variable-length Bubble Trouble skins.

Hard glyphs (doors) must not stretch ridge tiles. Soft membranes stretch via
``objectBoundingBox`` fills and do not need nine-slice.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from june.console.skins.bubble_trouble import NineSliceSpec


@dataclass(frozen=True)
class PlacedPiece:
    """One tile/corner placement in local node coordinates."""

    symbol: str
    x: float
    y: float
    w: float
    h: float
    rotate: float = 0.0


def plan_nine_slice(width: float, height: float, slice: NineSliceSpec) -> list[PlacedPiece]:
    """Lay out NW/N/NE/W/C/E/SW/S/SE pieces for ``width`` × ``height``.

    Edge and center pieces are repeated at ``slice.edge`` pitch so ridge motifs
    tile instead of stretch. Corners stay fixed at ``slice.corner``.
    """
    if width <= 0 or height <= 0:
        return []
    c = float(slice.corner)
    e = float(slice.edge)
    if width < 2 * c or height < 2 * c:
        # Degenerate: single stretched center symbol.
        return [PlacedPiece("c", 0, 0, width, height)]

    inner_w = width - 2 * c
    inner_h = height - 2 * c
    pieces: list[PlacedPiece] = [
        PlacedPiece("nw", 0, 0, c, c),
        PlacedPiece("ne", width - c, 0, c, c),
        PlacedPiece("sw", 0, height - c, c, c),
        PlacedPiece("se", width - c, height - c, c, c),
    ]

    # Top / bottom edges — tile horizontally.
    n_cols = max(1, math.ceil(inner_w / e))
    col_w = inner_w / n_cols
    for i in range(n_cols):
        x = c + i * col_w
        pieces.append(PlacedPiece("n", x, 0, col_w, c))
        pieces.append(PlacedPiece("s", x, height - c, col_w, c))

    # Left / right edges — tile vertically.
    n_rows = max(1, math.ceil(inner_h / e))
    row_h = inner_h / n_rows
    for j in range(n_rows):
        y = c + j * row_h
        pieces.append(PlacedPiece("w", 0, y, c, row_h))
        pieces.append(PlacedPiece("e", width - c, y, c, row_h))

    # Center — tile both axes.
    for j in range(n_rows):
        for i in range(n_cols):
            pieces.append(
                PlacedPiece(
                    "c",
                    c + i * col_w,
                    c + j * row_h,
                    col_w,
                    row_h,
                )
            )
    return pieces


def nine_slice_svg_fragment(
    width: float,
    height: float,
    slice: NineSliceSpec,
    *,
    symbol_prefix: str = "door",
    defs_href: str = "skin-defs.svg",
    opacity: float = 1.0,
    class_name: str = "bt-nine-slice",
) -> str:
    """Emit an SVG ``<g>`` that composites nine-slice pieces via ``<use>``."""
    parts = [
        f'<g class="{class_name}" opacity="{opacity}" pointer-events="none">'
    ]
    for piece in plan_nine_slice(width, height, slice):
        href = f"{defs_href}#{symbol_prefix}-{piece.symbol}"
        # Symbols are authored at unit corner/edge size; scale via width/height.
        parts.append(
            f'<use href="{href}" xlink:href="{href}" '
            f'x="{piece.x:.3f}" y="{piece.y:.3f}" '
            f'width="{piece.w:.3f}" height="{piece.h:.3f}"/>'
        )
    parts.append("</g>")
    return "".join(parts)
