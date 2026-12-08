# AGENTS.md — `agent-tower` Monorepo Guide for AI Coding Agents

Single source of architectural truth for AI agents working inside `agent-tower`.

## 1. Monorepo Architecture

```text
agent-tower/
├── Cargo.toml / Cargo.lock         # Rust 2024 workspace (exact =x.y.z pinned dependencies)
├── cli/                            # `agent-tower` CLI (small-tool single crate: core / io / main)
├── packages/
│   ├── tower/                      # Python stdlib local control tower + stdio MCP (`mcp_server.py`)
│   ├── super-prompt-iso/           # Python stdlib context-isolated Super-Prompt MCP + pure methodology
│   └── codesym/                    # Rust + Boa JS (=0.22.0) 2-Tool Code Mode symbol MCP (`crates/{core,app,mcp,cli}`)
├── docs/en/ · docs/ko/             # Bilingual documentation mirrors (enforced by check_docs_parity.py)
├── docs/ROADMAP.md · ROADMAP.ko.md # Prioritized v0.2+ Super-Prompt & Agent Tower roadmap
├── examples/                       # Synthetic workspace + MCP JSON-RPC request/response fixtures
├── scripts/sanitize/               # PII/secret/path/EXIF scanner + EN/KO doc parity checker
└── .github/workflows/              # ci.yml, secret-scan.yml, release.yml (manual dispatch)
```

## 2. Build, Test, and Audit Commands

```bash
# Rust workspace
cargo fmt --check
cargo clippy --all-targets -- -D warnings
cargo test
cargo build --release

# Python stdlib packages
python -m unittest discover -s packages/tower/tests -v
python -m unittest discover -s packages/super-prompt-iso/tests -v

# Sanitization & Bilingual Docs Parity
python scripts/sanitize/scan.py
python scripts/sanitize/check_docs_parity.py
```

## 3. Non-Negotiable Invariants

1. **Zero Personal Data or Hardcoded Paths**: `python scripts/sanitize/scan.py` must return `0` findings at all times. Never store personal denylist terms inside the repository; pass external denylists via `AGENT_TOWER_DENYLIST`.
2. **Rust Purity & Size Limits**:
   - Every `.rs` file must stay `<= 400` lines; functions `<= 60` lines.
   - `cli/src/core.rs` and `packages/codesym/crates/core` must perform zero filesystem, network, or environment I/O.
   - `.unwrap()`, `.expect()`, `panic!`, `unsafe`, and custom `macro_rules!` are forbidden outside test blocks.
3. **Destructive Config Safety**: Client config edits (`agent-tower register`) must remain dry-run by default and perform backup + temp write + atomic rename + post-write parse verification when `--apply` is passed.

## 4. Signals to Escalate Structure

- **`cli` (`agent-tower`)**: Currently a 3-command small tool (`init`, `register`, `doctor`). If subcommands grow past 4 or acquire persistent background state, split `cli/` into workspace crates (`tower-cli-core`, `tower-cli-app`, `tower-cli`).
- **`packages/codesym`**: Escalate from embedded syntax/identifier matching to an optional SCIP or on-demand LSP crate only when receiver-type disambiguation across 50,000+ files becomes necessary.
