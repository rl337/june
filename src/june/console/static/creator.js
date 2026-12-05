/** Agent creator preview — flowchart authoring + BT skin / nine-slice demo. */

import {
  appendFlowShape,
  appendSkinnedGlyph,
  ensureFlowchartDefs,
  ensureSkinDefs,
  injectFlowchartDefsSync,
  injectSkinDefsSync,
  loadSkinManifest,
} from "./skin.js";

const SAMPLE_FLOW = [
  { id: "start", shape: "terminator", label: "wake", x: 40, y: 40, w: 120, h: 48 },
  { id: "intake", shape: "input", label: "goal / context", x: 200, y: 36, w: 150, h: 56 },
  { id: "plan", shape: "process", label: "bind recipe", x: 390, y: 36, w: 150, h: 56 },
  { id: "gate", shape: "decision", label: "verify?", x: 580, y: 18, w: 130, h: 90 },
  { id: "run", shape: "subroutine", label: "MH tile", x: 390, y: 160, w: 150, h: 56 },
  { id: "end", shape: "terminator", label: "accept", x: 580, y: 166, w: 120, h: 48 },
];

const SAMPLE_EDGES = [
  ["start", "intake"],
  ["intake", "plan"],
  ["plan", "gate"],
  ["gate", "run", "no"],
  ["gate", "end", "yes"],
  ["run", "plan"],
];

const GLYPH_ROW = [
  { glyph: "chamber", frontier: "idle", label: "chamber" },
  { glyph: "dive", frontier: "running", label: "dive" },
  { glyph: "bead", frontier: "occupied", label: "bead" },
  { glyph: "plaque", frontier: "recent", label: "plaque" },
  { glyph: "badge", frontier: "idle", label: "badge" },
  { glyph: "door", frontier: "idle", label: "door (tiled)" },
];

function el(name, attrs = {}) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", name);
  for (const [k, v] of Object.entries(attrs)) {
    if (v == null) continue;
    if (k === "class") node.setAttribute("class", v);
    else node.setAttribute(k, String(v));
  }
  return node;
}

function centerOf(n) {
  return { x: n.x + n.w / 2, y: n.y + n.h / 2 };
}

function drawFlow(svg) {
  while (svg.firstChild) svg.removeChild(svg.firstChild);
  injectSkinDefsSync(svg);
  injectFlowchartDefsSync(svg);

  svg.setAttribute("viewBox", "0 0 760 260");
  const root = el("g", { class: "flow-root" });
  svg.appendChild(root);

  const byId = Object.fromEntries(SAMPLE_FLOW.map((n) => [n.id, n]));
  for (const [a, b, label] of SAMPLE_EDGES) {
    const from = byId[a];
    const to = byId[b];
    const p1 = centerOf(from);
    const p2 = centerOf(to);
    const midX = (p1.x + p2.x) / 2;
    const path = el("path", {
      d: `M ${p1.x} ${p1.y} C ${midX} ${p1.y}, ${midX} ${p2.y}, ${p2.x} ${p2.y}`,
      fill: "none",
      stroke: "#6a4cb8",
      "stroke-width": 1.6,
      "marker-end": "url(#edgeArrow)",
    });
    root.appendChild(path);
    if (label) {
      const t = el("text", {
        x: midX,
        y: (p1.y + p2.y) / 2 - 6,
        class: "flow-label",
        "font-size": 11,
        "text-anchor": "middle",
        fill: "#ff8ec8",
      });
      t.textContent = label;
      root.appendChild(t);
    }
  }

  for (const n of SAMPLE_FLOW) {
    appendFlowShape(root, n.shape, n.x, n.y, n.w, n.h, n.label);
  }
}

function drawSkins(svg, manifest, doorW) {
  while (svg.firstChild) svg.removeChild(svg.firstChild);
  injectSkinDefsSync(svg);
  svg.setAttribute("viewBox", "0 0 420 280");
  const root = el("g", { class: "skin-root" });
  svg.appendChild(root);

  let x = 16;
  let y = 24;
  const softH = 48;
  for (const item of GLYPH_ROW) {
    if (item.glyph === "door") continue;
    const w = item.glyph === "bead" ? 56 : item.glyph === "plaque" ? 90 : 100;
    const g = el("g", { transform: `translate(${x} ${y})` });
    appendSkinnedGlyph(g, manifest, {
      glyph: item.glyph,
      frontier: item.frontier,
      w,
      h: softH,
      selected: false,
      reveal: false,
      live: item.frontier === "running",
    });
    const t = el("text", {
      x: w / 2,
      y: softH + 16,
      "text-anchor": "middle",
      class: "skin-label",
      "font-size": 11,
    });
    t.textContent = item.label;
    g.appendChild(t);
    root.appendChild(g);
    x += w + 18;
    if (x > 360) {
      x = 16;
      y += softH + 36;
    }
  }

  // Variable-length door row — demonstrates nine-slice tiling.
  const doorY = 160;
  const doorH = 56;
  const widths = [64, doorW, Math.min(260, doorW + 80)];
  let dx = 16;
  for (const w of widths) {
    const g = el("g", { transform: `translate(${dx} ${doorY})` });
    appendSkinnedGlyph(g, manifest, {
      glyph: "door",
      frontier: "idle",
      w,
      h: doorH,
      selected: w === doorW,
      reveal: false,
      live: false,
    });
    const t = el("text", {
      x: w / 2,
      y: doorH + 16,
      "text-anchor": "middle",
      class: "skin-label",
      "font-size": 11,
    });
    t.textContent = `${Math.round(w)}px door`;
    g.appendChild(t);
    root.appendChild(g);
    dx += w + 16;
  }
}

async function main() {
  const flowSvg = document.getElementById("creator-flow");
  const skinSvg = document.getElementById("creator-skins");
  const slider = document.getElementById("door-width");
  const out = document.getElementById("door-width-out");
  const legend = document.getElementById("flow-legend");

  legend.innerHTML = [
    "<li>terminator — wake / accept</li>",
    "<li>input — soft points &amp; context</li>",
    "<li>process — hard June steps</li>",
    "<li>decision — verify / policy gates</li>",
    "<li>subroutine — nested MH tiles</li>",
  ].join("");

  const manifest = await loadSkinManifest();
  await ensureSkinDefs(skinSvg);
  await ensureFlowchartDefs(flowSvg);

  drawFlow(flowSvg);
  const redrawSkins = () => {
    const doorW = Number(slider.value);
    out.textContent = String(doorW);
    drawSkins(skinSvg, manifest, doorW);
  };
  slider.addEventListener("input", redrawSkins);
  redrawSkins();
}

main().catch((err) => {
  console.error(err);
  document.body.insertAdjacentHTML(
    "beforeend",
    `<p style="color:#ff8ec8;padding:1rem">Skin load failed: ${String(err)}</p>`,
  );
});
