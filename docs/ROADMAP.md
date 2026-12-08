# Super-Prompt & Agent Tower Expansion Roadmap

[한국어 로드맵 (ROADMAP.ko.md)](./ROADMAP.ko.md)

This roadmap prioritizes six extensions built around `super-prompt-iso`, `codesym`, and `tower`, ranked by **user impact relative to engineering effort**. The top three items form the **`v0.2` milestone**.

> **Isolation Invariant**: Every roadmap item preserves Stage 1 context isolation. Features that train on, index, or feed previously archived `prompts/*.md` contents back into prompt generation are intentionally excluded because they re-introduce cross-task anchoring and PII drift.

## Summary Ranking & `v0.2` Milestone Selection

| Rank | Milestone | Initiative | Effort | Dependent Modules |
| --- | --- | --- | --- | --- |
| 1 | **`v0.2` (Implemented)** | `prompt-lint` Deterministic Specification Linter (CLI + MCP) | **S** | `packages/super-prompt-iso`, `cli` |
| 2 | **`v0.2` (Implemented)** | Two-Stage Isolated Pipeline (`super-prompt-iso` -> Worker + `codesym`) | **M** | `packages/tower`, `packages/super-prompt-iso`, `packages/codesym` |
| 3 | **`v0.2` (Implemented)** | Blind Super-Prompt Evaluation Harness | **M** | `packages/super-prompt-iso` |
| 4 | `v0.3` | Versioned Domain Quality-Pack Plugins | **M** | `packages/super-prompt-iso` |
| 5 | `v0.3` | GitHub Issue-to-Super-Prompt Action | **S** | `packages/super-prompt-iso`, `.github/workflows` |
| 6 | `v0.4` | Pluggable Generator Backends Benchmarked by Eval Harness | **L** | `packages/super-prompt-iso` |

## 1. `prompt-lint` Deterministic Specification Linter (`v0.2`)

- **Problem**: Even with strong system rules, an LLM generator can occasionally slip in trailing confirmation questions ("Would you like me to proceed?"), unlabelled assumptions, or non-executable verification steps.
- **Proposal**: Build a fast deterministic linter (`prompt-lint`, exposed as both a subcommand and an MCP check) that scores any generated specification against structural invariants: zero question lists, explicit `[Assumption]` / `Unconfirmed` section at the top, concrete failure anti-patterns, and runnable verification commands.
- **User Value**: Catches specification regressions in milliseconds before an execution agent spends minutes running a flawed plan, and enables automated retries when a generated prompt fails a structural rule.
- **Effort**: `S`
- **Dependent Modules**: `packages/super-prompt-iso`, `cli`
- **First Step**: Encode the 12 absolute rules from `methodology/SKILL.md` §5 as pure deterministic checks over Markdown AST headings and regex patterns, with fixture tests covering passing and failing prompts.
- **Success Measurement**: Run `prompt-lint` over a corpus of labeled passing and intentionally broken specifications (missing assumption blocks, injected question lists, vague adjectives) and measure false-positive and false-negative counts on held-out fixtures.

## 2. Two-Stage Isolated Pipeline in Agent Tower (`v0.2`)

- **Problem**: When an orchestrator dispatches a coding task directly to a worker agent inside a large repository, the worker either over-reads irrelevant files or anchors on outdated patterns before defining acceptance criteria.
- **Proposal**: Add a declarative pipeline runner in `tower` that enforces strict two-stage handoff: Stage 1 passes *only* the raw task brief to `super-prompt-iso` (`generate_super_prompt`); Stage 2 hands the resulting specification to an execution worker where `codesym` (`search` + `execute`) supplies exact symbol definitions and references on demand.
- **User Value**: Combines unbiased specification design with surgical symbol-level code navigation while guaranteeing that repository internals never leak into Stage 1 prompt generation.
- **Effort**: `M`
- **Dependent Modules**: `packages/tower`, `packages/super-prompt-iso`, `packages/codesym`
- **First Step**: Add a `pipeline` step kind in `packages/tower/programs.py` that invokes `super-prompt-iso` first, archives the output write-only to `<work_dir>/prompts/`, and passes the in-memory prompt string + `codesym` root to the configured worker CLI.
- **Success Measurement**: Compare total tokens consumed, files read, and test-suite pass rates on a fixed set of multi-file refactoring tasks executed via the two-stage pipeline versus single-stage direct execution.

## 3. Blind Super-Prompt Evaluation Harness (`v0.2`)

- **Problem**: Upgrading methodology rules (`SKILL.md`, `domains.md`, `build-standard.md`) without an isolated benchmark risks overfitting to one example while silently degrading other domains.
- **Proposal**: Create an automated evaluation harness that runs a held-out set of tasks across multiple domains twice in clean temporary environments—once executing the raw user request directly (baseline) and once executing via `super-prompt-iso`—then randomizes A/B order and anonymizes outputs for a separate judge model that grades final artifacts against domain rubrics (explicitly allowing `"undecided"` ties).
- **User Value**: Proves with reproducible blind evidence whether a methodology edit actually improves downstream artifacts rather than merely making prompts longer.
- **Effort**: `M`
- **Dependent Modules**: `packages/super-prompt-iso`
- **First Step**: Build `packages/super-prompt-iso/eval/` with a 12-task seed suite (4 coding, 4 research/decision, 4 writing/UI, plus 3 hidden holdout tasks) and a blind randomized A/B runner that swaps presentation order twice per pair to detect position bias.
- **Success Measurement**: Track blind judge win/loss/undecided counts across both presentation orders and require zero regressions on previously failed test cases before merging changes to `methodology/`.

## 4. Versioned Domain Quality-Pack Plugins (`v0.3`)

- **Problem**: Adding specialized domain rubrics (for example, embedded firmware, medical compliance copy, or financial SQL auditing) directly into `domains.md` increases system-prompt token cost for unrelated tasks.
- **Proposal**: Split domain criteria into versioned, schema-validated TOML/Markdown packs (`methodology/packs/<domain>.toml`) loaded selectively by `domain_hint` or lightweight keyword routing, allowing community contributors to submit domain packs via pull requests.
- **User Value**: Keeps Stage 1 prompt generation fast and compact while letting teams plug in audited industry standards without forking `core.py`.
- **Effort**: `M`
- **Dependent Modules**: `packages/super-prompt-iso`
- **First Step**: Define the pack manifest schema (`version`, `id`, `triggers`, `quality_anchor`, `dimensions`, `anti_patterns`, `verification`) and extract two existing sections of `domains.md` into standalone packs verified by unit tests.
- **Success Measurement**: Measure Stage 1 input token count and generation latency before and after selective pack loading, plus blind eval parity against monolithic `domains.md`.

## 5. GitHub Issue-to-Super-Prompt Action (`v0.3`)

- **Problem**: Open-source issues and internal feature tickets are often one-sentence requests lacking edge-case specifications, forcing maintainers or coding agents into multi-day clarification ping-pong.
- **Proposal**: Provide a reusable GitHub Action that triggers when a maintainer applies the `super-prompt` label to an issue, runs `super-prompt-iso` on the issue title and body alone (zero repository checkout during generation), passes the result through `prompt-lint`, and posts the structured execution specification as an issue comment.
- **User Value**: Turns terse bug/feature tickets into contributor-ready or agent-ready implementation specifications right inside GitHub Issues while keeping human maintainers in control via explicit label gating.
- **Effort**: `S`
- **Dependent Modules**: `packages/super-prompt-iso`, `.github/workflows`
- **First Step**: Author `.github/actions/issue-super-prompt/action.yml` triggered strictly on `issues.labeled` (`label.name == 'super-prompt'`) using minimal `issues: write` permissions and no `actions/checkout` of private workspace data.
- **Success Measurement**: Measure lint pass rate of generated issue comments and median time-to-first-passing-PR on labeled versus unlabeled issues of comparable scope.

## 6. Pluggable Generator Backends (`v0.4`)

- **Problem**: `super-prompt-iso` currently targets locally authenticated `claude` and `codex` subscription CLIs, limiting teams that run local open-weight models or direct HTTPS API endpoints in CI.
- **Proposal**: Introduce a `GeneratorBackend` adapter interface in `runner.py` supporting direct stateless HTTPS providers (Anthropic Messages API, OpenAI Responses API, Gemini API, and local OpenAI-compatible endpoints such as `llama.cpp` / `vLLM`) alongside existing CLI runners, with zero tool definitions attached at the API payload level.
- **User Value**: Enables deterministic CI execution, air-gapped local model deployment, and head-to-head cost/quality comparison across model providers.
- **Effort**: `L`
- **Dependent Modules**: `packages/super-prompt-iso`
- **First Step**: Refactor `runner.py` around a minimal `run_isolated(system_rules, user_payload, timeout_sec)` protocol and add one stateless `urllib.request` OpenAI-compatible HTTP backend with environment-only API key loading.
- **Success Measurement**: Compare `prompt-lint` pass rates, latency, and blind evaluation harness win rates across CLI and HTTP backends on the exact same held-out task suite.
