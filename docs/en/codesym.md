# `codesym` — Rust + Boa JS 2-Tool Code Mode Symbol Engine

`packages/codesym` provides daemonless, read-only symbol and reference queries over multi-language repositories through two MCP tools (`search` and `execute`).

## 1. Why Pure-Rust Boa (`boa_engine =0.22.0`)

- **Zero C/C++ Toolchain Friction**: Embedding V8 or C QuickJS bindings requires platform-specific C compilers (`clang`/`libclang`/MSVC CMake) that frequently fail on Windows developer machines. `boa_engine` (`default-features = false`) compiles as 100% pure Rust inside `cargo build --release`.
- **Built-In Deterministic `RuntimeLimits`**: Boa exposes native bytecode-level loop iteration, recursion depth, and value-stack caps directly on `Context::runtime_limits_mut()`, aborting runaway scripts in milliseconds without killing the MCP server process.
- **Zero Ambient I/O Capabilities**: Unlike Node.js or Deno runtimes, a bare `boa_engine::Context` has no `fs`, `net`, `process`, `fetch`, or `require` globals unless explicitly registered by the host.

## 2. Exact Sandbox Limits & Isolation Boundaries

All limits below are enforced in `packages/codesym/crates/mcp/src/sandbox.rs`, `sandbox_support.rs`, and `crates/app/src/security.rs`:

| Boundary | Enforced Value | Source Location |
| --- | --- | --- |
| Fresh JS context per call | New `Context` built & dropped on every `execute` | `crates/mcp/src/sandbox.rs:145` |
| ES module `import` blocking | `IdleModuleLoader` rejects all module loads | `crates/mcp/src/sandbox.rs:150` |
| Strict mode + raw bridge deletion | `"use strict"` + `delete globalThis.__cs_*` before user code | `crates/mcp/src/sandbox.rs:208-215` |
| Maximum input JS size | `65,536` bytes (`64 KB`) | `crates/mcp/src/sandbox_support.rs` (`MAX_CODE_BYTES`) |
| Maximum output JSON payload | `262,144` bytes (`256 KB`), auto-truncated with `truncated: true` | `crates/mcp/src/sandbox_support.rs` (`MAX_RESULT_BYTES`) |
| Console log cap | `200` lines (`MAX_LOG_LINES`), `1,024` bytes/line | `crates/mcp/src/sandbox_support.rs` |
| Loop iteration limit | `2,000,000` iterations (`ErrorKind::Timeout` on breach) | `crates/mcp/src/sandbox.rs:161` |
| Recursion & stack limits | `128` recursion depth, `8,192` stack slots (`ErrorKind::Limit`) | `crates/mcp/src/sandbox.rs:162-163` |
| Wall-clock timeout | `5,000 ms` default, clamped to `1..=30,000 ms` via worker thread deadline | `crates/mcp/src/sandbox.rs:22, 78-99` |
| Path traversal & symlink guard | Canonicalized target must stay inside canonicalized `--root`; `follow_links(false)` | `crates/app/src/security.rs` |
| Blocked secret filenames | `.env`, `.env.*`, `*.pem`, `*.key`, `id_rsa*`, `*.pfx`, `*.p12`, `.secrets`, `auth.json`, `*credentials*` | `crates/app/src/security.rs` |

### Memory Ceiling Note

`boa_engine 0.22.0` enforces value-stack slots (`8,192`), recursion depth (`128`), script bytes (`64 KB`), and output JSON bytes (`256 KB`), rather than a custom OS `GlobalAlloc` heap quota. Very large transient string allocations inside a single loop iteration are bounded indirectly by the loop limit and wall-clock timeout thread.

## 3. Language Parsing Precision

- **Rust (`precision: "ast"`)**: Full `syn =2.0.119` AST visitor extracting functions, methods (`impl` container-aware), structs, enums, traits, type aliases, constants, modules, and fields, paired with `proc-macro2` span locations to strip comments and string literals from references.
- **Python, TypeScript/TSX, JavaScript, Go (`precision: "syntax"`)**: Dedicated comment/string-stripping lexers (`crates/app/src/lexer.rs`) and block/indentation trackers (`parse_python.rs`, `parse_ts_go.rs`).
- **Coordinates**: All `line`, `end_line`, and `col` fields are **1-based Unicode scalar (`char`) offsets**, preserving exact column numbers on non-ASCII/Korean identifiers and UTF-8 BOM + CRLF files.
