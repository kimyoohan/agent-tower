# Contributing to `agent-tower`

Contributions that improve reliability, cross-platform compatibility, security boundaries, or bilingual documentation clarity are welcome.

## Prerequisites

- **Rust**: Stable toolchain supporting Edition 2024 (`rustc 1.85+`), `rustfmt`, and `clippy`.
- **Python**: Python `3.11+` (uses standard-library `tomllib` in `scripts/sanitize/scan.py`; `packages/tower` and `packages/super-prompt-iso` use zero third-party packages).

## Mandatory Pre-PR Verification Loop

Run all four checks from the repository root before submitting a pull request:

```bash
# 1. Rust formatting, strict lints, and workspace tests
cargo fmt --check
cargo clippy --all-targets -- -D warnings
cargo test

# 2. Python package unit tests
python -m unittest discover -s packages/tower/tests -v
python -m unittest discover -s packages/super-prompt-iso/tests -v

# 3. Bilingual EN/KO documentation heading parity
python scripts/sanitize/check_docs_parity.py

# 4. Zero-PII / zero-secret / zero-hardcoded-path sanitization scan
python scripts/sanitize/scan.py
```

## Architectural & Code Standards

1. **Zero Hardcoded Machine Paths or PII**:
   - Never commit drive-letter paths, `/home/<username>` paths, real emails, phone numbers, `.env` files, or compiled binaries. Use `<WORKSPACE>` in documentation examples.
2. **Rust Rules (`cli` and `packages/codesym`)**:
   - Pin dependencies with exact `=x.y.z` versions in the root `Cargo.toml` and commit `Cargo.lock`.
   - Keep every `.rs` file at or below **400 lines** and functions at or below **60 lines**.
   - Never use `.unwrap()`, `.expect()`, `panic!`, `unsafe`, or custom `macro_rules!` outside test code (`#[cfg(test)]` and `tests/`).
   - Keep pure domain crates/modules (`packages/codesym/crates/core` and `cli/src/core.rs`) completely free of `std::fs`, `std::net`, and `std::env`.
3. **Python Rules (`packages/tower` and `packages/super-prompt-iso`)**:
   - Keep runtime packages zero-dependency (Python standard library only) so users can run them immediately without virtual-environment breakage.
4. **Honest Security & Performance Documentation**:
   - Every security or isolation claim in `README*.md` or `docs/` must reference the exact enforcing module and explicitly state what is *not* guaranteed.
   - Whenever you update a document in `docs/en/`, update its counterpart in `docs/ko/` with matching heading hierarchy.

## Dual Licensing

Unless you explicitly state otherwise, any contribution intentionally submitted for inclusion in `agent-tower` shall be dual-licensed under `MIT OR Apache-2.0`, without additional terms or conditions.
