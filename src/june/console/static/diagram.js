/** Directed-edge annotations belong to June's graph semantics, not skin artwork. */
import { disposeSkinInstances } from "./skin.js";

const NS = "http://www.w3.org/2000/svg";
let sequence = 0;

export function resetDiagram(svg) {
  disposeSkinInstances(svg);
  svg.replaceChildren();
  const id = `june-direction-${++sequence}`;
  const defs = document.createElementNS(NS, "defs");
  const marker = document.createElementNS(NS, "marker");
  for (const [key, value] of Object.entries({
    id, viewBox: "0 0 10 10", refX: 9, refY: 5,
    markerWidth: 6, markerHeight: 6, orient: "auto-start-reverse",
  })) marker.setAttribute(key, value);
  const arrow = document.createElementNS(NS, "path");
  arrow.setAttribute("d", "M 0 0 L 10 5 L 0 10 Z");
  arrow.setAttribute("fill", "context-stroke");
  marker.appendChild(arrow);
  defs.appendChild(marker);
  svg.appendChild(defs);
  svg.style.setProperty("--direction-marker", `url(#${id})`);
}
