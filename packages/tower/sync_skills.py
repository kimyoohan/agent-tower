#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""One-way cross-agent skill synchronizer (`~/.claude/skills` -> `~/.agents/skills`).

Keeps a single canonical skill folder (`~/.claude/skills`, configurable via
`AGENT_TOWER_CLAUDE_SKILLS_DIR`) mirrored into `~/.agents/skills` (shared by
Codex and Antigravity, configurable via `AGENT_TOWER_SHARED_SKILLS_DIR`) with
timestamped backups of removed skills under `<tower_data_root>/state/skill_backups/`.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from config import data_root

KST = timezone(timedelta(hours=9))
SKIP_NAMES = {"__pycache__", ".git", ".DS_Store", "Thumbs.db"}


def _src_dir() -> Path:
    custom = os.environ.get("AGENT_TOWER_CLAUDE_SKILLS_DIR", "").strip()
    return Path(custom).resolve() if custom else (Path.home() / ".claude" / "skills")


def _dst_dir() -> Path:
    custom = os.environ.get("AGENT_TOWER_SHARED_SKILLS_DIR", "").strip()
    return Path(custom).resolve() if custom else (Path.home() / ".agents" / "skills")


def _backup_root() -> Path:
    return data_root() / "state" / "skill_backups"


def now_iso() -> str:
    return datetime.now(KST).isoformat(timespec="seconds")


def list_skill_dirs(root: Path) -> dict[str, Path]:
    if not root.exists():
        return {}
    out: dict[str, Path] = {}
    for d in sorted(root.iterdir()):
        if d.is_dir() and not d.name.startswith(".") and (d / "SKILL.md").is_file():
            out[d.name] = d
    return out


def folder_manifest(root: Path) -> dict[str, str]:
    res: dict[str, str] = {}
    if not root.exists():
        return res
    for p in sorted(root.rglob("*")):
        if any(part in SKIP_NAMES for part in p.relative_to(root).parts):
            continue
        if p.is_file():
            rel = str(p.relative_to(root)).replace("\\", "/")
            try:
                res[rel] = hashlib.sha256(p.read_bytes()).hexdigest()
            except OSError:
                pass
    return res


def copy_skill_clean(src: Path, dst: Path) -> None:
    tmp = dst.parent / f".sync_tmp_{dst.name}_{os.getpid()}"
    if tmp.exists():
        shutil.rmtree(tmp, ignore_errors=True)
    shutil.copytree(src, tmp, ignore=shutil.ignore_patterns(*SKIP_NAMES))
    if dst.exists():
        shutil.rmtree(dst)
    tmp.rename(dst)


def backup_removed(dst: Path, reason: str = "removed") -> str:
    ts = datetime.now(KST).strftime("%Y%m%d_%H%M%S")
    bdir = _backup_root() / f"{ts}_{reason}" / dst.name
    bdir.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(dst, bdir)
    return str(bdir)


def sync_once(check_only: bool = False, quiet: bool = False) -> dict:
    src_dir = _src_dir()
    dst_dir = _dst_dir()
    if not check_only:
        dst_dir.mkdir(parents=True, exist_ok=True)
    src_skills = list_skill_dirs(src_dir)
    dst_skills = list_skill_dirs(dst_dir)

    added, updated, removed, unchanged, backups = [], [], [], [], []
    for name, sdir in src_skills.items():
        ddir = dst_dir / name
        if name not in dst_skills:
            added.append(name)
            if not check_only:
                copy_skill_clean(sdir, ddir)
        elif folder_manifest(sdir) != folder_manifest(ddir):
            updated.append(name)
            if not check_only:
                copy_skill_clean(sdir, ddir)
        else:
            unchanged.append(name)

    for name, ddir in dst_skills.items():
        if name not in src_skills:
            removed.append(name)
            if not check_only:
                backups.append(backup_removed(ddir, "removed"))
                shutil.rmtree(ddir)

    result = {
        "ts": now_iso(),
        "mode": "check" if check_only else "sync",
        "total_skills": len(src_skills),
        "skills": sorted(src_skills.keys()),
        "added": added,
        "updated": updated,
        "removed": removed,
        "unchanged": unchanged,
        "backups": backups,
        "changed": bool(added or updated or removed),
    }
    if not check_only:
        state_file = data_root() / "state" / "skills_sync.json"
        state_file.parent.mkdir(parents=True, exist_ok=True)
        state_file.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if not quiet:
        tag = "[check]" if check_only else "[synced]"
        print(
            f"{tag} skills={len(src_skills)} | added={len(added)} updated={len(updated)} "
            f"removed={len(removed)} unchanged={len(unchanged)}"
        )
    return result


def main() -> None:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    ap = argparse.ArgumentParser(description="Synchronize canonical ~/.claude/skills to ~/.agents/skills")
    ap.add_argument("--check", action="store_true", help="Preview changes without writing")
    ap.add_argument("--watch", action="store_true", help="Continuously watch and sync")
    ap.add_argument("--interval", type=int, default=5)
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()
    if args.watch:
        while True:
            sync_once(check_only=False, quiet=True)
            time.sleep(max(2, args.interval))
    else:
        sync_once(check_only=args.check, quiet=args.quiet)


if __name__ == "__main__":
    main()
