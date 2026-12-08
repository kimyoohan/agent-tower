#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Blind Super-Prompt Evaluation Harness (`eval/harness.py`).

Compares two execution modes on each task inside fresh empty temporary workspaces:
  - Baseline:  Raw user request executed directly
  - Treatment: Isolated `super-prompt-iso` specification -> execution

Blind A/B & B/A Anti-Bias Protocol:
  - Strips all mode labels (`Candidate X` vs `Candidate Y`).
  - Evaluates every pair TWICE (original order and swapped order) with an independent judge.
  - Explicitly allows `"undecided"` ties.
  - If the judge picks different winners when presentation order is swapped, the pair is
    classified as `"position_bias_undecided"` instead of counting as a win or loss.

Supports `--backend mock` (deterministic zero-cost CI mode) and `--backend claude|codex`.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

PKG_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PKG_DIR))

from linter import lint_prompt
from runner import _run_claude_isolated, _run_codex_isolated, find_claude_cli, find_codex_cli, generate_isolated_super_prompt

KST = timezone(timedelta(hours=9))
EVAL_DIR = Path(__file__).resolve().parent


def load_tasks(include_holdout: bool = False, limit: int | None = None) -> list[dict[str, Any]]:
    seed = json.loads((EVAL_DIR / "suite.json").read_text(encoding="utf-8"))
    tasks = list(seed.get("tasks") or [])
    if include_holdout:
        hold = json.loads((EVAL_DIR / "holdout.json").read_text(encoding="utf-8"))
        for t in hold.get("tasks") or []:
            t_copy = dict(t)
            t_copy["holdout"] = True
            tasks.append(t_copy)
    return tasks[:limit] if limit else tasks


def _mock_generate_spec(task: dict[str, Any]) -> str:
    rubric_lines = "\n".join(f"- {r}" for r in task.get("rubric") or [])
    return (
        f"# Specification for {task['id']}\n\n"
        f"## 0. Fact Scope & Assumptions\n"
        f"- Fact: {task['request']}\n"
        f"- [Assumption] Target standard cross-platform environment; mark missing facts Unconfirmed.\n\n"
        f"## 1. Quality Anchor\n"
        f"Production-grade developer deliverable meeting every rubric dimension:\n{rubric_lines}\n\n"
        f"## 2. Anti-Patterns (Must Not)\n"
        f"- No hardcoded paths, no unverified claims, no trailing confirmation questions.\n\n"
        f"## 3. Verification Loop\n"
        f"Run automated unit tests and verify every rubric item before finishing.\n"
    )


def _mock_execute(prompt_or_request: str, task: dict[str, Any], is_treatment: bool) -> str:
    rubric = task.get("rubric") or []
    if is_treatment:
        bullets = "\n".join(f"- Verified: {r}" for r in rubric)
        return f"Artifact for {task['id']} (structured execution)\n{bullets}\nTests: exit 0\n"
    return f"Artifact for {task['id']} (direct draft)\n- Basic implementation addressing: {task['request'][:80]}\n"


def _mock_judge(task: dict[str, Any], cand_x: str, cand_y: str) -> dict[str, str]:
    rubric = task.get("rubric") or []

    def score_text(txt: str) -> int:
        low = txt.lower()
        hits = sum(1 for r in rubric if r.lower() in low)
        return hits * 10 + (5 if "tests: exit 0" in low else 0)

    sx, sy = score_text(cand_x), score_text(cand_y)
    if sx > sy:
        return {"winner": "X", "reason": f"Candidate X covered more rubric items ({sx} vs {sy})."}
    if sy > sx:
        return {"winner": "Y", "reason": f"Candidate Y covered more rubric items ({sy} vs {sx})."}
    return {"winner": "undecided", "reason": f"Tie on deterministic rubric coverage ({sx} == {sy})."}


def _run_live_llm(backend: str, system_prompt: str, user_payload: str, timeout_sec: int = 180) -> str:
    if backend == "claude":
        bin_path = find_claude_cli()
        if not bin_path:
            raise RuntimeError("claude CLI not found for live evaluation")
        return _run_claude_isolated(bin_path, system_prompt, user_payload, timeout_sec=timeout_sec)
    if backend == "codex":
        bin_path = find_codex_cli()
        if not bin_path:
            raise RuntimeError("codex CLI not found for live evaluation")
        return _run_codex_isolated(bin_path, system_prompt, user_payload, timeout_sec=timeout_sec)
    raise ValueError(f"unsupported backend: {backend}")


def _live_judge(backend: str, task: dict[str, Any], cand_x: str, cand_y: str) -> dict[str, str]:
    rubric_str = "\n".join(f"- {r}" for r in task.get("rubric") or [])
    sys_msg = (
        "You are an independent blind evaluator. Compare Candidate X and Candidate Y against the "
        "rubric below. Output ONLY a single JSON object: "
        '{"winner": "X" | "Y" | "undecided", "reason": "<one concise sentence>"}. '
        "Choose 'undecided' if quality is indistinguishable or insufficient to decide."
    )
    user_msg = (
        f"[Task]\n{task['request']}\n\n[Rubric]\n{rubric_str}\n\n"
        f"[Candidate X]\n{cand_x[:6000]}\n\n[Candidate Y]\n{cand_y[:6000]}\n"
    )
    raw = _run_live_llm(backend, sys_msg, user_msg, timeout_sec=120)
    start = raw.find("{")
    end = raw.rfind("}")
    if start >= 0 and end > start:
        try:
            parsed = json.loads(raw[start : end + 1])
            w = str(parsed.get("winner", "undecided")).strip()
            if w in ("X", "Y", "undecided"):
                return {"winner": w, "reason": str(parsed.get("reason", ""))[:240]}
        except Exception:
            pass
    return {"winner": "undecided", "reason": "Judge output could not be parsed cleanly as JSON."}


def reconcile_dual_order(first_order_x_is_treatment: bool, w1: str, w2: str) -> str:
    """Maps two swapped blind judge votes (`w1`, `w2` in {'X','Y','undecided'}) into final verdict."""
    def to_mode(x_is_treat: bool, vote: str) -> str:
        if vote == "X":
            return "treatment" if x_is_treat else "baseline"
        if vote == "Y":
            return "baseline" if x_is_treat else "treatment"
        return "undecided"

    v1 = to_mode(first_order_x_is_treatment, w1)
    v2 = to_mode(not first_order_x_is_treatment, w2)
    if v1 == v2:
        return v1
    if "undecided" in (v1, v2):
        return "undecided"
    return "position_bias_undecided"


def evaluate_task(task: dict[str, Any], backend: str, rng: random.Random) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix=f"sp_eval_{task['id']}_"):
        if backend == "mock":
            spec_text = _mock_generate_spec(task)
            lint_res = lint_prompt(spec_text)
            baseline_out = _mock_execute(task["request"], task, is_treatment=False)
            treatment_out = _mock_execute(spec_text, task, is_treatment=True)
        else:
            gen = generate_isolated_super_prompt(
                request=task["request"],
                domain_hint=task.get("domain", ""),
                engine=backend,
            )
            spec_text = gen["super_prompt"]
            lint_res = lint_prompt(spec_text)
            baseline_out = _run_live_llm(backend, "Complete the following task thoroughly.", task["request"])
            treatment_out = _run_live_llm(backend, "Execute the following specification thoroughly.", spec_text)

        first_x_is_treatment = rng.choice([True, False])
        cand_x1, cand_y1 = (treatment_out, baseline_out) if first_x_is_treatment else (baseline_out, treatment_out)
        cand_x2, cand_y2 = cand_y1, cand_x1

        if backend == "mock":
            j1 = _mock_judge(task, cand_x1, cand_y1)
            j2 = _mock_judge(task, cand_x2, cand_y2)
        else:
            j1 = _live_judge(backend, task, cand_x1, cand_y1)
            j2 = _live_judge(backend, task, cand_x2, cand_y2)

        verdict = reconcile_dual_order(first_x_is_treatment, j1["winner"], j2["winner"])
        return {
            "task_id": task["id"],
            "domain": task.get("domain", ""),
            "holdout": bool(task.get("holdout", False)),
            "lint_ok": lint_res["ok"],
            "lint_score": lint_res["score"],
            "verdict": verdict,
            "pass_1_vote": j1["winner"],
            "pass_2_vote": j2["winner"],
            "reason_1": j1["reason"],
            "reason_2": j2["reason"],
            "spec_sha256": hashlib.sha256(spec_text.encode("utf-8")).hexdigest()[:16],
        }


def wilson_ci_95(wins: int, total: int) -> tuple[float, float]:
    """Computes deterministic Wilson 95% confidence interval (z=1.96) for win rate."""
    if total <= 0:
        return (0.0, 0.0)
    z = 1.96
    p = wins / total
    denom = 1.0 + (z * z) / total
    center = (p + (z * z) / (2.0 * total)) / denom
    margin = (z * math.sqrt((p * (1.0 - p) + (z * z) / (4.0 * total)) / total)) / denom
    return (round(max(0.0, center - margin), 4), round(min(1.0, center + margin), 4))


def run_evaluation(
    backend: str = "mock",
    include_holdout: bool = False,
    limit: int | None = None,
    seed: int = 20261208,
) -> dict[str, Any]:
    tasks = load_tasks(include_holdout=include_holdout, limit=limit)
    rng = random.Random(seed)
    rows = [evaluate_task(t, backend=backend, rng=rng) for t in tasks]

    treat_wins = sum(1 for r in rows if r["verdict"] == "treatment")
    base_wins = sum(1 for r in rows if r["verdict"] == "baseline")
    decided = treat_wins + base_wins
    ci_lo, ci_hi = wilson_ci_95(treat_wins, decided)

    counts = {
        "treatment_wins": treat_wins,
        "baseline_wins": base_wins,
        "undecided": sum(1 for r in rows if r["verdict"] == "undecided"),
        "position_bias_undecided": sum(1 for r in rows if r["verdict"] == "position_bias_undecided"),
        "decided_total": decided,
        "treatment_win_rate": round(treat_wins / decided, 4) if decided else None,
        "wilson_95_ci": [ci_lo, ci_hi],
        "sample_size_note": "Reference range only (n < 20, not a statistical proof)" if len(rows) < 20 else "n >= 20",
        "lint_passed": sum(1 for r in rows if r["lint_ok"]),
        "total_tasks": len(rows),
    }
    return {
        "version": 1,
        "generated_at": datetime.now(KST).isoformat(timespec="seconds"),
        "backend": backend,
        "include_holdout": include_holdout,
        "seed": seed,
        "summary": counts,
        "results": rows,
    }


def main() -> int:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

    ap = argparse.ArgumentParser(description="Blind dual-order Super-Prompt evaluation harness")
    ap.add_argument("--backend", default="mock", choices=["mock", "claude", "codex"])
    ap.add_argument("--include-holdout", action="store_true", help="Include the 3 hidden holdout regression tasks")
    ap.add_argument("--limit", type=int, default=0, help="Optional max number of tasks to run")
    ap.add_argument("--seed", type=int, default=20261208)
    ap.add_argument("--json", action="store_true", dest="as_json")
    args = ap.parse_args()

    report = run_evaluation(
        backend=args.backend,
        include_holdout=args.include_holdout,
        limit=args.limit or None,
        seed=args.seed,
    )
    if args.as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        s = report["summary"]
        print(
            f"[blind-eval] backend={report['backend']} | tasks={s['total_tasks']} | "
            f"treatment={s['treatment_wins']} baseline={s['baseline_wins']} "
            f"undecided={s['undecided']} position_bias={s['position_bias_undecided']} | "
            f"lint_passed={s['lint_passed']}/{s['total_tasks']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
