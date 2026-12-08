# Core Control Tower (`packages/tower`)

`packages/tower` is a local-first registry, cross-session handoff index, whitelisted step runner, and single-file HTML dashboard generator for multi-agent developer workstations.

## 1. Configuration (`tower.config.json`)

All workspace-specific settings reside in `<DATA_DIR>/tower.config.json` (scaffolded via `python packages/tower/tower.py init --dir <DATA_DIR>`). No domain names, repository paths, or ownership markers are hardcoded in Python modules.

| Field | Default | Purpose |
| --- | --- | --- |
| `tower_name` | `"Agent Tower"` | Display title in `dashboard.html` and `CATALOG.md` |
| `port` | `8790` | Loopback port (`127.0.0.1`) when running `tower.py serve` |
| `local_only` | `true` | Disables all cloud push/pull/deploy endpoints when `true` |
| `health_urls` | `[]` | Optional `[name, url]` or `{"name", "url"}` list for `tower.py collect` |
| `git_repos` | `[]` | Optional repository paths checked for uncommitted changes during `collect` |
| `process_watchers` | `[]` | Optional `{"match", "tag", "hb_id"}` rules for background process heartbeats |

## 2. Registering a Program (`programs/<id>.json`)

Each tool or project is registered as one declarative JSON file under `<DATA_DIR>/programs/<kebab-id>.json`. `{tower}` expands automatically to the active Tower data root, and `{project}` expands to the program's `project` field.

```json
{
  "id": "my-service",
  "name": "My Local Service",
  "project": "<WORKSPACE>/my-service",
  "group": "Code · CLI · Developer Tools",
  "mcp": "codesym",
  "desc": "Example service with deterministic self-check step.",
  "tags": ["service", "cli", "rust"],
  "steps": [
    {
      "id": "selftest",
      "name": "Run Self-Test",
      "kind": "python",
      "cwd": "{project}",
      "target": "{project}/check.py",
      "args": ["--json"]
    }
  ],
  "verify": "selftest"
}
```

After adding or editing a definition, verify offline links and rebuild the catalog and dashboard:

```bash
AGENT_TOWER_DATA_DIR=<DATA_DIR> python packages/tower/tower.py verify my-service --no-url
AGENT_TOWER_DATA_DIR=<DATA_DIR> python packages/tower/tower.py build
```

## 3. Session Continuity (`HANDOFF.md`)

Placing a `HANDOFF.md` file in any registered project root makes it queryable in under a second via CLI or MCP:

```bash
AGENT_TOWER_DATA_DIR=<DATA_DIR> python packages/tower/tower.py handoff my-service
```

## 4. Cross-Agent Skill Synchronizer (`sync_skills.py`)

`packages/tower/sync_skills.py` mirrors canonical skills from `~/.claude/skills` (override via `AGENT_TOWER_CLAUDE_SKILLS_DIR`) into `~/.agents/skills` (override via `AGENT_TOWER_SHARED_SKILLS_DIR`), backing up removed skill folders into `<DATA_DIR>/state/skill_backups/` before deletion.
