# Recipe authoring studio (Unchartable flowcharts)

## Goal

June-owned services to **visually author and incubate Agentic Recipes** as
flowchart graphs, then compile them into June `GraphTemplateSpec` /
bindable MechaHarness graphs.

Rendering and layout use **[Unchartable](https://github.com/rl337/unchartable)**
`TypedDiagram(kind="flow")` with classic flowchart silhouettes. Live execution
visualization stays **Bubble Trouble** ([`bubble-trouble-graph-viz.md`](./bubble-trouble-graph-viz.md))
— authoring structure ≠ execution weather.

## Ownership

| Concern | Owner |
|---------|--------|
| Authoring IR, catalog, compile, soft-point binding UI policy | **June** |
| Flowchart layout, shapes, routed SVG/PNG | **Unchartable** |
| Generic Agentic Recipe / GraphTemplate substrate, validation, run | **MechaHarness** |
| Live multi-locus execution viz | June console (Bubble Trouble) |

Incubate recipes in June until reuse evidence justifies MH promotion
([`AGENTS.md`](../../AGENTS.md), host-friction ledger).

## Why not extend Bubble Trouble?

Bubble Trouble answers “what is running where?” on a fixed execution topology.
Authoring answers “what should the recipe be?” with editable flowchart symbols.
Mixing them would either fight Unchartable’s measured layout or dilute live
frontier semantics. Share **node id / kind vocabulary** where useful; keep
render pipelines separate.

## Flowchart vocabulary (Unchartable `flow`)

| Flowchart shape | Unchartable node kind | June authoring meaning |
|-----------------|----------------------|-------------------------|
| Rectangle | `process` | Hard step / runner node (`june.*` kind) |
| Diamond | `decision` | Branch, verify gate, policy check |
| Ellipse / stadium | `terminator` | Start / end / accept boundaries |
| Parallelogram | `input` | Soft point, context intake, IO plaque |
| Subroutine | `subroutine` | Nested recipe / tile / recipe-as-tool |

Edges use Unchartable relation `flow` (optional labels for branch reasons).
Groups map to nest chambers / fan-out bands at compile time; regions are
optional lane annotations (observe / prepare / execute).

## Services (June)

### 1. `RecipeDocumentStore`

Durable authoring documents (not execution checkpoints):

- `id`, `name`, `description`, `status` (draft / incubating / candidate)
- `nodes[]`: `id`, `label`, `shape`, `node_kind`, soft-point refs, position?
- `edges[]`: `source`, `target`, `label`, `reason`
- `groups[]` / optional `regions[]`
- provenance + revision

Persist under June data dir (`JsonStore` collection `recipe_docs`).

### 2. `RecipeCatalogService`

- List June incubating templates + authoring docs
- Import read-only MH catalog recipe ids as **starting points** (structure
  snapshot → new draft doc); never write back into MH from the studio
- Clone / rename / retire drafts

### 3. `RecipeDiagramService`

- `document_to_typed_diagram(doc) -> TypedDiagram`
- `typed_diagram_patch_to_document(...)` for round-trips when the editor
  sends flowchart edits
- Enforce shape ↔ kind rules above

### 4. `RecipeRenderService`

- `render_svg(doc) -> bytes` via Unchartable `render()`
- Optional PNG behind `unchartable[pillow]`
- Server-side only; browser may show SVG and send JSON edits

### 5. `RecipeCompileService`

- Validate flowchart (single start terminator, reachable end, no orphan
  soft-points, decision out-degree ≥ 2, etc.)
- Emit / update `GraphTemplateSpec` (`node_kinds`, `soft_points`)
- Optionally emit a bind skeleton (runners still June-bound)

Compile failures return structured diagnostics anchored to node ids.

## HTTP surface (console)

| Method | Path | Role |
|--------|------|------|
| GET | `/api/recipes` | Catalog list |
| POST | `/api/recipes` | Create draft from blank / MH recipe id |
| GET | `/api/recipes/{id}` | Authoring document JSON |
| PUT | `/api/recipes/{id}` | Save document |
| GET | `/api/recipes/{id}/diagram.svg` | Unchartable flowchart render |
| POST | `/api/recipes/{id}/compile` | Validate + write `GraphTemplateSpec` |

Interactive drag-edit can land later; **v1** is document JSON + SVG preview +
compile. Palette UX should expose the five flowchart shapes explicitly.

## Dependency / runtime

Unchartable requires **Python ≥ 3.11**. Ship behind optional extras
`june[authoring]` / `june[skins]` (Unchartable pin including SVG Skin Pack
v1 — see [`svg-skin-pack.md`](./svg-skin-pack.md)). Console without the
extra still serves vendored Skin Pack assets + Loader JS for Bubble Trouble;
authoring routes return 503 with install hint.

## Non-goals (v1)

- Replacing Bubble Trouble live viz
- In-browser Unchartable port (layout stays Python)
- Promoting authored recipes into MechaHarness automatically
- Full WYSIWYG canvas with freeform drawing (flowchart symbols only)

## Acceptance

1. Authoring an incubating `june.chat`-shaped draft renders a flowchart SVG
   with terminator → process → process → terminator and at least one `input`
   soft-point parallelogram.
2. Decision diamonds compile only with ≥2 outbound flow edges.
3. Compile produces a `GraphTemplateSpec` visible in June’s template registry.
4. Live console graph viz remains Bubble Trouble (Unchartable
   `june-bubble-trouble` pack + Loader JS) and does not import authoring
   skins.
5. Catalog change / new draft does not require MH package edits.

## Phasing

1. **P0** — IR + diagram map + SVG render + catalog CRUD + compile to
   `GraphTemplateSpec` (this doc).
2. **P1** — Console authoring pane (palette of flowchart shapes, SVG preview,
   JSON/form edit).
3. **P2** — Import MH `recipes render` structure as draft; bind soft points in UI.
4. **P3** — Benchmark / evidence gate before MH promotion.
