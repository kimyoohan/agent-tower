# Examples

This directory contains a ready-to-run synthetic workspace (`examples/synthetic-workspace`) and real MCP JSON-RPC 2.0 call payloads (`examples/mcp-requests/sample-calls.jsonl`).

## Try the Synthetic Workspace

```bash
# 1. Verify program definitions and build CATALOG.md + dashboard.html into a temp copy
python -c "import shutil, tempfile; d = tempfile.mkdtemp(); shutil.copytree('examples/synthetic-workspace', d, dirs_exist_ok=True); print(d)"

# 2. Query symbols in the synthetic Python service with codesym
codesym defs apply_delta --root examples/synthetic-workspace --json
codesym exec "return sym.outline('sample-service/app.py');" --root examples/synthetic-workspace
```
