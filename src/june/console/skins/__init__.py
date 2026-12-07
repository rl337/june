"""Console skin packs — Unchartable SVG Skin Pack v1 consumers.

Normative schema, validation, and loaders are owned by Unchartable
(``docs/requirements/svg-skin-pack.md``, SKIN-*). June vendors conformant
packs under ``static/skins/`` and the JS loader under ``static/svg-skin-pack/``,
refreshed via ``python -m june.console.skins``.
"""

from june.console.skins.sync import (
    UNCHARTABLE_PIN,
    loader_root,
    skins_root,
    sync_skin_packs,
)

__all__ = [
    "UNCHARTABLE_PIN",
    "loader_root",
    "skins_root",
    "sync_skin_packs",
]
