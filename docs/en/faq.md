# Frequently Asked Questions (FAQ)

## 1. Do I need all three packages (`tower`, `super-prompt-iso`, `codesym`)?

No. Each package runs independently as a standalone stdio MCP server or CLI, while `agent-tower register` wires all three together in one step if you want the complete workflow.

## 2. How does `codesym` differ from LSP-based MCP servers such as Serena?

LSP-based servers spawn persistent language-server daemons (`rust-analyzer`, `pyright`, `gopls`) that provide full compiler type resolution at the cost of multi-gigabyte RAM usage, warm-up delays, and 20+ granular MCP tool schemas. `codesym` trades full compiler type inference for zero-daemon startup, a single Rust binary, and a 2-Tool Code Mode (`search` + `execute`) JavaScript sandbox. When you need exact trait dynamic-dispatch resolution across 100k+ files, pair an LSP; for daily multi-repo agent navigation, `codesym` answers immediately with minimal context tokens.

## 3. Does `super-prompt-iso` require paid API keys?

Not if you already use Claude Code (`claude`) or OpenAI Codex CLI (`codex`) with an active subscription login on your machine. `super-prompt-iso` invokes your installed CLI headlessly (`claude -p` primary, `codex exec` fallback). If running headless without interactive OAuth, standard `ANTHROPIC_API_KEY` or `OPENAI_API_KEY` environment variables are also passed through.

## 4. Why should archived `prompts/*.md` files never be read back?

Reading prior generated prompts into new sessions causes two compounding failures: (1) style and architecture anchoring, where a new project unconsciously copies constraints invented for an unrelated old task, and (2) context contamination across separate domains or clients. `save_super_prompt` writes prompts strictly as human audit records (`ARCHIVE ONLY`).

## 5. What happens if `agent-tower register --apply` is interrupted mid-write?

`atomic_apply_client_config` (`cli/src/io.rs`) first copies your existing config to `<file>.bak-<timestamp>`, writes the new config to `<file>.tmp-<pid>`, calls `sync_all()`, and swaps it via an atomic filesystem rename (`std::fs::rename`). If killed before rename, your original config file and backup remain byte-for-byte intact.
