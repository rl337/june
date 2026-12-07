"""Vendored Unchartable SVG Skin Pack v1 assets for Bubble Trouble."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from june.console.skins import UNCHARTABLE_PIN, loader_root, skins_root

STATIC = Path(__file__).resolve().parents[2] / "src" / "june" / "console" / "static"


def test_vendored_bubble_trouble_is_svg_skin_pack_v1() -> None:
    root = skins_root() / "bubble-trouble"
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["schema"] == "svg-skin-pack/v1"
    assert manifest["id"] == "bubble-trouble"
    assert manifest["baker"] == "unchartable"
    assert manifest["profile"] == "june-bubble-trouble"
    assert set(manifest["tokens"]) >= {
        "surface",
        "ink",
        "accent",
        "selected",
        "edge_idle",
        "edge_live",
    }
    assert set(manifest["families"]["glyph"]) == {
        "chamber",
        "door",
        "dive",
        "bead",
        "plaque",
        "badge",
    }
    assert set(manifest["states"]["frontier"]) == {
        "idle",
        "recent",
        "occupied",
        "running",
        "failed",
    }
    assert (root / "skin-defs.svg").is_file()
    defs = (root / "skin-defs.svg").read_text(encoding="utf-8")
    assert 'id="glyph-chamber"' in defs
    assert "<script" not in defs.lower()


def test_vendored_flowchart_basic_pack() -> None:
    root = skins_root() / "flowchart-basic"
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["schema"] == "svg-skin-pack/v1"
    assert manifest["id"] == "flowchart-basic"
    assert set(manifest["families"]["flowchart"]) == {
        "process",
        "decision",
        "terminator",
        "input",
        "subroutine",
    }
    assert (root / "skin-defs.svg").is_file()


def test_vendored_js_loader_present() -> None:
    loader = loader_root() / "loader.js"
    assert loader.is_file()
    text = loader.read_text(encoding="utf-8")
    assert "svg-skin-pack/v1" in text
    assert "export async function loadPack" in text
    assert UNCHARTABLE_PIN


def test_interim_june_static_manifest_retired() -> None:
    """Hard break: no june-static / replaceable_by interim schema."""
    for path in STATIC.joinpath("skins").rglob("manifest.json"):
        data = json.loads(path.read_text(encoding="utf-8"))
        assert data.get("schema") == "svg-skin-pack/v1", path
        assert "renderer" not in data
        assert "replaceable_by" not in data
        assert "glyphs" not in data  # legacy June-shaped keys
        assert "frontiers" not in data


@pytest.mark.skipif(
    __import__("sys").version_info < (3, 11),
    reason="unchartable requires Python >= 3.11",
)
def test_validate_vendored_packs_with_unchartable() -> None:
    pytest.importorskip("unchartable")
    from unchartable.skin_pack import validate_skin_pack

    for pack_id in ("bubble-trouble", "flowchart-basic"):
        validate_skin_pack(skins_root() / pack_id)


@pytest.mark.skipif(
    __import__("sys").version_info < (3, 11),
    reason="unchartable requires Python >= 3.11",
)
def test_sync_skin_packs_round_trip(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("unchartable")
    from june.console.skins import sync as sync_mod

    # Point sync at a temp static tree so we do not clobber the repo copy mid-test.
    fake_static = tmp_path / "static"
    monkeypatch.setattr(sync_mod, "static_root", lambda: fake_static)
    written = sync_mod.sync_skin_packs(validate=True)
    assert (fake_static / "skins" / "bubble-trouble" / "manifest.json").is_file()
    assert (fake_static / "svg-skin-pack" / "loader.js").is_file()
    assert "bubble-trouble" in written
