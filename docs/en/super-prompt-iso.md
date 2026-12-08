# Context-Isolated Super-Prompt MCP (`packages/super-prompt-iso`)

`packages/super-prompt-iso` generates domain-calibrated execution specifications in a separate headless CLI subprocess before the main coding agent touches workspace files.

## 1. Code-Verified Isolation Mechanism

Every claim below corresponds directly to `packages/super-prompt-iso/core.py` and `packages/super-prompt-iso/runner.py`:

### What Is Passed Into the Generator Subprocess

1. **Pure Methodology Rules (`core.py:load_pure_super_prompt_rules`)**:
   - `ISOLATION_PREAMBLE` plus `methodology/SKILL.md`, `methodology/references/domains.md`, `methodology/references/universal.md`, and `methodology/references/build-standard.md`.
   - Hard filename filter (`if path.name.lower() == "user-env.md": continue`) guarantees any `user-env.md` file is skipped even when `SUPER_PROMPT_SKILL_DIR` points to a custom folder.
2. **User Payload (`core.py:build_user_payload`)**:
   - Only the `request` string and optional `domain_hint` string passed to `generate_super_prompt`.
3. **Minimal OS Environment Allowlist (`runner.py:SAFE_ENV_KEYS`)**:
   - Standard OS runtime paths (`PATH`, `HOME`/`USERPROFILE`, `TEMP`/`TMPDIR`, locale, TLS certificate env vars, and optional `ANTHROPIC_API_KEY` / `OPENAI_API_KEY`). Arbitrary project environment variables are not inherited.

### What Is Blocked From the Generator Subprocess

1. **Workspace Directory & Past Prompts**:
   - Both runners create a fresh empty `tempfile.TemporaryDirectory` (`work/`) and pass `cwd=str(empty_work)`.
2. **Claude Code Mode (`runner.py:_run_claude_isolated`)**:
   - `--tools ""`: Disables all built-in filesystem, shell, and search tools.
   - `--no-session-persistence` + `CLAUDE_CODE_SKIP_PROMPT_HISTORY=1`: Writes zero chat history.
   - `--setting-sources local`: Resolves settings only from the empty `work/` folder, ignoring user `~/.claude/CLAUDE.md`.
   - `--strict-mcp-config --mcp-config <empty_mcp.json>`: Attaches zero MCP servers.
3. **Codex CLI Mode (`runner.py:_run_codex_isolated`)**:
   - Sets `CODEX_HOME` to a temporary folder containing a minimal `config.toml` (`project_doc_max_bytes = 0`, `skills.include_instructions = false`, `features.plugins = false`, no `[mcp_servers]`).
   - Invokes `codex exec -C <empty_work> --sandbox read-only --skip-git-repo-check`.

## 2. What Is NOT Guaranteed (Honest Boundaries)

- **Not an OS Kernel, Container, or VM Sandbox**: The child `claude` or `codex` binary runs as a normal OS user process. `super-prompt-iso` prevents the LLM from calling tools or auto-loading user context files; it does not defend against a malicious or compromised `claude`/`codex` binary.
- **Caller Discipline Required**: If the calling agent embeds local file paths or secrets inside the `request` argument string itself, the generator will see whatever string was passed.
- **Outbound Model API Network Access**: The headless CLI requires HTTPS connectivity to its configured LLM provider to generate the prompt.
- **Temporary Codex Auth Copy**: When falling back to Codex CLI, `_run_codex_isolated` copies `~/.codex/auth.json` (if present) into the temporary `CODEX_HOME` so authentication succeeds, and `tempfile.TemporaryDirectory` deletes that copy when the call exits.

## 3. Write-Only Archiving (`save_super_prompt`)

`save_super_prompt` writes `<work_dir>/prompts/YYYY-MM-DD-<slug>.md` via a temporary `.tmp_<pid>_*` file and atomic `Path.replace()`, prepending `<!-- ARCHIVE ONLY ... -->` so downstream agents treat archived prompts strictly as audit records rather than future inputs.
