/** Bubble Trouble skin compositor — loads baked assets, tiles variable lengths.
 *
 * Asset contract lives under /static/skins/bubble-trouble/ (manifest + defs).
 * A future Unchartable bake can replace those files without changing this API.
 */

const NS = "http://www.w3.org/2000/svg";
const SKIN_BASE = "/static/skins/bubble-trouble";

let _manifestPromise = null;
let _defsCache = null;

export function skinBase() {
  return SKIN_BASE;
}

export function loadSkinManifest() {
  if (!_manifestPromise) {
    _manifestPromise = fetch(`${SKIN_BASE}/manifest.json`)
      .then((r) => {
        if (!r.ok) throw new Error(`skin manifest ${r.status}`);
        return r.json();
      })
      .catch((err) => {
        _manifestPromise = null;
        throw err;
      });
  }
  return _manifestPromise;
}

async function loadDefsDocument() {
  if (_defsCache) return _defsCache;
  const manifest = await loadSkinManifest();
  const href = `${SKIN_BASE}/${manifest.defs_href || "skin-defs.svg"}`;
  const res = await fetch(href);
  if (!res.ok) throw new Error(`skin defs ${res.status}`);
  const text = await res.text();
  const parsed = new DOMParser().parseFromString(text, "image/svg+xml");
  const srcDefs = parsed.querySelector("defs");
  if (!srcDefs) throw new Error("skin-defs.svg missing <defs>");
  _defsCache = { manifest, srcDefs };
  return _defsCache;
}

/** Sync inject when defs are already cached (used every GraphViewport.render). */
export function injectSkinDefsSync(svg) {
  if (!svg || !_defsCache) return false;
  if (svg.querySelector("defs#bubble-trouble-runtime")) return true;
  const dest = document.createElementNS(NS, "defs");
  dest.setAttribute("id", "bubble-trouble-runtime");
  for (const child of [..._defsCache.srcDefs.childNodes]) {
    dest.appendChild(document.importNode(child, true));
  }
  svg.insertBefore(dest, svg.firstChild);
  return true;
}

/** Inject baked defs (gradients, patterns, filters, nine-slice symbols) into svg. */
export async function ensureSkinDefs(svg) {
  if (!svg) return loadSkinManifest();
  if (svg.querySelector("defs#bubble-trouble-runtime")) {
    return loadSkinManifest();
  }
  const { manifest } = await loadDefsDocument();
  injectSkinDefsSync(svg);
  return manifest;
}

export function glyphRadius(manifest, glyph, height) {
  const spec = (manifest.glyphs && manifest.glyphs[glyph]) || { soft: true, rx_ratio: 0.28, rx_min: 14, rx_max: 26 };
  if (spec.rx_min === spec.rx_max && (!spec.rx_ratio || spec.rx_ratio === 0)) {
    return spec.rx_min;
  }
  return Math.min(spec.rx_max, Math.max(spec.rx_min, height * spec.rx_ratio));
}

export function frontierPaint(manifest, frontier, soft) {
  const key = frontier && manifest.frontiers[frontier] ? frontier : "idle";
  const p = manifest.frontiers[key];
  return {
    fill: soft ? p.soft_fill : p.hard_fill,
    opacity: soft ? p.soft_opacity : p.hard_opacity,
    revealOpacity: p.reveal_opacity,
    strokeSoft: p.stroke_soft,
    strokeHard: p.stroke_hard,
  };
}

/**
 * Plan nine-slice placements (mirrors june.console.skins.tiling.plan_nine_slice).
 */
export function planNineSlice(width, height, slice) {
  const c = slice.corner;
  const e = slice.edge;
  if (width <= 0 || height <= 0) return [];
  if (width < 2 * c || height < 2 * c) {
    return [{ symbol: "c", x: 0, y: 0, w: width, h: height }];
  }
  const innerW = width - 2 * c;
  const innerH = height - 2 * c;
  const pieces = [
    { symbol: "nw", x: 0, y: 0, w: c, h: c },
    { symbol: "ne", x: width - c, y: 0, w: c, h: c },
    { symbol: "sw", x: 0, y: height - c, w: c, h: c },
    { symbol: "se", x: width - c, y: height - c, w: c, h: c },
  ];
  const nCols = Math.max(1, Math.ceil(innerW / e));
  const colW = innerW / nCols;
  for (let i = 0; i < nCols; i++) {
    const x = c + i * colW;
    pieces.push({ symbol: "n", x, y: 0, w: colW, h: c });
    pieces.push({ symbol: "s", x, y: height - c, w: colW, h: c });
  }
  const nRows = Math.max(1, Math.ceil(innerH / e));
  const rowH = innerH / nRows;
  for (let j = 0; j < nRows; j++) {
    const y = c + j * rowH;
    pieces.push({ symbol: "w", x: 0, y, w: c, h: rowH });
    pieces.push({ symbol: "e", x: width - c, y, w: c, h: rowH });
  }
  for (let j = 0; j < nRows; j++) {
    for (let i = 0; i < nCols; i++) {
      pieces.push({
        symbol: "c",
        x: c + i * colW,
        y: c + j * rowH,
        w: colW,
        h: rowH,
      });
    }
  }
  return pieces;
}

function el(name, attrs = {}) {
  const node = document.createElementNS(NS, name);
  for (const [k, v] of Object.entries(attrs)) {
    if (v == null) continue;
    if (k === "class") node.setAttribute("class", v);
    else node.setAttribute(k, String(v));
  }
  return node;
}

function appendUse(parent, href, attrs) {
  const use = el("use", attrs);
  use.setAttribute("href", href);
  use.setAttributeNS("http://www.w3.org/1999/xlink", "href", href);
  parent.appendChild(use);
  return use;
}

/** Paint body + overlays from baked skin (no inline glyph geometry). */
export function appendSkinnedGlyph(g, manifest, opts) {
  const {
    glyph,
    frontier,
    w,
    h,
    selected = false,
    reveal = false,
    live = false,
  } = opts;
  const spec = (manifest.glyphs && manifest.glyphs[glyph]) || { soft: true };
  const soft = !!spec.soft;
  const rx = glyphRadius(manifest, glyph, h);
  const paint = frontierPaint(manifest, frontier, soft);
  const tokens = manifest.tokens || {};

  const fillOpacity = reveal ? paint.revealOpacity : paint.opacity;
  const stroke = selected
    ? tokens.selected || "#5eeaff"
    : soft
      ? paint.strokeSoft
      : paint.strokeHard;

  const body = el("rect", {
    x: 0,
    y: 0,
    width: w,
    height: h,
    rx,
    ry: rx,
    fill: paint.fill,
    "fill-opacity": fillOpacity,
    stroke,
    "stroke-width": selected ? 3 : live ? 2.35 : 1.25,
    class: soft ? "bt-body soft" : "bt-body hard",
  });
  if (frontier === "running") body.setAttribute("filter", "url(#glow)");
  else if (frontier === "occupied") body.setAttribute("filter", "url(#glowOccupied)");
  g.appendChild(body);

  if (soft) {
    appendSoftOverlays(g, w, h, { running: frontier === "running", reveal, occupied: frontier === "occupied" });
  } else {
    appendHardOverlays(g, manifest, w, h, { reveal });
  }

  g.dataset.shape = soft ? "soft" : "hard";
  g.dataset.running = frontier === "running" ? "1" : "0";
  return { soft, rx };
}

function appendSoftOverlays(g, w, h, { running, reveal, occupied }) {
  const sheenId = running ? "#soft-sheen-run" : "#soft-sheen";
  const sheen = appendUse(g, sheenId, {
    x: 0,
    y: 0,
    width: w,
    height: h,
    class: "bubble-sheen",
    "pointer-events": "none",
  });
  sheen.setAttribute(
    "fill-opacity",
    reveal ? "0.95" : occupied ? "0.85" : "1",
  );
  // <use> opacity via attribute
  sheen.setAttribute("opacity", reveal ? "0.95" : occupied ? "0.85" : "1");

  appendUse(g, "#soft-rim", {
    x: 0,
    y: 0,
    width: w,
    height: h,
    class: "bubble-rim",
    "pointer-events": "none",
  });
  const glints = appendUse(g, "#soft-glints", {
    x: 0,
    y: 0,
    width: w,
    height: h,
    class: "bubble-glints",
    "pointer-events": "none",
  });
  glints.setAttribute("opacity", running ? "0.95" : "0.85");
}

function appendHardOverlays(g, manifest, w, h, { reveal }) {
  const sliceName =
    (manifest.glyphs && manifest.glyphs.door && manifest.glyphs.door.nine_slice) || "door";
  const slice = manifest.nine_slices && manifest.nine_slices[sliceName];
  if (slice) {
    const wrap = el("g", {
      class: "bt-nine-slice",
      "pointer-events": "none",
      opacity: reveal ? "0.55" : "0.85",
    });
    const prefix = slice.symbol_prefix || "door";
    for (const piece of planNineSlice(w, h, slice)) {
      appendUse(wrap, `#${prefix}-${piece.symbol}`, {
        x: piece.x,
        y: piece.y,
        width: piece.w,
        height: piece.h,
      });
    }
    g.appendChild(wrap);
    return;
  }
  // Fallback: stretchable pattern fill symbol.
  appendUse(g, "#hard-tile-fill", {
    x: 0,
    y: 0,
    width: w,
    height: h,
    class: "tile-texture",
    "pointer-events": "none",
    opacity: reveal ? "0.28" : "0.4",
  });
}

let _flowDefsCache = null;

async function loadFlowDefsDocument() {
  if (_flowDefsCache) return _flowDefsCache;
  const manifest = await loadSkinManifest();
  const href = `${SKIN_BASE}/${manifest.flowchart_defs_href || "flowchart-defs.svg"}`;
  const res = await fetch(href);
  if (!res.ok) throw new Error(`flowchart defs ${res.status}`);
  const text = await res.text();
  const parsed = new DOMParser().parseFromString(text, "image/svg+xml");
  const srcDefs = parsed.querySelector("defs");
  if (!srcDefs) throw new Error("flowchart-defs.svg missing <defs>");
  _flowDefsCache = { manifest, srcDefs };
  return _flowDefsCache;
}

export function injectFlowchartDefsSync(svg) {
  if (!svg || !_flowDefsCache) return false;
  if (svg.querySelector("defs#flowchart-runtime")) return true;
  const dest = document.createElementNS(NS, "defs");
  dest.setAttribute("id", "flowchart-runtime");
  for (const child of [..._flowDefsCache.srcDefs.childNodes]) {
    dest.appendChild(document.importNode(child, true));
  }
  svg.insertBefore(dest, svg.firstChild);
  return true;
}

/** Inject flowchart symbols (agent creator). */
export async function ensureFlowchartDefs(svg) {
  await loadFlowDefsDocument();
  // Flowchart soft fills reference bubbleSheen — pull BT defs too.
  await ensureSkinDefs(svg);
  injectFlowchartDefsSync(svg);
  return loadSkinManifest();
}

export function appendFlowShape(parent, shape, x, y, w, h, label) {
  const g = el("g", {
    class: `flow-node kind-${shape}`,
    transform: `translate(${x} ${y})`,
  });
  appendUse(g, `#flow-${shape}`, { x: 0, y: 0, width: w, height: h });
  if (label) {
    const t = el("text", {
      x: w / 2,
      y: h / 2 + 4,
      "text-anchor": "middle",
      class: "flow-label",
      "font-size": 12,
      fill: "#f4e8ff",
    });
    t.textContent = label;
    g.appendChild(t);
  }
  parent.appendChild(g);
  return g;
}
