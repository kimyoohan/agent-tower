# Security Policy

## Supported Versions

| Version | Supported |
| --- | --- |
| `0.2.x` | Yes |
| `0.1.x` | Security fixes only |

## Reporting a Vulnerability

- **Private Disclosure Channel**: Submit private vulnerability reports through GitHub Security Advisories at <https://github.com/kimyoohan/agent-tower/security/advisories/new>.
- Do **not** open a public GitHub issue for suspected sandbox escapes, path traversal bypasses, command injection in launcher specs, or credential leakage.
- Include reproduction steps, affected package (`cli`, `packages/tower`, `packages/super-prompt-iso`, or `packages/codesym`), and impact assessment.

## Verified Security Boundaries

Please review `docs/en/security-and-privacy.md` (or `docs/ko/security-and-privacy.md`) for an exact line-by-line mapping between security claims and source code enforcement:

1. **`codesym` JavaScript Sandbox (`packages/codesym/crates/mcp/src/sandbox.rs`)**:
   - Evaluates user code inside a fresh `boa_engine` (`=0.22.0`) `Context` per request using `IdleModuleLoader` (no ES module imports, no Node/Web APIs, no filesystem writes, no network sockets, no process environment access).
   - Enforces path containment (`packages/codesym/crates/app/src/security.rs`) and denies reading `.env*`, `*.pem`, `*.key`, `id_rsa*`, `*.pfx`, `.secrets`, and `auth.json`.
2. **`super-prompt-iso` Context Isolation (`packages/super-prompt-iso/runner.py`)**:
   - Isolates prompt-generation context at the CLI subprocess layer (`--tools ""`, `--strict-mcp-config`, empty temporary working directory, pure methodology rules only).
   - **Important non-guarantee**: `super-prompt-iso` is **not** an OS kernel, container, or VM sandbox. The invoked `claude` or `codex` CLI runs under the current OS user account and makes outbound HTTPS calls to its configured LLM provider.
3. **`tower` Local Server & Whitelisted Launchers (`packages/tower/tower.py`, `launch.py`, `programs.py`)**:
   - Binds HTTP server strictly to `127.0.0.1` (loopback) by default and runs with `local_only = true`.
   - Executes only whitelisted steps declared in `programs/*.json` or `launchers.json` (`shell=False` argument arrays) and refuses serving sensitive filenames over `/files/`.
