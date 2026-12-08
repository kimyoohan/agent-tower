# -*- coding: utf-8 -*-
"""Unified agent catalog, keyword search, and session handoff lookup (`catalog.py`).

Generates `CATALOG.md` and `catalog.json` from registered `programs/*.json` entries
and supports sub-second `tower.py find <keyword>` and `tower.py handoff <keyword>` queries
with zero third-party dependencies and zero hardcoded machine paths.
"""
from __future__ import annotations

import json
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from config import CODE_ROOT, data_root, load_config

KST = timezone(timedelta(hours=9))

GROUP_ORDER = [
    "Control · Agents · MCP",
    "Code · CLI · Developer Tools",
    "Web Apps · Sites · Dashboards",
    "Docs · Office · Reports",
    "Content · Social · Publishing",
    "Media · Video · Audio",
    "Design · Images · Assets",
    "Data · Analytics · Automation",
    "System · Ops · Security",
    "Experiments & Archive",
]

GROUP_META = {
    "Control · Agents · MCP": {"icon": "🧭", "short": "Agents/MCP", "hint": "MCP servers, agent orchestrators, prompt isolation, skills"},
    "Code · CLI · Developer Tools": {"icon": "🦀", "short": "DevTools", "hint": "Code symbol indexers, linters, CLIs, SDKs"},
    "Web Apps · Sites · Dashboards": {"icon": "🌐", "short": "Web/UI", "hint": "Dashboards, portals, APIs, static sites"},
    "Docs · Office · Reports": {"icon": "📄", "short": "Docs", "hint": "Documents, spreadsheets, slides, diagrams"},
    "Content · Social · Publishing": {"icon": "✍️", "short": "Publishing", "hint": "Editorial pipelines, newsletters, CMS tools"},
    "Media · Video · Audio": {"icon": "🎬", "short": "Media", "hint": "Video editing, transcription, TTS, music tools"},
    "Design · Images · Assets": {"icon": "🎨", "short": "Design", "hint": "Image processing, screenshots, SVG/UI assets"},
    "Data · Analytics · Automation": {"icon": "📈", "short": "Data", "hint": "ETL pipelines, crawlers, metrics, backtests"},
    "System · Ops · Security": {"icon": "🛠️", "short": "System", "hint": "Backups, cleaners, health monitors, remote ops"},
    "Experiments & Archive": {"icon": "🧪", "short": "Archive", "hint": "Prototypes, sandboxes, archived projects"},
}

_LEDGER_CACHE: dict[str, object] = {"path": "", "mtime": -1.0, "records": [], "by_proj": {}}


def _now_iso() -> str:
    return datetime.now(KST).isoformat(timespec="seconds")


def load_website_businesses() -> list[dict]:
    root = data_root()
    path = root / "data" / "website-businesses.json"
    if not path.is_file():
        return []
    marker_set = set(load_config(root).get("ownership_markers") or [])
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return []
    sites = []
    for site in data:
        markers = [m for m in site.get("markers", []) if m in marker_set]
        sites.append({**site, "markers": markers, "business": "Primary" if markers else "External"})
    return sites


def _infer_group(p: dict) -> str:
    explicit = (p.get("group") or "").strip()
    if explicit:
        return explicit
    cat = ((p.get("cat") or "") + " " + (p.get("area") or "")).lower()
    if any(k in cat for k in ("mcp", "agent", "tower", "관제", "에이전트")):
        return "Control · Agents · MCP"
    if any(k in cat for k in ("code", "cli", "rust", "dev", "개발")):
        return "Code · CLI · Developer Tools"
    if any(k in cat for k in ("web", "site", "dashboard", "홈페이지", "웹")):
        return "Web Apps · Sites · Dashboards"
    if any(k in cat for k in ("doc", "office", "report", "문서", "오피스")):
        return "Docs · Office · Reports"
    if any(k in cat for k in ("blog", "social", "content", "블로그")):
        return "Content · Social · Publishing"
    if any(k in cat for k in ("video", "audio", "tts", "영상", "음성")):
        return "Media · Video · Audio"
    if any(k in cat for k in ("image", "design", "이미지", "디자인")):
        return "Design · Images · Assets"
    if any(k in cat for k in ("data", "analytics", "데이터", "수집")):
        return "Data · Analytics · Automation"
    if any(k in cat for k in ("ops", "system", "security", "pc", "유틸")):
        return "System · Ops · Security"
    return "Experiments & Archive"


def ordered_groups(entries: list[dict]) -> list[str]:
    extras = sorted({e["group"] for e in entries if e.get("group") and e["group"] not in GROUP_ORDER})
    return list(GROUP_ORDER) + extras


def group_meta_list(entries: list[dict]) -> list[dict]:
    out = []
    for g in ordered_groups(entries):
        if g in GROUP_META:
            out.append({"id": g, **GROUP_META[g], "dynamic": False})
        else:
            out.append({"id": g, "icon": "🆕", "short": g[:12], "hint": "Dynamic category", "dynamic": True})
    return out


def _norm_path(s: str) -> str:
    s = (s or "").strip()
    if not s:
        return ""
    if s.startswith("\\\\?\\"):
        s = s[4:]
    return os.path.normcase(os.path.normpath(s))


def load_project_handoffs() -> dict:
    root = data_root()
    p_idx = root / "data" / "project-handoffs.json"
    a_idx = root / "data" / "agent-handoffs.json"
    try:
        index = json.loads(p_idx.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        index = {}
    try:
        agents = json.loads(a_idx.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return index
    index.setdefault("projects", []).extend(agents.get("projects", []))
    return index


def _resume_key(value: str) -> str:
    return re.sub(r"[\W_]+", "", value.casefold())


def _folder_resume_notes(path: str) -> dict:
    if Path(path).name.casefold() != "handoff.md":
        return {}
    try:
        content = Path(path).read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError):
        return {}
    notes = {}
    for label in ("TOWER_PROJECT_RESUME", "TOWER_MULTIAPP_HANDOFF"):
        block = content.partition(f"<!-- {label}_START -->")[2].partition(f"<!-- {label}_END -->")[0]
        sections = re.split(r"(?m)^### (.+?)\s*$", block)
        for title, body in zip(sections[1::2], sections[2::2]):
            for marker_kw in ("**Next**", "**이어갈 일**"):
                done, marker, following = body.strip().partition(marker_kw)
                if marker and following.strip():
                    notes[title.strip()] = {"done": done.strip(), "next": following.strip().splitlines()[0]}
                    break
    return notes


def _resume_matches(index: dict, query: str, program_id: str, matched_programs: list[dict], limit: int) -> list[dict]:
    words = [_resume_key(w) for w in query.split() if _resume_key(w)]
    key = _resume_key(query)
    folders = [
        _norm_path(p["project"])
        for p in matched_programs
        if p.get("project") and p["id"].casefold() == (program_id or query).casefold()
    ]
    ranked = []
    for group in ("projects", "legacy"):
        for item in index.get(group, []):
            folder = _norm_path(str(Path(item["path"]).parent))
            in_program = any(folder == fp or folder.startswith(fp + os.sep) for fp in folders)
            if program_id and not in_program:
                continue
            fields = [_resume_key(s) for s in [item["title"], *item.get("aliases", [])]]
            ids = item.get("session_ids", [])
            if not key:
                if group != "projects":
                    continue
                score = 1
            elif key in fields or query in ids:
                score = 100
            elif any(key in f for f in fields):
                score = 80
            elif words and all(any(w in f for f in fields) for w in words):
                score = 65
            elif in_program and (not program_id or not query):
                score = 40
            else:
                continue
            ranked.append((score, int(group == "projects"), item.get("date", ""), item))
    ranked.sort(key=lambda row: row[:3], reverse=True)
    matches = []
    seen = set()
    notes_cache = {}
    for _, _, _, item in ranked:
        identity = (_norm_path(item["path"]), item["title"])
        if identity in seen or not Path(item["path"]).is_file():
            continue
        seen.add(identity)
        p_str = item["path"]
        if p_str not in notes_cache:
            notes_cache[p_str] = _folder_resume_notes(p_str)
        matches.append({**item, **notes_cache[p_str].get(item["title"], {})})
        if len(matches) >= limit:
            break
    return matches


def load_handoff_ledger() -> tuple[list[dict], dict[str, list[dict]]]:
    lp = data_root() / "state" / "chat_handoff_ledger.jsonl"
    if not lp.is_file():
        return [], {}
    try:
        mt = lp.stat().st_mtime
    except OSError:
        return [], {}
    if _LEDGER_CACHE["path"] == str(lp) and _LEDGER_CACHE["mtime"] == mt:
        return _LEDGER_CACHE["records"], _LEDGER_CACHE["by_proj"]  # type: ignore[return-value]
    recs: list[dict] = []
    by_proj: dict[str, list[dict]] = {}
    for line in lp.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.strip():
            continue
        try:
            r = json.loads(line)
        except Exception:
            continue
        recs.append(r)
        np = _norm_path(r.get("project") or "")
        if np:
            by_proj.setdefault(np, []).append(r)
    recs.sort(key=lambda r: (r.get("date") or "", r.get("session_id") or ""), reverse=True)
    for k in by_proj:
        by_proj[k].sort(key=lambda r: (r.get("date") or "", r.get("session_id") or ""), reverse=True)
    _LEDGER_CACHE["path"] = str(lp)
    _LEDGER_CACHE["mtime"] = mt
    _LEDGER_CACHE["records"] = recs
    _LEDGER_CACHE["by_proj"] = by_proj
    return recs, by_proj


def _handoff_for_project(proj_path: str) -> tuple[str, int, list[dict]]:
    np = _norm_path(proj_path)
    if not np:
        return "", 0, []
    hfile = Path(proj_path) / "HANDOFF.md"
    hpath = str(hfile) if hfile.is_file() else ""
    _, by_proj = load_handoff_ledger()
    matched: list[dict] = []
    for k, items in by_proj.items():
        if k == np or k.startswith(np + os.sep):
            matched.extend(items)
    matched.sort(key=lambda r: (r.get("date") or "", r.get("session_id") or ""), reverse=True)
    preview = [
        {
            "date": r.get("date") or "",
            "source": r.get("source") or "",
            "title": (r.get("title") or "")[:90],
            "done": (r.get("done_summary") or "")[:140],
            "next": (r.get("next_todo") or "")[:140],
            "status": r.get("status") or "",
        }
        for r in matched[:5]
    ]
    return hpath, len(matched), preview


def find_handoff(query: str = "", program_id: str = "", limit: int = 15) -> dict:
    recs, _ = load_handoff_ledger()
    matched_progs: list[dict] = []
    if program_id:
        cat = build_catalog()
        matched_progs = [e for e in cat["programs"] if e["id"] == program_id]
    elif query:
        matched_progs = search(query, limit=6)

    index = load_project_handoffs()
    resume_files = _resume_matches(index, query, program_id, matched_progs, limit)
    linked_sessions = {i for item in resume_files for i in item.get("session_ids", [])} if (query or program_id) else set()
    q_low = (query or "").strip().lower()
    toks = [t for t in re.split(r"[\s,/·\-_]+", q_low) if t]

    prog_paths = [_norm_path(p.get("project") or "") for p in matched_progs if p.get("project")]
    scored = []
    for r in recs:
        rp = _norm_path(r.get("project") or "")
        score = 0
        if r.get("session_id") in linked_sessions:
            score += 250
        if any(rp == pp or (pp and rp.startswith(pp + os.sep)) for pp in prog_paths):
            score += 60
        if toks:
            hay = " ".join(
                [
                    r.get("project") or "",
                    r.get("title") or "",
                    r.get("done_summary") or "",
                    r.get("next_todo") or "",
                    r.get("source") or "",
                    r.get("date") or "",
                    r.get("session_id") or "",
                ]
            ).lower()
            hits = sum(1 for t in toks if t in hay)
            if hits == len(toks):
                score += 40 + hits * 10
            elif hits > 0:
                score += hits * 8
        elif not program_id:
            score = 10
        if score > 0:
            scored.append((score, r.get("date") or "", r))

    scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
    sessions = [x[2] for x in scored[:limit]]

    handoff_files = []
    seen_hf: set[str] = set()
    for item in resume_files:
        hp = item["path"]
        if Path(hp).name.lower() == "handoff.md" and hp.lower() not in seen_hf:
            seen_hf.add(hp.lower())
            handoff_files.append({"program_id": program_id, "name": item["title"], "path": hp})
    for p in matched_progs:
        hp = p.get("handoff_path") or ""
        if hp and os.path.isfile(hp) and hp.lower() not in seen_hf:
            seen_hf.add(hp.lower())
            handoff_files.append({"program_id": p["id"], "name": p["name"], "path": hp})
    for r in sessions:
        proj = r.get("project") or ""
        if proj:
            hf = Path(proj) / "HANDOFF.md"
            if hf.is_file() and str(hf).lower() not in seen_hf:
                seen_hf.add(str(hf).lower())
                handoff_files.append({"program_id": "", "name": Path(proj).name, "path": str(hf)})

    master_cfg = load_config().get("master_handoff_md") or ""
    master_md = str(master_cfg) if master_cfg and Path(master_cfg).is_file() else ""

    return {
        "query": query or program_id,
        "resume_index": index.get("resume_index", ""),
        "hold_index": index.get("hold_index", ""),
        "resume_files": resume_files,
        "master_md": master_md,
        "total_ledger": len(recs),
        "handoff_files": handoff_files[:10],
        "programs": [
            {
                "id": p["id"],
                "name": p["name"],
                "project": p["project"],
                "handoff_path": p.get("handoff_path") or "",
                "handoff_count": p.get("handoff_count") or 0,
            }
            for p in matched_progs[:6]
        ],
        "sessions": sessions,
    }


def enrich_program(p: dict, verify_sum: dict | None = None) -> dict:
    group = _infer_group(p)
    tags = list(p.get("tags") or [])
    mcp = p.get("mcp") or ""
    proj = p.get("project") or ""
    proj_exists = bool(proj) and os.path.exists(proj)
    broken = int((verify_sum or {}).get("broken") or 0)
    if not proj_exists:
        status = "archived"
    elif broken > 0:
        status = "warn"
    else:
        status = "active"
    urls = [l.get("url") for l in (p.get("links") or []) if l.get("url")]
    hpath, hcnt, hprev = _handoff_for_project(proj) if proj_exists else ("", 0, [])
    return {
        "group": group,
        "tags": tags,
        "mcp": mcp,
        "catalog_status": status,
        "urls": urls[:3],
        "handoff_path": hpath,
        "handoff_count": hcnt,
        "handoff_preview": hprev,
    }


def _build_entry(p: dict, verify_map: dict) -> dict:
    pid = p.get("id", "")
    v = verify_map.get(pid)
    meta = enrich_program(p, v)
    steps = [s.get("id") for s in (p.get("steps") or []) if s.get("id")]
    return {
        "id": pid,
        "name": p.get("name") or pid,
        "group": meta["group"],
        "cat": p.get("cat") or "",
        "area": p.get("area") or "",
        "status": meta["catalog_status"],
        "project": p.get("project") or "",
        "desc": (p.get("desc") or "").strip(),
        "tags": meta["tags"],
        "mcp": meta["mcp"],
        "steps": steps,
        "urls": meta["urls"],
        "handoff_path": meta["handoff_path"],
        "handoff_count": meta["handoff_count"],
        "inspect_cmd": f"python {CODE_ROOT / 'tower.py'} programs {pid}",
    }


def build_catalog() -> dict:
    import programs

    progs = programs.load_all()
    verify_map = programs.load_verify()
    entries = [_build_entry(p, verify_map) for p in progs if not p.get("error")]
    g_order = ordered_groups(entries)
    entries.sort(
        key=lambda e: (
            g_order.index(e["group"]) if e["group"] in g_order else 999,
            0 if e["status"] == "active" else (1 if e["status"] == "warn" else 2),
            e["id"],
        )
    )
    by_group = {g: [] for g in g_order}
    for e in entries:
        by_group.setdefault(e["group"], []).append(e)
    mcp_map = [
        {"mcp": e["mcp"], "id": e["id"], "name": e["name"], "project": e["project"], "status": e["status"]}
        for e in entries
        if e.get("mcp")
    ]
    return {
        "generated_at": _now_iso(),
        "root": str(data_root()),
        "total": len(entries),
        "active": sum(1 for e in entries if e["status"] == "active"),
        "warn": sum(1 for e in entries if e["status"] == "warn"),
        "archived": sum(1 for e in entries if e["status"] == "archived"),
        "groups": {g: len(by_group.get(g, [])) for g in g_order},
        "group_list": group_meta_list(entries),
        "mcp_servers": mcp_map,
        "programs": entries,
        "website_businesses": load_website_businesses(),
    }


def search(
    query: str = "",
    group: str | None = None,
    include_archived: bool = True,
    limit: int = 25,
    cat_data: dict | None = None,
) -> list[dict]:
    data = cat_data or build_catalog()
    q = (query or "").strip().lower()
    tokens = [t for t in re.split(r"[\s,/·\-_]+", q) if t]
    g_filter = (group or "").strip().lower()
    scored = []
    for e in data["programs"]:
        if not include_archived and e["status"] == "archived":
            continue
        if g_filter and g_filter not in e["group"].lower():
            continue
        if not tokens:
            scored.append((10 if e["status"] == "active" else 1, e))
            continue
        pid_l = e["id"].lower()
        name_l = e["name"].lower()
        tags_l = " ".join(e.get("tags") or []).lower()
        mcp_l = (e.get("mcp") or "").lower()
        meta_l = f"{e['group']} {e['cat']} {e['area']}".lower()
        body_l = f"{e['desc']} {e['project']} {' '.join(e.get('steps') or [])} {' '.join(e.get('urls') or [])}".lower()
        score = 0
        matched_tokens = 0
        if q == pid_l:
            score += 200
        elif q in pid_l:
            score += 80
        if q in name_l:
            score += 60
        for t in tokens:
            ts = 0
            if t == pid_l or t in pid_l.split("-"):
                ts = max(ts, 55)
            elif t in pid_l:
                ts = max(ts, 35)
            if t in name_l:
                ts = max(ts, 40)
            if t in tags_l:
                ts = max(ts, 35)
            if mcp_l and t in mcp_l:
                ts = max(ts, 45)
            if t in meta_l:
                ts = max(ts, 20)
            if t in body_l:
                ts = max(ts, 12)
            if ts > 0:
                matched_tokens += 1
                score += ts
        if matched_tokens == 0:
            continue
        if matched_tokens == len(tokens) and len(tokens) > 1:
            score += 25
        if e["status"] == "archived":
            score -= 15
        scored.append((score, e))
    scored.sort(key=lambda x: (-x[0], x[1]["id"]))
    return [e for _, e in scored[:limit]]


def _esc_md(s: object) -> str:
    return str(s or "").replace("|", "\\|").replace("\r", " ").replace("\n", " ").strip()


def render_markdown(data: dict) -> str:
    cfg = load_config()
    tower_name = cfg.get("tower_name") or "Agent Tower"
    lines = [
        f"# {tower_name} · Master Program & MCP Catalog",
        "",
        f"> Generated: `{data['generated_at']}` | Total **{data['total']}** (Active `{data['active']}` · Needs Check `{data['warn']}` · Archived `{data['archived']}` · MCP `{len(data['mcp_servers'])}`)",
        "",
        "## Quick Agent Lookup Commands",
        "",
        "```bash",
        "python packages/tower/tower.py find <keyword>",
        "python packages/tower/tower.py handoff <project-or-topic>",
        "python packages/tower/tower.py programs <id>",
        "python packages/tower/tower.py step <id> <step> --wait",
        "python packages/tower/tower.py verify --no-url",
        "```",
        "",
    ]
    g_order = ordered_groups(data["programs"])
    by_group = {g: [] for g in g_order}
    for e in data["programs"]:
        by_group.setdefault(e["group"], []).append(e)

    lines.append(f"## Category Summary ({len(g_order)} Groups)")
    lines.append("")
    lines.append("| Group | Total | Active | Warn | Archived | MCP | Focus |")
    lines.append("| --- | ---: | ---: | ---: | ---: | ---: | --- |")
    for g in g_order:
        items = by_group.get(g, [])
        meta = GROUP_META.get(g) or {"icon": "🆕", "hint": "Dynamic category"}
        act = sum(1 for x in items if x["status"] == "active")
        wrn = sum(1 for x in items if x["status"] == "warn")
        arc = sum(1 for x in items if x["status"] == "archived")
        mcp_n = sum(1 for x in items if x.get("mcp"))
        lines.append(f"| {meta.get('icon', '')} {g} | {len(items)} | {act} | {wrn} | {arc} | {mcp_n} | {meta.get('hint', '')} |")
    lines.append("")

    if data["mcp_servers"]:
        lines.append("## Registered MCP Servers")
        lines.append("")
        lines.append("| MCP Name | Tower ID | Name | Status |")
        lines.append("| --- | --- | --- | --- |")
        for m in data["mcp_servers"]:
            lines.append(f"| `{_esc_md(m['mcp'])}` | `{m['id']}` | {_esc_md(m['name'])} | {m['status']} |")
        lines.append("")

    for g in g_order:
        items = by_group.get(g, [])
        if not items:
            continue
        icon = (GROUP_META.get(g) or {}).get("icon", "🆕")
        lines.append(f"## {icon} {g} ({len(items)})")
        lines.append("")
        lines.append("| ID | Name | Status | Summary |")
        lines.append("| --- | --- | --- | --- |")
        for e in items:
            st = "✓" if e["status"] == "active" else ("△" if e["status"] == "warn" else "archived")
            desc = _esc_md(e["desc"])[:100]
            mcp_s = f" **[MCP: `{e['mcp']}`]**" if e.get("mcp") else ""
            lines.append(f"| `{e['id']}` | {_esc_md(e['name'])} | {st} | {desc}{mcp_s} |")
        lines.append("")
    return "\n".join(lines)


def generate() -> dict:
    root = data_root()
    data = build_catalog()
    (root / "catalog.json").write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (root / "CATALOG.md").write_text(render_markdown(data), encoding="utf-8")
    return data
