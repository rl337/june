# SVG Skin Pack (June consumer note)

**Normative SoT is Unchartable**, not this document.

- Spec: [Unchartable `docs/requirements/svg-skin-pack.md`](https://github.com/rl337/unchartable/blob/master/docs/requirements/svg-skin-pack.md)
  (SKIN-01…SKIN-11)
- Issue / delivery: [unchartable#12](https://github.com/rl337/unchartable/issues/12),
  [PR #13](https://github.com/rl337/unchartable/pull/13)
- June pin: Unchartable `d082e81fa2fd755748da880b11d6d2398ca08892` (PR #13)
  via `june[authoring]` / `june[skins]` (`UNCHARTABLE_PIN`)

## June role

| Concern | Owner |
|---------|--------|
| Pack schema, validate, bake helpers, Loader Python / Loader JS | **Unchartable** |
| Host layout, multi-locus frontier, graph/world interaction | **June** |
| Vendored pack copies under `static/skins/` + loader under `static/svg-skin-pack/` | June (synced from pin) |

June MUST NOT publish a conflicting pack schema. Interim
`renderer: "june-static"` manifests and `june.console.skins` bakers are
retired. Refresh vendored assets with:

```bash
pip install -e '.[skins]'   # Python >= 3.11
python -m june.console.skins
```

Console hosts load packs only through Unchartable Loader JS
(`static/svg-skin-pack/loader.js`). Non-conformant packs are refused
(fail-fast; SKIN-06/07).

## Packs used by the console

| Pack id | Profile | Path |
|---------|---------|------|
| `bubble-trouble` | `june-bubble-trouble` | `/static/skins/bubble-trouble/` |
| `flowchart-basic` | `chrome-basic` (+ flowchart family) | `/static/skins/flowchart-basic/` |

Full Bubble Trouble chamber art remains an Unchartable follow-on; June
consumes the shipped geometric glyph stubs + `states.frontier` paints until
that port lands (stable symbol/state keys).

See also [`bubble-trouble-graph-viz.md`](./bubble-trouble-graph-viz.md) and
[`recipe-authoring-studio.md`](./recipe-authoring-studio.md).
