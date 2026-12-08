# Architecture

`agent-tower` follows a **One Core + Dual Entrypoints (Human CLI/UI + AI MCP)** design across three complementary packages and one onboarding CLI.

## 1. End-to-End Request Flow

```text
User Request (raw text)
   │
   ├─► Stage 1 · Isolated Specification (`packages/super-prompt-iso`)
   │     • Input: raw request string + pure methodology Markdown only
   │     • Blocked: workspace files, global CLAUDE.md/AGENTS.md, MCP tools, past prompts
   │     • Output: self-contained execution spec (archived write-only to <WORKSPACE>/prompts/)
   │
   └─► Stage 2 · Grounded Workspace Execution (Main Coding Agent)
         ├── `packages/tower` (`tower` MCP / `tower.py` CLI)
         │     • 1-second lookup of registered tools (`programs/*.json`) & `HANDOFF.md`
         │     • Whitelisted step execution + offline target verification
         └── `packages/codesym` (`codesym` 2-Tool Code Mode MCP)
               • `search` -> discover TypeScript signatures of 9 read-only host APIs
               • `execute` -> run sandboxed JS in Boa (`=0.22.0`) over AST/syntax index
```

## 2. Why Two Languages (Rust + Zero-Dependency Python)

- **Rust (Edition 2024)** powers performance-critical, safety-critical binaries (`cli/agent-tower` and `packages/codesym`):
  - Compile-time type guarantees, deterministic `RuntimeLimits` inside `boa_engine`, zero-daemon startup, and atomic config updates.
- **Python 3.11+ (100% Standard Library)** powers local glue and orchestration (`packages/tower` and `packages/super-prompt-iso`):
  - Zero `pip` dependencies means zero broken virtual environments across machines while keeping HTML dashboard templates and subprocess wrappers easy to audit and customize.

## 3. Crate & Module Boundaries

### Pure Core vs. I/O Shell

Both Rust components enforce a strict boundary between pure logic and operating-system I/O:

- `cli/src/core.rs`: Config serialization, JSON/TOML merging, diff generation, and doctor table formatting (`0` imports of `std::fs`, `std::net`, or `std::env`).
- `cli/src/io.rs`: Environment discovery, `.bak-<ts>` backup, `.tmp-<pid>` write + `fs::rename`, and child process stdio JSON-RPC probing.
- `packages/codesym/crates/core`: Symbol model, `SymbolId` newtype, inverted index, and glob matcher (`0` filesystem/network/env imports).
- `packages/codesym/crates/app` & `crates/mcp`: `.gitignore`-aware walker, `syn` + polyglot syntax parsers, incremental SHA-256 cache, path/secret guards, Boa JS sandbox, and stdio JSON-RPC server.

## 4. Why 2-Tool Code Mode for Code Navigation

Traditional code-navigation MCP servers expose 15 to 30 separate tools (`find_symbol`, `find_references`, `read_lines`, `list_files`, ...), consuming thousands of prompt tokens before work begins and forcing multi-turn ping-pong to filter results. `codesym` exposes only `search` and `execute`: the agent writes a 5-line JavaScript loop that queries definitions, filters references by confidence, and returns only the final compact JSON object.
