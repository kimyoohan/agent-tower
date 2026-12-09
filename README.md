# agent-tower

Local-first control tower, context-isolated prompt specification MCP, and 2-Tool Code Mode symbol engine for Claude Code, OpenAI Codex CLI, and Antigravity.

[한국어 문서 (README.ko.md)](./README.ko.md) · [Getting Started](./docs/en/getting-started.md) · [Architecture](./docs/en/architecture.md) · [Security & Privacy](./docs/en/security-and-privacy.md) · [Roadmap](./docs/ROADMAP.md)

## 30-Second Demo

Measured output from running `agent-tower` in a clean workspace (local path prefixes normalized to `<WORKSPACE>`):

```text
$ agent-tower init <WORKSPACE>
Created <WORKSPACE>/agent-tower.toml (version 1)

$ agent-tower register --client claude-code --scope project --workspace <WORKSPACE>
--- <WORKSPACE>/.mcp.json (before)
+++ <WORKSPACE>/.mcp.json (after)
+ {
+   "mcpServers": {
+     "codesym": {
+       "args": [
+         "mcp",
+         "--root",
+         "<WORKSPACE>"
+       ],
+       "command": "<WORKSPACE>/target/release/codesym"
+     },
+     "super-prompt-iso": {
+       "args": [
+         "<WORKSPACE>/packages/super-prompt-iso/server.py"
+       ],
+       "command": "python3"
+     },
+     "tower": {
+       "args": [
+         "<WORKSPACE>/packages/tower/mcp_server.py"
+       ],
+       "command": "python3"
+     }
+   }
+ }
Dry-run only. Re-run with `--apply` to back up and write <WORKSPACE>/.mcp.json.

$ agent-tower doctor --workspace <WORKSPACE>
Agent Tower Doctor: PASS
CHECK                  STATUS   VERSION / TOOLS          DETAIL
--------------------------------------------------------------------------------------
runtime:python         PASS     Python 3.11.9            python3
binary:codesym         PASS     codesym 0.1.0            <WORKSPACE>/target/release/codesym
mcp:tower              PASS     v0.1.0 (4 tools)         initialize + tools/list ok
mcp:super-prompt-iso   PASS     v0.1.0 (3 tools)         initialize + tools/list ok
mcp:codesym            PASS     v0.1.0 (2 tools)         initialize + tools/list ok
```

## 1-Minute Super Prompt Setup (No Rust Required)

If you only want the `super-prompt` skill and context-isolated MCP server (`super-prompt-iso`), you only need **Python `3.10+`** (zero `pip` installs, no Rust build required) and an authenticated `claude` or `codex` CLI.

### 1) Clone and Copy the Skill

Clone the repository and copy the entire `packages/super-prompt-iso/methodology` directory (`SKILL.md` + `references/`) into your agent's skills directory:

```powershell
# Windows (PowerShell)
git clone https://github.com/kimyoohan/agent-tower.git
cd agent-tower

# For Claude Code
Copy-Item -Recurse -Force packages\super-prompt-iso\methodology "$env:USERPROFILE\.claude\skills\super-prompt"

# For Codex / Antigravity (optional, if you use them)
Copy-Item -Recurse -Force packages\super-prompt-iso\methodology "$env:USERPROFILE\.agents\skills\super-prompt"
```

```bash
# macOS / Linux
git clone https://github.com/kimyoohan/agent-tower.git
cd agent-tower

# For Claude Code
mkdir -p ~/.claude/skills && cp -r packages/super-prompt-iso/methodology ~/.claude/skills/super-prompt

# For Codex / Antigravity (optional, if you use them)
mkdir -p ~/.agents/skills && cp -r packages/super-prompt-iso/methodology ~/.agents/skills/super-prompt
```

### 2) Register the `super-prompt-iso` MCP Server

Register the MCP server in your client (replace `<AGENT_TOWER_PATH>` with the absolute path to your cloned repository):

- **Claude Code** (one-liner):
  ```bash
  claude mcp add super-prompt-iso -- python "<AGENT_TOWER_PATH>/packages/super-prompt-iso/server.py"
  ```
- **Codex** (add to `~/.codex/config.toml`):
  ```toml
  [mcp_servers.super-prompt-iso]
  command = "python"
  args = ["<AGENT_TOWER_PATH>/packages/super-prompt-iso/server.py"]
  ```
- **Antigravity** (add under `mcpServers` in `~/.gemini/antigravity/mcp_config.json`):
  ```json
  "super-prompt-iso": {
    "command": "python",
    "args": ["<AGENT_TOWER_PATH>/packages/super-prompt-iso/server.py"]
  }
  ```

Verify CLI detection and loaded methodology rules:

```bash
python packages/super-prompt-iso/server.py --status
```

### 3) Start Using It

Open a new chat and ask normally:

- **Automatic 2-stage execution**: `"Build a landing page for ..."` → generates an expert specification in an isolated context → archives it to `prompts/` → executes the task end-to-end.
- **Prompt only**: `"Write a super-prompt only for ... (do not execute)"` → outputs the standalone prompt without running the task.

See [`packages/super-prompt-iso/README.md`](./packages/super-prompt-iso/README.md) for full details.

## Installation (Full Monorepo)

Prerequisites: Rust stable toolchain (Edition 2024, `rustc 1.85+`) and Python `3.11+` (standard library only; zero `pip` packages required).

```bash
git clone https://github.com/kimyoohan/agent-tower.git
cd agent-tower
cargo build --release --workspace
./target/release/agent-tower doctor
```

To preview or apply MCP client registration:

```bash
# Preview unified diff without modifying any file
./target/release/agent-tower register --client claude-code
./target/release/agent-tower register --client codex
./target/release/agent-tower register --client antigravity

# Back up existing config (.bak-<timestamp>), write atomically, and re-verify syntax
./target/release/agent-tower register --client claude-code --apply
```

## Three Modules, One Local Workflow

| Package | Runtime | MCP Tools Exposed | Role in the Agent Loop |
| --- | --- | --- | --- |
| [`packages/tower`](./packages/tower/README.md) | Python stdlib (`0` external deps) | `tower_find`, `tower_handoff`, `tower_programs`, `tower_verify`, `tower_pipeline_status` | Local program registry (`programs/*.json`), cross-session `HANDOFF.md` lookup, 2-stage isolated pipeline (`pipeline.py`), offline target verification, skill sync, and single-file `dashboard.html`. |
| [`packages/super-prompt-iso`](./packages/super-prompt-iso/README.md) | Python stdlib + local `claude`/`codex` CLI | `generate_super_prompt`, `save_super_prompt`, `isolation_status`, `lint_super_prompt` | Context-isolated specification generation, deterministic `prompt-lint` checker (`linter.py`), and dual-order blind evaluation harness (`eval/harness.py`). |
| [`packages/codesym`](./packages/codesym/README.md) | Rust 2024 + embedded `boa_engine =0.22.0` | `search`, `execute` (2-Tool Code Mode) | Daemonless read-only symbol/reference index across Rust (`syn` AST), Python, TypeScript/TSX, JavaScript, and Go, queried via sandboxed synchronous JavaScript. |
| [`cli`](./cli/Cargo.toml) (`agent-tower`) | Rust 2024 | Onboarding & Lint CLI (`init`, `register`, `doctor`, `lint`) | Generates `agent-tower.toml`, previews/applies client MCP configs with rollback backups, lints specs deterministically, and verifies live JSON-RPC handshakes. |

## Security & Privacy Principles

- **Local-Only by Default**: `tower` ships with `local_only = true`, binds its optional HTTP server strictly to `127.0.0.1`, and makes zero outbound cloud requests unless explicitly reconfigured by the user.
- **Dry-Run Config Registration**: `agent-tower register` never touches `~/.claude.json`, `~/.codex/config.toml`, or `~/.gemini/antigravity/mcp_config.json` without `--apply`, and aborts before writing if an existing file is malformed.
- **Sandboxed Read-Only Symbol Queries**: `codesym` creates a fresh `boa_engine` context per `execute` call with `IdleModuleLoader`, enforced loop/recursion/stack/wall-clock limits, path traversal checks, and automatic blocking of `.env*`, private keys, and auth files.
- **Honest Isolation Claims**: `super-prompt-iso` isolates *LLM prompt context and CLI tool/MCP access* via subprocess flags and temporary directories (`runner.py`). It is **not** an OS kernel, container, or network sandbox. See [`docs/en/security-and-privacy.md`](./docs/en/security-and-privacy.md) for the complete claim-to-code audit table.

## Supported Platforms & License

- **Platforms**: Windows 11 (primary, verified) and Linux x86_64 (CI verified). macOS is built on a best-effort basis in CI and is not officially supported in `v0.2.0`.
- **License**: Dual-licensed under [`MIT`](./LICENSE-MIT) OR [`Apache-2.0`](./LICENSE-APACHE), at your option.
