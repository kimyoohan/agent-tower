# Security and Privacy

This document maps every security, isolation, and privacy claim made in `agent-tower` directly to the source files that enforce it, and lists known boundaries that are **not** claimed.

## 1. Claim-to-Code Verification Table

| Claim | Enforcing File & Symbol | Automated Test / Verification |
| --- | --- | --- |
| `agent-tower init` never overwrites an existing `agent-tower.toml` | `cli/src/io.rs` (`write_init_config` using `OpenOptions::create_new(true)`) | `cli/tests/cli_integration.rs` (`init_creates_versioned_toml_and_refuses_overwrite`) |
| `agent-tower register` is dry-run by default and validates JSON/TOML before & after atomic `--apply` | `cli/src/main.rs` (`handle_register`), `cli/src/io.rs` (`atomic_apply_client_config`) | `cli/tests/cli_integration.rs` (`register_dry_run_apply_broken_config_and_crash_recovery`) |
| `tower` runs in local-only mode by default (`local_only = true`) and binds HTTP to `127.0.0.1` | `packages/tower/config.py` (`DEFAULT_CONFIG`), `packages/tower/tower.py` (`local_only_enabled`, `serve`) | `packages/tower/tests/test_tower.py` |
| `tower` `/files/` endpoint blocks sensitive credential/env filenames and paths outside registered roots | `packages/tower/programs.py` (`SENSITIVE_NAME`, `file_allowed`) | `packages/tower/programs.py:317-335` |
| `super-prompt-iso` excludes `user-env.md` even when loading a custom skill directory | `packages/super-prompt-iso/core.py` (`load_pure_super_prompt_rules`) | `packages/super-prompt-iso/tests/test_super_prompt_iso.py` (`test_loads_bundled_pure_rules_and_excludes_user_env`) |
| `super-prompt-iso` disables built-in CLI tools, MCP servers, and user `CLAUDE.md` in headless Claude mode | `packages/super-prompt-iso/runner.py` (`_run_claude_isolated`: `--tools ""`, `--setting-sources local`, `--strict-mcp-config`) | `packages/super-prompt-iso/runner.py:139-163` |
| `codesym` core crate performs zero filesystem, network, or environment I/O | `packages/codesym/crates/core/src/*.rs` | Verified by ripgrep/AST audit (`0` occurrences of `std::fs`, `std::net`, `std::env`) |
| `codesym` resets JS global state per call, blocks `require`/`import`, caps loops/recursion/code/output, and blocks `.env*` & path traversal | `packages/codesym/crates/mcp/src/sandbox.rs`, `packages/codesym/crates/app/src/security.rs` | `packages/codesym/crates/mcp/tests/integration_suite.rs` (`sandbox_isolation_enforces_all_seven_guards_and_context_reset`) |
| Public repository contains zero hardcoded drive paths, user homes, real emails/phones, API tokens, `.env` files, or EXIF metadata | `scripts/sanitize/scan.py` + `scripts/sanitize/rules.toml` | `python scripts/sanitize/scan.py` + `.github/workflows/secret-scan.yml` |

## 2. Explicit Non-Guarantees

1. **No OS Kernel / Container Sandbox**: Neither `super-prompt-iso` nor `tower` places child processes inside Linux namespaces, `seccomp`, macOS Seatbelt, or Windows AppContainer. Do not run untrusted binaries or untrusted `programs/*.json` definitions.
2. **Local Loopback Trust Model**: When `tower.py serve` is running on `127.0.0.1:8790`, other processes running as the same local user on the same machine can reach `127.0.0.1:8790` without authentication. Do not expose `tower.py serve` on `0.0.0.0` or untrusted multi-tenant hosts.
3. **Audit Logs Store Script Hashes, Not Raw Secrets**: `codesym` records SHA-256 hashes, byte lengths, and elapsed milliseconds of `execute` scripts in the user's local cache directory (`crates/app/src/audit_log.rs`), keeping repository directories untouched.

## 3. Running the Sanitization Scanner Locally

Keep any personal sensitive-term denylist **outside** the repository and pass its path via `AGENT_TOWER_DENYLIST`:

```bash
AGENT_TOWER_DENYLIST=/path/outside/repo/denylist.txt python scripts/sanitize/scan.py
```

If someone mistakenly places the denylist file inside the repository tree, `scan.py` aborts with exit code `2`.
