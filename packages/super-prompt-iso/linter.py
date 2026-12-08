#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Deterministic specification linter (`prompt-lint`) for `super-prompt-iso`.

Checks generated execution specifications against the 12 structural and isolation
invariants from `methodology/SKILL.md` in milliseconds without invoking an LLM:
  1. `no_question_list`            (error)   Zero trailing confirmation questions or fill-in-the-blank tables
  2. `no_past_prompt_reference`    (error)   Zero directives to read past `prompts/*.md` or `user-env.md`
  3. `no_hardcoded_machine_paths`  (error)   Zero Windows drive paths, `/home/<user>/`, `/Users/<user>/`, or UNC paths
  4. `no_fabricated_secrets`       (error)   Zero API token prefixes (`sk-`, `ghp_`, `AKIA`, `AIza`, PEM blocks)
  5. `fact_and_assumption_block`   (error)   Explicit scope separating facts, `[Assumption]`/`(가정)`, or `Unconfirmed`
  6. `has_quality_anchor`          (error)   Concrete quality anchor or acceptance bar
  7. `has_anti_patterns`           (error)   Explicit failure anti-patterns / forbidden list
  8. `has_verification_loop`       (error)   Executable verification commands or concrete inspection loop
  9. `has_structured_headings`     (error)   Structured Markdown headings (`#` + at least 3 `##` sections)
 10. `appropriate_length`          (error/w) Rejects trivial specs (<120 chars); warns if >25,000 chars
 11. `no_vague_filler_only`        (warning) Flags generic hollow marketing phrases without measurable criteria
 12. `no_ungrounded_causal_claims` (warning) Flags ungrounded platform ranking causal claims
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

TRAILING_QUESTION_PATTERNS = (
    re.compile(r"(?:바로\s*실행할까요|진행할까요|시작할까요|알려\s*주세요|채워\s*넣어\s*주세요)\s*\?", re.I),
    re.compile(r"(?:would you like me to proceed|shall i continue|please confirm before|do you want me to)\b", re.I),
    re.compile(r"^\s*#{1,3}\s*(?:채워\s*넣을\s*값|받아야\s*할\s*값|확인\s*질문|질문\s*리스트|questions\s+to\s+clarify|fill\s+in\s+the\s+blanks)\b", re.I | re.M),
)

PAST_PROMPT_REF_PATTERNS = (
    re.compile(r"(?:참고|읽어|복사|불러와|read|reference|load|copy)[^\n]{0,40}prompts[\\/]\*?\.?md", re.I),
    re.compile(r"\buser-env\.md\b", re.I),
)

HARDCODED_PATH_PATTERNS = (
    re.compile(r"(?<![A-Za-z0-9_])[A-Za-z]:(?:\\\\|\\|/)[A-Za-z0-9_.\-가-힣]+"),
    re.compile(r"(?<![A-Za-z0-9_<])/(?:home|Users)/(?!<)[A-Za-z0-9_.\-]+/"),
    re.compile(r"(?:^|[\s\"'`])\\\\[A-Za-z0-9_.\-]+\\[A-Za-z0-9_.$\-]+"),
)

SECRET_TOKEN_RE = re.compile(
    r"(?:\b(?:sk-[A-Za-z0-9_\-]{16,}|ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|"
    r"AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_\-]{35}|xox[baprs]-[0-9A-Za-z\-]{16,})\b|"
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----)"
)

FACT_ASSUMPTION_RE = re.compile(r"(?:사실\s*범위|기본\s*가정|\(가정\)|\[가정\]|확인\s*불가|fact\s*scope|assumptions?|\[assumption\]|unconfirmed)", re.I)
QUALITY_ANCHOR_RE = re.compile(r"(?:품질\s*앵커|품질\s*기준|합격\s*기준|quality\s*anchor|quality\s*bar|acceptance\s*criteria)", re.I)
ANTI_PATTERN_RE = re.compile(r"(?:이렇게\s*되면\s*안|금지\s*목록|금지\s*패턴|anti[\-\s]?patterns?|must\s+not|forbidden)", re.I)
VERIFICATION_RE = re.compile(r"(?:검수\s*루프|검수\s*방법|검증\s*방법|통과\s*조건|verification\s*loop|verification|test\s*plan|cargo\s+test|pytest|unittest)", re.I)
VAGUE_FILLER_RE = re.compile(r"(?:강력하고\s*유연한|깔끔하고\s*직관적인|사용자\s*친화적으로\s*만드|powerful\s+and\s+flexible|clean\s+and\s+user[\-\s]friendly)", re.I)
CAUSAL_RANKING_RE = re.compile(r"(?:키워드\s*\d+회\s*(?:이상|이하).{0,20}(?:상위\s*노출|저품질)|guaranteed\s+#?1\s+ranking)", re.I)


def _strip_fenced_code(text: str) -> str:
    out: list[str] = []
    in_fence = False
    for line in text.splitlines():
        if line.lstrip().startswith(("```", "~~~")):
            in_fence = not in_fence
            continue
        if not in_fence:
            out.append(line)
    return "\n".join(out)


def lint_prompt(prompt_text: str, *, strict: bool = False) -> dict[str, Any]:
    """Evaluates a generated super-prompt deterministically against 12 absolute rules."""
    text = (prompt_text or "").lstrip("\ufeff").replace("\r\n", "\n").strip()
    prose = _strip_fenced_code(text)
    checks: list[dict[str, Any]] = []

    def record(rule_id: str, severity: str, passed: bool, detail: str) -> None:
        checks.append({"id": rule_id, "severity": severity, "passed": bool(passed), "detail": detail})

    # 1. Zero question list / trailing confirmation
    q_hit = next((p.search(prose) for p in TRAILING_QUESTION_PATTERNS if p.search(prose)), None)
    record(
        "no_question_list",
        "error",
        q_hit is None,
        "ok" if q_hit is None else f"Found disallowed question/confirmation pattern: '{q_hit.group(0)[:50]}'",
    )

    # 2. Zero past-prompt or user-env references
    # Allow explicit prohibition sentences like "prompts/*.md 참조 금지" / "never read prompts/*.md"
    past_hit = None
    for line in prose.splitlines():
        if re.search(r"(?:금지|않는다|않습니다|never|do\s+not|must\s+not|exclude|차단)", line, re.I):
            continue
        for pat in PAST_PROMPT_REF_PATTERNS:
            m = pat.search(line)
            if m:
                past_hit = m.group(0)
                break
        if past_hit:
            break
    record(
        "no_past_prompt_reference",
        "error",
        past_hit is None,
        "ok" if past_hit is None else f"Found past prompt or user-env reference: '{past_hit}'",
    )

    # 3. Zero hardcoded machine paths
    path_hit = next((p.search(text) for p in HARDCODED_PATH_PATTERNS if p.search(text)), None)
    record(
        "no_hardcoded_machine_paths",
        "error",
        path_hit is None,
        "ok" if path_hit is None else f"Found hardcoded OS path: '{path_hit.group(0)[:45]}'",
    )

    # 4. Zero real API keys / private keys
    sec_hit = SECRET_TOKEN_RE.search(text)
    record(
        "no_fabricated_secrets",
        "error",
        sec_hit is None,
        "ok" if sec_hit is None else "Found API token prefix or PEM private key header",
    )

    # 5. Fact & assumption separation
    has_facts = bool(FACT_ASSUMPTION_RE.search(prose))
    record(
        "fact_and_assumption_block",
        "error",
        has_facts,
        "ok" if has_facts else "Missing explicit facts vs. [Assumption]/Unconfirmed scope marker",
    )

    # 6. Quality anchor / criteria
    has_qa = bool(QUALITY_ANCHOR_RE.search(prose))
    record(
        "has_quality_anchor",
        "error",
        has_qa,
        "ok" if has_qa else "Missing concrete quality anchor or acceptance bar",
    )

    # 7. Anti-patterns / forbidden list
    has_anti = bool(ANTI_PATTERN_RE.search(prose))
    record(
        "has_anti_patterns",
        "error",
        has_anti,
        "ok" if has_anti else "Missing explicit anti-patterns / must-not failure criteria",
    )

    # 8. Executable verification loop
    has_ver = bool(VERIFICATION_RE.search(text))
    record(
        "has_verification_loop",
        "error",
        has_ver,
        "ok" if has_ver else "Missing executable verification loop or test criteria",
    )

    # 9. Structured Markdown headings
    h1_count = len(re.findall(r"(?m)^#\s+\S", prose))
    h2_count = len(re.findall(r"(?m)^##\s+\S", prose))
    record(
        "has_structured_headings",
        "error",
        h1_count >= 1 and h2_count >= 3,
        f"h1={h1_count}, h2={h2_count}" if (h1_count >= 1 and h2_count >= 3) else f"Need >=1 '#' and >=3 '##' headings (got h1={h1_count}, h2={h2_count})",
    )

    # 10. Appropriate length
    length = len(text)
    if length < 120:
        record("appropriate_length", "error", False, f"Prompt too short ({length} chars < 120)")
    elif length > 25_000:
        record("appropriate_length", "warning", False, f"Prompt unusually long ({length} chars > 25000)")
    else:
        record("appropriate_length", "error", True, f"{length} chars")

    # 11. Hollow filler adjectives
    filler_hit = VAGUE_FILLER_RE.search(prose)
    record(
        "no_vague_filler_only",
        "warning",
        filler_hit is None,
        "ok" if filler_hit is None else f"Generic filler phrase detected: '{filler_hit.group(0)}'",
    )

    # 12. Ungrounded causal platform claims
    causal_hit = CAUSAL_RANKING_RE.search(prose)
    record(
        "no_ungrounded_causal_claims",
        "warning",
        causal_hit is None,
        "ok" if causal_hit is None else f"Ungrounded causal ranking claim: '{causal_hit.group(0)[:50]}'",
    )

    errors = [c for c in checks if not c["passed"] and c["severity"] == "error"]
    warnings = [c for c in checks if not c["passed"] and c["severity"] == "warning"]
    passed_count = sum(1 for c in checks if c["passed"])
    score = round(passed_count / len(checks) * 100)
    ok = (len(errors) == 0) and (not strict or len(warnings) == 0)

    return {
        "schema_version": 1,
        "ok": ok,
        "score": score,
        "passed_rules": passed_count,
        "total_rules": len(checks),
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
        "checks": checks,
    }


def main() -> int:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

    ap = argparse.ArgumentParser(description="Deterministic linter for generated Super-Prompts (prompt-lint)")
    ap.add_argument("target", help="Markdown file path or '-' to read from stdin")
    ap.add_argument("--strict", action="store_true", help="Treat warnings as errors")
    ap.add_argument("--json", action="store_true", dest="as_json", help="Output structured JSON")
    args = ap.parse_args()

    if args.target == "-":
        raw = sys.stdin.read()
    else:
        p = Path(args.target)
        if not p.is_file():
            print(f"error: file not found: {args.target}", file=sys.stderr)
            return 2
        raw = p.read_text(encoding="utf-8", errors="replace")

    res = lint_prompt(raw, strict=args.strict)
    if args.as_json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        status = "PASS" if res["ok"] else "FAIL"
        print(
            f"[prompt-lint] {status} | score={res['score']}/100 "
            f"({res['passed_rules']}/{res['total_rules']}) | errors={res['error_count']} warnings={res['warning_count']}"
        )
        for item in res["errors"] + res["warnings"]:
            print(f"  [{item['severity'].upper()}] {item['id']}: {item['detail']}")
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
