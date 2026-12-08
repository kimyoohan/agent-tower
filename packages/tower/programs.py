# -*- coding: utf-8 -*-
"""Program definition, folder snapshot, and connection-verification engine (`programs.py`).

- Each `programs/<id>.json` file defines one tool/project cockpit (steps, inputs, folder panels, links).
- Only steps declared in the JSON definition or matching a `scripts` panel pattern can execute.
- `{tower}` and `{project}` variables expand automatically across drives and OSes.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import ssl
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from config import data_root
import verify_cache

_cache: dict[str, tuple[float, dict]] = {}
_lock = threading.Lock()
SLOT_RE_DEFAULT = r"^\d\d-\d\d-\d\d,\d\d_\d\d$"
IMG_EXT = (".jpg", ".jpeg", ".png", ".webp", ".gif")
SAFE_PARAM = re.compile(r"^[\w\-.,:/\\ ㄱ-ㅎ가-힣()]{0,120}$")
FILE_EXT = {
    ".html": "text/html; charset=utf-8",
    ".htm": "text/html; charset=utf-8",
    ".txt": "text/plain; charset=utf-8",
    ".md": "text/plain; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".log": "text/plain; charset=utf-8",
    ".csv": "text/plain; charset=utf-8",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".svg": "image/svg+xml",
}
CODE_KINDS = ("python", "python-gui", "notebook-run", "notebook-open", "bat", "powershell", "node")
SENSITIVE_NAME = re.compile(
    r"(?i)(password|passwd|secret|credential|token|api[_-]?key|\.env$|^config\.json$|cookies?|auth\.json$)"
)


def _pdir() -> Path:
    return data_root() / "programs"


def _verify_file() -> Path:
    return data_root() / "state" / "program_verify.json"


def _now() -> str:
    from tower import now_iso

    return now_iso()


def _subst(s, vars_: dict):
    if not isinstance(s, str):
        return s
    for _ in range(4):
        out = re.sub(r"\{(\w+)\}", lambda m: str(vars_.get(m.group(1), m.group(0))), s)
        if out == s:
            break
        s = out
    return s


def _expand(obj, vars_: dict):
    if isinstance(obj, dict):
        return {k: _expand(v, vars_) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_expand(v, vars_) for v in obj]
    return _subst(obj, vars_)


def editor_exe() -> str | None:
    env_ed = os.environ.get("EDITOR", "").strip()
    if env_ed:
        found = shutil.which(env_ed) or (env_ed if os.path.isfile(env_ed) else None)
        if found:
            return found
    for cand in ("antigravity", "agy", "cursor", "code"):
        found = shutil.which(cand)
        if found:
            return found
    return None


def _hb_ids(d: dict) -> list[str]:
    ids = set(d.get("hb_ids") or [])
    base = os.path.basename((d.get("project") or "").rstrip("\\/"))
    if base:
        ids.add("prog_" + base)
    for st in d.get("steps") or []:
        t = st.get("target", "") if st.get("kind") in ("notebook-run", "notebook-open") else ""
        if t and t.lower().endswith(".ipynb"):
            ids.add("nb_" + Path(t).stem)
    return sorted(ids)


def _code_path(d: dict) -> str:
    for st in d.get("steps") or []:
        if st.get("kind") == "notebook-open" and st.get("target"):
            return str(Path(st.get("cwd") or d.get("project", "")) / st["target"])
    return d.get("project", "")


def _step_code(d: dict, st: dict) -> str:
    t = cwd = ""
    if st.get("launcher"):
        try:
            import launch

            l = next((x for x in launch.registry() if x.get("id") == st["launcher"]), None)
            if l and l.get("kind") in CODE_KINDS:
                t, cwd = l.get("target", ""), l.get("cwd", "")
        except Exception:
            pass
    elif st.get("kind", "python") in CODE_KINDS and st.get("target"):
        t, cwd = st["target"], st.get("cwd", "")
    elif st.get("file"):
        t = st["file"]
    if not t:
        return ""
    p = t if os.path.isabs(t) else str(Path(cwd or d.get("project", "")) / t)
    return p if os.path.exists(p) else ""


def load_all() -> list[dict]:
    out: list[dict] = []
    pdir = _pdir()
    if not pdir.exists():
        return out
    root_str = str(data_root())
    for f in sorted(pdir.glob("*.json")):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except Exception as e:
            out.append(
                {
                    "id": f.stem,
                    "name": f.stem,
                    "project": "",
                    "error": f"{type(e).__name__}: {e}",
                    "steps": [],
                    "panels": [],
                    "file": str(f),
                }
            )
            continue
        vars_ = dict(d.get("vars") or {})
        vars_.setdefault("tower", root_str)
        vars_.setdefault("project", d.get("project", ""))
        for _ in range(4):
            vars_ = {k: _subst(v, vars_) for k, v in vars_.items()}
        d = _expand(d, vars_)
        d["vars"] = vars_
        d.setdefault("id", f.stem)
        d["file"] = str(f)
        d["code"] = _code_path(d)
        for st in d.get("steps") or []:
            st["code"] = _step_code(d, st)
        d["hb_ids"] = _hb_ids(d)
        out.append(d)
    return out


def get(pid: str) -> dict | None:
    return next((p for p in load_all() if p.get("id") == pid), None)


def open_spec(prog: dict, path: str) -> dict:
    ap = os.path.abspath(str(path))
    bn = os.path.basename(ap) or ap
    candidates = (
        [prog.get("project", "")]
        + [v for v in (prog.get("vars") or {}).values() if isinstance(v, str)]
        + [pn.get("path", "") for pn in prog.get("panels") or []]
        + [prog.get("code", "")]
        + [st.get("code", "") for st in prog.get("steps") or []]
    )
    roots = [os.path.normcase(os.path.abspath(r)) for r in candidates if r and os.path.isabs(r)]
    n = os.path.normcase(ap)
    if not os.path.exists(ap) or not any(
        n == r or n.startswith(r.rstrip("\\/") + os.sep) for r in roots
    ):
        raise PermissionError(f"outside program scope: {path}")
    base = {"id": f"{prog['id']}:open", "project": prog.get("project", ""), "program": prog["id"], "step": "open:" + bn}
    if ap.lower().endswith(".ipynb"):
        return dict(base, name="Open Notebook: " + bn, kind="notebook-open", cwd=prog.get("project") or str(Path(ap).parent), target=ap)
    exe = editor_exe()
    if exe:
        proj = prog.get("project") if os.path.isdir(prog.get("project", "")) else (ap if os.path.isdir(ap) else str(Path(ap).parent))
        args = [proj] if os.path.isdir(ap) and n == os.path.normcase(proj) else [proj, ap]
        return dict(base, name="Open in Editor: " + bn, kind="editor", exe=exe, cwd=proj, args=args)
    return dict(base, name="Open: " + bn, kind="folder", target=ap)


def _mtime(p: Path) -> str:
    try:
        return time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(p.stat().st_mtime))
    except Exception:
        return ""


def _title_of(folder: Path) -> str:
    t = folder / "title.txt"
    try:
        if t.exists():
            lines = [l.strip() for l in t.read_text(encoding="utf-8-sig").splitlines() if l.strip()]
            if lines:
                return lines[0][:90]
    except Exception:
        pass
    for name in ("Content.html", "Content.txt", "README.md"):
        f = folder / name
        if not f.exists():
            continue
        try:
            h = f.read_text(encoding="utf-8", errors="replace")[:20000]
            m = re.search(r"<title>(.*?)</title>", h, re.S) or re.search(r"<h[12][^>]*>(.*?)</h[12]>", h, re.S)
            if m:
                return re.sub(r"<[^>]+>", "", m.group(1)).strip()[:90]
            return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", h)).strip()[:90]
        except Exception:
            pass
    return ""


def _panel_slots(p: dict) -> dict:
    root = Path(p.get("path", ""))
    pat = re.compile(p.get("pattern") or SLOT_RE_DEFAULT)
    if not root.exists():
        return {"path": str(root), "missing": True, "items": [], "count": 0}
    dirs = sorted(
        [d for d in root.iterdir() if d.is_dir() and pat.match(d.name)],
        key=lambda d: d.name,
        reverse=(p.get("order") == "desc"),
    )
    lim = int(p.get("limit") or 60)
    items = []
    for d in dirs[:lim]:
        try:
            names = os.listdir(d)
        except Exception:
            names = []
        content = next((d / n for n in ("Content.html", "Content.txt") if n in names), None)
        preview = next((d / n for n in ("preview.html",) if n in names), None)
        items.append(
            {
                "name": d.name,
                "path": str(d),
                "title": _title_of(d),
                "images": len([n for n in names if n.lower().endswith(IMG_EXT)]),
                "content": str(content) if content else "",
                "preview": str(preview) if preview else "",
                "quality": None,
                "mtime": _mtime(d),
            }
        )
    return {"path": str(root), "items": items, "count": len(dirs), "fails": 0, "partial": len(dirs) > lim}


def _panel_dir(p: dict) -> dict:
    root = Path(p.get("path", ""))
    if not root.exists():
        return {"path": str(root), "missing": True, "items": [], "count": 0}
    pat = re.compile(p["pattern"]) if p.get("pattern") else None
    items = []
    for d in root.iterdir():
        if d.name.startswith(".") or (pat and not pat.match(d.name)):
            continue
        try:
            st = d.stat()
        except Exception:
            continue
        items.append(
            {
                "name": d.name,
                "path": str(d),
                "dir": d.is_dir(),
                "size": None if d.is_dir() else st.st_size,
                "mtime": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(st.st_mtime)),
            }
        )
    items.sort(key=lambda x: x["mtime"], reverse=True)
    return {"path": str(root), "items": items[: int(p.get("limit") or 30)], "count": len(items)}


def _doc_of(f: Path) -> str:
    try:
        src = f.read_text(encoding="utf-8", errors="replace")[:3000]
    except Exception:
        return ""
    m = re.match(r'(?:\s*(?:#[^\n]*|from __future__[^\n]*|import [^\n]*)\n)*\s*("""|\'\'\')(.*?)\1', src, re.S)
    if m:
        lines = [l.strip() for l in m.group(2).splitlines() if l.strip()]
        if lines:
            return lines[0][:140]
    m = re.search(r"^#\s*(.+)$", src, re.M)
    return m.group(1).strip()[:140] if m and not m.group(1).startswith(("-*-", "!")) else ""


def _panel_scripts(p: dict) -> dict:
    root = Path(p.get("path", ""))
    if not root.exists():
        return {"path": str(root), "missing": True, "items": [], "count": 0}
    pat = re.compile(p.get("pattern") or r"^[\w\-]+\.py$")
    cpat = re.compile(p["confirm_pattern"]) if p.get("confirm_pattern") else None
    items = [
        {
            "name": f.name,
            "path": str(f),
            "doc": _doc_of(f),
            "mtime": _mtime(f),
            "confirm": bool(cpat and cpat.search(f.name)),
        }
        for f in root.iterdir()
        if f.is_file() and pat.match(f.name)
    ]
    items.sort(key=lambda x: x["mtime"], reverse=True)
    return {"path": str(root), "items": items[: int(p.get("limit") or 12)], "count": len(items)}


PANEL_FN = {"slots": _panel_slots, "dir": _panel_dir, "scripts": _panel_scripts}


def fingerprint(prog: dict) -> dict:
    fp = {}
    for pn in prog.get("panels") or []:
        if pn.get("watch") is False:
            continue
        root = Path(pn.get("path", ""))
        parts = []
        try:
            parts.append(int(root.stat().st_mtime))
            with os.scandir(root) as it:
                entries = []
                for e in it:
                    try:
                        entries.append((e.name, e.is_dir(follow_symlinks=False), int(e.stat(follow_symlinks=False).st_mtime)))
                    except Exception:
                        pass
                parts.extend(mt for _, _, mt in sorted(entries, key=lambda e: e[2], reverse=True)[:60])
        except Exception:
            parts = [-1]
        fp[pn["id"]] = parts
    return fp


def _fp_hash(fp: dict) -> str:
    return hashlib.md5(json.dumps(fp, sort_keys=True).encode()).hexdigest()[:12]


def all_fingerprints() -> dict[str, str]:
    out: dict[str, str] = {}
    for p in load_all():
        if not p.get("error"):
            out[p["id"]] = _fp_hash(fingerprint(p))
    for f in list(_pdir().glob("*.json")) + [data_root() / "launchers.json"]:
        try:
            out["def:" + f.name] = str(int(f.stat().st_mtime))
        except Exception:
            pass
    return out


def invalidate() -> None:
    with _lock:
        _cache.clear()


def snapshot(prog: dict, max_age: int = 20) -> dict:
    pid = prog["id"]
    with _lock:
        c = _cache.get(pid)
        if c and time.time() - c[0] < max_age:
            return c[1]
    panels = {}
    for p in prog.get("panels") or []:
        fn = PANEL_FN.get(p.get("type"), _panel_dir)
        try:
            panels[p["id"]] = fn(p)
        except Exception as e:
            panels[p["id"]] = {"error": f"{type(e).__name__}: {e}", "items": [], "count": 0}
    parts = []
    for p in prog.get("panels") or []:
        d = panels.get(p["id"]) or {}
        want = p.get("summary", p.get("type") == "slots")
        if want and not d.get("missing"):
            parts.append(f"{p.get('short') or p.get('title')} {d.get('count', 0)}")
    snap = {"ts": _now(), "panels": panels, "summary": " · ".join(parts), "fp": _fp_hash(fingerprint(prog))}
    with _lock:
        _cache[pid] = (time.time(), snap)
    return snap


def public_list(with_summary: bool = True) -> list[dict]:
    try:
        import catalog as _cat
    except Exception:
        _cat = None
    out = []
    for p in load_all():
        item = {k: p.get(k) for k in ("id", "name", "project", "desc", "cat", "area", "error", "verify", "hb_ids")}
        vsum = verify_summary(p["id"])
        item["steps"] = len(p.get("steps") or [])
        item["verify_step"] = p.get("verify")
        item["verify"] = vsum
        if _cat is not None and not p.get("error"):
            item.update(_cat.enrich_program(p, vsum))
        else:
            item.setdefault("group", p.get("group") or "Experiments & Archive")
            item.setdefault("tags", list(p.get("tags") or []))
            item.setdefault("mcp", p.get("mcp") or "")
            item.setdefault("catalog_status", "warn" if p.get("error") else "active")
            item.setdefault("urls", [])
        if with_summary and not p.get("error"):
            try:
                item["summary"] = snapshot(p).get("summary", "")
            except Exception:
                item["summary"] = ""
        out.append(item)
    return out


def all_snapshots() -> dict[str, dict]:
    return {p["id"]: snapshot(p) for p in load_all() if not p.get("error")}


def all_defs() -> dict[str, dict]:
    return {p["id"]: p for p in load_all()}


def allowed_roots() -> set[str]:
    roots: set[str] = set()
    for p in load_all():
        vals = [p.get("project", "")] + list((p.get("vars") or {}).values()) + [pn.get("path", "") for pn in p.get("panels") or []]
        for v in vals:
            if isinstance(v, str) and os.path.isabs(v) and os.path.isdir(v):
                roots.add(os.path.normcase(os.path.abspath(v)))
    return roots


def file_allowed(path: str) -> bool:
    ap = os.path.normcase(os.path.abspath(path))
    p = Path(ap)
    if SENSITIVE_NAME.search(p.name):
        return False
    return p.suffix.lower() in FILE_EXT and any(
        ap == r or ap.startswith(r.rstrip("\\/") + os.sep) for r in allowed_roots()
    )


def _clean_params(prog: dict, params: dict) -> dict[str, str]:
    out: dict[str, str] = {}
    snap = None
    for inp in prog.get("inputs") or []:
        k = inp.get("k")
        v = params.get(k, inp.get("default", ""))
        v = "" if v is None else str(v).strip()
        if inp.get("type") == "number":
            if v and not re.match(r"^-?\d+(\.\d+)?$", v):
                raise ValueError(f"{k}: not a valid number")
        elif inp.get("type") == "select":
            if v:
                snap = snap or snapshot(prog, max_age=0)
                names = [x["name"] for x in (snap["panels"].get(inp.get("from"), {}).get("items") or [])]
                if v not in names:
                    raise ValueError(f"{k}: unknown option")
        elif inp.get("type") == "textarea":
            if len(v) > 4000 or any(ord(ch) < 32 and ch not in "\r\n\t" for ch in v):
                raise ValueError(f"{k}: invalid textarea input")
        elif not SAFE_PARAM.match(v):
            raise ValueError(f"{k}: disallowed characters")
        out[k] = v
    return out


def _args(step_args, params: dict) -> list[str]:
    out = []
    for a in step_args or []:
        s = _subst(str(a), params)
        if re.search(r"\{\w+\}", s):
            raise ValueError(f"unresolved placeholder: {a}")
        if s == "" or re.match(r"^--[\w-]+=$", s):
            continue
        out.append(s)
    return out


def resolve(extra: dict | None) -> dict:
    extra = extra or {}
    prog = get(str(extra.get("program", "")))
    if not prog or prog.get("error"):
        raise KeyError(f"unregistered program: {extra.get('program')}")
    vars_ = prog.get("vars") or {}
    base = {"project": prog.get("project", ""), "program": prog["id"]}
    if extra.get("open"):
        return open_spec(prog, extra["open"])
    script = extra.get("script")
    if script:
        script = os.path.basename(str(script))
        for pn in prog.get("panels") or []:
            if pn.get("type") != "scripts":
                continue
            pat = re.compile(pn.get("pattern") or r"^[\w\-]+\.py$")
            f = Path(pn["path"]) / script
            if pat.match(script) and f.is_file():
                cpat = re.compile(pn["confirm_pattern"]) if pn.get("confirm_pattern") else None
                return dict(
                    base,
                    id=f"{prog['id']}:{script}",
                    step="script:" + script,
                    name=script,
                    kind=pn.get("kind") or "python",
                    cwd=pn.get("cwd") or pn["path"],
                    target=str(f),
                    args=[],
                    py=pn.get("py") or vars_.get("py"),
                    capture=not pn.get("console"),
                    confirm=bool(cpat and cpat.search(script)),
                )
        raise KeyError(f"script not matched by panel pattern: {script}")
    step_id = str(extra.get("step", ""))
    st = next((s for s in prog.get("steps") or [] if s.get("id") == step_id), None)
    if not st:
        raise KeyError(f"unknown step: {step_id}")
    params = _clean_params(prog, extra.get("params") or {})
    sid = f"{prog['id']}:{st['id']}"
    if st.get("launcher"):
        import launch

        l = next((x for x in launch.registry() if x.get("id") == st["launcher"]), None)
        if not l:
            raise KeyError(f"missing launcher in launchers.json: {st['launcher']}")
        l = dict(l)
        if st.get("args") is not None:
            l["args"] = _args(st["args"], params)
        return dict(l, **base, step=st["id"], name=st.get("name") or l.get("name"))
    if st.get("file"):
        f = _subst(st["file"], params)
        if not os.path.exists(f):
            raise FileNotFoundError(f)
        return dict(base, id=sid, step=st["id"], name=st["name"], kind="folder", target=f)
    if st.get("url"):
        return dict(base, id=sid, step=st["id"], name=st["name"], kind="url", target=st["url"])
    kind = st.get("kind") or "python"
    if kind == "bat":
        params = {}
    return dict(
        base,
        id=sid,
        step=st["id"],
        name=st["name"],
        kind=kind,
        cwd=st.get("cwd") or prog.get("project"),
        target=st.get("target", ""),
        args=_args(st.get("args"), params),
        py=st.get("py") or vars_.get("py"),
        capture=not st.get("console"),
        confirm=bool(st.get("confirm")),
    )


def _url_ok(url: str, timeout: int = 6) -> tuple[bool, str]:
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (agent-tower verify)"})
        with urllib.request.urlopen(req, timeout=timeout, context=ssl.create_default_context()) as r:
            return True, f"HTTP {r.status}"
    except urllib.error.HTTPError as e:
        return (e.code in (401, 403, 405, 429)), f"HTTP {e.code}"
    except Exception as e:
        return False, type(e).__name__


def _is_local(url: str) -> bool:
    return re.match(r"^https?://(127\.0\.0\.1|localhost)", url or "") is not None


def verify(prog: dict, check_urls: bool = True) -> dict:
    import launch

    checks: list[dict] = []

    def add(what: str, target, ok: bool, why: str = "", warn: bool = False) -> None:
        checks.append({"what": what, "target": str(target), "ok": bool(ok), "why": why, "warn": bool(warn)})

    def url_check(what: str, url: str) -> None:
        if not check_urls:
            add(what, url, True)
            return
        ok, why = _url_ok(url)
        if ok:
            add(what, url, True, why)
        elif _is_local(url):
            add(what, url, True, "local server offline", warn=True)
        else:
            add(what, url, False, f"unreachable ({why})")

    def file_check(what: str, p: str, kind: str = "file") -> None:
        ok = os.path.exists(p)
        add(what, p, ok, "" if ok else f"missing {kind}")

    proj = prog.get("project", "")
    file_check("project folder", proj, "directory")
    reg = {l["id"]: l for l in launch.registry()}
    for st in prog.get("steps") or []:
        name = f"step {st.get('name')}"
        if st.get("launcher"):
            l = reg.get(st["launcher"])
            if not l:
                add(name, st["launcher"], False, "missing from launchers.json")
                continue
            k = l.get("kind")
            t = l.get("target", "")
            cwd = l.get("cwd") or ""
            if k == "url":
                url_check(name, t)
            elif k == "tower":
                add(name, t, True)
            else:
                file_check(name, t if os.path.isabs(t) else os.path.join(cwd, t))
        elif st.get("file"):
            file_check(name, st["file"])
        elif st.get("url"):
            url_check(name, st["url"])
        else:
            k = st.get("kind") or "python"
            t = st.get("target", "")
            cwd = st.get("cwd") or proj
            if k == "notebook-open" and not t:
                file_check(name, cwd, "directory")
            else:
                file_check(name, t if os.path.isabs(t) else os.path.join(cwd, t))
            py = st.get("py") or (prog.get("vars") or {}).get("py")
            if py and k in ("python", "python-gui", "notebook-run") and not shutil.which(py):
                file_check(name + " (python)", py)
    for l in prog.get("links") or []:
        if l.get("url"):
            url_check(f"link {l.get('name')}", l["url"])
        elif l.get("path"):
            file_check(f"link {l.get('name')}", l["path"])
    for pn in prog.get("panels") or []:
        file_check(f"panel {pn.get('title')}", pn.get("path", ""), "directory")
    if prog.get("code"):
        file_check("code target", prog["code"])
    if prog.get("verify") and not any(s.get("id") == prog["verify"] for s in prog.get("steps") or []):
        add("verify step", prog["verify"], False, "undefined step id")
    broken = [c for c in checks if not c["ok"]]
    warns = [c for c in checks if c.get("warn")]
    return {"ts": _now(), "ok": not broken, "broken": len(broken), "warn": len(warns), "checks": checks}


def load_verify() -> dict:
    return verify_cache.load(_verify_file())


def save_verify(data: dict, removals: dict | None = None) -> dict:
    return verify_cache.merge(_verify_file(), data, removals=removals)


def verify_all(check_urls: bool = True) -> dict:
    before = load_verify()
    out = {p["id"]: verify(p, check_urls) for p in load_all() if not p.get("error")}
    save_verify(out, {k: v for k, v in before.items() if k not in out})
    return out


def verify_one(pid: str, check_urls: bool = True) -> dict:
    p = get(pid)
    if not p or p.get("error"):
        raise KeyError(pid)
    v = verify(p, check_urls)
    save_verify({pid: v})
    return v


def verify_summary(pid: str) -> dict | None:
    v = load_verify().get(pid)
    return {k: v.get(k) for k in ("ts", "ok", "broken", "warn")} if v else None
