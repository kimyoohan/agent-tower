#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Zero-dependency stdio JSON-RPC 2.0 MCP server for Agent Tower (`packages/tower`).

Exposes read-only lookup and offline verification tools to Claude Code, Codex, and Antigravity:
- `tower_find`: Search registered programs by keyword or category.
- `tower_handoff`: Query `HANDOFF.md` paths and session continuity records.
- `tower_programs`: Inspect one program definition or list all registered programs.
- `tower_verify`: Run offline connection verification (`check_urls=False`).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import catalog
import programs

SERVER_VERSION = "0.2.0"
PROTOCOLS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")

INSTRUCTIONS = (
    "Use tower_find to locate registered programs, tools, and MCP servers in 1 second before "
    "scanning folders manually. Use tower_handoff to inspect prior session continuity notes."
)

TOOLS = [
    {
        "name": "tower_find",
        "description": "Search registered programs, projects, and MCP servers by keyword or group.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Keyword, tag, or MCP server name."},
                "group": {"type": "string", "description": "Optional category group substring filter."},
                "active_only": {"type": "boolean", "description": "Exclude archived entries when true."},
                "limit": {"type": "integer", "minimum": 1, "maximum": 100, "default": 20},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "tower_handoff",
        "description": "Look up HANDOFF.md files and prior session summaries by keyword or program ID.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Project keyword or task topic."},
                "program_id": {"type": "string", "description": "Exact registered program ID."},
                "limit": {"type": "integer", "minimum": 1, "maximum": 50, "default": 10},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "tower_programs",
        "description": "Return detailed steps/panels/links for one program ID, or list all programs.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "program_id": {"type": "string", "description": "Optional program ID for detailed view."},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "tower_verify",
        "description": "Verify filesystem targets, steps, panels, and launchers offline (check_urls=False).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "program_id": {"type": "string", "description": "Optional single program ID to verify."},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "tower_pipeline_status",
        "description": "Inspect readiness of the 2-stage isolated pipeline (super-prompt-iso + prompt-lint + codesym).",
        "inputSchema": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
    },
]


def _text_result(payload: Any) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False, indent=2)}]}


def call_tool(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(arguments, dict):
        raise ValueError("arguments must be a JSON object.")

    if name == "tower_find":
        hits = catalog.search(
            query=str(arguments.get("query", "")),
            group=str(arguments.get("group", "")) or None,
            include_archived=not bool(arguments.get("active_only", False)),
            limit=int(arguments.get("limit", 20)),
        )
        return _text_result({"total": len(hits), "results": hits})

    if name == "tower_handoff":
        res = catalog.find_handoff(
            query=str(arguments.get("query", "")),
            program_id=str(arguments.get("program_id", "")),
            limit=int(arguments.get("limit", 10)),
        )
        return _text_result(res)

    if name == "tower_programs":
        pid = str(arguments.get("program_id", "")).strip()
        if pid:
            prog = programs.get(pid)
            if not prog:
                raise KeyError(f"unknown program_id: {pid}")
            return _text_result({"program": prog, "verify": programs.load_verify().get(pid)})
        return _text_result({"programs": programs.public_list()})

    if name == "tower_verify":
        pid = str(arguments.get("program_id", "")).strip()
        if pid:
            return _text_result({pid: programs.verify_one(pid, check_urls=False)})
        return _text_result(programs.verify_all(check_urls=False))

    if name == "tower_pipeline_status":
        import pipeline

        cs_bin = pipeline._find_codesym_binary()
        return _text_result(
            {
                "ok": True,
                "stage1_super_prompt_iso": (pipeline.SP_ISO_PKG / "server.py").is_file(),
                "stage1_prompt_lint": (pipeline.SP_ISO_PKG / "linter.py").is_file(),
                "stage2_codesym_available": cs_bin is not None,
            }
        )

    raise LookupError(f"Unknown tool: {name}")


def dispatch(message: dict[str, Any]) -> Any:
    method = message.get("method")
    params = message.get("params") or {}
    if not isinstance(params, dict):
        raise ValueError("MCP params must be an object.")

    if method == "initialize":
        ver = params.get("protocolVersion")
        return {
            "protocolVersion": ver if ver in PROTOCOLS else PROTOCOLS[0],
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": "tower", "version": SERVER_VERSION},
            "instructions": INSTRUCTIONS,
        }
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": TOOLS}
    if method == "tools/call":
        try:
            return call_tool(str(params.get("name", "")), params.get("arguments") or {})
        except Exception as exc:
            return {"isError": True, "content": [{"type": "text", "text": str(exc)[:1500]}]}
    if method == "resources/list":
        return {"resources": []}
    if method == "prompts/list":
        return {"prompts": []}
    raise LookupError(f"Unsupported MCP method: {method}")


def serve_stdio() -> None:
    src = sys.stdin.buffer
    dst = sys.stdout.buffer
    while True:
        line = src.readline(16_000_001)
        if not line or len(line) > 16_000_000:
            return
        rid = None
        try:
            msg = json.loads(line.decode("utf-8"))
            if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0":
                raise ValueError("JSON-RPC 2.0 request object required.")
            if "id" not in msg:
                continue
            rid = msg["id"]
            out = {"jsonrpc": "2.0", "id": rid, "result": dispatch(msg)}
        except LookupError as exc:
            out = {"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": str(exc)}}
        except (ValueError, TypeError, json.JSONDecodeError) as exc:
            out = {"jsonrpc": "2.0", "id": rid, "error": {"code": -32600, "message": str(exc)[:400]}}
        except Exception as exc:
            out = {"jsonrpc": "2.0", "id": rid, "error": {"code": -32603, "message": str(exc)[:400]}}
        dst.write((json.dumps(out, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8"))
        dst.flush()


def main() -> None:
    ap = argparse.ArgumentParser(description="Agent Tower stdio MCP server")
    ap.add_argument("--data-dir", default="", help="Optional AGENT_TOWER_DATA_DIR override")
    args = ap.parse_args()
    if args.data_dir:
        os.environ["AGENT_TOWER_DATA_DIR"] = str(Path(args.data_dir).resolve())
    serve_stdio()


if __name__ == "__main__":
    main()
