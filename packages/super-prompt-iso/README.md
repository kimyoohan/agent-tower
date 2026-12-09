# super-prompt-iso — Context-Isolated Super-Prompt MCP Server

[한국어 안내 (README.ko.md)](./README.ko.md)

`super-prompt-iso` is a zero-dependency Python 3.10+ stdio MCP server that turns a raw user request into a question-free, domain-calibrated execution specification inside a **tool-disabled, MCP-disabled, empty-directory CLI subprocess**, preventing local workspace files, global agent rules, or prior prompt archives from contaminating prompt design.

## Why Context Isolation Matters

When an AI coding agent drafts its own plan inside a live workspace, it inherits existing folder quirks, old `HANDOFF.md` notes, and global persona files—anchoring the new design to past habits. `super-prompt-iso` separates **Stage 1 (Specification Design)** from **Stage 2 (Workspace Execution)**:

1. **Stage 1 (`generate_super_prompt`)**: Receives **only** the user's raw request string and bundled pure methodology (`methodology/SKILL.md` + `references/{domains,universal,build-standard}.md`), running headless `claude -p` (`--tools ""`, `--setting-sources local`, `--strict-mcp-config`, empty temp cwd) or `codex exec` (isolated temporary `CODEX_HOME`, `--sandbox read-only`, empty temp cwd).
2. **Stage 2 (`save_super_prompt` + Agent Execution)**: Archives the specification write-only to `<WORKSPACE>/prompts/YYYY-MM-DD-<slug>.md` with an `ARCHIVE ONLY` header, and the main coding agent executes the specification with full local tools (such as `codesym`).

## Isolation Guarantees & Honest Boundaries

- **Blocked during Stage 1**: Built-in CLI file/shell tools (`--tools ""`), external MCP servers (`--strict-mcp-config` with empty `mcpServers`), global `CLAUDE.md`/`AGENTS.md`/`GEMINI.md`, any `user-env.md` file, and local project directories.
- **Not a kernel/VM sandbox**: `super-prompt-iso` isolates *LLM context and CLI tool access* via subprocess flags and temporary directories. It does **not** create an OS container, VM, or network firewall; the underlying `claude` or `codex` CLI makes an outbound HTTPS request to its model provider API using your existing CLI authentication.

## Quick Setup (Skill + MCP, No Rust Required)

### 1. Copy the Skill Folder (`SKILL.md` + `references/`)

Copy `packages/super-prompt-iso/methodology` into your agent's skills directory so the agent automatically triggers the 2-stage pipeline:

```powershell
# Windows (PowerShell) — run from repository root
Copy-Item -Recurse -Force packages\super-prompt-iso\methodology "$env:USERPROFILE\.claude\skills\super-prompt"
Copy-Item -Recurse -Force packages\super-prompt-iso\methodology "$env:USERPROFILE\.agents\skills\super-prompt"
```

```bash
# macOS / Linux — run from repository root
mkdir -p ~/.claude/skills && cp -r packages/super-prompt-iso/methodology ~/.claude/skills/super-prompt
mkdir -p ~/.agents/skills && cp -r packages/super-prompt-iso/methodology ~/.agents/skills/super-prompt
```

### 2. Quick Verification

```bash
python packages/super-prompt-iso/server.py --status
python -m unittest discover -s packages/super-prompt-iso/tests -v
```

## MCP Registration Examples

Replace `<AGENT_TOWER_PATH>` with your cloned repository path:

- **Claude Code**:
  ```bash
  claude mcp add super-prompt-iso -- python "<AGENT_TOWER_PATH>/packages/super-prompt-iso/server.py"
  ```
- **Codex** (`~/.codex/config.toml`):
  ```toml
  [mcp_servers.super-prompt-iso]
  command = "python"
  args = ["<AGENT_TOWER_PATH>/packages/super-prompt-iso/server.py"]
  ```
- **Antigravity / Generic MCP JSON** (`~/.gemini/antigravity/mcp_config.json` or `.mcp.json`):
  ```json
  {
    "mcpServers": {
      "super-prompt-iso": {
        "command": "python",
        "args": ["<AGENT_TOWER_PATH>/packages/super-prompt-iso/server.py"]
      }
    }
  }
  ```

## Exposed MCP Tools

| Tool | Input Schema | Purpose |
| --- | --- | --- |
| `generate_super_prompt` | `{ "request": string, "domain_hint"?: string, "engine"?: "auto" \| "claude" \| "codex" }` | Generate a self-contained execution prompt in an isolated headless CLI subprocess. |
| `save_super_prompt` | `{ "work_dir": string, "title": string, "prompt_text": string, "engine_used"?: string }` | Atomically write `<work_dir>/prompts/YYYY-MM-DD-<slug>.md` with an `ARCHIVE ONLY` header. |
| `isolation_status` | `{}` | Report `claude`/`codex` CLI detection and loaded pure methodology rule files. |
| `lint_super_prompt` | `{ "prompt_text": string }` | Run the deterministic `prompt-lint` checker against structural and quality rules. |
