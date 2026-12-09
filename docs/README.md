# June documentation

- **[Developer blog inspiration](inspiration/dev-blog-inspiration.md)** — living
  design notes and MUST/SHOULD/MAY requirements for June as a MechaHarness
  client (Agentic Recipe vocabulary).
- **[Remote task orchestration](requirements/remote-task-orchestration.md)** —
  bootstrap requirements for durable remote tasks.
- **[MechaHarness host friction](requirements/mechaharness-host-friction.md)** —
  June-sourced asks for a more readable MH host API.
- **[pyiv DI asks](requirements/pyiv-di-asks.md)** — pull-based DI promotion
  backlog shared with MechaHarness.
- **[Codegen integration suite](requirements/codegen-integration.md)** —
  containerized `june.codegen` / `.refine` / `.package` recipe E2E
  (offline DI completers + live JuneSpark; stdlib-only generated code).
- **[Imagegen integration suite](requirements/imagegen-integration.md)** —
  incubating `june.imagegen` against ComfyUI (Flux2 / Qwen Image).
- **[Interactive chat + channels](requirements/interactive-chat-channels.md)** —
  channel-agnostic `june.chat` recipe, `generate_image` tool, REST/console fronts.
- **[Recipe authoring studio](requirements/recipe-authoring-studio.md)** —
  Unchartable flowchart authoring services for incubating June recipes.
- **[Unchartable skin integration](requirements/svg-skin-pack.md)** — installed
  library artwork, runtime, fonts and June’s semantic bindings.
- **[Eval research brief](inspiration/eval-research.md)** — application-level
  evaluation research handoff.
- **[OpenAI Dots always-on inspiration](inspiration/openai-dots-always-on-agent-inspiration.md)** —
  standing goals, Observe/Prepare/Execute, authorization revocation.
- **[Personal agent reliability inspiration](inspiration/personal-agent-reliability-inspiration.md)** —
  constitution, memory freshness, earned autonomy, proactive observations.
- **[Always-on standing goals](requirements/always-on-standing-goals.md)** —
  synthesis requirements map (DOTS + PA → June modules/phases).
- **[Social-inspiration triage plan](inspiration/social-inspiration-triage-plan.md)** —
  consolidated triage of draft PRs #25–#29 vs DOTS/PA/R* and a phased plan.
- **[Social-inspiration gap stories](requirements/social-inspiration-gap-stories.md)** —
  user stories for diffs vs landed always-on / remote-task implementation.
- **[Cursor knowledge-change review](inspiration/cursor-agent-sdk-knowledge-change-review.md)** —
  change-triggered review against versioned authoritative lessons (JUNE-KCR-01).
- **[Residual-start verification](inspiration/trouble-residual-start-2026-10-29.md)** —
  inherited-work / starting-state robustness candidates (JN-RESIDUAL-01/02).
- **[EAL memory authority](inspiration/trouble-permission-memory-and-authority-laundering-2026-11-03.md)** —
  memory must not authorize action (JN-EAL-01/02 → DOTS-04/05).
- **[Durable work claims](inspiration/trouble-agenthaven-durable-work-claims-2026-11-10.md)** —
  cross-task resource admission candidates (JN-CLAIM-01).
- **[Proactive silence + workflow eval](inspiration/trouble-proactive-and-adaptive-workflow-2026-11-17.md)** —
  intervene/silence ledger and adaptive workflow comparison (JN-INIT-01, JN-WF-01).
- **[README](../README.md)** — project overview and setup.
- **[AGENTS.md](../AGENTS.md)** — guidance for agents working in this repo.

Companion harness documentation lives in the
[mechaharness](https://github.com/rl337/mechaharness) repository. Floor:
`mechaharness>=0.5.0` (requires `pyiv>=1.1.0`).
