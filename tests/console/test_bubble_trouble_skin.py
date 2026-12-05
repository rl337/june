"""Bubble Trouble static skin bake + nine-slice tiling."""

from __future__ import annotations

import json
from pathlib import Path

from june.console.skins import (
    BubbleTroubleSkin,
    bake_bubble_trouble_skin,
    plan_nine_slice,
)


def test_bake_writes_manifest_and_defs(tmp_path: Path) -> None:
    root = bake_bubble_trouble_skin(tmp_path / "bubble-trouble")
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["id"] == "bubble-trouble"
    assert manifest["replaceable_by"] == "unchartable"
    assert manifest["glyphs"]["door"]["nine_slice"] == "door"
    assert (root / "skin-defs.svg").is_file()
    assert (root / "tiles" / "door-ridge.svg").is_file()
    assert (root / "flowchart-defs.svg").is_file()
    for shape in ("process", "decision", "terminator", "input", "subroutine"):
        assert (root / "flowchart" / f"{shape}.svg").is_file()
    defs = (root / "skin-defs.svg").read_text(encoding="utf-8")
    assert 'id="metroidTile"' in defs
    assert 'id="door-nw"' in defs
    assert 'id="soft-sheen"' in defs


def test_nine_slice_tiles_longer_doors() -> None:
    skin = BubbleTroubleSkin()
    short = plan_nine_slice(48, 40, skin.door_slice)
    long = plan_nine_slice(200, 40, skin.door_slice)
    assert any(p.symbol == "nw" for p in short)
    # Longer width → more center/edge tiles, not a single stretch.
    assert len(long) > len(short)
    centers = [p for p in long if p.symbol == "c"]
    assert len(centers) >= 2
    assert abs(sum(p.w for p in centers if abs(p.y - skin.door_slice.corner) < 0.01) - (200 - 2 * skin.door_slice.corner)) < 1.0


def test_packaged_skin_matches_bake() -> None:
    packaged = (
        Path(__file__).resolve().parents[2]
        / "src"
        / "june"
        / "console"
        / "static"
        / "skins"
        / "bubble-trouble"
        / "manifest.json"
    )
    assert packaged.is_file(), "run: python -m june.console.skins.bake"
    data = json.loads(packaged.read_text(encoding="utf-8"))
    assert data["renderer"] == "june-static"
    assert "door" in data["nine_slices"]
