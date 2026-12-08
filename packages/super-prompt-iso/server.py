#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Zero-dependency stdio MCP server & CLI for context-isolated Super-Prompt generation.

Works across Claude Code, OpenAI Codex CLI, and Antigravity:
- `generate_super_prompt`: Spawns a tool-disabled, MCP-disabled headless CLI subprocess
  in an empty temporary directory with only pure methodology rules + the raw user request.
- `save_super_prompt`: Atomically archives the generated prompt under
  `<work_dir>/prompts/YYYY-MM-DD-<slug>.md` with an `ARCHIVE ONLY` anti-contamination header.
- `isolation_status`: Verifies available CLI engines and bundled pure rule files.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from core import save_prompt_atomically
from linter import lint_prompt
from runner import generate_isolated_super_prompt, get_isolation_status

SERVER_VERSION = "0.2.0"
PROTOCOLS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")

INSTRUCTIONS = (
    "For substantive build, research, analysis, planning, writing, or design tasks, call "
    "generate_super_prompt(request) first with ONLY the user's raw request text (do not mix in "
    "local paths or prior chat history). Optionally archive it via save_super_prompt into "
    "<work_dir>/prompts/, then execute the generated specification directly. Never read or "
    "reference previously archived prompts/*.md files."
)

TOOLS = [
    {
        "name": "generate_super_prompt",
        "description": (
            "Generates a question-free expert execution prompt from the user's raw request inside "
            "a context-isolated CLI subprocess (tools disabled, MCP disabled, empty temp cwd, "
            "global rules excluded). Do not call from subagents or for trivial one-line lookups."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "request": {
                    "type": "string",
                    "description": "The user's raw request verbatim, without local paths or prior chat context.",
                },
                "domain_hint": {
                    "type": "string",
                    "description": "Optional one-line domain hint (e.g., web-app, research, cli).",
                },
                "engine": {
                    "type": "string",
                    "enum": ["auto", "claude", "codex"],
                    "description": "CLI engine selection (default 'auto': claude primary, codex fallback).",
                },
            },
            "required": ["request"],
            "additionalProperties": False,
        },
    },
    {
        "name": "save_super_prompt",
        "description": (
            "Atomically archives a generated super-prompt to <work_dir>/prompts/YYYY-MM-DD-<title>.md "
            "with an ARCHIVE ONLY header. Archived files must never be read back in future tasks."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "work_dir": {
                    "type": "string",
                    "description": "Target workspace directory path (e.g., <WORKSPACE>/my-project).",
                },
                "title": {
                    "type": "string",
                    "description": "Short slug title for the archive filename (e.g., symbol-indexer).",
                },
                "prompt_text": {
                    "type": "string",
                    "description": "The super_prompt Markdown body returned by generate_super_prompt.",
                },
                "engine_used": {
                    "type": "string",
                    "description": "Optional generator engine identifier.",
                },
            },
            "required": ["work_dir", "title", "prompt_text"],
            "additionalProperties": False,
        },
    },
    {
        "name": "isolation_status",
        "description": "Checks isolated CLI engine availability (claude/codex) and pure methodology rule loading.",
        "inputSchema": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
    },
    {
        "name": "lint_super_prompt",
        "description": "Deterministically checks a generated Super-Prompt against 12 structural and isolation rules (zero LLM calls).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "prompt_text": {
                    "type": "string",
                    "description": "Generated Super-Prompt Markdown text to validate.",
                },
                "strict": {
                    "type": "boolean",
                    "default": False,
                    "description": "When true, warnings also cause ok=false.",
                },
            },
            "required": ["prompt_text"],
            "additionalProperties": False,
        },
    },
]


def _encode(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def _text_result(payload: Any) -> dict[str, Any]:
    text = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False, indent=2)
    return {"content": [{"type": "text", "text": text}]}


def call_tool(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(arguments, dict):
        raise ValueError("arguments must be a JSON object.")

    if name == "generate_super_prompt":
        res = generate_isolated_super_prompt(
            request=str(arguments.get("request", "")),
            domain_hint=str(arguments.get("domain_hint", "")),
            engine=str(arguments.get("engine", "auto")),
        )
        return _text_result(res)

    if name == "save_super_prompt":
        saved_path = save_prompt_atomically(
            work_dir=str(arguments.get("work_dir", "")),
            title=str(arguments.get("title", "")),
            prompt_text=str(arguments.get("prompt_text", "")),
            engine_used=str(arguments.get("engine_used", "")),
        )
        return _text_result(
            {
                "ok": True,
                "saved_path": str(saved_path),
                "archive_only": True,
                "note": "Archived as write-only record. Do not read or reference this file in future sessions.",
            }
        )

    if name == "isolation_status":
        return _text_result(get_isolation_status())

    if name == "lint_super_prompt":
        return _text_result(
            lint_prompt(
                prompt_text=str(arguments.get("prompt_text", "")),
                strict=bool(arguments.get("strict", False)),
            )
        )

    raise LookupError(f"Unknown tool: {name}")


def dispatch(message: dict[str, Any]) -> Any:
    method = message.get("method")
    params = message.get("params") or {}
    if not isinstance(params, dict):
        raise ValueError("MCP params must be an object.")

    if method == "initialize":
        version = params.get("protocolVersion")
        return {
            "protocolVersion": version if version in PROTOCOLS else PROTOCOLS[0],
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": "super-prompt-iso", "version": SERVER_VERSION},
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
    source = sys.stdin.buffer
    target = sys.stdout.buffer
    while True:
        line = source.readline(16_000_001)
        if not line or len(line) > 16_000_000:
            return
        rid = None
        try:
            message = json.loads(line.decode("utf-8"))
            if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
                raise ValueError("JSON-RPC 2.0 request object required.")
            if "id" not in message:
                continue
            rid = message["id"]
            result = dispatch(message)
            output = {"jsonrpc": "2.0", "id": rid, "result": result}
        except LookupError as exc:
            output = {"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": str(exc)}}
        except (ValueError, TypeError, json.JSONDecodeError) as exc:
            output = {"jsonrpc": "2.0", "id": rid, "error": {"code": -32600, "message": str(exc)[:400]}}
        except Exception as exc:
            output = {"jsonrpc": "2.0", "id": rid, "error": {"code": -32603, "message": str(exc)[:400]}}
        target.write((_encode(output) + "\n").encode("utf-8"))
        target.flush()


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

    ap = argparse.ArgumentParser(description="Context-isolated Super-Prompt MCP server & CLI")
    ap.add_argument("--status", action="store_true", help="Print JSON status of CLI engines and loaded rules")
    ap.add_argument("--generate", type=str, help="Generate one isolated super-prompt from raw request text")
    ap.add_argument("--engine", type=str, default="auto", choices=["auto", "claude", "codex"])
    ap.add_argument("--save-dir", type=str, default="", help="Optional workspace directory to archive prompt")
    ap.add_argument("--title", type=str, default="task", help="Slug title when archiving")
    ap.add_argument("--json", action="store_true", help="Emit JSON output")
    args = ap.parse_args()

    if args.status:
        print(json.dumps(get_isolation_status(), ensure_ascii=False, indent=2))
        return

    if args.generate:
        res = generate_isolated_super_prompt(request=args.generate, engine=args.engine)
        if args.save_dir:
            saved = save_prompt_atomically(
                work_dir=args.save_dir,
                title=args.title,
                prompt_text=res["super_prompt"],
                engine_used=res["engine_used"],
            )
            res["saved_path"] = str(saved)
        if args.json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print(res["super_prompt"])
        return

    serve_stdio()


if __name__ == "__main__":
    main()
