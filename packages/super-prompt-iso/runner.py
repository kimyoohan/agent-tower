# -*- coding: utf-8 -*-
"""Isolated subscription CLI runner (Claude Code primary, OpenAI Codex CLI fallback).

Verified process-level isolation mechanisms:
- Spawns inside a freshly created empty `tempfile.TemporaryDirectory` (`work/`).
- Passes only a minimal OS environment allowlist (`SAFE_ENV_KEYS`), stripping custom
  project env vars and credentials not needed by the CLI binary.
- Claude Code mode (`claude -p`):
  - `--tools ""` disables all built-in file/bash/search tools.
  - `--no-session-persistence` prevents writing to user chat history.
  - `--setting-sources local` against the empty temp directory ignores user `~/.claude/CLAUDE.md`
    and project `CLAUDE.md`.
  - `--strict-mcp-config --mcp-config <empty_mcp.json>` blocks all MCP servers.
- Codex CLI mode (`codex exec`):
  - Redirects `CODEX_HOME` to a temporary directory containing only `config.toml`
    (`project_doc_max_bytes = 0`, `skills.include_instructions = false`, `features.plugins = false`,
    zero `[mcp_servers]`) plus a temporary copy of `~/.codex/auth.json` if present.
  - Runs with `--sandbox read-only` and `--skip-git-repo-check` inside `empty_work`.
- All temporary directories (including any temporary `auth.json` copy) are deleted
  automatically when `TemporaryDirectory` exits.
"""
from __future__ import annotations

import glob
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from core import build_user_payload, load_pure_super_prompt_rules

CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0

SAFE_ENV_KEYS = (
    # Windows runtime keys
    "SYSTEMROOT",
    "COMSPEC",
    "WINDIR",
    "PATHEXT",
    "PATH",
    "USERPROFILE",
    "HOMEDRIVE",
    "HOMEPATH",
    "APPDATA",
    "LOCALAPPDATA",
    "PROGRAMFILES",
    "PROGRAMFILES(X86)",
    "TEMP",
    "TMP",
    "NUMBER_OF_PROCESSORS",
    "PROCESSOR_ARCHITECTURE",
    # POSIX runtime keys
    "HOME",
    "USER",
    "LOGNAME",
    "SHELL",
    "LANG",
    "LC_ALL",
    "TMPDIR",
    "XDG_CONFIG_HOME",
    "XDG_CACHE_HOME",
    "XDG_DATA_HOME",
    "SSL_CERT_FILE",
    "SSL_CERT_DIR",
    # Explicit API key pass-through when running headless without interactive OAuth
    "ANTHROPIC_API_KEY",
    "OPENAI_API_KEY",
)


def _minimal_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    env: dict[str, str] = {}
    for k in SAFE_ENV_KEYS:
        v = os.environ.get(k)
        if v is not None:
            env[k] = v
    env["PYTHONUTF8"] = "1"
    env["CLAUDE_CODE_SKIP_PROMPT_HISTORY"] = "1"
    if extra:
        env.update(extra)
    return env


def find_claude_cli() -> str | None:
    override = os.environ.get("SUPER_PROMPT_ISO_CLAUDE_PATH", "").strip()
    if override and Path(override).is_file():
        return override
    for name in ("claude", "claude.exe", "claude.cmd"):
        found = shutil.which(name)
        if found:
            return found
    home = Path.home()
    desktop_bins = sorted(
        glob.glob(str(home / "AppData" / "Roaming" / "Claude" / "claude-code" / "*" / "*" / "claude.exe")),
        reverse=True,
    )
    for m in desktop_bins:
        if Path(m).is_file():
            return m
    candidates = [
        home / ".local" / "bin" / "claude",
        home / ".local" / "bin" / "claude.exe",
        home / "AppData" / "Roaming" / "npm" / "claude.cmd",
        home / "AppData" / "Local" / "Programs" / "claude-code" / "claude.exe",
    ]
    for c in candidates:
        if c.is_file():
            return str(c)
    return None


def _wrap_cmd(binary: str, args: list[str]) -> list[str]:
    if os.name == "nt" and binary.lower().endswith((".cmd", ".bat")):
        return ["cmd", "/c", binary, *args]
    return [binary, *args]


def find_codex_cli() -> str | None:
    override = os.environ.get("SUPER_PROMPT_ISO_CODEX_PATH", "").strip()
    if override and Path(override).is_file():
        return override
    for name in ("codex", "codex.exe", "codex.cmd"):
        found = shutil.which(name)
        if found:
            return found
    prog_files = os.environ.get("ProgramFiles", "").strip()
    if prog_files:
        win_apps = Path(prog_files) / "WindowsApps"
        matches = sorted(
            glob.glob(str(win_apps / "OpenAI.Codex_*" / "app" / "resources" / "codex.exe")),
            reverse=True,
        )
        for m in matches:
            if Path(m).is_file():
                return m
    home = Path.home()
    for cand in (
        home / ".local" / "bin" / "codex",
        home / "AppData" / "Roaming" / "npm" / "codex.cmd",
    ):
        if cand.is_file():
            return str(cand)
    return None


def _run_claude_isolated(
    claude_bin: str,
    system_rules: str,
    user_payload: str,
    timeout_sec: int = 180,
) -> str:
    with tempfile.TemporaryDirectory(prefix="sp_iso_claude_") as tmp_dir:
        tmp = Path(tmp_dir)
        empty_work = tmp / "work"
        empty_work.mkdir()
        empty_mcp = tmp / "empty_mcp.json"
        empty_mcp.write_text(json.dumps({"mcpServers": {}}, ensure_ascii=False), encoding="utf-8")
        sys_prompt_file = tmp / "system_prompt.txt"
        sys_prompt_file.write_text(system_rules, encoding="utf-8")

        cmd = _wrap_cmd(
            claude_bin,
            [
                "-p",
                "--tools", "",
                "--no-session-persistence",
                "--setting-sources", "local",
                "--strict-mcp-config",
                "--mcp-config", str(empty_mcp),
                "--system-prompt-file", str(sys_prompt_file),
            ],
        )

        proc = subprocess.run(
            cmd,
            input=user_payload,
            cwd=str(empty_work),
            env=_minimal_env(),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_sec,
            creationflags=CREATE_NO_WINDOW,
        )
        if proc.returncode != 0:
            err = (proc.stderr or proc.stdout or "").strip()[:600]
            raise RuntimeError(f"Claude isolated execution failed (exit {proc.returncode}): {err}")
        out = (proc.stdout or "").strip()
        if not out:
            raise RuntimeError("Claude isolated execution returned empty output.")
        return out


def _run_codex_isolated(
    codex_bin: str,
    system_rules: str,
    user_payload: str,
    timeout_sec: int = 240,
) -> str:
    real_codex_home = Path.home() / ".codex"
    auth_src = real_codex_home / "auth.json"

    with tempfile.TemporaryDirectory(prefix="sp_iso_codex_") as tmp_dir:
        tmp = Path(tmp_dir)
        iso_home = tmp / "codex_home"
        empty_work = tmp / "work"
        iso_home.mkdir()
        empty_work.mkdir()

        if auth_src.is_file():
            shutil.copy2(auth_src, iso_home / "auth.json")

        minimal_cfg = (
            "project_doc_max_bytes = 0\n"
            'model_reasoning_effort = "high"\n'
            "\n"
            "[skills]\n"
            "include_instructions = false\n"
            "\n"
            "[features]\n"
            "plugins = false\n"
        )
        (iso_home / "config.toml").write_text(minimal_cfg, encoding="utf-8")

        out_file = tmp / "last_message.txt"
        combined_prompt = (
            f"{system_rules}\n\n"
            "========================================\n"
            f"{user_payload}\n"
        )

        cmd = _wrap_cmd(
            codex_bin,
            [
                "exec",
                "-C", str(empty_work),
                "--sandbox", "read-only",
                "--skip-git-repo-check",
                "-o", str(out_file),
                "-",
            ],
        )

        proc = subprocess.run(
            cmd,
            input=combined_prompt,
            cwd=str(empty_work),
            env=_minimal_env({"CODEX_HOME": str(iso_home)}),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_sec,
            creationflags=CREATE_NO_WINDOW,
        )

        if out_file.is_file():
            out = out_file.read_text(encoding="utf-8", errors="replace").strip()
            if out:
                return out

        if proc.returncode != 0:
            err = (proc.stderr or proc.stdout or "").strip()[:600]
            raise RuntimeError(f"Codex isolated execution failed (exit {proc.returncode}): {err}")

        out = (proc.stdout or "").strip()
        if not out:
            raise RuntimeError("Codex isolated execution returned empty output.")
        return out


def get_isolation_status() -> dict[str, Any]:
    claude_bin = find_claude_cli()
    codex_bin = find_codex_cli()
    rules_ok = False
    loaded_files: list[str] = []
    rule_error = ""
    try:
        _, loaded_files = load_pure_super_prompt_rules()
        rules_ok = True
    except Exception as exc:
        rule_error = str(exc)

    return {
        "isolated_mode": "subscription_cli_sandbox",
        "claude_cli_found": claude_bin is not None,
        "codex_cli_found": codex_bin is not None,
        "codex_auth_present": (Path.home() / ".codex" / "auth.json").is_file(),
        "rules_loaded": loaded_files,
        "rules_ok": rules_ok,
        "rule_error": rule_error,
        "user_env_excluded": True,
        "tools_disabled_in_generator": True,
        "mcp_disabled_in_generator": True,
    }


def generate_isolated_super_prompt(
    request: str,
    domain_hint: str = "",
    engine: str = "auto",
    timeout_sec: int = 210,
) -> dict[str, Any]:
    """Generates an execution prompt inside a context-isolated CLI subprocess."""
    system_rules, loaded_files = load_pure_super_prompt_rules()
    user_payload = build_user_payload(request=request, domain_hint=domain_hint)

    claude_bin = find_claude_cli()
    codex_bin = find_codex_cli()

    choice = (engine or "auto").strip().lower()
    order: list[tuple[str, str | None]]
    if choice == "claude":
        order = [("claude", claude_bin)]
    elif choice == "codex":
        order = [("codex", codex_bin)]
    else:
        order = [("claude", claude_bin), ("codex", codex_bin)]

    errors: list[str] = []
    for name, binary in order:
        if not binary:
            errors.append(f"{name}: CLI executable not found")
            continue
        try:
            if name == "claude":
                text = _run_claude_isolated(binary, system_rules, user_payload, timeout_sec=timeout_sec)
            else:
                text = _run_codex_isolated(binary, system_rules, user_payload, timeout_sec=timeout_sec)
            return {
                "ok": True,
                "engine_used": name,
                "isolated": True,
                "rules_loaded": loaded_files,
                "super_prompt": text,
            }
        except Exception as exc:
            errors.append(f"{name}: {exc}")

    raise RuntimeError("Isolated super-prompt generation failed — " + " | ".join(errors))
