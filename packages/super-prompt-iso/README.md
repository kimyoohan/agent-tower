# super-prompt-iso — Context-Isolated Super-Prompt MCP Server

`super-prompt-iso` is a zero-dependency Python 3.10+ stdio MCP server that turns a raw user request into a question-free, domain-calibrated execution specification inside a **tool-disabled, MCP-disabled, empty-directory CLI subprocess**, preventing local workspace files, global agent rules, or prior prompt archives from contaminating prompt design.

## Why Context Isolation Matters

When an AI coding agent drafts its own plan inside a live workspace, it inherits existing folder quirks, old `HANDOFF.md` notes, and global persona files—anchoring the new design to past habits. `super-prompt-iso` separates **Stage 1 (Specification Design)** from **Stage 2 (Workspace Execution)**:

1. **Stage 1 (`generate_super_prompt`)**: Receives **only** the user's raw request string and bundled pure methodology (`methodology/SKILL.md` + `references/{domains,universal,build-standard}.md`), running headless `claude -p` (`--tools ""`, `--setting-sources local`, `--strict-mcp-config`, empty temp cwd) or `codex exec` (isolated temporary `CODEX_HOME`, `--sandbox read-only`, empty temp cwd).
2. **Stage 2 (`save_super_prompt` + Agent Execution)**: Archives the specification write-only to `<WORKSPACE>/prompts/YYYY-MM-DD-<slug>.md` with an `ARCHIVE ONLY` header, and the main coding agent executes the specification with full local tools (such as `codesym`).

## Isolation Guarantees & Honest Boundaries

- **Blocked during Stage 1**: Built-in CLI file/shell tools (`--tools ""`), external MCP servers (`--strict-mcp-config` with empty `mcpServers`), global `CLAUDE.md`/`AGENTS.md`/`GEMINI.md`, any `user-env.md` file, and local project directories.
- **Not a kernel/VM sandbox**: `super-prompt-iso` isolates *LLM context and CLI tool access* via subprocess flags and temporary directories. It does **not** create an OS container, VM, or network firewall; the underlying `claude` or `codex` CLI makes an outbound HTTPS request to its model provider API using your existing CLI authentication.

## Quick Verification

```bash
python packages/super-prompt-iso/server.py --status
python -m unittest discover -s packages/super-prompt-iso/tests -v
```

## MCP Registration Example

```json
{
  "mcpServers": {
    "super-prompt-iso": {
      "command": "python",
      "args": ["<WORKSPACE>/packages/super-prompt-iso/server.py"]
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
