# -*- coding: utf-8 -*-
"""Lightweight fire-and-forget heartbeat and event reporter for Agent Tower.

Never raises exceptions so instrumented scripts keep running even when the
local server is offline. Respects local-only mode by default (`local_only: true`).

Usage:
    import tower_report
    tower_report.heartbeat("worker-nightly", ok=True, detail="processed 42 items")
    tower_report.event("Nightly batch complete", project="<WORKSPACE>/my-service")
"""
from __future__ import annotations

import json
import os
import ssl
import urllib.request
from pathlib import Path

from config import data_root, load_config


def _local_url() -> str:
    port = int(load_config().get("port") or 8790)
    return f"http://127.0.0.1:{port}"


def _local_only_enabled() -> bool:
    root = data_root()
    try:
        value = json.loads((root / "state" / "local_only.json").read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return bool(load_config(root).get("local_only", True))
    except (OSError, ValueError):
        return True
    return not (isinstance(value, dict) and value.get("enabled") is False)


def _cloud() -> dict[str, str] | None:
    if _local_only_enabled():
        return None
    env_file = Path.home() / ".secrets" / "tower" / "tower.env"
    try:
        cfg: dict[str, str] = {}
        for line in env_file.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.strip().startswith("#"):
                k, v = line.split("=", 1)
                cfg[k.strip()] = v.strip()
        if cfg.get("TOWER_URL") and cfg.get("TOWER_KEY"):
            return cfg
    except Exception:
        pass
    return None


def _post(path: str, payload: dict[str, object], timeout: int = 5) -> bool:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    try:
        req = urllib.request.Request(
            _local_url() + path,
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status == 200
    except Exception:
        pass
    cfg = _cloud()
    if not cfg:
        return False
    try:
        req = urllib.request.Request(
            cfg["TOWER_URL"].rstrip("/") + path,
            data=data,
            method="POST",
            headers={
                "Content-Type": "application/json",
                "X-Tower-Key": cfg["TOWER_KEY"],
                "User-Agent": "tower_report",
            },
        )
        with urllib.request.urlopen(req, timeout=timeout, context=ssl.create_default_context()) as r:
            return r.status == 200
    except Exception:
        return False


def heartbeat(hb_id: str, ok: bool = True, detail: str = "", source: str = "program") -> bool:
    try:
        clean_id = str(hb_id).replace(":", "_").replace("/", "_").replace("\\", "_")
        return _post(
            "/api/heartbeat",
            {"id": clean_id, "ok": bool(ok), "detail": str(detail)[:300], "source": source},
        )
    except Exception:
        return False


def event(
    message: str,
    project: str = "",
    kind: str = "program",
    level: str = "info",
    source: str = "program",
) -> bool:
    try:
        return _post(
            "/api/event",
            {
                "message": str(message)[:500],
                "project": str(project),
                "kind": kind,
                "level": level,
                "source": source,
            },
        )
    except Exception:
        return False


def heartbeat_local(hb_id: str, ok: bool = True, detail: str = "", source: str = "program") -> bool:
    try:
        from tower import heartbeat as write_heartbeat

        write_heartbeat(str(hb_id), bool(ok), str(detail)[:300], str(source))
        return True
    except Exception:
        return False


def event_local(
    message: str,
    project: str = "",
    kind: str = "program",
    level: str = "info",
    source: str = "program",
) -> bool:
    try:
        from tower import log_event

        log_event(str(source), str(message)[:500], str(project), kind, level)
        return True
    except Exception:
        return False


if __name__ == "__main__":
    import sys

    a = sys.argv[1:]
    if a and a[0] == "heartbeat" and len(a) >= 2:
        print(heartbeat(a[1], ok="--fail" not in a, detail=" ".join(x for x in a[2:] if x != "--fail")))
    elif a and a[0] == "event" and len(a) >= 2:
        print(event(" ".join(a[1:])))
    else:
        print("usage: tower_report.py heartbeat <id> [--fail] [detail...] | event <message>")
