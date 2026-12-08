# codesym — Read-Only Code Symbol & Reference 2-Tool Code Mode MCP Server

`codesym` is a single-binary, daemonless code symbol and reference search engine built in Rust (Edition 2024) with an embedded Boa JavaScript (`=0.22.0`) sandbox. Instead of flooding an AI coding agent's context window with dozens of granular symbol tools, `codesym` exposes **two MCP tools** (`search` and `execute`) following the **2-Tool Code Mode** pattern.

## What It Does

- **2-Tool Code Mode (`search` + `execute`)**: Agents query TypeScript signatures via `search`, then run a short synchronous JavaScript snippet in `execute` to find definitions, trace references, inspect file outlines, and filter results in a single round-trip.
- **Zero-Daemon Startup**: Parses Rust via full `syn` AST (`precision: "ast"`) and Python, TypeScript/TSX, JavaScript, and Go via built-in syntax lexers/block parsers (`precision: "syntax"`), answering `initialize` immediately without background LSP servers.
- **Comment- and String-Aware Reference Filtering**: Excludes identifier matches inside line/block comments, Python triple-quoted docstrings, and JS/TS/Go raw or template strings, tagging each hit with `role` (`call` | `type` | `import` | `ident`) and `confidence` (`high` | `medium` | `low`).
- **Read-Only & Sandboxed Execution**:
  - Source roots are strictly read-only.
  - Every `execute` call runs in a fresh `boa_engine` context with `IdleModuleLoader` (no `import`, `require`, `fetch`, filesystem write, network, or environment variable access).
  - Blocks path traversal (`..`, outside symlinks) and sensitive filenames (`.env*`, `*.pem`, `*.key`, `id_rsa*`, `*.pfx`, `.secrets`, `auth.json`).
  - Enforces script size (`<= 64 KB`), output payload (`<= 256 KB` with automatic `truncated: true`), log lines (`200`), loop limit (`2,000,000`), recursion limit (`128`), stack limit (`8,192`), and wall-clock timeout (`5,000 ms` default, `30,000 ms` maximum).

## Build & Test

From the `agent-tower` workspace root:

```bash
cargo fmt --check
cargo clippy --all-targets -- -D warnings
cargo test
cargo build --release -p codesym-cli
```

## MCP Client Registration Example

```json
{
  "mcpServers": {
    "codesym": {
      "command": "<WORKSPACE>/target/release/codesym",
      "args": ["mcp", "--root", "<WORKSPACE>"]
    }
  }
}
```

Or preview the exact diff automatically with `agent-tower register --client claude-code`.

## Exposed MCP Tools

| MCP Tool | Input Arguments | Description |
| --- | --- | --- |
| `search` | `{ "query"?: string, "limit"?: number }` | Searches the single-source `API_REGISTRY` of 9 read-only JavaScript host APIs and returns TypeScript signatures + examples. |
| `execute` | `{ "code": string, "timeout_ms"?: number }` | Evaluates synchronous JavaScript against the 9 read-only APIs inside an isolated Boa context and returns JSON `{ ok, result, logs, truncated, elapsed_ms, error? }`. |

## Built-In JavaScript Host APIs (9 Read-Only Functions)

| Function | Signature | Description |
| --- | --- | --- |
| `repo.roots` | `repo.roots(): Root[]` | List indexed repository roots |
| `files.list` | `files.list({ glob?, lang?, limit=200 }): FileInfo[]` | List indexed source files |
| `files.read` | `files.read(path, { start?, end? })` | Read line range (max 400 lines; secret filenames blocked) |
| `sym.find` | `sym.find(query, { kind?, lang?, path?, exact=false, limit=50 }): Symbol[]` | Search symbols by name, kind, language, or path |
| `sym.defs` | `sym.defs(name, { lang? }): Symbol[]` | Look up exact definitions by name or `Symbol.id` |
| `sym.refs` | `sym.refs(nameOrId, { path?, limit=200 }): Ref[]` | Trace identifier references outside comments/strings |
| `sym.outline` | `sym.outline(path): OutlineSymbol[]` | Return nested symbol outline tree for one file |
| `text.grep` | `text.grep(pattern, { regex=false, glob?, limit=200 }): Hit[]` | Substring or linear-time regex search |
| `index.status` | `index.status()` | Return indexed file/symbol counts, cache reuse, and parse error stats |

## CLI Quick Reference

```bash
codesym find parse --kind function --lang rust --root <WORKSPACE> --json
codesym defs WorkspaceEngine --root <WORKSPACE> --json
codesym refs find_symbols --root <WORKSPACE> --json
codesym outline packages/codesym/crates/core/src/model.rs --root <WORKSPACE> --json
codesym exec "return index.status();" --root <WORKSPACE>
codesym api
```

Exit codes: `0` success | `1` no matches | `2` invalid input or JS error | `3` internal error.
