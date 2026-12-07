/** June console skin host — Unchartable SVG Skin Pack v1 Loader JS only.
 *
 * Packs live under /static/skins/<id>/ (schema svg-skin-pack/v1).
 * Loader: /static/svg-skin-pack/loader.js (vendored from Unchartable).
 * Normative SoT: Unchartable docs/requirements/svg-skin-pack.md (SKIN-*).
 */

import {
  SkinPackError,
  ensureDefs,
  loadPack,
  planNineSlice,
} from "./svg-skin-pack/loader.js";

const NS = "http://www.w3.org/2000/svg";
const BT_BASE = "/static/skins/bubble-trouble";
const FLOW_BASE = "/static/skins/flowchart-basic";

let _btPackPromise = null;
let _flowPackPromise = null;

export { SkinPackError, planNineSlice };

export function skinBase() {
  return BT_BASE;
}

export function flowchartSkinBase() {
  return FLOW_BASE;
}

function loadBubbleTroublePack() {
  if (!_btPackPromise) {
    _btPackPromise = loadPack(BT_BASE).catch((err) => {
      _btPackPromise = null;
      throw err;
    });
  }
  return _btPackPromise;
}

function loadFlowchartPack() {
  if (!_flowPackPromise) {
    _flowPackPromise = loadPack(FLOW_BASE).catch((err) => {
      _flowPackPromise = null;
      throw err;
    });
  }
  return _flowPackPromise;
}

/** @deprecated use loadBubbleTroublePack; kept for creator/graph call sites */
export async function loadSkinManifest() {
  const pack = await loadBubbleTroublePack();
  return pack.manifest;
}

export async function loadSkinPack() {
  return loadBubbleTroublePack();
}

function injectHostEdgeMarkers(svg, tokens) {
  if (!svg || svg.querySelector("defs#june-host-edge-markers")) return;
  const idle = (tokens && tokens.edge_idle) || "#8994aa";
  const live = (tokens && tokens.edge_live) || "#4459b8";
  const defs = document.createElementNS(NS, "defs");
  defs.setAttribute("id", "june-host-edge-markers");
  defs.innerHTML = `
    <marker id="edgeArrow" viewBox="0 0 10 10" refX="9" refY="5"
            markerWidth="6" markerHeight="6" orient="auto-start-reverse">
      <path d="M 0 0 L 10 5 L 0 10 z" fill="${idle}"/>
    </marker>
    <marker id="edgeArrowLive" viewBox="0 0 10 10" refX="9" refY="5"
            markerWidth="7" markerHeight="7" orient="auto-start-reverse">
      <path d="M 0 0 L 10 5 L 0 10 z" fill="${live}"/>
    </marker>
  `;
  svg.insertBefore(defs, svg.firstChild);
}

/** Sync reinject after GraphViewport clears the SVG. */
export function injectSkinDefsSync(svg, pack) {
  if (!svg || !pack) return false;
  ensureDefs(svg, pack);
  injectHostEdgeMarkers(svg, pack.manifest.tokens);
  return true;
}

export async function ensureSkinDefs(svg) {
  const pack = await loadBubbleTroublePack();
  if (svg) injectSkinDefsSync(svg, pack);
  return pack.manifest;
}

export function packTokens(manifest) {
  const t = (manifest && manifest.tokens) || {};
  return {
    surface: t.surface || "#edf1f7",
    ink: t.ink || "#253048",
    accent: t.accent || "#4459b8",
    selected: t.selected || "#5b8def",
    edge_idle: t.edge_idle || "#8994aa",
    edge_live: t.edge_live || "#4459b8",
  };
}

/** Stroke colour for graph edges — same tokens as host edge markers. */
export function edgeStroke(manifest, { live = false } = {}) {
  const tokens = packTokens(manifest);
  return live ? tokens.edge_live : tokens.edge_idle;
}

function relativeLuminance(hex) {
  const m = /^#([0-9a-fA-F]{6})$/.exec(String(hex || ""));
  if (!m) return 1;
  const n = parseInt(m[1], 16);
  const channel = (v) => {
    const s = (v / 255);
    return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
  };
  const r = channel((n >> 16) & 0xff);
  const g = channel((n >> 8) & 0xff);
  const b = channel(n & 0xff);
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

/**
 * Label colour that contrasts with the frontier body fill.
 * Light washes → pack ink; dark washes → pack surface.
 */
export function labelInk(manifest, frontier) {
  const tokens = packTokens(manifest);
  const paint = frontierPaint(manifest, frontier);
  return relativeLuminance(paint.fill) >= 0.45 ? tokens.ink : tokens.surface;
}

export function frontierPaint(manifest, frontier) {
  const table =
    (manifest.states && manifest.states.frontier) ||
    (manifest.frontiers) ||
    {};
  const key = frontier && table[frontier] ? frontier : "idle";
  const p = table[key] || { fill: "#edf1f7", stroke: "#8994aa" };
  return {
    fill: p.fill || p.soft_fill || "#edf1f7",
    stroke: p.stroke || p.stroke_soft || "#8994aa",
    opacity: typeof p.opacity === "number" ? p.opacity : 0.92,
    revealOpacity: typeof p.reveal_opacity === "number" ? p.reveal_opacity : 0.35,
  };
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

function paintSymbol(parent, entry, w, h) {
  if (entry.fit === "nine_slice" && entry.nine_slice) {
    const { corner, edge, symbol_prefix: prefix = entry.symbol } = entry.nine_slice;
    const wrap = el("g", { class: "skin-nine-slice", "pointer-events": "none" });
    for (const piece of planNineSlice(w, h, corner, edge)) {
      appendUse(wrap, `#${prefix}-${piece.piece}`, {
        x: piece.x,
        y: piece.y,
        width: piece.w,
        height: piece.h,
      });
    }
    parent.appendChild(wrap);
    return;
  }
  appendUse(parent, `#${entry.symbol}`, {
    x: 0,
    y: 0,
    width: w,
    height: h,
  });
}

/**
 * Paint a glyph from pack configuration (families.glyph + states.frontier).
 * Host applies frontier paints from the pack; it does not invent skin geometry.
 */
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
  const entry =
    (manifest.families && manifest.families.glyph && manifest.families.glyph[glyph]) ||
    null;
  const paint = frontierPaint(manifest, frontier);
  const tokens = manifest.tokens || {};
  const stroke = selected ? tokens.selected || paint.stroke : paint.stroke;
  const fillOpacity = reveal ? paint.revealOpacity : paint.opacity;

  // Frontier wash from pack states — keeps live loci readable with stub glyphs.
  const wash = el("rect", {
    x: 0,
    y: 0,
    width: w,
    height: h,
    rx: 8,
    ry: 8,
    fill: paint.fill,
    "fill-opacity": fillOpacity,
    stroke,
    "stroke-width": selected ? 3 : live ? 2.35 : 1.25,
    class: "bt-body pack-frontier",
  });
  g.appendChild(wash);

  if (entry) {
    const art = el("g", {
      class: "bt-glyph-art",
      "pointer-events": "none",
      opacity: reveal ? "0.55" : "0.9",
    });
    paintSymbol(art, entry, w, h);
    g.appendChild(art);
  }

  g.dataset.shape = glyph === "door" ? "hard" : "soft";
  g.dataset.running = frontier === "running" ? "1" : "0";
  g.dataset.frontier = frontier || "idle";
  return { soft: glyph !== "door", entry };
}

export function injectFlowchartDefsSync(svg, pack) {
  if (!svg || !pack) return false;
  ensureDefs(svg, pack);
  return true;
}

export async function ensureFlowchartDefs(svg) {
  const flow = await loadFlowchartPack();
  // Flowchart packs may reference chrome tokens; BT pack optional for theme.
  const bt = await loadBubbleTroublePack();
  if (svg) {
    injectSkinDefsSync(svg, bt);
    injectFlowchartDefsSync(svg, flow);
  }
  return flow.manifest;
}

export function appendFlowShape(parent, shape, x, y, w, h, label, manifest) {
  const entry =
    (manifest &&
      manifest.families &&
      manifest.families.flowchart &&
      manifest.families.flowchart[shape]) ||
    null;
  const g = el("g", {
    class: `flow-node kind-${shape}`,
    transform: `translate(${x} ${y})`,
  });
  if (entry) {
    paintSymbol(g, entry, w, h);
  } else {
    // Fallback symbol ids from flowchart-basic bake.
    appendUse(g, `#flowchart-${shape}`, { x: 0, y: 0, width: w, height: h });
  }
  if (label) {
    const ink =
      (manifest && manifest.tokens && manifest.tokens.ink) || "#253048";
    const t = el("text", {
      x: w / 2,
      y: h / 2 + 4,
      "text-anchor": "middle",
      class: "flow-label",
      "font-size": 12,
      fill: ink,
    });
    t.textContent = label;
    g.appendChild(t);
  }
  parent.appendChild(g);
  return g;
}
