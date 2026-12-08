# AGENTS.md — `codesym` Maintainer Guide

Technical rules for AI coding agents modifying or extending `packages/codesym`.

## 1. Crate Layout

```text
packages/codesym/
├── run.cmd                     # Windows CLI launcher helper
├── crates/
│   ├── core/                   # Pure symbol model, SymbolId newtype, inverted index (zero fs/net/env I/O)
│   ├── app/                    # .gitignore-aware walker, Rust(syn) & polyglot parsers, atomic cache, security guards
│   ├── mcp/                    # Single-source API_REGISTRY, Boa JS sandbox, stdio JSON-RPC 2.0 server (search + execute)
│   └── cli/                    # Binary entrypoint (`codesym`)
└── tests/fixtures/polyglot/    # Rust, Python, TypeScript, Go, Korean path, and .gitignore fixtures
```

### Invariants
- `crates/core` must never import `std::fs`, `std::net`, or `std::env`.
- Keep every `.rs` file at or under **400 lines** and functions at or under **60 lines** (avoid `utils`, `helpers`, `misc` module names).
- Outside test code (`#[cfg(test)]`, `tests/`), `.unwrap()`, `.expect()`, `panic!`, `unsafe`, and custom `macro_rules!` must remain **0**.
- Expose only **`search`** and **`execute`** at the MCP tool layer.

## 2. Adding a New JS Host API

Edit **`crates/mcp/src/registry.rs`** (`API_REGISTRY`):
1. Implement pure query logic in `crates/core/src/query.rs` and expose a read-only method on `WorkspaceEngine` (`crates/app/src/lib.rs`).
2. Register the `ApiSpec` entry in `API_REGISTRY` (`crates/mcp/src/registry.rs`).
3. Boa namespace bindings, `search`, and `codesym api` (`.d.ts` output) are generated automatically from `API_REGISTRY`.
4. Run `cargo test` from the workspace root and confirm `registry_and_boa_bindings_are_strictly_one_to_one` passes.

## 3. Known Boundaries & Next-Stage Signals

- `sym.refs` uses comment- and string-stripped identifier matching with heuristic `confidence` (`high` | `medium` | `low`), not full compiler type inference.
- Escalate to an optional SCIP index reader or on-demand LSP adapter crate only if receiver-type disambiguation across 50,000+ source files becomes required.
