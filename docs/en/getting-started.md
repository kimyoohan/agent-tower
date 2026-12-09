# Getting Started

This guide walks through building `agent-tower` from source, initializing a clean workspace, previewing client MCP configuration changes, and verifying live JSON-RPC handshakes in under five minutes.

## 1. Prerequisites

- **Rust**: Stable toolchain with Edition 2024 support (`rustc --version` >= `1.85`), `cargo`, `rustfmt`, and `clippy`.
- **Python**: Python `3.11+` on `PATH` (`python3 --version` or `python --version`). Both Python packages in this monorepo use only the standard library—no `pip install` or virtual environment is needed.
- **Optional Subscription CLIs**: Locally authenticated `claude` (Claude Code CLI) or `codex` (OpenAI Codex CLI) if you plan to run live `generate_super_prompt` calls through `super-prompt-iso`.

## 2. Build the Workspace

From the cloned `agent-tower` directory:

```bash
cargo build --release --workspace
```

This produces two standalone binaries in `target/release/` (`agent-tower` and `codesym`, with `.exe` on Windows).

## 3. Initialize a Workspace

Create `agent-tower.toml` in your target project directory (or the repository root):

```bash
./target/release/agent-tower init <WORKSPACE> --suite-root .
```

- `init` writes `agent-tower.toml` containing `version = 1` and default `[tower]` and `[mcp.*]` sections.
- If `agent-tower.toml` already exists, `init` exits with code `1` and leaves the existing file untouched.

## 4. Preview and Apply Client MCP Registration

`register` computes the merged configuration for your AI coding client and prints a unified diff without modifying disk unless `--apply` is specified.

### Official Default Client Paths

| Client Flag | `--scope user` (Default) | `--scope project` | Format |
| --- | --- | --- | --- |
| `--client claude-code` | `~/.claude.json` | `<WORKSPACE>/.mcp.json` | JSON (`mcpServers`) |
| `--client codex` | `~/.codex/config.toml` | `<WORKSPACE>/.codex/config.toml` | TOML (`[mcp_servers.<name>]`) |
| `--client antigravity` | `~/.gemini/antigravity/mcp_config.json` | `<WORKSPACE>/.gemini/antigravity/mcp_config.json` | JSON (`mcpServers`) |

### Dry-Run First, Then `--apply`

```bash
# 1. Dry-run diff preview (safe, zero writes)
./target/release/agent-tower register --client claude-code --scope project --workspace <WORKSPACE>

# 2. Apply with automatic timestamped backup (.bak-<unix_ts>) and post-write syntax verification
./target/release/agent-tower register --client claude-code --scope project --workspace <WORKSPACE> --apply
```

You can also target an arbitrary sandbox config file via `--config <FILE>`.

## 5. Run `agent-tower doctor`

Verify that Python, `codesym`, and all three MCP stdio servers answer JSON-RPC 2.0 `initialize` and `tools/list`:

```bash
./target/release/agent-tower doctor --workspace <WORKSPACE>
```

Pass `--json` to any subcommand (`init`, `register`, `doctor`) for machine-readable output in CI scripts.

## 6. Install the Super Prompt Skill (Optional)

To let your agent automatically trigger the 2-stage Super Prompt pipeline once `super-prompt-iso` is registered, copy `packages/super-prompt-iso/methodology` (`SKILL.md` + `references/`) into your skills directory:

```powershell
# Windows (PowerShell)
Copy-Item -Recurse -Force packages\super-prompt-iso\methodology "$env:USERPROFILE\.claude\skills\super-prompt"
Copy-Item -Recurse -Force packages\super-prompt-iso\methodology "$env:USERPROFILE\.agents\skills\super-prompt"
```

```bash
# macOS / Linux
mkdir -p ~/.claude/skills && cp -r packages/super-prompt-iso/methodology ~/.claude/skills/super-prompt
mkdir -p ~/.agents/skills && cp -r packages/super-prompt-iso/methodology ~/.agents/skills/super-prompt
```
