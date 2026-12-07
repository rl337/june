/**
 * SVG Skin Pack v1 — framework-independent browser loader (MVP).
 *
 * Hosts load a pack from an HTTP(S) directory URL or a ZIP/File/Blob, validate
 * the manifest, and instantiate named symbols. Non-conformant packs cannot be
 * used: loadPack rejects them. Layout, events, and a11y stay with the host.
 *
 * Schema SoT: Unchartable docs/requirements/svg-skin-pack.md
 */

const SCHEMA = 'svg-skin-pack/v1';
const FIT_MODES = new Set(['stretch', 'nine_slice', 'tile', 'none']);
const REQUIRED_TOKENS = ['surface', 'ink', 'accent', 'selected', 'edge_idle', 'edge_live'];
const CHROME_BASIC_SYMBOLS = ['window', 'button'];
const BISCUITBOX_MIN_SYMBOLS = ['window', 'button', 'launcher'];
const FLOWCHART_SYMBOLS = ['process', 'decision', 'terminator', 'input', 'subroutine'];
const GLYPH_SYMBOLS = ['chamber', 'door', 'dive', 'bead', 'plaque', 'badge'];
const FRONTIER_STATES = ['idle', 'recent', 'occupied', 'running', 'failed'];
const PROFILE_CHROME_BASIC = 'chrome-basic';
const PROFILE_BISCUITBOX_DESKTOP_V1 = 'biscuitbox-desktop-v1';
const PROFILE_JUNE_BUBBLE_TROUBLE = 'june-bubble-trouble';
const HEX = /^#[0-9a-fA-F]{6}$/;
const EVENT_HANDLER_ATTR = /\bon\s*[a-z]+\s*=/i;
const JS_PROTOCOL = /javascript\s*:/i;

export class SkinPackError extends Error {
  constructor(message) {
    super(message);
    this.name = 'SkinPackError';
  }
}

function assertPositiveInt(value, label) {
  if (!Number.isInteger(value) || value < 1) {
    throw new SkinPackError(`${label} must be a positive integer`);
  }
}

export function planNineSlice(width, height, corner, edge) {
  if (width <= 0 || height <= 0) return [];
  assertPositiveInt(corner, 'nine_slice.corner');
  assertPositiveInt(edge, 'nine_slice.edge');
  const c = corner;
  if (width < 2 * c || height < 2 * c) {
    return [{ piece: 'c', x: 0, y: 0, w: width, h: height }];
  }
  const innerW = width - 2 * c;
  const innerH = height - 2 * c;
  const pieces = [
    { piece: 'nw', x: 0, y: 0, w: c, h: c },
    { piece: 'ne', x: width - c, y: 0, w: c, h: c },
    { piece: 'sw', x: 0, y: height - c, w: c, h: c },
    { piece: 'se', x: width - c, y: height - c, w: c, h: c },
  ];
  const nCols = Math.max(1, Math.ceil(innerW / edge));
  const colW = innerW / nCols;
  for (let i = 0; i < nCols; i++) {
    const x = c + i * colW;
    pieces.push({ piece: 'n', x, y: 0, w: colW, h: c });
    pieces.push({ piece: 's', x, y: height - c, w: colW, h: c });
  }
  const nRows = Math.max(1, Math.ceil(innerH / edge));
  const rowH = innerH / nRows;
  for (let j = 0; j < nRows; j++) {
    const y = c + j * rowH;
    pieces.push({ piece: 'w', x: 0, y, w: c, h: rowH });
    pieces.push({ piece: 'e', x: width - c, y, w: c, h: rowH });
  }
  for (let j = 0; j < nRows; j++) {
    for (let i = 0; i < nCols; i++) {
      pieces.push({
        piece: 'c',
        x: c + i * colW,
        y: c + j * rowH,
        w: colW,
        h: rowH,
      });
    }
  }
  return pieces;
}

function assertDefsSafe(defsText) {
  const lowered = String(defsText).toLowerCase();
  if (lowered.includes('<script') || lowered.includes('foreignobject')) {
    throw new SkinPackError('Skin pack defs SVG must not include script or foreignObject');
  }
  if (EVENT_HANDLER_ATTR.test(defsText) || JS_PROTOCOL.test(defsText)) {
    throw new SkinPackError('Skin pack defs SVG must not include script or event handlers');
  }
}

function assertManifest(raw) {
  if (!raw || typeof raw !== 'object') {
    throw new SkinPackError('Skin pack manifest must be a JSON object');
  }
  if (raw.schema !== SCHEMA) {
    throw new SkinPackError(`Skin pack schema must be "${SCHEMA}"`);
  }
  if (typeof raw.id !== 'string' || !raw.id.trim()) {
    throw new SkinPackError('Skin pack id must be a nonempty string');
  }
  if (!Number.isInteger(raw.version) || raw.version < 1) {
    throw new SkinPackError('Skin pack version must be a positive integer');
  }
  if (typeof raw.baker !== 'string' || !raw.baker.trim()) {
    throw new SkinPackError('Skin pack baker must be a nonempty string');
  }
  if (!raw.tokens || typeof raw.tokens !== 'object') {
    throw new SkinPackError('Skin pack tokens must be an object');
  }
  for (const key of REQUIRED_TOKENS) {
    if (!HEX.test(raw.tokens[key] || '')) {
      throw new SkinPackError(`Skin pack token ${key} must be a six-digit hex colour`);
    }
  }
  if (typeof raw.defs_href !== 'string' || !raw.defs_href) {
    throw new SkinPackError('Skin pack defs_href must be a nonempty string');
  }
  if (raw.defs_href.includes('..') || raw.defs_href.startsWith('/')) {
    throw new SkinPackError('Skin pack defs_href must be pack-relative without traversal');
  }
  if (!raw.families || typeof raw.families !== 'object' || !Object.keys(raw.families).length) {
    throw new SkinPackError('Skin pack families must be a nonempty object');
  }
  if (raw.profile != null && (typeof raw.profile !== 'string' || !raw.profile.trim())) {
    throw new SkinPackError('Skin pack profile must be a nonempty string when present');
  }
  const profile = typeof raw.profile === 'string' ? raw.profile.trim() : null;
  for (const family of Object.values(raw.families)) {
    for (const entry of Object.values(family)) {
      if (!FIT_MODES.has(entry.fit)) {
        throw new SkinPackError(`Unknown symbol fit: ${entry.fit}`);
      }
      if (typeof entry.symbol !== 'string' || !entry.symbol) {
        throw new SkinPackError('Symbol entries require a symbol id');
      }
      if (entry.fit === 'nine_slice') {
        if (!entry.nine_slice || typeof entry.nine_slice !== 'object') {
          throw new SkinPackError('nine_slice metadata is required when fit is nine_slice');
        }
        assertPositiveInt(entry.nine_slice.corner, 'nine_slice.corner');
        assertPositiveInt(entry.nine_slice.edge, 'nine_slice.edge');
      }
    }
  }
  assertProfileAndFamilies(profile, raw.families, raw.states);
  if (profile != null) {
    raw.profile = profile;
  }
  return raw;
}

function requireSymbols(familyName, family, required, label) {
  if (!family || typeof family !== 'object') {
    throw new SkinPackError(`${label} requires families.${familyName}`);
  }
  for (const name of required) {
    if (!(name in family)) {
      throw new SkinPackError(`${label} requires families.${familyName}.${name}`);
    }
  }
}

function assertProfileAndFamilies(profile, families, states) {
  if (families.flowchart) {
    requireSymbols('flowchart', families.flowchart, FLOWCHART_SYMBOLS, 'flowchart family');
  }
  if (families.glyph) {
    requireSymbols('glyph', families.glyph, GLYPH_SYMBOLS, 'glyph family');
  }
  if (profile === PROFILE_BISCUITBOX_DESKTOP_V1) {
    requireSymbols('chrome', families.chrome, BISCUITBOX_MIN_SYMBOLS, profile);
    return;
  }
  if (profile === PROFILE_JUNE_BUBBLE_TROUBLE) {
    requireSymbols('chrome', families.chrome, CHROME_BASIC_SYMBOLS, profile);
    requireSymbols('glyph', families.glyph, GLYPH_SYMBOLS, profile);
    if (!states || typeof states !== 'object' || !states.frontier || typeof states.frontier !== 'object') {
      throw new SkinPackError(`${profile} requires states.frontier`);
    }
    for (const name of FRONTIER_STATES) {
      if (!(name in states.frontier)) {
        throw new SkinPackError(`${profile} requires states.frontier.${name}`);
      }
    }
    return;
  }
  if (profile === PROFILE_CHROME_BASIC || families.chrome) {
    requireSymbols('chrome', families.chrome, CHROME_BASIC_SYMBOLS, profile || 'chrome family');
  }
}

async function readDirectoryPack(baseUrl) {
  const base = baseUrl.endsWith('/') ? baseUrl : `${baseUrl}/`;
  const manifestRes = await fetch(`${base}manifest.json`);
  if (!manifestRes.ok) {
    throw new SkinPackError(`Failed to fetch manifest.json (${manifestRes.status})`);
  }
  const manifest = assertManifest(await manifestRes.json());
  const defsRes = await fetch(`${base}${manifest.defs_href}`);
  if (!defsRes.ok) {
    throw new SkinPackError(`Failed to fetch ${manifest.defs_href} (${defsRes.status})`);
  }
  const defsText = await defsRes.text();
  assertDefsSafe(defsText);
  return { manifest, defsText, baseUrl: base };
}

/**
 * Load a pack from an HTTP(S) directory URL.
 * ZIP/File loading requires a host-provided unzip helper in a later slice;
 * pass { unzip: async (blob) => ({ 'manifest.json': text, ... }) } when ready.
 */
export async function loadPack(source, options = {}) {
  if (typeof source === 'string') {
    return readDirectoryPack(source);
  }
  if (typeof Blob !== 'undefined' && source instanceof Blob) {
    if (!options.unzip) {
      throw new SkinPackError(
        'ZIP/File packs require options.unzip; directory URLs work without it in this MVP',
      );
    }
    const files = await options.unzip(source);
    if (!files['manifest.json']) {
      throw new SkinPackError('Archive must contain manifest.json at root');
    }
    const manifest = assertManifest(JSON.parse(files['manifest.json']));
    const defsText = files[manifest.defs_href];
    if (typeof defsText !== 'string') {
      throw new SkinPackError(`Archive missing ${manifest.defs_href}`);
    }
    assertDefsSafe(defsText);
    return { manifest, defsText, baseUrl: null, files };
  }
  throw new SkinPackError('loadPack expects a directory URL string or Blob/File');
}

const NS = 'http://www.w3.org/2000/svg';

function el(name, attrs = {}) {
  const node = document.createElementNS(NS, name);
  for (const [k, v] of Object.entries(attrs)) {
    if (v == null) continue;
    node.setAttribute(k, String(v));
  }
  return node;
}

function assertImportedNodeSafe(node) {
  if (node.nodeType !== 1) return;
  const tag = node.localName || node.nodeName || '';
  if (/^script$/i.test(tag) || /^foreignObject$/i.test(tag)) {
    throw new SkinPackError('Skin pack defs SVG must not include script or foreignObject');
  }
  for (const attr of [...node.attributes]) {
    if (/^on/i.test(attr.name) || JS_PROTOCOL.test(attr.value || '')) {
      throw new SkinPackError('Skin pack defs SVG must not include script or event handlers');
    }
  }
  for (const child of [...node.childNodes]) {
    assertImportedNodeSafe(child);
  }
}

/**
 * Inject pack defs into an svg root (idempotent per pack id).
 * Refuses to import script/handlers/foreignObject into the host document.
 */
export function ensureDefs(svg, pack) {
  assertDefsSafe(pack.defsText);
  const id = `skin-pack-${pack.manifest.id}`;
  if (svg.querySelector(`defs#${CSS.escape(id)}`)) return;
  const parsed = new DOMParser().parseFromString(pack.defsText, 'image/svg+xml');
  const src = parsed.querySelector('defs');
  if (!src) throw new SkinPackError('defs SVG missing <defs>');
  assertImportedNodeSafe(src);
  const dest = document.createElementNS(NS, 'defs');
  dest.setAttribute('id', id);
  for (const child of [...src.childNodes]) {
    assertImportedNodeSafe(child);
    dest.appendChild(document.importNode(child, true));
  }
  svg.insertBefore(dest, svg.firstChild);
}

/**
 * Create a namespaced group for a symbol instance.
 * Returns { element, resize, setState, dispose }.
 */
export function createInstance(svg, pack, family, name, { width = 100, height = 40, state = 'normal' } = {}) {
  ensureDefs(svg, pack);
  const entry = pack.manifest.families?.[family]?.[name];
  if (!entry) {
    throw new SkinPackError(`Unknown symbol ${family}.${name}`);
  }
  const g = el('g', {
    class: `skin-pack-instance family-${family} symbol-${name}`,
    'data-state': state,
  });
  svg.appendChild(g);

  function paint(w, h) {
    while (g.firstChild) g.removeChild(g.firstChild);
    if (entry.fit === 'nine_slice' && entry.nine_slice) {
      const { corner, edge, symbol_prefix: prefix = entry.symbol } = entry.nine_slice;
      for (const piece of planNineSlice(w, h, corner, edge)) {
        const use = el('use', {
          href: `#${prefix}-${piece.piece}`,
          x: piece.x,
          y: piece.y,
          width: piece.w,
          height: piece.h,
        });
        g.appendChild(use);
      }
    } else {
      g.appendChild(
        el('use', {
          href: `#${entry.symbol}`,
          x: 0,
          y: 0,
          width: w,
          height: h,
        }),
      );
    }
  }

  paint(width, height);

  return {
    element: g,
    resize(w, h) {
      paint(w, h);
    },
    setState(next) {
      g.setAttribute('data-state', next);
    },
    dispose() {
      g.remove();
    },
  };
}

export const svgSkinPack = {
  SCHEMA,
  SkinPackError,
  loadPack,
  ensureDefs,
  createInstance,
  planNineSlice,
};
