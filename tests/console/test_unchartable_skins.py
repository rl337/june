"""June serves the installed library rather than shipping a second skin engine."""
from importlib.metadata import version
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient
from unchartable.skin_pack import SkinRegistry, browser_loader_root

from june.console.hub import ConsoleHub
from june.console.server import create_app


def test_installed_library_assets_and_cleanup() -> None:
    app = create_app(ConsoleHub())
    exported = Path(app.state.skin_library.name) / "library"
    with TestClient(app) as client:
        manifest = client.get("/unchartable/skins/bubble-trouble/manifest.json")
        assert manifest.status_code == 200
        data = manifest.json()
        assert data["baker"] == "unchartable"
        assert data["version"] == SkinRegistry().load("bubble-trouble").manifest.version
        for family in ("glyph", "flowchart", "chrome"):
            assert family in data["families"]
        loader = client.get("/unchartable/js/loader.js")
        assert loader.status_code == 200
        assert "javascript" in loader.headers["content-type"]
        assert loader.content == (browser_loader_root() / "loader.js").read_bytes()
        for module in ("styles.js", "materials.js", "registry.js", "fonts.js", "windows.js"):
            assert client.get(f"/unchartable/js/{module}").status_code == 200
        assert "svg" in client.get(
            "/unchartable/skins/bubble-trouble/skin-defs.svg"
        ).headers["content-type"]
        assert client.get("/unchartable/fonts/Inter-Regular.ttf").content[:4] in (
            b"\x00\x01\x00\x00", b"OTTO"
        )
        assert client.get("/unchartable/skins/skins.json").status_code == 200
        assert client.get("/static/skins/bubble-trouble/manifest.json").status_code == 404
        assert client.get("/creator").status_code == 200
    assert not exported.exists()
    with TestClient(app) as client:
        assert client.get("/unchartable/js/loader.js").status_code == 200
    assert not exported.exists()
    assert tuple(map(int, version("unchartable").split(".")[:2])) >= (0, 4)
