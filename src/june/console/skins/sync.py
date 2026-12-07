"""Sync Unchartable SVG Skin Pack v1 artifacts into June console static/.

Normative pack+loader SoT lives in Unchartable (SKIN-01). June vendors
validated packs and the JS loader for StaticFiles serving; this module
refreshes those copies from an installed Unchartable pin and re-validates.
"""

from __future__ import annotations

import argparse
import shutil
import urllib.request
from pathlib import Path

UNCHARTABLE_PIN = "d082e81fa2fd755748da880b11d6d2398ca08892"
UNCHARTABLE_RAW = f"https://raw.githubusercontent.com/rl337/unchartable/{UNCHARTABLE_PIN}"
PACK_IDS = ("bubble-trouble", "flowchart-basic")
LOADER_FILES = ("loader.js", "README.md")


def static_root() -> Path:
    return Path(__file__).resolve().parent.parent / "static"


def skins_root() -> Path:
    return static_root() / "skins"


def loader_root() -> Path:
    return static_root() / "svg-skin-pack"


def sync_skin_packs(*, validate: bool = True) -> dict[str, Path]:
    """Copy packaged Unchartable packs + JS loader into ``console/static``.

    Requires ``unchartable`` installed at a revision that includes SVG Skin
    Pack v1 (June pins ``UNCHARTABLE_PIN`` / PR #13). Packs come from the
    installed package; the JS loader is taken from an editable checkout when
    present, otherwise fetched from GitHub raw at ``UNCHARTABLE_PIN`` (wheels
    do not currently install ``js/``).
    """
    try:
        from unchartable.skin_pack import validate_skin_pack
        from unchartable.skin_pack.builtin import packaged_skin_pack_root
    except ImportError as exc:  # pragma: no cover - env dependent
        raise RuntimeError(
            "unchartable is required to sync skin packs "
            "(pip install -e '.[skins]' on Python >= 3.11; "
            f"pin {UNCHARTABLE_PIN})"
        ) from exc

    written: dict[str, Path] = {}
    out_skins = skins_root()
    out_skins.mkdir(parents=True, exist_ok=True)
    for pack_id in PACK_IDS:
        src = packaged_skin_pack_root(pack_id)
        dest = out_skins / pack_id
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(src, dest)
        if validate:
            validate_skin_pack(dest)
        written[pack_id] = dest

    dest_loader = loader_root()
    dest_loader.mkdir(parents=True, exist_ok=True)
    local_loader = _resolve_js_loader_dir()
    for name in LOADER_FILES:
        dest_file = dest_loader / name
        if local_loader is not None and (local_loader / name).is_file():
            shutil.copy2(local_loader / name, dest_file)
        else:
            _fetch_loader_file(name, dest_file)
        written[f"loader:{name}"] = dest_file
    return written


def _resolve_js_loader_dir() -> Path | None:
    """Locate ``js/svg-skin-pack`` next to an editable Unchartable checkout."""
    import unchartable

    pkg = Path(unchartable.__file__).resolve().parent
    candidates = [
        pkg.parents[2] / "js" / "svg-skin-pack",  # editable / src layout
        pkg.parents[1] / "js" / "svg-skin-pack",
        pkg / "data" / "js" / "svg-skin-pack",
    ]
    for path in candidates:
        if (path / "loader.js").is_file():
            return path
    return None


def _fetch_loader_file(name: str, dest: Path) -> None:
    url = f"{UNCHARTABLE_RAW}/js/svg-skin-pack/{name}"
    try:
        with urllib.request.urlopen(url, timeout=30) as resp:  # noqa: S310
            dest.write_bytes(resp.read())
    except OSError as exc:  # pragma: no cover - network dependent
        raise RuntimeError(
            f"Could not fetch Unchartable JS loader {name} from {url}"
        ) from exc


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Sync Unchartable SVG Skin Pack v1 assets into June console static/"
    )
    parser.add_argument(
        "--no-validate",
        action="store_true",
        help="Skip validate_skin_pack after copy (not recommended)",
    )
    args = parser.parse_args(argv)
    written = sync_skin_packs(validate=not args.no_validate)
    for key, path in written.items():
        print(f"synced {key} → {path}")
    print(f"unchartable pin expected: {UNCHARTABLE_PIN}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
