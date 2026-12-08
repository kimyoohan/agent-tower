# -*- coding: utf-8 -*-
"""Two-stage isolated pipeline orchestrator for Agent Tower (`packages/tower/pipeline.py`).

Enforces strict separation between Stage 1 and Stage 2:
- Stage 1 (Isolated Specification): Calls `packages/super-prompt-iso` with ONLY the raw user
  request string (zero workspace files, zero `codesym` output, zero past `prompts/*.md`).
- Stage 1.5 (Deterministic Lint Gate): Runs `prompt-lint` (`linter.py`) on the generated spec.
- Archive Step: Atomically saves the spec write-only to `<work_dir>/prompts/YYYY-MM-DD-<slug>.md`
  with an `ARCHIVE ONLY` header.
- Stage 2 (Grounded Execution Context): ONLY AFTER Stage 1 completes, queries `codesym`
  read-only against `<work_dir>` to supply exact symbol/index context to the execution worker
  (dry-run preview by default; never copies the prompt body into `HANDOFF.md` or tower logs).
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

TOWER_PKG = Path(__file__).resolve().parent
REPO_ROOT = TOWER_PKG.parent.parent
SP_ISO_PKG = REPO_ROOT / "packages" / "super-prompt-iso"


def _find_codesym_binary() -> str | None:
    bin_name = "codesym.exe" if os.name == "nt" else "codesym"
    custom = os.environ.get("AGENT_TOWER_CODESYM_BIN", "").strip()
    if custom and Path(custom).is_file():
        return custom
    for cand in (
        REPO_ROOT / "target" / "release" / bin_name,
        REPO_ROOT / "target" / "debug" / bin_name,
        REPO_ROOT / "packages" / "codesym" / "bin" / bin_name,
    ):
        if cand.is_file():
            return str(cand)
    cargo_td = os.environ.get("CARGO_TARGET_DIR", "").strip()
    if cargo_td:
        for prof in ("release", "debug"):
            cand = Path(cargo_td) / prof / bin_name
            if cand.is_file():
                return str(cand)
    return shutil.which(bin_name)


def _query_codesym_stage2(work_dir: Path, js_code: str) -> dict[str, Any]:
    """Queries `codesym` read-only strictly inside Stage 2."""
    cs_bin = _find_codesym_binary()
    if not cs_bin:
        return {"available": False, "reason": "codesym binary not found"}
    proc = subprocess.run(
        [cs_bin, "exec", js_code, "--root", str(work_dir)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
    )
    raw = (proc.stdout or "").strip()
    try:
        parsed = json.loads(raw) if raw else {}
    except Exception:
        parsed = {"raw_output": raw[:1000]}
    return {
        "available": True,
        "exit_code": proc.returncode,
        "payload": parsed,
    }


def run_two_stage_pipeline(
    *,
    request: str,
    work_dir: str,
    title: str = "pipeline-task",
    domain_hint: str = "",
    engine: str = "auto",
    codesym_js: str = "return index.status();",
    enforce_lint: bool = True,
    dry_run: bool = True,
    mock_spec_text: str | None = None,
) -> dict[str, Any]:
    """Executes Stage 1 (isolated spec + lint + archive) -> Stage 2 (`codesym` context handoff)."""
    if os.environ.get("TOWER_WORKER") == "1":
        return {
            "ok": False,
            "exit_code": 5,
            "stage_failed": "recursion_guard",
            "error": "TOWER_WORKER=1 detected; refusing recursive Stage 1 prompt generation.",
        }
    clean_req = (request or "").strip()
    if not clean_req:
        raise ValueError("request must not be empty")
    wdir = Path(work_dir).resolve()
    if not wdir.is_dir():
        raise FileNotFoundError(f"work_dir does not exist: {wdir}")

    if str(SP_ISO_PKG) not in sys.path:
        sys.path.insert(0, str(SP_ISO_PKG))

    from core import save_prompt_atomically
    from linter import lint_prompt
    from runner import generate_isolated_super_prompt

    # Stage 1: Context-isolated specification generation (ONLY raw request passed)
    if mock_spec_text is not None:
        gen = {
            "ok": True,
            "engine_used": "mock",
            "isolated": True,
            "rules_loaded": ["SKILL.md", "domains.md", "universal.md", "build-standard.md"],
            "super_prompt": mock_spec_text,
        }
    else:
        gen = generate_isolated_super_prompt(
            request=clean_req,
            domain_hint=domain_hint,
            engine=engine,
        )

    spec_text = str(gen.get("super_prompt") or "")
    lint_res = lint_prompt(spec_text)

    if enforce_lint and not lint_res["ok"]:
        return {
            "ok": False,
            "stage_failed": "stage_1_lint",
            "isolated_stage1": True,
            "engine_used": gen.get("engine_used"),
            "lint": lint_res,
            "archive_path": "",
            "stage2_codesym": None,
        }

    # Archive write-only under <work_dir>/prompts/YYYY-MM-DD-<slug>.md
    saved_path = save_prompt_atomically(
        work_dir=str(wdir),
        title=title,
        prompt_text=spec_text,
        engine_used=str(gen.get("engine_used") or "isolated"),
    )

    # Stage 2: Grounded read-only code context supplied ONLY after Stage 1 finished
    cs_ctx = _query_codesym_stage2(wdir, codesym_js)

    # Record concise tower telemetry without copying prompt body
    try:
        import tower

        tower.heartbeat(
            f"pipeline_{title}",
            ok=True,
            detail=f"lint={lint_res['score']}/100 codesym={cs_ctx.get('available')}",
            source="pipeline",
        )
        tower.log_event(
            "pipeline",
            f"2-stage pipeline prepared ({title}, lint {lint_res['score']}/100, dry_run={dry_run})",
            project=str(wdir),
            kind="pipeline",
        )
    except Exception:
        pass

    return {
        "ok": True,
        "isolated_stage1": True,
        "codesym_supplied_in_stage2_only": True,
        "dry_run": dry_run,
        "engine_used": gen.get("engine_used"),
        "lint": lint_res,
        "archive_path": str(saved_path),
        "stage2_codesym": cs_ctx,
        "worker_handoff": {
            "work_dir": str(wdir),
            "spec_chars": len(spec_text),
            "codesym_ready": bool(cs_ctx.get("available")),
        },
    }
