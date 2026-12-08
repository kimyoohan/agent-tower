#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Verifies bilingual documentation structural parity between English and Korean docs.

Checks:
1. `docs/en/` and `docs/ko/` contain the exact same set of Markdown filenames.
2. Every paired document (`README.md` <-> `README.ko.md`, `docs/ROADMAP.md` <-> `docs/ROADMAP.ko.md`,
   and each `docs/en/<name>.md` <-> `docs/ko/<name>.md`) has the exact same sequence of heading levels
   (`#`, `##`, `###`) outside fenced code blocks.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def extract_heading_levels(md_path: Path) -> list[tuple[int, int, str]]:
    levels: list[tuple[int, int, str]] = []
    in_fence = False
    fence_marker = ""
    for lineno, raw in enumerate(md_path.read_text(encoding="utf-8").splitlines(), start=1):
        stripped = raw.lstrip()
        if stripped.startswith(("```", "~~~")):
            marker = stripped[:3]
            if not in_fence:
                in_fence = True
                fence_marker = marker
            elif stripped.startswith(fence_marker):
                in_fence = False
            continue
        if in_fence:
            continue
        if stripped.startswith("#"):
            hashes = len(stripped) - len(stripped.lstrip("#"))
            if 1 <= hashes <= 3 and len(stripped) > hashes and stripped[hashes] == " ":
                levels.append((hashes, lineno, stripped[hashes + 1 :].strip()))
    return levels


def check_parity(repo_root: Path) -> dict[str, object]:
    en_dir = repo_root / "docs" / "en"
    ko_dir = repo_root / "docs" / "ko"
    errors: list[str] = []
    checked_pairs: list[str] = []

    if not en_dir.is_dir() or not ko_dir.is_dir():
        return {"ok": False, "checked_pairs": [], "errors": ["docs/en or docs/ko directory missing"]}

    en_files = sorted(p.name for p in en_dir.glob("*.md"))
    ko_files = sorted(p.name for p in ko_dir.glob("*.md"))
    if en_files != ko_files:
        errors.append(f"Filename mismatch: docs/en={en_files} vs docs/ko={ko_files}")

    pairs: list[tuple[Path, Path, str]] = [
        (repo_root / "README.md", repo_root / "README.ko.md", "README.md <-> README.ko.md"),
        (
            repo_root / "docs" / "ROADMAP.md",
            repo_root / "docs" / "ROADMAP.ko.md",
            "docs/ROADMAP.md <-> docs/ROADMAP.ko.md",
        ),
    ]
    for fname in sorted(set(en_files) & set(ko_files)):
        pairs.append((en_dir / fname, ko_dir / fname, f"docs/en/{fname} <-> docs/ko/{fname}"))

    for en_path, ko_path, label in pairs:
        if not en_path.is_file():
            errors.append(f"Missing English document: {en_path.relative_to(repo_root)}")
            continue
        if not ko_path.is_file():
            errors.append(f"Missing Korean document: {ko_path.relative_to(repo_root)}")
            continue
        checked_pairs.append(label)
        en_h = extract_heading_levels(en_path)
        ko_h = extract_heading_levels(ko_path)
        en_lv = [x[0] for x in en_h]
        ko_lv = [x[0] for x in ko_h]
        if en_lv != ko_lv:
            errors.append(
                f"Heading level mismatch in {label}: EN has {len(en_lv)} headings {en_lv}, "
                f"KO has {len(ko_lv)} headings {ko_lv}"
            )

    return {"ok": len(errors) == 0, "checked_pairs": checked_pairs, "errors": errors}


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    default_root = Path(__file__).resolve().parent.parent.parent
    ap = argparse.ArgumentParser(description="Verify EN/KO Markdown structural parity.")
    ap.add_argument("--root", default=str(default_root))
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    res = check_parity(Path(args.root).resolve())
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print(
            f"[docs-parity] {'PASS' if res['ok'] else 'FAIL'} | "
            f"pairs={len(res['checked_pairs'])} | errors={len(res['errors'])}"
        )
        for err in res["errors"]:
            print(f"  - {err}")
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
