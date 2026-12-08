# -*- coding: utf-8 -*-
"""Workspace configuration loader for Agent Tower (`packages/tower`).

All environment-specific URLs, paths, process tags, and ownership markers live in
`tower.config.json` (never hardcoded in Python source).
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

CODE_ROOT = Path(__file__).resolve().parent


def data_root() -> Path:
    """Returns active Tower data directory (`AGENT_TOWER_DATA_DIR` or package directory)."""
    override = os.environ.get("AGENT_TOWER_DATA_DIR", "").strip()
    if override:
        return Path(override).resolve()
    return CODE_ROOT


DEFAULT_CONFIG: dict[str, Any] = {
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
}


def load_config(root: Path | None = None) -> dict[str, Any]:
    base = (root or data_root()).resolve()
    cfg_file = Path(os.environ.get("AGENT_TOWER_CONFIG", "") or (base / "tower.config.json"))
    merged = dict(DEFAULT_CONFIG)
    if cfg_file.is_file():
        try:
            loaded = json.loads(cfg_file.read_text(encoding="utf-8-sig"))
            if isinstance(loaded, dict):
                merged.update(loaded)
        except (OSError, ValueError):
            pass
    return merged


def normalize_pairs(items: Any, key_a: str = "name", key_b: str = "url") -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for entry in items or []:
        if isinstance(entry, (list, tuple)) and len(entry) >= 2:
            out.append((str(entry[0]), str(entry[1])))
        elif isinstance(entry, dict) and entry.get(key_a) and entry.get(key_b):
            out.append((str(entry[key_a]), str(entry[key_b])))
    return out
