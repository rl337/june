"""Bake Bubble Trouble (and flowchart) skins to static SVG assets.

Asset contract (Unchartable-replaceable):
  static/skins/bubble-trouble/
    manifest.json
    skin-defs.svg          # gradients, patterns, filters, nine-slice symbols
    tiles/door-ridge.svg   # standalone ridge tile (documentation / external use)
    flowchart-defs.svg     # process/decision/... symbols
    flowchart/*.svg        # per-shape previews
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from june.console.skins.bubble_trouble import (
    FLOW_SHAPES,
    BubbleTroubleSkin,
)


def default_skin_root() -> Path:
    return Path(__file__).resolve().parent.parent / "static" / "skins" / "bubble-trouble"


def bake_bubble_trouble_skin(
    out_dir: Path | None = None,
    *,
    skin: BubbleTroubleSkin | None = None,
) -> Path:
    skin = skin or BubbleTroubleSkin()
    root = out_dir or default_skin_root()
    root.mkdir(parents=True, exist_ok=True)
    (root / "tiles").mkdir(exist_ok=True)
    (root / "flowchart").mkdir(exist_ok=True)

    manifest = skin.to_manifest()
    (root / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    (root / "skin-defs.svg").write_text(_skin_defs_svg(skin), encoding="utf-8")
    (root / "tiles" / "door-ridge.svg").write_text(
        _door_ridge_tile_svg(skin), encoding="utf-8"
    )
    (root / "flowchart-defs.svg").write_text(
        _flowchart_defs_svg(skin), encoding="utf-8"
    )
    for shape in FLOW_SHAPES:
        (root / "flowchart" / f"{shape}.svg").write_text(
            _flowchart_preview_svg(skin, shape), encoding="utf-8"
        )
    return root


def _skin_defs_svg(skin: BubbleTroubleSkin) -> str:
    c = skin.door_slice.corner
    e = skin.door_slice.edge
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink"
     width="0" height="0" aria-hidden="true">
  <defs id="bubble-trouble-defs">
    <!-- Filters / markers kept here so graph.js stops owning glyph paint. -->
    <filter id="glow" x="-40%" y="-40%" width="180%" height="180%">
      <feGaussianBlur stdDeviation="3.5" result="b"/>
      <feColorMatrix in="b" type="matrix"
        values="0 0 0 0 1  0 0 0 0 0.35  0 0 0 0 0.55  0 0 0 0.8 0" result="g"/>
      <feMerge><feMergeNode in="g"/><feMergeNode in="SourceGraphic"/></feMerge>
    </filter>
    <filter id="glowOccupied" x="-40%" y="-40%" width="180%" height="180%">
      <feGaussianBlur stdDeviation="2.2" result="b"/>
      <feColorMatrix in="b" type="matrix"
        values="0 0 0 0 1  0 0 0 0 0.45  0 0 0 0 0.7  0 0 0 0.45 0" result="g"/>
      <feMerge><feMergeNode in="g"/><feMergeNode in="SourceGraphic"/></feMerge>
    </filter>
    <marker id="edgeArrow" viewBox="0 0 10 10" refX="9" refY="5"
            markerWidth="6" markerHeight="6" orient="auto-start-reverse">
      <path d="M 0 0 L 10 5 L 0 10 z" fill="{skin.idle_edge}"/>
    </marker>
    <marker id="edgeArrowLive" viewBox="0 0 10 10" refX="9" refY="5"
            markerWidth="7" markerHeight="7" orient="auto-start-reverse">
      <path d="M 0 0 L 10 5 L 0 10 z" fill="{skin.live_edge}"/>
    </marker>

    <radialGradient id="bubbleSheen" cx="0.28" cy="0.24" r="0.78"
                    gradientUnits="objectBoundingBox">
      <stop offset="0%" stop-color="#ffffff" stop-opacity="0.72"/>
      <stop offset="20%" stop-color="#ffb0d8" stop-opacity="0.28"/>
      <stop offset="55%" stop-color="{skin.membrane}" stop-opacity="0.06"/>
      <stop offset="100%" stop-color="#050208" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="bubbleSheenRun" cx="0.3" cy="0.28" r="0.72"
                    gradientUnits="objectBoundingBox">
      <stop offset="0%" stop-color="#ffffff" stop-opacity="0.8"/>
      <stop offset="22%" stop-color="#ffc4b8" stop-opacity="0.35"/>
      <stop offset="55%" stop-color="#e85a4f" stop-opacity="0.12"/>
      <stop offset="100%" stop-color="#2a0810" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="bubbleHot" cx="0.5" cy="0.5" r="0.5"
                    gradientUnits="objectBoundingBox">
      <stop offset="0%" stop-color="#ffffff" stop-opacity="0.92"/>
      <stop offset="40%" stop-color="#ffe8f4" stop-opacity="0.4"/>
      <stop offset="100%" stop-color="#ffffff" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="bubbleRim" x1="0" y1="0" x2="0" y2="1"
                    gradientUnits="objectBoundingBox">
      <stop offset="0%" stop-color="#ffffff" stop-opacity="0"/>
      <stop offset="70%" stop-color="#ffffff" stop-opacity="0"/>
      <stop offset="100%" stop-color="{skin.accent}" stop-opacity="0.22"/>
    </linearGradient>

    <pattern id="metroidTile" width="16" height="16" patternUnits="userSpaceOnUse">
      {_ridge_cell(skin)}
    </pattern>

    <!-- Soft overlay symbols: stretch with objectBoundingBox paints. -->
    <symbol id="soft-sheen" viewBox="0 0 100 60" preserveAspectRatio="none">
      <rect width="100" height="60" rx="18" ry="18" fill="url(#bubbleSheen)"/>
    </symbol>
    <symbol id="soft-sheen-run" viewBox="0 0 100 60" preserveAspectRatio="none">
      <rect width="100" height="60" rx="18" ry="18" fill="url(#bubbleSheenRun)"/>
    </symbol>
    <symbol id="soft-rim" viewBox="0 0 100 60" preserveAspectRatio="none">
      <rect width="100" height="60" rx="18" ry="18" fill="url(#bubbleRim)"/>
    </symbol>
    <symbol id="soft-glints" viewBox="0 0 100 60" preserveAspectRatio="none">
      <path d="M 20 28 A 18 12 0 0 1 42 14" fill="none" stroke="#ffffff"
            stroke-width="2.2" stroke-linecap="round" stroke-opacity="0.75"/>
      <ellipse cx="24" cy="14" rx="12" ry="7" fill="url(#bubbleHot)"/>
      <ellipse cx="36" cy="20" rx="4" ry="2.4" fill="#ffffff" fill-opacity="0.42"/>
    </symbol>
    <symbol id="hard-tile-fill" viewBox="0 0 100 60" preserveAspectRatio="none">
      <rect width="100" height="60" rx="4" ry="4" fill="url(#metroidTile)"/>
    </symbol>

    <!-- Nine-slice door pieces (canonical corner={c}, edge={e}). -->
    {_door_slice_symbols(skin, c, e)}
  </defs>
</svg>
"""


def _ridge_cell(skin: BubbleTroubleSkin) -> str:
    return f"""<rect width="16" height="16" fill="{skin.tile_void}"/>
      <rect x="0.5" y="0.5" width="15" height="15" fill="{skin.tile_face}"
            stroke="{skin.tile_edge}" stroke-width="1"/>
      <line x1="1.5" y1="4" x2="14.5" y2="4" stroke="{skin.ridge}"
            stroke-opacity="0.45" stroke-width="0.9"/>
      <line x1="1.5" y1="8" x2="14.5" y2="8" stroke="{skin.ridge}"
            stroke-opacity="0.45" stroke-width="0.9"/>
      <line x1="1.5" y1="12" x2="14.5" y2="12" stroke="{skin.ridge}"
            stroke-opacity="0.45" stroke-width="0.9"/>
      <circle cx="8" cy="8" r="3.2" fill="#2a1030" stroke="#c04090"
              stroke-opacity="0.4" stroke-width="0.8"/>
      <ellipse cx="6.8" cy="6.6" rx="1.1" ry="0.75" fill="#ffffff" opacity="0.22"/>"""


def _door_ridge_tile_svg(skin: BubbleTroubleSkin) -> str:
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 16 16">
  {_ridge_cell(skin)}
</svg>
"""


def _door_slice_symbols(skin: BubbleTroubleSkin, c: int, e: int) -> str:
    """Corner pieces keep fixed ridge art; edge/center expose the tile pattern."""
    face = skin.tile_face
    edge = skin.tile_edge
    void = skin.tile_void
    ridge = skin.ridge

    def corner(tag: str, flip_x: bool, flip_y: bool) -> str:
        # Local art in 0..c; transform mirrors for NE/SW/SE.
        sx = -1 if flip_x else 1
        sy = -1 if flip_y else 1
        tx = c if flip_x else 0
        ty = c if flip_y else 0
        return f"""<symbol id="door-{tag}" viewBox="0 0 {c} {c}" preserveAspectRatio="none">
      <g transform="translate({tx} {ty}) scale({sx} {sy})">
        <rect width="{c}" height="{c}" fill="{void}"/>
        <rect x="0.5" y="0.5" width="{c - 1}" height="{c - 1}" fill="{face}"
              stroke="{edge}" stroke-width="0.8"/>
        <line x1="1" y1="{c * 0.35}" x2="{c - 1}" y2="{c * 0.35}"
              stroke="{ridge}" stroke-opacity="0.5" stroke-width="0.7"/>
        <line x1="1" y1="{c * 0.65}" x2="{c - 1}" y2="{c * 0.65}"
              stroke="{ridge}" stroke-opacity="0.5" stroke-width="0.7"/>
        <circle cx="{c * 0.45}" cy="{c * 0.5}" r="{c * 0.18}" fill="#2a1030"
                stroke="#c04090" stroke-opacity="0.35" stroke-width="0.5"/>
      </g>
    </symbol>"""

    edge_h = f"""<symbol id="door-n" viewBox="0 0 {e} {c}" preserveAspectRatio="none">
      <rect width="{e}" height="{c}" fill="{void}"/>
      <rect x="0.4" y="0.4" width="{e - 0.8}" height="{c - 0.8}" fill="{face}"
            stroke="{edge}" stroke-width="0.7"/>
      <line x1="1" y1="{c * 0.4}" x2="{e - 1}" y2="{c * 0.4}"
            stroke="{ridge}" stroke-opacity="0.5" stroke-width="0.7"/>
      <line x1="1" y1="{c * 0.7}" x2="{e - 1}" y2="{c * 0.7}"
            stroke="{ridge}" stroke-opacity="0.5" stroke-width="0.7"/>
    </symbol>
    <symbol id="door-s" viewBox="0 0 {e} {c}" preserveAspectRatio="none">
      <use href="#door-n" width="{e}" height="{c}"/>
    </symbol>"""

    edge_v = f"""<symbol id="door-w" viewBox="0 0 {c} {e}" preserveAspectRatio="none">
      <rect width="{c}" height="{e}" fill="{void}"/>
      <rect x="0.4" y="0.4" width="{c - 0.8}" height="{e - 0.8}" fill="{face}"
            stroke="{edge}" stroke-width="0.7"/>
      <line x1="1" y1="{e * 0.33}" x2="{c - 1}" y2="{e * 0.33}"
            stroke="{ridge}" stroke-opacity="0.45" stroke-width="0.7"/>
      <line x1="1" y1="{e * 0.66}" x2="{c - 1}" y2="{e * 0.66}"
            stroke="{ridge}" stroke-opacity="0.45" stroke-width="0.7"/>
    </symbol>
    <symbol id="door-e" viewBox="0 0 {c} {e}" preserveAspectRatio="none">
      <use href="#door-w" width="{c}" height="{e}"/>
    </symbol>"""

    center = f"""<symbol id="door-c" viewBox="0 0 {e} {e}" preserveAspectRatio="none">
      <rect width="{e}" height="{e}" fill="url(#metroidTile)"/>
    </symbol>"""

    return "\n".join(
        [
            corner("nw", False, False),
            corner("ne", True, False),
            corner("sw", False, True),
            corner("se", True, True),
            edge_h,
            edge_v,
            center,
        ]
    )


def _flowchart_defs_svg(skin: BubbleTroubleSkin) -> str:
    """Authoring silhouettes (Unchartable flow kinds) in Bubble Trouble palette."""
    ink = skin.ink
    fill = skin.membrane
    stroke = skin.accent
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="0" height="0" aria-hidden="true">
  <defs id="flowchart-defs">
    <symbol id="flow-process" viewBox="0 0 160 72" preserveAspectRatio="none">
      <rect x="2" y="2" width="156" height="68" rx="10" ry="10"
            fill="{fill}" fill-opacity="0.85" stroke="{stroke}" stroke-width="2"/>
      <rect x="2" y="2" width="156" height="68" rx="10" ry="10" fill="url(#bubbleSheen)"
            fill-opacity="0.55"/>
    </symbol>
    <symbol id="flow-decision" viewBox="0 0 160 100" preserveAspectRatio="none">
      <polygon points="80,4 156,50 80,96 4,50"
               fill="{fill}" fill-opacity="0.88" stroke="{stroke}" stroke-width="2"/>
    </symbol>
    <symbol id="flow-terminator" viewBox="0 0 160 64" preserveAspectRatio="none">
      <rect x="2" y="2" width="156" height="60" rx="30" ry="30"
            fill="#2a1030" fill-opacity="0.92" stroke="{skin.selected}" stroke-width="2.2"/>
    </symbol>
    <symbol id="flow-input" viewBox="0 0 160 72" preserveAspectRatio="none">
      <polygon points="24,4 156,4 136,68 4,68"
               fill="{fill}" fill-opacity="0.82" stroke="{stroke}" stroke-width="2"/>
    </symbol>
    <symbol id="flow-subroutine" viewBox="0 0 160 72" preserveAspectRatio="none">
      <rect x="2" y="2" width="156" height="68" rx="6" ry="6"
            fill="{fill}" fill-opacity="0.85" stroke="{stroke}" stroke-width="2"/>
      <line x1="18" y1="2" x2="18" y2="70" stroke="{ink}" stroke-opacity="0.35" stroke-width="1.5"/>
      <line x1="142" y1="2" x2="142" y2="70" stroke="{ink}" stroke-opacity="0.35" stroke-width="1.5"/>
    </symbol>
  </defs>
</svg>
"""


def _flowchart_preview_svg(skin: BubbleTroubleSkin, shape: str) -> str:
    sizes = {
        "process": (160, 72),
        "decision": (160, 100),
        "terminator": (160, 64),
        "input": (160, 72),
        "subroutine": (160, 72),
    }
    w, h = sizes[shape]
    labels = {
        "process": "process",
        "decision": "decision",
        "terminator": "start/end",
        "input": "soft point",
        "subroutine": "nested recipe",
    }
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink"
     width="{w}" height="{h}" viewBox="0 0 {w} {h}">
  <use href="../flowchart-defs.svg#flow-{shape}"
       xlink:href="../flowchart-defs.svg#flow-{shape}"
       width="{w}" height="{h}"/>
  <text x="{w / 2}" y="{h / 2 + 5}" text-anchor="middle"
        fill="{skin.ink}" font-family="IBM Plex Sans, sans-serif" font-size="13">
    {labels[shape]}
  </text>
</svg>
"""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Bake Bubble Trouble skin assets")
    parser.add_argument(
        "-o",
        "--out",
        type=Path,
        default=None,
        help="Output directory (default: june.console/static/skins/bubble-trouble)",
    )
    args = parser.parse_args(argv)
    root = bake_bubble_trouble_skin(args.out)
    print(f"baked Bubble Trouble skin → {root}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
