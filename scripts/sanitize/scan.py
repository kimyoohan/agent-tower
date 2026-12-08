#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Zero-dependency PII, secret, path, and EXIF metadata scanner for agent-tower.

Checks:
1. Forbidden files (.env*, private keys, SQLite/DB, logs, cookies, compiled binaries).
2. Binary image EXIF / GPS metadata chunks (JPEG APP1 Exif, PNG eXIf, WebP EXIF, TIFF).
3. Hardcoded paths (Windows drive letters, Unix /home/<user> or /Users/<user>, UNC shares).
4. Current machine hostname & user home directory literals.
5. Non-placeholder email addresses, Korean phone numbers, resident/business IDs.
6. API keys, PATs, AWS keys, Google API keys, Slack tokens, JWTs, PEM blocks.
7. Optional external denylist passed via `--denylist` or `AGENT_TOWER_DENYLIST`
   (kept OUTSIDE the public repository so the denylist itself never leaks PII).
"""
from __future__ import annotations

import argparse
import getpass
import json
import os
import re
import socket
import sys
import tomllib
from pathlib import Path
from typing import Any

EMAIL_RE = re.compile(r"\b([A-Za-z0-9._%+\-]+)@([A-Za-z0-9.\-]+\.[A-Za-z]{2,})\b")


def load_rules(rules_path: Path) -> dict[str, Any]:
    with rules_path.open("rb") as fh:
        return tomllib.load(fh)


def load_external_denylist(denylist_path: str | None) -> list[str]:
    raw = (denylist_path or os.environ.get("AGENT_TOWER_DENYLIST") or "").strip()
    if not raw:
        return []
    path = Path(raw).resolve()
    if not path.is_file():
        raise FileNotFoundError(f"External denylist file not found: {path}")
    terms: list[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        item = line.strip()
        if not item or item.startswith("#"):
            continue
        terms.append(item)
    return terms


def has_image_exif_or_gps(path: Path) -> str | None:
    data = path.read_bytes()
    ext = path.suffix.lower()
    if ext in (".jpg", ".jpeg") and data.startswith(b"\xff\xd8"):
        if b"Exif\x00\x00" in data or b"http://ns.adobe.com/xap/1.0/" in data:
            return "JPEG contains EXIF/XMP metadata segment"
    elif ext == ".png" and data.startswith(b"\x89PNG\r\n\x1a\n"):
        if b"eXIf" in data:
            return "PNG contains eXIf metadata chunk"
    elif ext == ".webp" and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        if b"EXIF" in data or b"XMP " in data:
            return "WebP contains EXIF/XMP metadata chunk"
    elif ext in (".tif", ".tiff"):
        if b"GPS" in data or b"Exif" in data:
            return "TIFF contains EXIF/GPS tag bytes"
    return None


def is_forbidden_filename(name: str, files_cfg: dict[str, Any]) -> str | None:
    low = name.lower()
    if low in {n.lower() for n in files_cfg.get("forbidden_names", [])}:
        return f"forbidden filename '{name}'"
    if "cookie" in low and low.endswith((".json", ".txt", ".sqlite", ".db")):
        return f"cookie store file '{name}'"
    for pref in files_cfg.get("forbidden_prefixes", []):
        if low.startswith(pref.lower()):
            return f"forbidden filename prefix '{pref}'"
    for ext in files_cfg.get("forbidden_extensions", []):
        if low.endswith(ext.lower()):
            return f"forbidden file extension '{ext}'"
    return None


def build_machine_patterns() -> list[tuple[str, str, re.Pattern[str]]]:
    patterns: list[tuple[str, str, re.Pattern[str]]] = []
    hostname = socket.gethostname().strip()
    if len(hostname) >= 4 and hostname.lower() not in {"localhost", "ubuntu", "windows", "runner"}:
        patterns.append(
            (
                "machine_hostname",
                "Current machine hostname literal",
                re.compile(re.escape(hostname), re.IGNORECASE),
            )
        )
    try:
        username = getpass.getuser().strip()
    except Exception:
        username = ""
    if username:
        # Catch user home path segments even if drive letter was stripped
        patterns.append(
            (
                "machine_user_home",
                "Current OS username in user directory path",
                re.compile(
                    rf"(?:Users|home)[\\/]{re.escape(username)}(?=[\\/\s\"'`]|$)",
                    re.IGNORECASE,
                ),
            )
        )
    return patterns


def scan_repository(
    root: Path,
    rules: dict[str, Any],
    denylist_terms: list[str],
) -> dict[str, Any]:
    root = root.resolve()
    files_cfg = rules.get("files", {})
    ignore_dirs = set(files_cfg.get("ignore_dirs", []))
    image_exts = {e.lower() for e in files_cfg.get("image_extensions", [])}
    allowed_email_domains = {
        d.lower() for d in rules.get("allowlist", {}).get("email_domains", [])
    }

    compiled_rules: list[tuple[str, str, re.Pattern[str]]] = [
        (p["id"], p["description"], re.compile(p["regex"]))
        for p in rules.get("patterns", [])
    ]
    compiled_rules.extend(build_machine_patterns())

    compiled_denylist: list[tuple[str, re.Pattern[str]]] = [
        (term, re.compile(re.escape(term), re.IGNORECASE)) for term in denylist_terms
    ]

    findings: list[dict[str, Any]] = []
    files_scanned = 0

    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in sorted(dirnames) if d not in ignore_dirs]
        for fname in sorted(filenames):
            fpath = Path(dirpath) / fname
            rel = str(fpath.relative_to(root)).replace("\\", "/")
            files_scanned += 1

            forbidden_reason = is_forbidden_filename(fname, files_cfg)
            if forbidden_reason:
                findings.append(
                    {
                        "file": rel,
                        "line": 0,
                        "rule": "forbidden_file",
                        "detail": forbidden_reason,
                    }
                )
                continue

            if fpath.suffix.lower() in image_exts:
                exif_issue = has_image_exif_or_gps(fpath)
                if exif_issue:
                    findings.append(
                        {
                            "file": rel,
                            "line": 0,
                            "rule": "image_exif_gps",
                            "detail": exif_issue,
                        }
                    )
                continue

            try:
                raw_bytes = fpath.read_bytes()
            except OSError as exc:
                findings.append(
                    {
                        "file": rel,
                        "line": 0,
                        "rule": "unreadable_file",
                        "detail": str(exc),
                    }
                )
                continue

            if b"\x00" in raw_bytes[:8192]:
                # Non-image binary file should not be inside a source-only repository
                findings.append(
                    {
                        "file": rel,
                        "line": 0,
                        "rule": "unexpected_binary",
                        "detail": "Binary file containing NUL bytes found in repository",
                    }
                )
                continue

            text = raw_bytes.decode("utf-8", errors="replace")
            for lineno, line in enumerate(text.splitlines(), start=1):
                for rule_id, desc, pat in compiled_rules:
                    m = pat.search(line)
                    if m:
                        findings.append(
                            {
                                "file": rel,
                                "line": lineno,
                                "rule": rule_id,
                                "detail": f"{desc}: matched '{m.group(0)[:40]}'",
                            }
                        )

                for em in EMAIL_RE.finditer(line):
                    domain = em.group(2).lower()
                    if domain not in allowed_email_domains and not any(
                        domain.endswith("." + d) for d in allowed_email_domains
                    ):
                        findings.append(
                            {
                                "file": rel,
                                "line": lineno,
                                "rule": "non_placeholder_email",
                                "detail": f"Non-example email domain '{domain}'",
                            }
                        )

                for idx, (_, dpat) in enumerate(compiled_denylist):
                    if dpat.search(line):
                        findings.append(
                            {
                                "file": rel,
                                "line": lineno,
                                "rule": "external_denylist",
                                "detail": f"Matched external denylist entry #{idx + 1}",
                            }
                        )

    return {
        "ok": len(findings) == 0,
        "root": "<REPO_ROOT>",
        "files_scanned": files_scanned,
        "denylist_entries_loaded": len(denylist_terms),
        "finding_count": len(findings),
        "findings": findings,
    }


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

    here = Path(__file__).resolve().parent
    default_repo = here.parent.parent
    ap = argparse.ArgumentParser(description="Scan repository for PII, secrets, hardcoded paths, and EXIF.")
    ap.add_argument("--root", default=str(default_repo), help="Repository root directory to scan")
    ap.add_argument("--rules", default=str(here / "rules.toml"), help="Path to TOML rules file")
    ap.add_argument(
        "--denylist",
        default=None,
        help="Optional external sensitive-term denylist file (defaults to AGENT_TOWER_DENYLIST env var)",
    )
    ap.add_argument("--json", action="store_true", help="Output structured JSON report")
    args = ap.parse_args()

    rules = load_rules(Path(args.rules))
    denylist_terms = load_external_denylist(args.denylist)
    # Guard against accidentally placing the denylist file inside the repository root
    raw_dl = (args.denylist or os.environ.get("AGENT_TOWER_DENYLIST") or "").strip()
    if raw_dl:
        dl_resolved = Path(raw_dl).resolve()
        repo_resolved = Path(args.root).resolve()
        if dl_resolved == repo_resolved or repo_resolved in dl_resolved.parents:
            print("ERROR: External denylist file must reside OUTSIDE the public repository!", file=sys.stderr)
            return 2

    report = scan_repository(Path(args.root), rules, denylist_terms)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        status = "PASS (0 findings)" if report["ok"] else f"FAIL ({report['finding_count']} findings)"
        print(
            f"[sanitize-scan] {status} | files={report['files_scanned']} | "
            f"external_denylist_terms={report['denylist_entries_loaded']}"
        )
        for f in report["findings"][:50]:
            print(f"  - {f['file']}:{f['line']} [{f['rule']}] {f['detail']}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
