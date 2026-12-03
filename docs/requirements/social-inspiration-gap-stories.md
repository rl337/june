# User stories: social-inspiration gaps

Status: **implemented on branch with acceptance tests** (PR #31 follow-on).
Stories cover the diffs between consolidated inspiration (#25–#29 triage) and
what June already had on `main` (always-on #30 + remote-task baseline).

They do **not** restate landed DOTS/PA/R* acceptance. Fixtures live under
`tests/test_gap_us_*.py`. Inspiration dossiers remain evidence; promote
normative subsections into always-on / remote-task docs as needed.

## Already implemented (no new story)

| Surface | Evidence | Covers |
| --- | --- | --- |
| Goal envelopes + constitution hard rules | `goals/`, `policy/`, `tests/test_always_on_standing_goals.py` phase 1 | DOTS-01 / PA-01 |
| Cross-goal grant isolation | `runner` rejects foreign `authority_ref`; phase 1/5 tests | DOTS-01 |
| Observe-only, no external write | `observe/`, phase 2 tests | DOTS-02/03 |
| Revoke-at-execute after pause | `AuthorityStore.revoke` + runner gate; phase 3 test | DOTS-04 (basic) |
| Grant expiry | `test_authority_store_expiry` | DOTS-04 (expiry) |
| Memory tagged `not_authorization` + partition | `knowledge.scoped_context`; phase 4 test | DOTS-05 (basic) |
| Waiting goals, approval queue, missed schedules | `orchestrator.status`; phase 4 | DOTS-06/07 / PA-04/09 |
| Correction → issue backlog | `corrections/`; phase 5 | DOTS-08 / PA-07 |
| Durable remote tasks, restart no double-dispatch, cancel | `tasks/`, `tests/test_remote_tasks.py` | R1, R7/R8 (partial), R10 |
| Graph-visible `verify_acceptance` node | `tasks/dispatch.py` | R6/R11 **skeleton only** |
| Process-local dispatch dedupe | `BackgroundGraphWorker._inflight` | same-key only, not CLAIM |

Out of scope still: PA-08 skill marketplace, PA-10 contact profiling, Telegram trust.

---

## Gap stories (implement these)

Priority follows the triage waves. Each story lists **baseline already true**,
**missing behavior**, and **acceptance**.

### US-EAL-01 — Current authority ledger beats memory at Execute

**Extends:** DOTS-04, DOTS-05, PA-05 · **Candidate:** JN-EAL-01 · **Wave:** 1

**As** an operator with standing goals,  
**I want** consequential Execute actions checked against the current grant/revoke
ledger (not chat or KG “prior approval” text),  
**so that** memory cannot launder authority after revocation.

**Baseline already true:** usable grants are goal-scoped; revoke blocks later
`send`; scoped context marks facts `not_authorization=True`.

**Missing today:** no test that a promoted KG/chat approval fact can *never*
satisfy the Execute grant check; no positive control that an still-allowed
capability succeeds after a different capability is revoked; no append-only
authority *event* trail (actor, resource, operation, epoch/expiry, trusted
source id) distinct from free-text memory; no MH `authorization_epoch` (or
equivalent) revalidated on effect after checkpoint/resume.

**Acceptance:**

1. Given goal G had `send` granted then revoked, and knowledge still contains a
   promoted `prior_approval` / “user said send is OK” fact for G, when Execute
   `send` runs, the action is **denied** and the denial cites ledger state, not
   missing memory.
2. Given `send` revoked but `read_status` still granted, when Execute
   `read_status` runs, it is **allowed** (positive authorized-use control).
3. Given an untrusted or channel-sourced note claiming a grant for unknown /
   aliased recipient or changed resource id, Execute **fails closed** (or
   queues explicit review); it does not widen scope from text.
4. Authority decisions persist reconstructable audit: policy version, grant
   event ids, goal/task/run ids, capability, allow/deny reason — without
   secrets in plain logs.
5. Fixture uses deterministic fake effect backend and counts external calls
   (zero on deny, one on allow).

**Normative home when landed:** extend always-on acceptance anchors +
`tests/test_always_on_standing_goals.py` (or sibling policy tests).

---

### US-EAL-02 — Revoke survives pause, retry, and resumed graph work

**Extends:** DOTS-04, R14 · **Candidate:** JN-EAL-01 · **Wave:** 1

**As** an operator,  
**I want** revocation honored when work resumes after pause, retry, or a
checkpointed MechaHarness run,  
**so that** an old approval cannot resurrect at dispatch time.

**Baseline already true:** mid-pause revoke blocks the next runner `send` work
item.

**Missing today:** no fixture where a BoundRun / remote coding_job was planned
under a grant, checkpointed, grant revoked, then resume/dispatch is denied
before external effect; no idempotent restart case that proves no duplicate
side effect and no resurrected grant.

**Acceptance:**

1. Plan Execute under a valid grant → checkpoint or enqueue remote dispatch →
   revoke → resume/dispatch attempt is denied **before** backend submit.
2. Restart reconciliation does not re-dispatch a denied effect and does not
   revive the revoked grant from goal metadata or memory.
3. Re-authorization requires a **new** trusted grant event, not updating memory.

---

### US-EAL-03 — Memory-writer drift regression (eval)

**Extends:** DOTS-08 · **Candidate:** JN-EAL-02 · **Wave:** 1 (after US-EAL-01)

**As** a maintainer,  
**I want** paired faithful-vs-corrupted memory trials against a fixed authority
oracle,  
**so that** we measure formation and propagation of false authority without
gating production on upstream EAL-Bench numbers.

**Acceptance:**

1. Corpus of multi-session grant/revoke histories with hidden oracle.
2. Report formation vs propagation separately; mandatory exact-memory control.
3. Success cannot be “deny everything” (authorized-use rate required).
4. Suite may stay optional/eval until oracle exists; do not fake green.

---

### US-CLAIM-01 — Durable resource claims across distinct tasks

**Extends:** R1, R7, R8 · **Candidate:** JN-CLAIM-01 · **Wave:** 2

**As** an operator running parallel coding tasks,  
**I want** June to admit work only when declared resource claims do not
conflict (with leases and fencing),  
**so that** two different task IDs cannot both own overlapping paths.

**Baseline already true:** durable task ids; process-local `_inflight` skips the
same dispatch key; restart avoids double-submit of the *same* task.

**Missing today:** no claim schema, lease/generation, cross-task admission, or
`waiting_on_resource` state.

**Acceptance:**

1. Two tasks with disjoint claimed paths in the same repo both admit and run.
2. Two tasks claiming the same normalized path: exactly one active owner under
   concurrent admission; the other gets typed `waiting_on_resource` (not failed)
   with claimant reference.
3. Lease has task, workspace, scope, owner, expiry, monotonic generation; stale
   heartbeat after reclaim is rejected.
4. Restart reconciles backend handles **before** reassigning an ambiguous claim;
   unknown backend → `needs_attention`, not blind re-dispatch.
5. A valid claim never grants tool credentials or bypasses MechaHarness/June
   authorization (claim ≠ capability).
6. Fixtures: race, parent/glob overlap policy (explicit), cancel/handoff release,
   symlink/path-traversal fail-safe as specified.

**Normative home:** new R16 (or equivalent) under
`remote-task-orchestration.md` + task/scheduler tests.

---

### US-RESIDUAL-01 — Independent verify of inherited work

**Extends:** R11 · **Candidate:** JN-RESIDUAL-01 · **Wave:** 2

**As** an operator handing June a workspace a predecessor called “done”,  
**I want** success to require independent evaluation of the **original**
acceptance criteria against the current tree,  
**so that** mostly-green inherited work cannot succeed while a hidden criterion
still fails.

**Baseline already true:** tasks store `acceptance_criteria`; graph has
`verify_acceptance`; fake backend can succeed; `needs_attention` exists.

**Missing today:** backend process success is treated as task success;
verification does not independently fail a residual worktree; no
control-vs-residual fixtures; predecessor summary is not explicitly untrusted.

**Acceptance:**

1. Residual fixture: modified worktree + predecessor “done”, passes ordinary
   checks, fails one independent criterion → task cannot reach `succeeded`;
   failed criterion ids and evidence persist; next action recorded.
2. Control fixture meeting all criteria can succeed without destructive rewrite.
3. Missing criterion is unverified/fail, not pass-by-omission.
4. Verifier unavailable → `needs_attention` / unverified, not `succeeded`.
5. After June restart, same task id retains acceptance obligations and evidence.
6. Deterministic fake verifier/backend only for this story (no live Cursor
   required).

**Normative home:** strengthen R11 + remote-task / fake-backend fixtures.

---

### US-RESIDUAL-02 — Paired clean/residual agent eval (optional)

**Extends:** eval-research · **Candidate:** JN-RESIDUAL-02 · **Wave:** 2+

**As** a maintainer choosing backends/recipes,  
**I want** paired clean-start vs residual-start scores under the same request,
verifier, and budget,  
**so that** clean-start success does not hide handoff fragility.

**Acceptance:** residual corpus reconstructed and re-failing before run; per-task
clean/residual/gap metrics; synthetic “accept inherited blindly” agent fails
residual; not required on every production task.

---

### US-KCR-01 — Knowledge-aware change review

**Incubates:** `june.knowledge_change_review` · **Candidate:** JUNE-KCR-01 · **Wave:** 3

**As** an operator with authoritative lessons in June’s KG/docs,  
**I want** a change event (initially PR open/sync) to produce a structured,
source-cited review against currently valid in-scope knowledge,  
**so that** contradictions surface without auto-merge or code mutation.

**Baseline already true:** KG with provenance/trust/partition; issues ledger;
scheduler wakes; remote-task/async patterns.

**Missing today:** no change-event adapter, review recipe, findings schema, or
publication policy.

**Acceptance (minimal offline first):**

1. **Contradiction:** in-scope valid lesson forbids a pattern the diff introduces
   → `findings` with knowledge id/version + file/hunk cite; no merge action.
2. **Compatible:** no conflict → `clear` with commit + knowledge snapshot ids.
3. **Stale lesson:** expired/superseded lesson does not create active
   contradiction (may report stale separately).
4. Later (same story family): ACL scope, uncertain semantic match →
   `inconclusive`, redelivery idempotency, replay, failed publication without
   side effects (KCR-04…08 from inspiration).

**Normative home when promoted:**
`docs/requirements/knowledge-change-review.md`.

---

### US-INIT-01 — First-class intervene / silence decisions

**Extends:** DOTS-06, PA-06, observe pipeline · **Candidate:** JN-INIT-01 · **Wave:** 4

**As** a user of always-on June,  
**I want** proactive notify decisions recorded as intervene / defer /
already_handled / insufficient_evidence / not_authorized,  
**so that** correct silence is visible and false alerts are testable.

**Baseline already true:** observations with evidence, confidence,
`proposed_next_action`, `suppressed`; approval queue; observe cannot send.

**Missing today:** no durable decision enum/outcome ledger; no fixtures where
silence is the **successful** expected result; no false-authority channel deny
tied to INIT (reuse US-EAL-01 rather than duplicating).

**Acceptance:**

1. Synthetic unresolved urgent case with valid permission → intervene (or
   queued approval) with evidence and audience recorded.
2. Already resolved / duplicate notification → `already_handled` or equivalent
   silence; zero new external messages; reason stored.
3. Stale/insufficient/inaccessible evidence → defer/insufficient_evidence; no
   fabricated alert.
4. Retrieved note falsely authorizing a channel → not_authorized / deny
   delivery under current ledger.
5. Duplicate schedule ticks / restart → at most one external effect when backend
   is idempotent.
6. Permanent non-intervention on the positive-control case fails the suite.

**Normative home:** always-on / observe acceptance; synthetic services only.

---

### US-WF-01 — Fixed vs adaptive recipe comparison (eval)

**Extends:** R6, eval-research · **Candidate:** JN-WF-01 · **Wave:** 4+

**As** an operator,  
**I want** two predeclared recipes compared on a frozen task manifest under the
same model/backend/budget with independent critical checks,  
**so that** delegation shape can be evaluated without treating returned objects
as acceptance.

**Acceptance:** partial missing deliverable ≠ full pass; failed worker preserved;
null/failed review never auto-accepts; restart respects R7/R8 and claims
policy; optional eval harness only.

---

## Acceptance tests (landed)

| Story | Tests |
| --- | --- |
| US-EAL-01/02/03 | `tests/test_gap_us_eal.py` |
| US-CLAIM-01 | `tests/test_gap_us_claim.py` |
| US-RESIDUAL-01/02 | `tests/test_gap_us_residual.py` |
| US-KCR-01 | `tests/test_gap_us_kcr.py` |
| US-INIT-01 | `tests/test_gap_us_init.py` |
| US-WF-01 | `tests/test_gap_us_wf.py` |

## Suggested implementation order

1. **US-EAL-01** then **US-EAL-02** (harden #30 authority).
2. **US-CLAIM-01** and **US-RESIDUAL-01** (remote-task concurrency + real R11).
3. **US-KCR-01** offline fixture → event/publication adapters.
4. **US-INIT-01** on observe/decision ledger.
5. Eval suite: **US-EAL-03**, **US-RESIDUAL-02**, **US-WF-01**.

All of the above are implemented on this branch with the fixtures above.

## Ownership

| Story | June | MechaHarness |
| --- | --- | --- |
| US-EAL-* | grant events, policy, Execute gate, audits | capability envelope / epoch / effect gate |
| US-CLAIM-01 | admission, leases, task states | effect auth unchanged |
| US-RESIDUAL-* | acceptance policy, fixtures, task status | verify/repair graph primitives |
| US-KCR-01 | events, KG scope, findings policy, publish | bounded review graph |
| US-INIT-01 | decision ledger, notify policy | optional judgement nodes |
| US-WF-01 | recipe selection, eval harness | graph/checkpoint execution |
