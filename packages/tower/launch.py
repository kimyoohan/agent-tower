# -*- coding: utf-8 -*-
"""Whitelisted launcher execution engine for Agent Tower (`launch.py`).

- Executes only items declared in `launchers.json` or `programs/*.json` (no arbitrary shell strings).
- Persists execution history to `state/runs.json` and logs to `state/logs/<run_id>.log`.
"""
from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

from config import CODE_ROOT, data_root

_procs: dict[str, subprocess.Popen] = {}
_lock = threading.Lock()
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _state_dir() -> Path:
    return data_root() / "state"


def _runs_file() -> Path:
    return _state_dir() / "runs.json"


def _logs_dir() -> Path:
    return _state_dir() / "logs"


def _reg_file() -> Path:
    return data_root() / "launchers.json"


def _now() -> str:
    from tower import now_iso

    return now_iso()


def registry() -> list[dict]:
    try:
        items = json.loads(_reg_file().read_text(encoding="utf-8")).get("launchers", [])
    except Exception:
        return []
    root = str(data_root())
    return [
        {k: (v.replace("{tower}", root) if isinstance(v, str) else v) for k, v in l.items()}
        for l in items
    ]


def public_registry() -> list[dict]:
    keep = ("id", "name", "project", "kind", "target", "confirm", "note")
    return [{k: v for k, v in l.items() if k in keep} for l in registry()]


def _load_runs() -> dict:
    try:
        return json.loads(_runs_file().read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_runs(r: dict) -> None:
    rf = _runs_file()
    rf.parent.mkdir(parents=True, exist_ok=True)
    tmp = rf.with_suffix(".tmp")
    tmp.write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(rf)


def runs(limit: int = 60) -> list[dict]:
    r = _load_runs()
    return sorted(r.values(), key=lambda x: x.get("started", ""), reverse=True)[:limit]


def _record(run_rec: dict) -> None:
    with _lock:
        r = _load_runs()
        r[run_rec["run_id"]] = run_rec
        if len(r) > 300:
            for k in sorted(r, key=lambda k: r[k].get("started", ""))[: len(r) - 300]:
                old = r.pop(k, None)
                try:
                    if old and old.get("log") and os.path.exists(old["log"]):
                        os.remove(old["log"])
                except Exception:
                    pass
        _save_runs(r)


def _pid_alive(pid: int | None) -> bool:
    if not pid or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def reconcile() -> int:
    try:
        with _lock:
            r = _load_runs()
            n = 0
            for rec in r.values():
                if rec.get("status") != "running" or rec["run_id"] in _procs:
                    continue
                if rec.get("kind") in ("editor", "notebook-open", "url", "folder"):
                    rec.update({"status": "done", "code": 0, "ended": _now(), "note": "opened"})
                elif _pid_alive(rec.get("pid")):
                    rec["note"] = "server restarted — process still running"
                else:
                    rec.update({"status": "ended", "ended": _now(), "note": "ended before server restart"})
                if rec.get("log"):
                    try:
                        rec["log_tail"] = Path(rec["log"]).read_bytes()[-2500:].decode("utf-8", "replace")
                    except Exception:
                        pass
                n += 1
            if n:
                _save_runs(r)
        return n
    except Exception:
        return 0


def prune_logs(days: int = 7) -> int:
    try:
        ld = _logs_dir()
        if not ld.exists():
            return 0
        keep = {os.path.normcase(v.get("log", "")) for v in _load_runs().values() if v.get("log")}
        cutoff = time.time() - days * 86400
        n = 0
        for f in ld.glob("*.log"):
            if os.path.normcase(str(f)) not in keep and f.stat().st_mtime < cutoff:
                f.unlink()
                n += 1
        return n
    except Exception:
        return 0


def _venv_exe(cwd: str | Path, name: str) -> str | None:
    base = Path(cwd)
    candidates = [
        base / "venv" / "Scripts" / name,
        base / ".venv" / "Scripts" / name,
        base / "venv" / "bin" / name.removesuffix(".exe"),
        base / ".venv" / "bin" / name.removesuffix(".exe"),
    ]
    for p in candidates:
        if p.exists():
            return str(p)
    return None


def _open_os_target(target: str) -> None:
    if hasattr(os, "startfile"):
        os.startfile(target)  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", target])
    else:
        subprocess.Popen(["xdg-open", target])


def build_command(l: dict):
    kind = l.get("kind")
    cwd = l.get("cwd") or str(data_root())
    target = l.get("target", "")
    args = [str(a) for a in l.get("args", [])]
    if kind == "notebook-open":
        lab = _venv_exe(cwd, "jupyter-lab.exe") or "jupyter-lab"
        return ([lab] + ([target] if target else []), cwd, True, False)
    if kind == "notebook-run":
        py = l.get("py") or _venv_exe(cwd, "python.exe") or sys.executable
        return ([py, "run_notebook.py", target] + args, cwd, True, False)
    if kind == "bat":
        t = target if os.path.isabs(target) else str(Path(cwd) / target)
        if os.name == "nt":
            return (["cmd", "/c", t] + args, cwd, True, False)
        return (["sh", t] + args, cwd, True, False)
    if kind == "python":
        py = l.get("py") or _venv_exe(cwd, "python.exe") or sys.executable
        return ([py, target] + args, cwd, True, False)
    if kind == "python-gui":
        pyw = sys.executable.replace("python.exe", "pythonw.exe") if os.name == "nt" else sys.executable
        py = l.get("py") or _venv_exe(cwd, "pythonw.exe") or pyw
        return ([py, target] + args, cwd, False, False)
    if kind == "powershell":
        exe = "powershell" if os.name == "nt" else "pwsh"
        return ([exe, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", target] + args, cwd, True, False)
    if kind == "node":
        return (["node", target] + args, cwd, True, False)
    if kind == "editor":
        return ([l.get("exe")] + args, cwd, False, False)
    if kind in ("url", "folder"):
        return (target, cwd, False, "startfile")
    if kind == "tower":
        sub = {"collect": ["collect"], "build-deploy": ["build"]}[target]
        return ([sys.executable, str(CODE_ROOT / "tower.py")] + sub, str(data_root()), True, False)
    raise ValueError(f"unknown kind {kind}")


def run(launcher_id: str, by: str = "ui", extra: dict | None = None, via: str = "local") -> dict:
    if launcher_id == "program":
        import programs

        l = programs.resolve(extra)
    elif launcher_id == "folder":
        p = (extra or {}).get("path", "")
        if not p or not os.path.exists(p):
            raise FileNotFoundError(p)
        l = {"id": "folder", "name": "Open Folder", "kind": "folder", "target": p, "project": p}
    else:
        l = next((x for x in registry() if x.get("id") == launcher_id), None)
        if not l:
            raise KeyError(f"unregistered launcher: {launcher_id}")
    return run_spec(l, by, via)


def run_spec(l: dict, by: str = "ui", via: str = "local") -> dict:
    run_id = "r" + uuid.uuid4().hex[:10]
    rec = {
        "run_id": run_id,
        "launcher": l["id"],
        "name": l.get("name", ""),
        "project": l.get("project", ""),
        "kind": l.get("kind"),
        "by": by,
        "via": via,
        "started": _now(),
        "status": "running",
        "pid": None,
        "code": None,
        "ended": None,
        "log": "",
    }
    if l.get("program"):
        rec["program"] = l["program"]
        rec["step"] = l.get("step")
    try:
        cmd, cwd, _, mode = build_command(l)
        rec["cmd"] = cmd if isinstance(cmd, str) else " ".join(str(x) for x in cmd)
        if mode == "startfile":
            _open_os_target(str(cmd))
            rec.update({"status": "done", "code": 0, "ended": _now()})
        else:
            ld = _logs_dir()
            ld.mkdir(parents=True, exist_ok=True)
            kwargs: dict = {
                "env": dict(
                    os.environ,
                    PYTHONIOENCODING="utf-8",
                    PYTHONUNBUFFERED="1",
                    AGENT_TOWER_DATA_DIR=str(data_root()),
                )
            }
            if os.name == "nt":
                if l.get("console"):
                    kwargs["creationflags"] = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)
                    rec["note"] = "opened in new console"
                else:
                    kwargs["creationflags"] = NOWIN
            if not l.get("console"):
                log_path = ld / f"{run_id}.log"
                logf = open(log_path, "ab")
                kwargs.update({"stdout": logf, "stderr": subprocess.STDOUT, "stdin": subprocess.DEVNULL})
                rec["log"] = str(log_path)
            p = subprocess.Popen(cmd, cwd=cwd, **kwargs)
            rec["pid"] = p.pid
            if l.get("kind") in ("editor", "notebook-open"):
                rec.update({"status": "done", "code": 0, "ended": _now(), "note": f"opened (PID {p.pid})"})
                _record(rec)
                return rec
            _procs[run_id] = p
            threading.Thread(target=_watch, args=(run_id,), daemon=True).start()
    except Exception as e:
        rec.update({"status": "error", "ended": _now(), "error": f"{type(e).__name__}: {e}"})
    _record(rec)
    try:
        from tower import log_event

        log_event(
            by,
            f"run {rec['name']} ({rec['kind']}) -> {rec['status']}"
            + (f" [{rec.get('error')}]" if rec.get("error") else ""),
            project=rec["project"],
            kind="run",
            level="error" if rec["status"] == "error" else "info",
        )
    except Exception:
        pass
    return rec


def _watch(run_id: str) -> None:
    p = _procs.get(run_id)
    if not p:
        return
    code = p.wait()
    with _lock:
        r = _load_runs()
        rec = r.get(run_id)
        if rec:
            rec.update({"status": "done" if code == 0 else "failed", "code": code, "ended": _now()})
            if rec.get("log"):
                try:
                    rec["log_tail"] = Path(rec["log"]).read_bytes()[-2500:].decode("utf-8", "replace")
                except Exception:
                    pass
            _save_runs(r)
    _procs.pop(run_id, None)


def stop(run_id: str) -> bool:
    p = _procs.get(run_id)
    if not p:
        raise KeyError("process is not actively tracked by this server")
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True, creationflags=NOWIN)
    else:
        os.kill(p.pid, signal.SIGTERM)
    return True


def log_tail(run_id: str, n: int = 4000) -> str:
    r = _load_runs().get(run_id)
    if not r or not r.get("log"):
        return ""
    try:
        return Path(r["log"]).read_bytes()[-n:].decode("utf-8", "replace")
    except Exception:
        return ""


def poll_cloud_once() -> int:
    from tower import cloud_call, cloud_cfg

    if not cloud_cfg():
        return 0
    try:
        r = cloud_call("/api/commands", method="GET")
    except Exception:
        return 0
    n = 0
    for c in (r or {}).get("commands", []):
        if c.get("status") != "queued":
            continue
        try:
            rec = run(c.get("launcher"), by=c.get("by", "cloud"), extra=c.get("extra"), via="cloud")
        except Exception as e:
            rec = {"status": "error", "error": f"{type(e).__name__}: {e}", "launcher": c.get("launcher")}
        try:
            cloud_call("/api/commands/done", {"cid": c.get("cid"), "run": rec})
        except Exception:
            pass
        n += 1
    return n


def start_cloud_poller(interval: int = 20) -> None:
    def loop() -> None:
        while True:
            try:
                poll_cloud_once()
            except Exception:
                pass
            time.sleep(interval)

    threading.Thread(target=loop, daemon=True).start()
