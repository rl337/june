/** June roles and execution states bound to the installed Unchartable library. */
import {
  createInstance, loadPack, loadPortableFonts, resolveStyles,
} from "../unchartable/js/loader.js";

const NS = "http://www.w3.org/2000/svg";
const instances = new WeakMap();
let packPromise;
let pack;

export function loadSkin() {
  if (!packPromise) {
    packPromise = Promise.all([
      loadPack(new URL("../unchartable/skins/bubble-trouble/", import.meta.url).href),
      loadPortableFonts(),
    ]).then(([loaded, fonts]) => {
      pack = loaded;
      const { tokens, states } = pack.manifest;
      const styles = resolveStyles(pack.manifest);
      const values = {
        bg: tokens.surface, "bg-mid": styles.palette.canvas,
        glass: tokens.surface, "glass-strong": tokens.surface,
        text: tokens.ink, muted: tokens.ink, accent: tokens.selected,
        running: states.frontier.running.stroke,
        occupied: states.frontier.occupied.stroke,
        danger: states.frontier.failed.stroke,
        hard: tokens.edge_idle, soft: tokens.accent, teal: tokens.accent,
        edge: styles.diagram.edge_colour,
        "skin-title-height": `${loaded.manifest.families.chrome.window.content_inset.top}px`,
        "font-body": fonts.sans, "font-mono": fonts.mono,
      };
      for (const [key, value] of Object.entries(values)) {
        document.documentElement.style.setProperty(`--${key}`, value);
      }
      document.documentElement.dataset.skin = pack.manifest.id;
      return pack;
    }).catch((error) => { packPromise = null; throw error; });
  }
  return packPromise;
}

export function disposeSkinInstances(svg) {
  for (const viewport of [svg, ...svg.querySelectorAll("svg")]) {
    instances.get(viewport)?.dispose();
    instances.delete(viewport);
  }
}

/** The library enforces intrinsic minima; June fits its result into layout boxes. */
export function appendSkinSymbol(parent, loaded, family, name, width, height, state = "normal") {
  const entry = loaded.manifest.families[family][name];
  const w = Math.max(width, entry.min_width || 1);
  const h = Math.max(height, entry.min_height || 1);
  const viewport = document.createElementNS(NS, "svg");
  for (const [key, value] of Object.entries({
    width, height, viewBox: `0 0 ${w} ${h}`, preserveAspectRatio: "none",
    "aria-hidden": "true", "pointer-events": "none",
  })) viewport.setAttribute(key, value);
  parent.appendChild(viewport);
  const instance = createInstance(viewport, loaded, family, name, { width: w, height: h, state });
  instances.set(viewport, instance);
  return instance;
}

export function appendSkinnedGlyph(parent, loaded, { glyph, frontier, w, h, selected, reveal }) {
  const target = document.createElementNS(NS, "rect");
  for (const [key, value] of Object.entries({
    width: w, height: h, fill: "transparent", class: "node-hit-target",
  })) target.setAttribute(key, value);
  parent.appendChild(target);
  const state = Object.hasOwn(loaded.manifest.states.frontier, frontier) ? frontier : "idle";
  const instance = appendSkinSymbol(parent, loaded, "glyph", glyph, w, h, state);
  if (reveal) instance.element.setAttribute("opacity", "0.35");
  parent.dataset.shape = glyph === "door" ? "hard" : "soft";
  parent.dataset.running = frontier === "running" ? "1" : "0";
  // Selection is host interaction chrome, independent of execution state.
  if (selected) {
    const outline = document.createElementNS(NS, "rect");
    for (const [key, value] of Object.entries({
      width: w, height: h, fill: "none", stroke: loaded.manifest.tokens.selected,
      "stroke-width": 3, "pointer-events": "none", class: "selection-outline",
    })) outline.setAttribute(key, value);
    parent.appendChild(outline);
  }
}

export function appendFlowShape(parent, shape, x, y, w, h, label) {
  const group = document.createElementNS(NS, "g");
  group.setAttribute("class", `flow-node kind-${shape}`);
  group.setAttribute("transform", `translate(${x} ${y})`);
  parent.appendChild(group);
  appendSkinSymbol(group, pack, "flowchart", shape, w, h);
  if (label) {
    const text = document.createElementNS(NS, "text");
    for (const [key, value] of Object.entries({
      x: w / 2, y: h / 2 + 4, "text-anchor": "middle", class: "flow-label", "font-size": 12,
    })) text.setAttribute(key, value);
    text.textContent = label;
    group.appendChild(text);
  }
  return group;
}
