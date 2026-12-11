/** Bind Unchartable artwork to June's existing accessible HTML controls. */
import { appendSkinSymbol, disposeSkinInstances } from "./skin.js";

const NS = "http://www.w3.org/2000/svg";
const selector = ".view-pane, .console-dialog, .creator-panel, .menu-expanded, button:not(.event-rate-bar), .shape";

function symbolFor(host) {
  if (host.matches(".shape")) return ["glyph", host.matches(".hard") ? "door" : "chamber"];
  return ["chrome", host.matches(".menu-orb") ? "launcher"
    : host.matches("button") ? "button" : "window"];
}

export function skinInterface(pack) {
  const mounted = new Map();
  function attach(host) {
    const svg = document.createElementNS(NS, "svg");
    svg.classList.add("unchartable-chrome");
    svg.setAttribute("aria-hidden", "true");
    host.prepend(svg);
    host.classList.add("unchartable-host");
    let instance;
    let size;
    let hovering = false;
    let pressed = false;
    const [family, name] = symbolFor(host);
    let lastState;
    function update() {
      const width = host.clientWidth;
      const height = host.clientHeight;
      if (!width || !height) return;
      const next = `${width}:${height}`;
      if (size !== next) {
        disposeSkinInstances(svg);
        svg.replaceChildren();
        svg.setAttribute("viewBox", `0 0 ${width} ${height}`);
        instance = appendSkinSymbol(svg, pack, family, name, width, height);
        size = next;
        lastState = "normal";
      }
      const state = host.disabled ? "disabled" : pressed ? "pressed"
        : host.matches(":focus-visible") ? "focused" : hovering ? "hover" : "normal";
      if (lastState !== state) { instance.setState(state); lastState = state; }
    }
    const events = {
      pointerenter: () => { hovering = true; update(); },
      pointerleave: () => { hovering = false; pressed = false; update(); },
      pointerdown: () => { pressed = true; update(); },
      pointerup: () => { pressed = false; update(); },
      pointercancel: () => { pressed = false; update(); },
      keydown: (event) => { if (["Enter", " "].includes(event.key)) { pressed = true; update(); } },
      keyup: () => { pressed = false; update(); },
      focus: update, blur: () => { pressed = false; update(); },
    };
    for (const [event, listener] of Object.entries(events)) host.addEventListener(event, listener);
    const resize = new ResizeObserver(update);
    resize.observe(host);
    mounted.set(host, { svg, family, name, update, dispose() {
      resize.disconnect();
      disposeSkinInstances(svg);
      for (const [event, listener] of Object.entries(events)) host.removeEventListener(event, listener);
      svg.remove();
      host.classList.remove("unchartable-host");
    } });
    update();
  }
  function refresh() {
    for (const [host, binding] of mounted) {
      const [family, name] = symbolFor(host);
      if (!host.isConnected || !host.matches(selector) || !host.contains(binding.svg)
        || family !== binding.family || name !== binding.name) {
        binding.dispose();
        mounted.delete(host);
      } else binding.update();
    }
    for (const host of document.querySelectorAll(selector)) if (!mounted.has(host)) attach(host);
  }
  // Observe host changes only: library SVG mutations must not trigger repaint loops.
  const observer = new MutationObserver((records) => {
    if (records.some(record => record.target instanceof HTMLElement)) refresh();
  });
  refresh();
  observer.observe(document.body, { childList: true, subtree: true, attributes: true,
    attributeFilter: ["disabled", "class", "style"] });
  return () => {
    observer.disconnect();
    for (const binding of mounted.values()) binding.dispose();
    mounted.clear();
  };
}
