# Unchartable skin consumption

June requires `unchartable>=0.4.0,<0.5` and Python 3.11 or newer.
The authoritative pack schema, validators, artwork, fonts, state styling and
browser compositor belong to [Unchartable](https://github.com/rl337/unchartable/tree/v0.4.0).
June does not maintain a parallel skin-pack contract or baker.

## Integration

`create_app()` uses Unchartable's public `export_skin_library()` API to export
this installed distribution into an application-owned temporary directory.
It serves that library at `/unchartable/` and removes it on application shutdown.
The modules, fonts and skins therefore always come from the same dependency
version; no CDN, development checkout or committed generated artwork is needed.

`static/skin.js` binds June roles and execution states to `glyph` symbols, and
creator shapes to `flowchart` symbols. It uses Unchartable `loadPack()`,
`loadPortableFonts()`, `resolveStyles()` and `createInstance()`. The default is
the bundled `bubble-trouble` pack. CSS consumes its palette and font tokens.
`static/ui-skin.js` binds the same pack's chrome to HTML panels and buttons.
Native HTML retains events, labels, focus, disabled controls and accessibility.

June owns graph layout, semantic role/state selection, selection outlines,
labels and hit targets. Intrinsic minimum sizes remain Unchartable's contract:
June fits library-rendered results into its existing graph layout boxes using
SVG viewports. Shape construction, resize modes and state artwork stay upstream.
Library instances are disposed before an SVG is rebuilt. Removed HTML controls
release their instances and resize observers.

## Acceptance

- The installed wheel supplies the runtime, artwork and portable fonts over HTTP.
- Both live graphs and creator previews use library symbol instances.
- Repeated graph rebuilds and creator resizing preserve resolvable SVG references.
- Multiple SVG roots and different execution states remain independent.
- Selection does not overwrite running/failed execution state.
- June ships no local baker, validator, nine-slice implementation or skin assets.

Covered by `tests/console/test_unchartable_skins.py` and
`tests/ui/test_unchartable_skin_ui.py`, alongside existing console interaction tests.
