# Changelog

All notable changes to `agent-tower` are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [0.2.0] - 2026-12-09

### Added

- **`prompt-lint` Deterministic Specification Linter (`cli` + `packages/super-prompt-iso`)**:
  - Native Rust `agent-tower lint <FILE|-> [--strict] [--json]` (`cli/src/lint.rs`, zero I/O, BOM/CRLF normalized, `schema_version: 1`) and Python `packages/super-prompt-iso/linter.py` + MCP tool `lint_super_prompt`.
  - Validates generated execution specifications deterministically in milliseconds with zero LLM calls (question lists, past-prompt references, hardcoded OS paths, secret headers, fact vs. assumption separation, quality anchor, anti-patterns, verification loop, Markdown structure).
- **Two-Stage Isolated Pipeline (`packages/tower/pipeline.py`, `tower.py pipeline`, `tower_pipeline_status`)**:
  - Strictly enforces Stage 1 isolated specification generation (`super-prompt-iso` with raw request only) -> `prompt-lint` gate -> atomic `ARCHIVE ONLY` save -> Stage 2 read-only `codesym` symbol context injection, with `TOWER_WORKER=1` infinite-recursion guard.
- **Blind Super-Prompt Evaluation Harness (`packages/super-prompt-iso/eval/`)**:
  - 12 multi-domain seed tasks (`suite.json`) + 3 held-out regression tasks (`holdout.json`) evaluated via randomized dual-order (`A/B` and `B/A`) blind comparison allowing `"undecided"` ties, detecting `"position_bias_undecided"`, and reporting Wilson 95% confidence intervals.

## [0.1.0] - 2026-12-08

### Added

- **`cli` (`agent-tower` Rust CLI)**:
  - `agent-tower init [DIR]` to scaffold versioned `agent-tower.toml` without overwriting existing configs.
  - `agent-tower register --client <claude-code|codex|antigravity>` with dry-run unified diff preview by default and `--apply` atomic backup (`.bak-<timestamp>`), temp write, rename, and post-write JSON/TOML re-validation.
  - `agent-tower doctor` to verify runtime binaries, versions, and live JSON-RPC 2.0 stdio MCP handshakes (`initialize` + `tools/list`) across all three MCP servers, with `--json` output across all commands.
- **`packages/tower` (Core Control Tower & `tower` MCP Server)**:
  - Zero-dependency Python 3.10+ local program registry (`programs/*.json`), keyword search (`find`), cross-session handoff lookup (`handoff`), offline target verification (`verify --no-url`), single-file dashboard generator (`build_dashboard.py`), cross-agent skill synchronizer (`sync_skills.py`), and stdio MCP server (`mcp_server.py`).
- **`packages/super-prompt-iso` (Context-Isolated Super-Prompt MCP Server)**:
  - Zero-dependency stdio MCP server (`generate_super_prompt`, `save_super_prompt`, `isolation_status`) and bundled pure methodology (`SKILL.md`, `domains.md`, `universal.md`, `build-standard.md`).
- **`packages/codesym` (Rust + Boa JS 2-Tool Code Mode Symbol MCP Server)**:
  - Daemonless read-only symbol/reference engine supporting Rust (`syn` AST), Python, TypeScript/TSX, JavaScript, and Go with `search` + `execute` Boa JS (`=0.22.0`) sandbox.
- **Quality, Sanitization & Documentation**:
  - Bilingual English (`docs/en/`) and Korean (`docs/ko/`) documentation suite, Super-Prompt expansion roadmap (`docs/ROADMAP.md`, `docs/ROADMAP.ko.md`), synthetic workspace examples (`examples/`), automated PII/secret/EXIF sanitizer (`scripts/sanitize/scan.py`), heading parity verifier (`scripts/sanitize/check_docs_parity.py`), and GitHub Actions CI/Security/Release workflows.
