#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Agent Tower Core Engine (`tower.py`) — local registry, search, handoff, verification, and dashboard server.

Zero third-party dependencies (Python 3.10+ standard library only).
All workspace-specific URLs, git repos, and folder watchers come from `tower.config.json`.
Local-only mode (`local_only: true`) is enabled by default.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import socket
import ssl
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlsplit, urlunsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):
        pass

NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_orig_run = subprocess.run


def _run_nowin(*a, **kw):
    if os.name == "nt":
        kw.setdefault("creationflags", NOWIN)
    if "stdin" not in kw and kw.get("input") is None:
        kw["stdin"] = subprocess.DEVNULL
    return _orig_run(*a, **kw)


subprocess.run = _run_nowin

import catalog
from config import CODE_ROOT, data_root, load_config, normalize_pairs
import launch
import programs

KST = timezone(timedelta(hours=9))
MAX_EVENTS_KEEP = 2000


def now_iso() -> str:
    return datetime.now(KST).isoformat(timespec="seconds")


def _state_dir() -> Path:
    return data_root() / "state"


def _hb_dir() -> Path:
    return _state_dir() / "heartbeats"


def _events_file() -> Path:
    return _state_dir() / "events.jsonl"


def _overrides_file() -> Path:
    return _state_dir() / "overrides.json"


def _actions_file() -> Path:
    return _state_dir() / "actions.json"


def _collected_file() -> Path:
    return _state_dir() / "collected.json"


def _prefs_file() -> Path:
    return _state_dir() / "ui_prefs.json"


def _db_batch_file() -> Path:
    return _state_dir() / "db_batch.json"


def ensure_dirs() -> None:
    _state_dir().mkdir(parents=True, exist_ok=True)
    _hb_dir().mkdir(parents=True, exist_ok=True)


def read_json(p: Path | None, default):
    if not p:
        return default
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:
        return default


def write_json(p: Path, obj) -> None:
    Path(p).parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(str(p) + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(p)


def latest_inventory() -> Path | None:
    root = data_root()
    cands = sorted(root.glob("inventory-*.merged.json")) or sorted(root.glob("inventory-*.json"))
    cands = [c for c in cands if not c.name.endswith(".raw.json")]
    return cands[-1] if cands else None


def pid_of(path: str) -> str:
    return "p" + hashlib.sha1((path or "").lower().replace("/", "\\").encode("utf-8")).hexdigest()[:10]


def aid_of(action: str, project: str) -> str:
    return "a" + hashlib.sha1((action + "|" + project).encode("utf-8")).hexdigest()[:10]


def log_event(source: str, message: str, project: str = "", kind: str = "info", level: str = "info", data=None) -> dict:
    ensure_dirs()
    ef = _events_file()
    ev = {"ts": now_iso(), "source": source, "project": project, "kind": kind, "level": level, "message": message}
    if data:
        ev["data"] = data
    with ef.open("a", encoding="utf-8") as f:
        f.write(json.dumps(ev, ensure_ascii=False) + "\n")
    try:
        if ef.stat().st_size > 4_000_000:
            lines = ef.read_text(encoding="utf-8").splitlines()[-MAX_EVENTS_KEEP:]
            ef.write_text("\n".join(lines) + "\n", encoding="utf-8")
    except Exception:
        pass
    return ev


def heartbeat(hb_id: str, ok: bool = True, detail: str = "", source: str = "") -> dict:
    ensure_dirs()
    safe = re.sub(r"[^A-Za-z0-9_.\-가-힣]", "_", hb_id)
    doc = {"id": hb_id, "ts": now_iso(), "ok": bool(ok), "detail": detail, "source": source or hb_id}
    write_json(_hb_dir() / f"{safe}.json", doc)
    return doc


def set_status(key: str, status: str, note: str | None = None, by: str = "agent"):
    ensure_dirs()
    inv = read_json(latest_inventory(), {})
    projects_list = inv.get("projects", [])
    target = None
    if key.startswith("p") and len(key) == 11 and re.fullmatch(r"p[0-9a-f]{10}", key):
        target = next((p for p in projects_list if pid_of(p.get("path", "")) == key), None)
    else:
        k = key.lower().replace("/", "\\").rstrip("\\")
        target = next(
            (p for p in projects_list if p.get("path", "").lower().replace("/", "\\").rstrip("\\") == k),
            None,
        )
        if not target:
            target = next(
                (
                    p
                    for p in projects_list
                    if k in p.get("path", "").lower().replace("/", "\\") or k in p.get("name", "").lower()
                ),
                None,
            )
    if not target:
        raise SystemExit(f"project not found: {key}")
    ov = read_json(_overrides_file(), {})
    pid = pid_of(target["path"])
    cur = ov.get(pid, {})
    cur.update({"status": status, "updatedAt": now_iso(), "path": target["path"], "name": target.get("name", ""), "by": by})
    if note is not None:
        cur["note"] = note
    ov[pid] = cur
    write_json(_overrides_file(), ov)
    log_event(by, f"status {target.get('name', '')} -> {status}" + (f" ({note})" if note else ""), project=target["path"], kind="status")
    return pid, target


def action_add(action: str, project: str, priority: str = "P1", why: str = "", by: str = "agent") -> str:
    ensure_dirs()
    acts = read_json(_actions_file(), {})
    aid = aid_of(action, project)
    acts[aid] = {
        "action": action,
        "project": project,
        "priority": priority,
        "why": why,
        "done": False,
        "createdAt": now_iso(),
        "by": by,
    }
    write_json(_actions_file(), acts)
    log_event(by, f"action added [{priority}] {action}", project=project, kind="action")
    return aid


def action_set_done(aid: str, done: bool = True, by: str = "agent") -> None:
    ensure_dirs()
    acts = read_json(_actions_file(), {})
    cur = acts.get(aid, {})
    cur.update({"done": bool(done), "updatedAt": now_iso(), "by": by})
    acts[aid] = cur
    write_json(_actions_file(), acts)
    log_event(by, f"action {'done' if done else 'reopened'} {aid} {cur.get('action', '')}", project=cur.get("project", ""), kind="action")


def ps(cmd: str, timeout: int = 90) -> str:
    if os.name != "nt":
        return ""
    try:
        r = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-NonInteractive",
                "-ExecutionPolicy",
                "Bypass",
                "-Command",
                "[Console]::OutputEncoding=[Text.Encoding]::UTF8; " + cmd,
            ],
            capture_output=True,
            timeout=timeout,
        )
        return r.stdout.decode("utf-8", "replace")
    except Exception:
        return ""


def collect_tasks() -> list[dict]:
    if os.name != "nt":
        return []
    out = ps(
        r"$r = @(); foreach ($t in (Get-ScheduledTask | Where-Object { $_.TaskPath -notlike '\Microsoft\*' })) { try { $i = $t | Get-ScheduledTaskInfo -ErrorAction Stop } catch { $i = $null }; $last = ''; $next = ''; $res = ''; if ($i) { if ($i.LastRunTime -and $i.LastRunTime.Year -gt 2000) { $last = $i.LastRunTime.ToString('yyyy-MM-dd HH:mm') }; if ($i.NextRunTime -and $i.NextRunTime.Year -gt 2000) { $next = $i.NextRunTime.ToString('yyyy-MM-dd HH:mm') }; $res = [string]$i.LastTaskResult }; $act = ''; try { $act = (($t.Actions | ForEach-Object { [string]$_.Execute + ' ' + [string]$_.Arguments }) -join ' | ') } catch {}; $r += [pscustomobject]@{ name=[string]$t.TaskName; state=[string]$t.State; last=$last; next=$next; result=$res; action=$act } }; ConvertTo-Json -InputObject $r -Compress"
    )
    try:
        data = json.loads(out) if out.strip() else []
        if isinstance(data, dict):
            data = [data]
    except Exception:
        data = []
    skip = re.compile(r"Adobe|MSI|OneDrive|NVIDIA|Google|Microsoft|Intel|Edge", re.I)
    return [t for t in data if not skip.search(t.get("name", "") or "")]


def collect_processes() -> list[dict]:
    cfg = load_config()
    watchers = cfg.get("process_watchers") or []
    if os.name != "nt":
        return []
    out = ps(
        r"Get-CimInstance Win32_Process | Where-Object { $_.Name -match '^(node|python|pythonw|codex|claude)(\.exe)?$' } | ForEach-Object { [pscustomobject]@{ pid=$_.ProcessId; name=$_.Name; started=(($_.CreationDate) -as [datetime]).ToString('yyyy-MM-dd HH:mm'); cmd=(($_.CommandLine) -replace '(?i)(password|token|secret|cookie|key)(=|\s+)\S+','$1$2[REDACTED]') } } | ConvertTo-Json -Compress"
    )
    try:
        data = json.loads(out) if out.strip() else []
        if isinstance(data, dict):
            data = [data]
    except Exception:
        data = []
    for d in data:
        c = d.get("cmd") or ""
        d["cmd"] = c[:220]
        tag = ""
        for w in watchers:
            if isinstance(w, dict) and w.get("match") and w["match"] in c:
                tag = str(w.get("tag") or w["match"])
                break
        if not tag:
            tag = (
                "Codex"
                if "codex" in c.lower()
                else "Claude"
                if "claude" in c.lower()
                else "Tower"
                if "tower.py" in c
                else ""
            )
        d["tag"] = tag
    return data


def _ascii_url(u: str) -> str:
    s = urlsplit(u)
    host = s.hostname or ""
    try:
        host_a = host.encode("idna").decode("ascii")
    except Exception:
        host_a = host
    netloc = host_a + (f":{s.port}" if s.port else "")
    return urlunsplit((s.scheme, netloc, quote(s.path, safe="/%:@&=+$,;~") or "/", s.query, ""))


def check_url(u: str, timeout: int = 12) -> dict:
    t0 = time.time()
    try:
        req = urllib.request.Request(_ascii_url(u), headers={"User-Agent": "Mozilla/5.0 agent-tower-collector"})
        with urllib.request.urlopen(req, timeout=timeout, context=ssl.create_default_context()) as r:
            return {"status": r.status, "ok": 200 <= r.status < 400, "ms": int((time.time() - t0) * 1000)}
    except urllib.error.HTTPError as e:
        return {"status": e.code, "ok": e.code in (401, 403, 405), "ms": int((time.time() - t0) * 1000), "note": f"HTTP {e.code}"}
    except Exception as e:
        return {"status": 0, "ok": False, "ms": int((time.time() - t0) * 1000), "note": type(e).__name__}


def collect_health() -> list[dict]:
    urls = normalize_pairs(load_config().get("health_urls"), "name", "url")
    res: list[dict] = []

    def one(name: str, url: str) -> None:
        r = check_url(url)
        r.update({"name": name, "url": url})
        res.append(r)

    ths = [threading.Thread(target=one, args=x) for x in urls]
    for t in ths:
        t.start()
    for t in ths:
        t.join(20)
    return sorted(res, key=lambda r: urls.index((r["name"], r["url"])) if (r["name"], r["url"]) in urls else 99)


def count_dirs(p: str) -> int | None:
    try:
        return sum(1 for x in Path(p).iterdir() if x.is_dir())
    except Exception:
        return None


def newest_mtime(
    p: str,
    depth: int = 2,
    skip: tuple[str, ...] = ("node_modules", ".git", "__pycache__", "venv", ".venv", "logs", "dist", "target"),
) -> str | None:
    best = 0.0
    try:
        base = Path(p)
        if not base.exists():
            return None
        stack = [(base, 0)]
        while stack:
            d, lv = stack.pop()
            try:
                entries = list(d.iterdir())
            except Exception:
                continue
            for e in entries:
                if e.name in skip:
                    continue
                try:
                    m = e.stat().st_mtime
                except Exception:
                    continue
                if m > best:
                    best = m
                if e.is_dir() and lv < depth:
                    stack.append((e, lv + 1))
    except Exception:
        return None
    return datetime.fromtimestamp(best, KST).strftime("%Y-%m-%d %H:%M") if best else None


def collect_blog() -> list[dict]:
    queues = normalize_pairs(load_config().get("content_queues"), "name", "path")
    return [{"name": name, "path": p, "dirs": count_dirs(p), "newest": newest_mtime(p, depth=1)} for name, p in queues]


def collect_git() -> list[dict]:
    repos = [str(r) for r in (load_config().get("git_repos") or []) if r]
    res = []
    for r in repos:
        try:
            st = subprocess.run(["git", "-C", r, "status", "--porcelain"], capture_output=True, timeout=60)
            n = len([l for l in st.stdout.decode("utf-8", "replace").splitlines() if l.strip()])
            lg = subprocess.run(["git", "-C", r, "log", "-1", "--format=%cd", "--date=short"], capture_output=True, timeout=30)
            rem = subprocess.run(["git", "-C", r, "remote"], capture_output=True, timeout=30)
            res.append({"repo": r, "dirty": n, "last_commit": lg.stdout.decode().strip(), "has_remote": bool(rem.stdout.strip())})
        except Exception as e:
            res.append({"repo": r, "error": type(e).__name__})
    return res


def collect_disks() -> list[dict]:
    cfg_drives = [str(d) for d in (load_config().get("drives") or []) if d]
    targets = cfg_drives or [str(data_root())]
    res = []
    seen = set()
    for t in targets:
        try:
            usage = shutil.disk_usage(t)
            label = Path(t).drive.rstrip(":") or "/"
            if label in seen:
                continue
            seen.add(label)
            res.append(
                {
                    "drive": label,
                    "free_gb": round(usage.free / (1024**3), 1),
                    "used_gb": round(usage.used / (1024**3), 1),
                }
            )
        except Exception:
            pass
    return res


def collect_codex_automations() -> list[dict]:
    base = Path.home() / ".codex" / "automations"
    res = []
    if not base.exists():
        return res
    for d in sorted(base.iterdir()):
        f = d / "automation.toml"
        if not f.exists():
            continue
        txt = f.read_text(encoding="utf-8", errors="replace")

        def g(k: str) -> str:
            m = re.search(rf'^\s*{k}\s*=\s*"?([^"\n]*)"?', txt, re.M)
            return m.group(1).strip() if m else ""

        res.append(
            {
                "id": d.name,
                "name": g("name") or g("title") or d.name,
                "status": g("status"),
                "schedule": g("schedule") or g("cron") or g("interval"),
                "mtime": datetime.fromtimestamp(f.stat().st_mtime, KST).strftime("%Y-%m-%d %H:%M"),
            }
        )
    return res


def collect_activity() -> list[dict]:
    roots = normalize_pairs(load_config().get("activity_roots"), "name", "path")
    if not roots:
        roots = [(p["name"], p["project"]) for p in programs.load_all() if not p.get("error") and p.get("project")]
    return [{"name": n, "path": p, "newest": newest_mtime(p, depth=2)} for n, p in roots[:25]]


def load_heartbeats() -> list[dict]:
    ensure_dirs()
    hbs = []
    for f in sorted(_hb_dir().glob("*.json")):
        d = read_json(f, None)
        if d:
            hbs.append(d)
    return hbs


def load_events(limit: int = 60) -> list[dict]:
    ef = _events_file()
    if not ef.exists():
        return []
    lines = ef.read_text(encoding="utf-8").splitlines()[-limit:]
    out = []
    for l in lines:
        try:
            out.append(json.loads(l))
        except Exception:
            pass
    return list(reversed(out))


def collect(quiet: bool = False) -> dict:
    ensure_dirs()
    t0 = time.time()
    data: dict = {"ts": now_iso(), "host": socket.gethostname()}
    steps = [
        ("tasks", collect_tasks),
        ("processes", collect_processes),
        ("health", collect_health),
        ("blog", collect_blog),
        ("git", collect_git),
        ("disks", collect_disks),
        ("codex_automations", collect_codex_automations),
        ("activity", collect_activity),
    ]
    errors = {}
    for k, fn in steps:
        try:
            data[k] = fn()
        except Exception as e:
            data[k] = []
            errors[k] = f"{type(e).__name__}: {e}"
    try:
        data["program_verify"] = {
            k: {kk: v.get(kk) for kk in ("ok", "broken", "warn", "ts")}
            for k, v in programs.verify_all(check_urls=False).items()
        }
    except Exception as e:
        errors["program_verify"] = f"{type(e).__name__}: {e}"
    try:
        data["server"] = "alive" if server_alive() else "inactive"
    except Exception as e:
        errors["server"] = f"{type(e).__name__}: {e}"
    data["errors"] = errors
    data["took_s"] = round(time.time() - t0, 1)

    procs = data.get("processes", [])
    for w in load_config().get("process_watchers") or []:
        if not isinstance(w, dict) or not w.get("tag") or not w.get("hb_id"):
            continue
        tag, hb_id = str(w["tag"]), str(w["hb_id"])
        alive = any(p.get("tag") == tag for p in procs)
        prev = read_json(_hb_dir() / f"{hb_id}.json", None)
        if alive:
            heartbeat(hb_id, True, f"process active: {tag}", source="collector")
        elif prev and prev.get("ok"):
            heartbeat(hb_id, False, f"process missing: {tag}", source="collector")
            log_event("collector", f"process stopped: {tag}", kind="process", level="warn")
    for h in data.get("health", []):
        heartbeat("site:" + h["name"], h["ok"], f"HTTP {h['status']} {h.get('ms', '')}ms", source="collector")
    write_json(_collected_file(), data)
    heartbeat("tower-collector", True, f"{data['took_s']}s, errors={len(errors)}", source="collector")
    if not quiet:
        print(
            f"collected @ {data['ts']} in {data['took_s']}s — "
            f"procs={len(procs)}, health={sum(1 for h in data['health'] if h['ok'])}/{len(data['health'])} ok"
        )
    if cloud_cfg():
        pull(quiet=quiet)
        push(quiet=quiet)
    return data


def build_state() -> dict:
    return {
        "collected": read_json(_collected_file(), {}),
        "heartbeats": load_heartbeats(),
        "events": load_events(80),
        "overrides": read_json(_overrides_file(), {}),
        "actions": read_json(_actions_file(), {}),
        "prefs": read_json(_prefs_file(), {}),
        "launchers": launch.public_registry(),
        "runs": launch.runs(60),
        "programs": programs.public_list(),
        "generated_state_at": now_iso(),
    }


def build(out: str = "dashboard.html") -> None:
    root = data_root()
    inv = latest_inventory()
    if not inv:
        raise SystemExit("No inventory-*.json found — run `python tower.py init` first.")
    state = build_state()
    snap_path = _state_dir() / "state_snapshot.json"
    write_json(snap_path, state)
    env = dict(os.environ, AGENT_TOWER_DATA_DIR=str(root))
    r = subprocess.run(
        [sys.executable, str(CODE_ROOT / "build_dashboard.py"), str(inv), str(root / out), "--state", str(snap_path)],
        capture_output=True,
        env=env,
    )
    print(r.stdout.decode("utf-8", "replace").strip())
    if r.returncode != 0:
        print(r.stderr.decode("utf-8", "replace"))
        raise SystemExit(r.returncode)
    try:
        catalog.generate()
    except Exception as e:
        print("catalog warning:", e)
    log_event("tower", f"rebuilt dashboard ({inv.name})", kind="build")


def local_only_enabled() -> bool:
    root = data_root()
    try:
        value = json.loads((_state_dir() / "local_only.json").read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return bool(load_config(root).get("local_only", True))
    except (OSError, ValueError):
        return True
    return not (isinstance(value, dict) and value.get("enabled") is False)


def cloud_cfg() -> dict[str, str] | None:
    if local_only_enabled():
        return None
    cloud_env = Path.home() / ".secrets" / "tower" / "tower.env"
    cfg: dict[str, str] = {}
    if cloud_env.exists():
        for line in cloud_env.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.strip().startswith("#"):
                k, v = line.split("=", 1)
                cfg[k.strip()] = v.strip()
    return cfg if cfg.get("TOWER_URL") and cfg.get("TOWER_KEY") else None


def cloud_call(path: str, payload=None, method: str = "POST", timeout: int = 30):
    cfg = cloud_cfg()
    if not cfg:
        return None
    url = cfg["TOWER_URL"].rstrip("/") + path
    data = json.dumps(payload or {}, ensure_ascii=False).encode("utf-8") if method == "POST" else None
    req = urllib.request.Request(
        url,
        data=data,
        method=method,
        headers={"Content-Type": "application/json", "X-Tower-Key": cfg["TOWER_KEY"], "User-Agent": "agent-tower"},
    )
    with urllib.request.urlopen(req, timeout=timeout, context=ssl.create_default_context()) as r:
        return json.loads(r.read().decode("utf-8"))


def push(quiet: bool = False):
    if not cloud_cfg():
        if not quiet:
            print("Cloud sync disabled (local_only=true or ~/.secrets/tower/tower.env not configured).")
        return None
    payload = {
        "collected": read_json(_collected_file(), {}),
        "heartbeats": load_heartbeats(),
        "events": load_events(120),
        "host": socket.gethostname(),
        "launchers": launch.public_registry(),
        "runs": launch.runs(60),
        "programs": programs.public_list(),
        "program_defs": programs.all_defs(),
        "snapshots": programs.all_snapshots(),
        "program_verify": programs.load_verify(),
    }
    return cloud_call("/api/push", payload)


def pull(quiet: bool = False):
    if not cloud_cfg():
        return None
    r = cloud_call("/api/pull", {})
    if not r or not r.get("ok"):
        return None
    write_json(_overrides_file(), r.get("overrides") or {})
    write_json(_actions_file(), r.get("actions") or {})
    write_json(_prefs_file(), r.get("prefs") or {})
    return r


def deploy() -> None:
    if local_only_enabled():
        raise SystemExit("Local-only mode is active (`state/local_only.json`); cloud deployment is disabled.")
    raise SystemExit("Configure a `cloud/` Worker project before running `deploy`.")


def init_workspace(target_dir: str = "") -> dict:
    if target_dir:
        os.environ["AGENT_TOWER_DATA_DIR"] = str(Path(target_dir).resolve())
    root = data_root()
    root.mkdir(parents=True, exist_ok=True)
    ensure_dirs()
    (root / "programs").mkdir(parents=True, exist_ok=True)

    cfg_path = root / "tower.config.json"
    created_files: list[str] = []
    if not cfg_path.exists():
        write_json(
            cfg_path,
            {
                "version": 1,
                "tower_name": "Agent Tower",
                "port": 8790,
                "local_only": True,
                "health_urls": [],
                "content_queues": [],
                "git_repos": [],
                "activity_roots": [],
                "drives": [],
                "process_watchers": [],
                "ownership_markers": [],
                "master_handoff_md": "",
            },
        )
        created_files.append(str(cfg_path))

    lo_path = _state_dir() / "local_only.json"
    if not lo_path.exists():
        write_json(lo_path, {"enabled": True})
        created_files.append(str(lo_path))

    launch_path = root / "launchers.json"
    if not launch_path.exists():
        write_json(launch_path, {"launchers": []})
        created_files.append(str(launch_path))

    if not latest_inventory():
        today = datetime.now(KST).strftime("%Y-%m-%d")
        inv_path = root / f"inventory-{today}.json"
        write_json(
            inv_path,
            {
                "generated": today,
                "projects": [
                    {
                        "name": "Agent Tower Workspace",
                        "path": str(root),
                        "status": "active",
                        "category": "Control-MCP",
                        "area": "Agent Orchestration",
                        "purpose": "Local-only program registry, session handoff, and dashboard",
                        "status_evidence": "Initialized via `tower.py init`",
                        "last_activity": today,
                        "next_actions": ["Register your local tools under programs/<id>.json"],
                    }
                ],
                "synthesis": {
                    "headline": "Local Agent Tower initialized and running in local-only mode.",
                    "business_lines": [],
                    "user_action_queue": [],
                },
                "areas": [],
                "critic": {},
            },
        )
        created_files.append(str(inv_path))

    sample_prog = root / "programs" / "tower-self.json"
    if not any((root / "programs").glob("*.json")):
        write_json(
            sample_prog,
            {
                "id": "tower-self",
                "name": "Agent Tower Self-Check",
                "project": "{tower}",
                "group": "Control · Agents · MCP",
                "cat": "Control-MCP",
                "area": "Agent Orchestration",
                "mcp": "tower",
                "desc": "Built-in Agent Tower catalog, verification, and local dashboard builder.",
                "tags": ["tower", "mcp", "catalog", "dashboard", "handoff"],
                "steps": [
                    {
                        "id": "doctor",
                        "name": "Run Tower Doctor",
                        "desc": "Inspect local state, inventory, and server status",
                        "kind": "python",
                        "cwd": "{tower}",
                        "target": str(CODE_ROOT / "tower.py"),
                        "args": ["doctor"],
                    }
                ],
                "panels": [
                    {"id": "programs", "type": "dir", "title": "Registered Programs", "short": "programs", "path": "{tower}/programs", "summary": True}
                ],
                "verify": "doctor",
            },
        )
        created_files.append(str(sample_prog))

    handoff_md = root / "HANDOFF.md"
    if not handoff_md.exists():
        handoff_md.write_text(
            "# Workspace Handoff\n\n"
            "<!-- TOWER_PROJECT_RESUME_START -->\n"
            "### Agent Tower Workspace\n"
            "Initialized clean local Agent Tower workspace.\n\n"
            "**Next**\n"
            "Add `programs/<id>.json` definitions and run `python tower.py build`.\n"
            "<!-- TOWER_PROJECT_RESUME_END -->\n",
            encoding="utf-8",
        )
        created_files.append(str(handoff_md))

    return {"ok": True, "root": str(root), "created": created_files}


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=str(data_root()), **kw)

    def log_message(self, *a):
        pass

    def _json(self, obj, code: int = 200):
        b = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        if self.path.startswith("/api/state"):
            return self._json(build_state())
        if self.path.startswith("/api/launchers"):
            return self._json({"ok": True, "launchers": launch.public_registry(), "runs": launch.runs(60)})
        if self.path.startswith("/api/runs/log"):
            q = parse_qs(urlsplit(self.path).query)
            rid = (q.get("rid") or [""])[0]
            n = int((q.get("n") or ["4000"])[0])
            return self._json({"ok": True, "rid": rid, "log": launch.log_tail(rid, max(200, min(n, 200000)))})
        if self.path.startswith("/api/verify"):
            pid = (parse_qs(urlsplit(self.path).query).get("id") or [""])[0]
            return self._json({"ok": True, "verify": programs.verify_one(pid) if pid else programs.verify_all()})
        if self.path.startswith("/api/catalog"):
            return self._json({"ok": True, "catalog": catalog.build_catalog()})
        if self.path.startswith("/api/search"):
            q = parse_qs(urlsplit(self.path).query)
            query = (q.get("q") or [""])[0]
            group = (q.get("group") or [""])[0] or None
            lim = int((q.get("limit") or ["25"])[0])
            return self._json(
                {"ok": True, "query": query, "group": group, "results": catalog.search(query, group=group, limit=max(1, min(lim, 200)))}
            )
        if self.path.startswith("/api/handoff"):
            q = parse_qs(urlsplit(self.path).query)
            query = (q.get("q") or [""])[0]
            pid = (q.get("id") or [""])[0]
            lim = int((q.get("limit") or ["15"])[0])
            return self._json({"ok": True, **catalog.find_handoff(query=query, program_id=pid, limit=max(1, min(lim, 100)))})
        if self.path.startswith("/api/programs"):
            return self._json({"ok": True, "programs": programs.public_list()})
        if self.path.startswith("/api/program?") or self.path == "/api/program":
            pid = (parse_qs(urlsplit(self.path).query).get("id") or [""])[0]
            p = programs.get(pid)
            if not p:
                return self._json({"ok": False, "error": f"unknown program: {pid}"}, 404)
            return self._json(
                {
                    "ok": True,
                    "program": p,
                    "snapshot": programs.snapshot(p, max_age=3) if not p.get("error") else None,
                    "verify": programs.load_verify().get(pid),
                }
            )
        if self.path.startswith("/files/"):
            fp = Path(unquote(self.path[len("/files/") :].split("?")[0]))
            if not fp.is_file() or not programs.file_allowed(str(fp)):
                return self._json({"ok": False, "error": "forbidden file"}, 403)
            raw = fp.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", programs.FILE_EXT[fp.suffix.lower()])
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Robots-Tag", "noindex")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return
        if self.path.startswith("/api/collect"):
            threading.Thread(target=collect, kwargs={"quiet": True}, daemon=True).start()
            return self._json({"ok": True, "started": now_iso()})
        if self.path in ("/", "/index.html"):
            self.path = "/dashboard.html"
        return super().do_GET()

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0) or 0)
        body = self.rfile.read(n) if n else b""
        try:
            payload = json.loads(body.decode("utf-8") or "{}")
        except Exception:
            return self._json({"ok": False, "error": "bad json"}, 400)
        by = payload.get("by", "ui")
        try:
            if self.path == "/api/event":
                return self._json(
                    {
                        "ok": True,
                        "event": log_event(
                            payload.get("source", by),
                            payload.get("message", ""),
                            payload.get("project", ""),
                            payload.get("kind", "info"),
                            payload.get("level", "info"),
                            payload.get("data"),
                        ),
                    }
                )
            if self.path == "/api/heartbeat":
                return self._json(
                    {"ok": True, "hb": heartbeat(payload["id"], payload.get("ok", True), payload.get("detail", ""), payload.get("source", ""))}
                )
            if self.path == "/api/status":
                pid, t = set_status(payload["key"], payload["status"], payload.get("note"), by)
                return self._json({"ok": True, "pid": pid, "name": t.get("name")})
            if self.path == "/api/action":
                if payload.get("op") == "add":
                    return self._json(
                        {
                            "ok": True,
                            "aid": action_add(
                                payload["action"], payload.get("project", ""), payload.get("priority", "P1"), payload.get("why", ""), by
                            ),
                        }
                    )
                action_set_done(payload["aid"], payload.get("done", True), by)
                return self._json({"ok": True})
            if self.path == "/api/build":
                build()
                return self._json({"ok": True})
            if self.path == "/api/run":
                rec = launch.run(payload.get("launcher", ""), by=by, extra=payload.get("extra"))
                return self._json({"ok": rec.get("status") != "error", "run": rec})
            if self.path == "/api/stop":
                launch.stop(payload.get("run_id", ""))
                return self._json({"ok": True})
            if self.path == "/api/prefs":
                pr = payload.get("prefs")
                if not isinstance(pr, dict):
                    return self._json({"ok": False, "error": "prefs must be object"}, 400)
                write_json(_prefs_file(), pr)
                return self._json({"ok": True})
        except SystemExit as e:
            return self._json({"ok": False, "error": str(e)}, 400)
        except Exception as e:
            return self._json({"ok": False, "error": f"{type(e).__name__}: {e}"}, 500)
        return self._json({"ok": False, "error": "unknown endpoint"}, 404)


def server_alive(port: int | None = None, timeout: int = 3) -> bool:
    p = port or int(load_config().get("port") or 8790)
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{p}/api/state", timeout=timeout) as r:
            return r.status == 200
    except Exception:
        return False


def serve(port: int = 8790) -> None:
    ensure_dirs()
    launch.prune_logs()
    launch.reconcile()
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    heartbeat("tower-server", True, f"port {port}", source="server")
    log_event("tower", f"live server listening on 127.0.0.1:{port}", kind="server")
    tower_name = load_config().get("tower_name") or "Agent Tower"
    print(f"{tower_name} live server: http://127.0.0.1:{port}/  (Ctrl+C to stop)")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


def doctor() -> None:
    root = data_root()
    print("ROOT:", root)
    print("inventory:", latest_inventory())
    print("local_only:", local_only_enabled())
    print("state files:", [p.name for p in _state_dir().glob("*")] if _state_dir().exists() else "none")
    print("heartbeats:", len(load_heartbeats()), "| events:", len(load_events(10**5)))
    port = int(load_config().get("port") or 8790)
    print("server:", "alive" if server_alive(port) else "offline")


def _api_post(path: str, payload: dict, timeout: int = 30) -> dict:
    port = int(load_config().get("port") or 8790)
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}{path}",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def cli_run(launcher: str, extra: dict | None = None, by: str = "agent", wait: bool = False, yes: bool = False, max_wait: int = 7200) -> dict:
    spec = None
    try:
        if launcher == "program":
            spec = programs.resolve(extra)
        elif launcher != "folder":
            spec = next((x for x in launch.registry() if x.get("id") == launcher), None)
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}
    if spec is None and launcher not in ("folder",):
        return {"ok": False, "error": f"unregistered launcher: {launcher}"}
    if spec and spec.get("confirm") and not yes:
        return {"ok": False, "error": f"confirmation required for '{spec.get('name')}' — re-run with --yes", "confirm": True}
    if server_alive():
        j = _api_post("/api/run", {"launcher": launcher, "extra": extra, "by": by})
        rec = j.get("run") or {}
        if not wait or rec.get("status") != "running":
            return {"ok": j.get("ok", False), "run": rec, "via": "server"}
        t0 = time.time()
        while time.time() - t0 < max_wait:
            time.sleep(1)
            cur = next((x for x in launch.runs(300) if x.get("run_id") == rec.get("run_id")), None)
            if cur and cur.get("status") != "running":
                return {"ok": cur.get("status") == "done", "run": cur, "via": "server", "log_tail": launch.log_tail(cur["run_id"], 3000)}
        return {"ok": False, "run": rec, "error": "timeout"}
    rec = launch.run(launcher, by=by, extra=extra)
    p = launch._procs.get(rec.get("run_id"))
    if p is not None:
        try:
            p.wait(timeout=max_wait)
        except Exception:
            pass
        time.sleep(0.2)
        rec = next((x for x in launch.runs(300) if x.get("run_id") == rec["run_id"]), rec)
    return {"ok": rec.get("status") == "done", "run": rec, "via": "direct", "log_tail": launch.log_tail(rec.get("run_id", ""), 3000)}


def _print_run(res: dict) -> None:
    r = res.get("run") or {}
    print(
        f"{'OK' if res.get('ok') else 'FAIL'} {r.get('name', '')} | "
        f"status={r.get('status')} exit={r.get('code')} via={res.get('via', '')} run_id={r.get('run_id', '')}"
        + (f" | {res.get('error')}" if res.get("error") else "")
    )
    if res.get("log_tail"):
        print("--- log tail ---")
        print(res["log_tail"].strip()[-3000:])


def main() -> None:
    ap = argparse.ArgumentParser(description="Agent Tower Core Engine")
    sub = ap.add_subparsers(dest="cmd")

    s = sub.add_parser("init", help="Initialize a clean Agent Tower workspace")
    s.add_argument("--dir", default="", help="Workspace directory (defaults to AGENT_TOWER_DATA_DIR or package dir)")
    s.add_argument("--json", action="store_true", dest="as_json")

    s = sub.add_parser("collect")
    s.add_argument("--quiet", action="store_true")

    sub.add_parser("build")
    sub.add_parser("doctor")
    sub.add_parser("push")
    sub.add_parser("pull")
    sub.add_parser("deploy")

    s = sub.add_parser("serve")
    s.add_argument("--port", type=int, default=8790)

    s = sub.add_parser("event")
    s.add_argument("message")
    s.add_argument("--source", default="agent")
    s.add_argument("--project", default="")
    s.add_argument("--kind", default="info")
    s.add_argument("--level", default="info")

    s = sub.add_parser("heartbeat")
    s.add_argument("id")
    s.add_argument("--fail", action="store_true")
    s.add_argument("--detail", default="")
    s.add_argument("--source", default="")

    s = sub.add_parser("status")
    s.add_argument("key")
    s.add_argument("status", choices=["active", "dormant", "stale", "done", "abandoned", "unknown"])
    s.add_argument("--note")
    s.add_argument("--by", default="agent")

    s = sub.add_parser("action")
    s.add_argument("op", choices=["add", "done", "open", "list"])
    s.add_argument("arg", nargs="?")
    s.add_argument("--project", default="")
    s.add_argument("--priority", default="P1")
    s.add_argument("--why", default="")
    s.add_argument("--by", default="agent")

    s = sub.add_parser("run")
    s.add_argument("launcher")
    s.add_argument("--wait", action="store_true")
    s.add_argument("--yes", action="store_true")
    s.add_argument("--by", default="agent")

    s = sub.add_parser("step")
    s.add_argument("program")
    s.add_argument("step")
    s.add_argument("--param", action="append", default=[])
    s.add_argument("--wait", action="store_true")
    s.add_argument("--yes", action="store_true")
    s.add_argument("--by", default="agent")

    s = sub.add_parser("script")
    s.add_argument("program")
    s.add_argument("script")
    s.add_argument("--wait", action="store_true")
    s.add_argument("--yes", action="store_true")
    s.add_argument("--by", default="agent")

    s = sub.add_parser("programs")
    s.add_argument("program", nargs="?")

    for alias in ("find", "search"):
        s = sub.add_parser(alias)
        s.add_argument("query", nargs="*")
        s.add_argument("--group", default="")
        s.add_argument("--active-only", action="store_true")
        s.add_argument("--limit", type=int, default=20)
        s.add_argument("--json", action="store_true", dest="as_json")

    s = sub.add_parser("handoff")
    s.add_argument("query", nargs="*")
    s.add_argument("--id", default="")
    s.add_argument("--limit", type=int, default=10)
    s.add_argument("--json", action="store_true", dest="as_json")

    sub.add_parser("catalog")
    s = sub.add_parser("runs")
    s.add_argument("-n", type=int, default=15)
    s = sub.add_parser("verify")
    s.add_argument("program", nargs="?")
    s.add_argument("--no-url", action="store_true")

    s = sub.add_parser("pipeline", help="Run 2-stage isolated pipeline (super-prompt-iso -> codesym Stage 2)")
    s.add_argument("--request", required=True, help="Raw user request (Stage 1 isolated input only)")
    s.add_argument("--work-dir", required=True, help="Target workspace directory for archive + Stage 2 codesym")
    s.add_argument("--title", default="pipeline-task")
    s.add_argument("--domain-hint", default="")
    s.add_argument("--engine", default="auto", choices=["auto", "claude", "codex"])
    s.add_argument("--codesym-js", default="return index.status();")
    s.add_argument("--no-lint", action="store_true")
    s.add_argument("--json", action="store_true", dest="as_json")

    a = ap.parse_args()
    if a.cmd == "init":
        res = init_workspace(a.dir)
        if a.as_json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print(f"Initialized Agent Tower workspace at {res['root']} ({len(res['created'])} files created)")
    elif a.cmd == "collect":
        collect(quiet=a.quiet)
    elif a.cmd == "build":
        build()
    elif a.cmd == "serve":
        serve(a.port)
    elif a.cmd == "push":
        push()
    elif a.cmd == "pull":
        pull()
    elif a.cmd == "deploy":
        deploy()
    elif a.cmd == "run":
        res = cli_run(a.launcher, by=a.by, wait=a.wait, yes=a.yes)
        _print_run(res)
        sys.exit(0 if res.get("ok") else 1)
    elif a.cmd == "step":
        params = dict(kv.split("=", 1) for kv in a.param if "=" in kv)
        res = cli_run("program", {"program": a.program, "step": a.step, "params": params}, by=a.by, wait=a.wait, yes=a.yes)
        _print_run(res)
        sys.exit(0 if res.get("ok") else 1)
    elif a.cmd == "script":
        res = cli_run("program", {"program": a.program, "script": a.script}, by=a.by, wait=a.wait, yes=a.yes)
        _print_run(res)
        sys.exit(0 if res.get("ok") else 1)
    elif a.cmd == "programs":
        if a.program:
            p = programs.get(a.program)
            if not p:
                print("unknown program:", a.program)
                sys.exit(1)
            print(f"{p['id']} — {p['name']}\nproject: {p.get('project')}\n{p.get('desc', '')}")
            for st in p.get("steps") or []:
                print(f"  step {st['id']}: {st['name']} — {st.get('desc', '')}")
        else:
            for p in programs.public_list():
                v = p.get("verify") or {}
                print(f"{p['id']:20} {p['name'][:36]:38} steps={p['steps']:2} | verify={'ERR:' + str(v['broken']) if v.get('broken') else ('OK' if v else '?')}")
    elif a.cmd in ("find", "search"):
        q = " ".join(a.query or []).strip()
        res = catalog.search(q, group=a.group or None, include_archived=not a.active_only, limit=a.limit)
        if a.as_json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        elif not res:
            print("No matches:", q or a.group)
        else:
            for e in res:
                mcp_s = f" [MCP:{e['mcp']}]" if e.get("mcp") else ""
                print(f"{e['id']:26} | {e['status']:8} | {e['group']:28} | {e['name']}{mcp_s}")
    elif a.cmd == "handoff":
        q = " ".join(a.query or []).strip()
        res = catalog.find_handoff(query=q, program_id=a.id, limit=a.limit)
        if a.as_json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print(f"[Handoff Lookup] {res['query'] or '(all)'} | handoff_files={len(res['handoff_files'])}")
            for hf in res.get("handoff_files") or []:
                print(f"  HANDOFF.md: {hf['path']}")
    elif a.cmd == "catalog":
        d = catalog.generate()
        print(f"Updated CATALOG.md & catalog.json: total={d['total']} (active={d['active']})")
    elif a.cmd == "runs":
        for r in launch.runs(a.n):
            print(f"{r.get('started', '')[:16]} {r.get('status', ''):8} exit={str(r.get('code')):4} {r.get('name', '')[:40]}")
    elif a.cmd == "verify":
        if a.program:
            v = programs.verify_one(a.program, check_urls=not a.no_url)
            print(f"{a.program}: broken={v['broken']}, warn={v['warn']}, checks={len(v['checks'])}")
            sys.exit(1 if v["broken"] else 0)
        else:
            res = programs.verify_all(check_urls=not a.no_url)
            bad = {k: v for k, v in res.items() if v["broken"]}
            print(f"Verified {len(res)} programs — broken={len(bad)}")
            sys.exit(1 if bad else 0)
    elif a.cmd == "pipeline":
        import pipeline

        res = pipeline.run_two_stage_pipeline(
            request=a.request,
            work_dir=a.work_dir,
            title=a.title,
            domain_hint=a.domain_hint,
            engine=a.engine,
            codesym_js=a.codesym_js,
            enforce_lint=not a.no_lint,
            dry_run=True,
        )
        if a.as_json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print(f"[pipeline] ok={res['ok']} lint={res['lint']['score']}/100 archive={res.get('archive_path')}")
        sys.exit(0 if res.get("ok") else 1)
    elif a.cmd == "doctor":
        doctor()
    elif a.cmd == "event":
        print(log_event(a.source, a.message, a.project, a.kind, a.level))
    elif a.cmd == "heartbeat":
        print(heartbeat(a.id, not a.fail, a.detail, a.source))
    elif a.cmd == "status":
        pid, t = set_status(a.key, a.status, a.note, a.by)
        print(pid, t.get("name"), "->", a.status)
    elif a.cmd == "action":
        if a.op == "add":
            print(action_add(a.arg, a.project, a.priority, a.why, a.by))
        elif a.op == "done":
            action_set_done(a.arg, True, a.by)
        elif a.op == "open":
            action_set_done(a.arg, False, a.by)
        else:
            for aid, x in read_json(_actions_file(), {}).items():
                print(("[x]" if x.get("done") else "[ ]"), aid, x.get("priority"), x.get("action"))
    else:
        ap.print_help()


if __name__ == "__main__":
    main()
