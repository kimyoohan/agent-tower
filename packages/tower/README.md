# tower — Local-Only Multi-Agent Control Tower & MCP Server

`packages/tower` is a zero-dependency Python 3.10+ registry, session handoff engine, whitelisted program launcher, and single-file HTML dashboard generator shared across Claude Code, OpenAI Codex CLI, and Antigravity.

## What It Solves

Developers running multiple local tools, scripts, and MCP servers across separate AI agent sessions lose context constantly ("Where does that tool live?", "How do I run its self-test?", "What did the previous chat finish and leave next?"). `tower` provides:

- **1-Second Program & MCP Discovery (`find`)**: Every local tool or MCP server is one declarative JSON file under `programs/<id>.json`.
- **Cross-Chat Continuity (`handoff`)**: Indexes `<project>/HANDOFF.md` files and session summaries so any new chat resumes immediately without re-scanning drives.
- **Whitelisted Execution & Connection Verification (`verify` / `step`)**: Verifies every declared folder, script, and launcher offline (`--no-url`), and runs only explicitly declared steps.
- **Offline + Live Single-File Dashboard (`build` / `serve`)**: Compiles `dashboard.html` with spreadsheet filtering, category distribution cards, and optional localhost HTTP API (`127.0.0.1:8790`).
- **Cross-Agent Skill Sync (`sync_skills.py`)**: Mirrors `~/.claude/skills` one-way into `~/.agents/skills` with timestamped backups of removed skills.

## Quick Start

```bash
python packages/tower/tower.py init --dir <WORKSPACE>/tower-data
AGENT_TOWER_DATA_DIR=<WORKSPACE>/tower-data python packages/tower/tower.py verify --no-url
AGENT_TOWER_DATA_DIR=<WORKSPACE>/tower-data python packages/tower/tower.py build
AGENT_TOWER_DATA_DIR=<WORKSPACE>/tower-data python packages/tower/tower.py find tower
```

## MCP Registration Example

```json
{
  "mcpServers": {
    "tower": {
      "command": "python",
      "args": ["<WORKSPACE>/packages/tower/mcp_server.py"]
    }
  }
}
```

## Exposed MCP Tools (`mcp_server.py`)

| Tool | Input Schema | Description |
| --- | --- | --- |
| `tower_find` | `{ "query"?: string, "group"?: string, "active_only"?: boolean, "limit"?: integer }` | Search registered programs and MCP servers by keyword, tag, or category. |
| `tower_handoff` | `{ "query"?: string, "program_id"?: string, "limit"?: integer }` | Look up `HANDOFF.md` paths and recent session summaries. |
| `tower_programs` | `{ "program_id"?: string }` | Inspect steps, panels, and verification state for one program or list all programs. |
| `tower_verify` | `{ "program_id"?: string }` | Run offline connection checks (`check_urls=False`) across registered definitions. |
