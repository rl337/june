# Social-inspiration triage plan

Status: **working plan** after consolidating draft docs PRs #25–#29 onto current
`main` (which already includes always-on standing goals via #30). Inspiration
dossiers remain evidence, not normative requirements, until a story is
explicitly promoted into `docs/requirements/` and acceptance fixtures.

Consolidated sources:

| Draft PR | Inspiration dossier | Candidate IDs |
| --- | --- | --- |
| #25 | [`cursor-agent-sdk-knowledge-change-review.md`](cursor-agent-sdk-knowledge-change-review.md) | JUNE-KCR-01, KCR-01…08 |
| #26 | [`trouble-residual-start-2026-10-29.md`](trouble-residual-start-2026-10-29.md) | JN-RESIDUAL-01/02 |
| #27 | [`trouble-permission-memory-and-authority-laundering-2026-11-03.md`](trouble-permission-memory-and-authority-laundering-2026-11-03.md) | JN-EAL-01/02 |
| #28 | [`trouble-agenthaven-durable-work-claims-2026-11-10.md`](trouble-agenthaven-durable-work-claims-2026-11-10.md) | JN-CLAIM-01 |
| #29 | [`trouble-proactive-and-adaptive-workflow-2026-11-17.md`](trouble-proactive-and-adaptive-workflow-2026-11-17.md) | JN-INIT-01, JN-WF-01 |

Already on `main` (not re-litigated here): DOTS-01…08, PA-01…10 via
[`openai-dots-always-on-agent-inspiration.md`](openai-dots-always-on-agent-inspiration.md),
[`personal-agent-reliability-inspiration.md`](personal-agent-reliability-inspiration.md),
and the normative map
[`../requirements/always-on-standing-goals.md`](../requirements/always-on-standing-goals.md)
(Phases 1–5 landed in #30). Remote-task baseline:
[`../requirements/remote-task-orchestration.md`](../requirements/remote-task-orchestration.md)
R1–R15.

---

## Existing story inventory (authority for triage)

| Family | IDs | Where | Landed state |
| --- | --- | --- | --- |
| Always-on control plane | DOTS-01…08 | always-on map + inspiration | Phases 1–5 acceptance tests on `main` |
| Personal-agent ops/policy | PA-01…10 | always-on map + inspiration | Mapped; PA-08/PA-10 still out of v1 scope |
| Remote coding tasks | R1–R15 | remote-task-orchestration | Normative requirements; partial code |
| Dev-blog MUST/SHOULD | §§1–13 | `dev-blog-inspiration.md` | Living design authority |
| Host friction / DI | HF-*, PY-* | mechaharness-host-friction, pyiv-di-asks | Asks to MH/pyiv, not June product stories |
| Eval research | — | `eval-research.md` | Research brief only |

---

## Triage of candidate stories

Disposition key:

- **Close as covered** — already expressed by landed DOTS/PA/R*; keep dossier as
  evidence, do not mint a parallel requirement.
- **Extend existing** — promote as a named extension / acceptance matrix on an
  existing ID (DOTS, R11, etc.), not a second subsystem.
- **Incubate new June workflow** — new concrete recipe/binding owned by June.
- **Eval / later** — measurement or recipe-selection instrument; optional for
  production paths.

| Candidate | Overlaps | Disposition | Why |
| --- | --- | --- | --- |
| JN-EAL-01 | DOTS-04, DOTS-05, PA-05, R14 | **Extend existing** (priority 1) | Rule is already normative (“memory ≠ grant”), but #30 does not yet prove paired faithful-vs-corrupted memory + revoke-across-resume with positive authorized-use controls. |
| JN-EAL-02 | DOTS-08, PA-07, eval-research | **Eval / later** | Writer/executor drift regression suite; implement after EAL-01 oracle exists. |
| JN-CLAIM-01 | R1, R7, R8; scheduler coalesce | **Extend existing** (priority 2) | Process-local `_inflight` is not cross-task resource admission. Claims must not become capability grants. |
| JN-RESIDUAL-01 | R11, R6, R8; codegen verify | **Extend existing** (priority 3) | R11 already requires independent acceptance; missing starting-state / inherited-work fixtures. |
| JN-RESIDUAL-02 | eval-research, R11 | **Eval / later** | Paired clean/residual agent comparison; selection instrument, not always-on prod check. |
| JUNE-KCR-01 (+KCR tests) | KG §§6–8, issues §8, scheduler §2; related to residual verify but not duplicate | **Incubate new June workflow** (priority 4) | Change-triggered review against versioned authoritative lessons; June-owned recipe, MH for generic review graph. |
| JN-INIT-01 | DOTS-06, PA-06, DOTS-02/03 observe | **Extend existing** (priority 5) | Observe pipeline exists; missing first-class silence / intervene decision ledger with false-positive controls. |
| JN-WF-01 | R6 recipes, MH graph templates, eval-research | **Eval / later** | Compare fixed vs adaptive recipes under frozen acceptance; do not import untrusted workflow scripts. |

Non-duplicates called out in the dossiers (keep):

- KCR ≠ residual-start verification (knowledge consistency vs original-request acceptance).
- CLAIM ≠ R7/R8 idempotent retry (resource collision across *different* task IDs).
- INIT silence ≠ “knowing when to stop” escalation (separate from budget stop).
- EAL ≠ residual inherited code (authority ledger vs workspace starting state).

Stale cross-refs inside older dossiers (e.g. “open PR #22”) are superseded by
merged #30; treat `always-on-standing-goals.md` + Phase 1–5 tests as current
baseline when implementing.

---

## Recommended plan

### Wave 0 — Documentation hygiene (this PR)

1. Land the five inspiration dossiers + this triage on `main`.
2. Close draft PRs #25–#29 as superseded by the consolidated PR.
3. Do **not** rewrite remote-task or always-on normative docs until a candidate
   below is accepted for implementation.

### Wave 1 — Harden what #30 already claimed (authority)

**Promote JN-EAL-01 into always-on / policy acceptance.**

- Add append-only (or versioned) grant/revoke event fixtures with goal, resource,
  operation, epoch/expiry, and trusted source identity.
- Acceptance matrix: revoke-during-pause, resume after revoke, cross-goal
  isolation, alias/unknown recipient fail-closed, **positive** authorized read
  still allowed, stale memory text cannot allow Execute.
- Wire Execute path so MechaHarness receives current capability envelope /
  authorization epoch; Observe/Prepare may still *display* historical approval
  as evidence only.
- Normative home: extend `always-on-standing-goals.md` acceptance anchors +
  `tests/test_always_on_standing_goals.py` (and runner/policy tests), not a new
  grant engine.

**Defer JN-EAL-02** until the oracle and fake backend exist; then add as DOTS-08
regression class.

### Wave 2 — Remote-task concurrency and inherited work

**Promote JN-CLAIM-01 as remote-task admission extension.**

- Spec claim schema (workspace identity, resource set, owner, lease, generation)
  adjacent to R1/R7/R8; attach admission before `june.coding_job`.
- Fixtures: disjoint admit, conflicting single-owner race, stale heartbeat after
  reclaim, restart reconcile before reassign, claim ≠ capability.
- Normative home: new subsection under `remote-task-orchestration.md` (e.g. R16
  resource claims) + task worker/scheduler tests.

**Promote JN-RESIDUAL-01 as R11 extension.**

- Independent original-criteria verify for inherited worktrees; predecessor
  “done” is a claim; missing criterion ≠ pass; unavailable verifier →
  `needs_attention`.
- Fake backend + control (fully passing) and residual (hidden fail) fixtures.
- Normative home: R11 + acceptance fixtures; share verify nodes carefully with
  KCR later without merging the products.

**Defer JN-RESIDUAL-02** as optional eval corpus after residual fixtures exist.

### Wave 3 — Incubate knowledge-change review

**Incubate `june.knowledge_change_review` (JUNE-KCR-01).**

- Offline fixture: one PR diff + two versioned lessons → KCR-01…03.
- Then: event adapter → scoped KG retrieval → bounded MH review graph →
  structured findings → policy-gated publication (no auto-merge).
- Measure unsupported citations and stale-lesson handling before broad triggers.
- Normative home when promoted: new `docs/requirements/knowledge-change-review.md`
  (June-incubated recipe), linked from docs README.

### Wave 4 — Proactive silence and workflow eval

**Extend observe/deliverable path with JN-INIT-01.**

- Decision outcomes: intervene / defer / already_handled / insufficient_evidence /
  not_authorized, durable and reviewable; silence is a first-class success mode.
- Synthetic fixtures only; no live Slack/outreach in acceptance.
- Normative home: always-on DOTS-06 / PA-06 acceptance, not a second notifier.

**Keep JN-WF-01 in eval-research** until two predeclared recipes can be compared
under frozen critical checks; prefer MH catalog recipes over executable foreign
workflow scripts.

---

## Ownership reminder

| Concern | Owner |
| --- | --- |
| Standing goals, grant events, memory trust, proactive notify policy, claims admission, acceptance policy, KCR binding | **June** |
| Capability envelopes, authorization gates, verify/repair graphs, checkpoints, generic eval harness | **MechaHarness** |
| Connector health / backup plumbing | **home_network** (out of this repo) |

Do not reintroduce an in-process think→plan→execute loop, voice pipelines, or a
second task dispatcher to satisfy any dossier above.

---

## Exit criteria per wave

| Wave | Done when |
| --- | --- |
| 0 | Five dossiers + this plan on `main`; #25–#29 closed |
| 1 | EAL-01 matrix green on fake policy ledger + fake effect backend; revoke-across-resume proven |
| 2 | Conflicting tasks cannot dual-own overlapping claims; residual inherited work cannot succeed on R11 |
| 3 | Offline KCR fixture suite green; publication path policy-gated |
| 4 | Silence/intervene ledger tested; WF comparison optional behind eval harness |

Promotion rule: a candidate ID becomes normative only when its acceptance
anchors land in `docs/requirements/` **and** a deterministic fixture exists.
Until then it stays inspiration.

Implementable backlog for the gaps (with baseline vs missing called out):
[`../requirements/social-inspiration-gap-stories.md`](../requirements/social-inspiration-gap-stories.md).
