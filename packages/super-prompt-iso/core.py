# -*- coding: utf-8 -*-
"""Pure core logic for the isolated Super-Prompt MCP server (`super-prompt-iso`).

Isolation boundaries enforced in this module:
- Loads ONLY pure methodology files (`SKILL.md`, `domains.md`, `universal.md`,
  and optional `build-standard.md`).
- Explicitly skips any environment-specific `user-env.md` file even if present in a
  custom `SUPER_PROMPT_SKILL_DIR`.
- Never reads `CLAUDE.md`, `AGENTS.md`, `GEMINI.md`, `HANDOFF.md`, chat transcripts,
  or previously archived `prompts/*.md` files.
"""
from __future__ import annotations

import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

KST = timezone(timedelta(hours=9))
PACKAGE_ROOT = Path(__file__).resolve().parent

ARCHIVE_HEADER = (
    "<!-- ARCHIVE ONLY: 보관 전용 내부 슈퍼프롬프트. "
    "이후 어떤 작업·폴더·채팅·에이전트에서도 읽기·참고·복사 금지 -->\n"
)

ISOLATION_PREAMBLE = """# 격리 모드 — Super Prompt 생성 전용 규칙

당신은 로컬 작업 폴더·프로젝트 기록·다른 채팅 기록·과거 프롬프트에 접근하지 않는 격리 실행 환경에서 동작합니다.
아래 규칙을 최우선으로 따르세요.

1. **질문 리스트 완전 금지**: 사용자에게 되묻는 질문, '채워 넣을 값(필수/선택)' 표, '받아야 할 값' 요청, '바로 실행할까요?' 같은 확인 질문을 일절 쓰지 마세요.
2. **전문가 최선 가정으로 빈칸 즉시 확정**: 요청에 빠진 조건(예산·타깃·톤·기술 스택·구성·분량 등)은 그 분야 최고 전문가의 최선 결정으로 바로 못 박아 실행 에이전트가 멈추지 않고 끝까지 완수하게 하세요.
3. **고유 사실 날조만 금지**: 실제 이름·전화번호·주소·계좌·실측 통계처럼 지어내면 사고가 나는 사실만 날조를 금지하고, 확인이 불가능하면 `[가정]` 또는 `확인 불가`로 표기해 실행이 멈추지 않게 하세요.
4. **과거 작업·과거 프롬프트 참조 금지**: 예전 작업물이나 기존 `prompts/*.md`를 참고하라는 지시를 절대 넣지 마세요.
5. **바로 실행 가능한 순수 프롬프트 본문만 출력**: 앞뒤 잡담, "내가 정한 것" 부가 설명, 마지막 확인 질문 없이 실행 에이전트가 즉시 수행할 완성된 슈퍼프롬프트 본문만 마크다운으로 출력하세요.
"""


def skill_root_candidates() -> list[Path]:
    home = Path.home()
    return [
        PACKAGE_ROOT / "methodology",
        home / ".claude" / "skills" / "super-prompt",
        home / ".agents" / "skills" / "super-prompt",
    ]


def find_skill_root() -> Path:
    env_dir = os.environ.get("SUPER_PROMPT_SKILL_DIR", "").strip()
    if env_dir:
        p = Path(env_dir)
        if (p / "SKILL.md").is_file():
            return p
    for cand in skill_root_candidates():
        if (cand / "SKILL.md").is_file():
            return cand
    raise FileNotFoundError(
        "Could not locate super-prompt methodology files (checked bundled methodology/ and ~/.claude/skills/super-prompt)."
    )


def load_pure_super_prompt_rules() -> tuple[str, list[str]]:
    """Loads ONLY pure methodology rules; strictly excludes any user-env.md file."""
    root = find_skill_root()
    parts: list[str] = [ISOLATION_PREAMBLE.strip()]
    loaded: list[str] = []

    ordered_files = [
        root / "SKILL.md",
        root / "references" / "domains.md",
        root / "references" / "universal.md",
        root / "references" / "build-standard.md",
    ]

    for path in ordered_files:
        if path.name.lower() == "user-env.md":
            continue
        if path.is_file():
            text = path.read_text(encoding="utf-8", errors="replace").strip()
            parts.append(f"\n\n=== RULE SOURCE: {path.name} ===\n\n{text}")
            loaded.append(path.name)

    return "\n".join(parts), loaded


def build_user_payload(request: str, domain_hint: str = "") -> str:
    clean_req = (request or "").strip()
    if not clean_req:
        raise ValueError("request (raw user prompt) must not be empty.")

    lines = [
        "아래 [사용자 요청 원문]을 실행 에이전트가 질문 없이 즉시 완료할 수 있는 초전문가 실행 프롬프트 1편으로 변환하세요.",
        "반드시 순수 실행 프롬프트 본문만 출력하세요.",
    ]
    if domain_hint and domain_hint.strip():
        lines.append(f"\n[참고 분야 힌트]\n{domain_hint.strip()}")
    lines.append(f"\n[사용자 요청 원문]\n{clean_req}")
    return "\n".join(lines)


def slugify_title(title: str, max_len: int = 48) -> str:
    raw = (title or "").strip()
    cleaned = re.sub(r"[^\w가-힣\s-]", "", raw)
    cleaned = re.sub(r"[\s_]+", "-", cleaned).strip("-")
    if not cleaned:
        cleaned = "task"
    return cleaned[:max_len].rstrip("-")


def validate_work_dir(work_dir: str) -> Path:
    raw = (work_dir or "").strip()
    if not raw:
        raise ValueError("work_dir must not be empty.")
    p = Path(raw).resolve()
    forbidden_raw = os.environ.get("SUPER_PROMPT_FORBIDDEN_DRIVES", "").strip()
    if forbidden_raw and p.drive:
        blocked = {
            d.strip().upper().rstrip("\\/")
            for d in forbidden_raw.split(",")
            if d.strip()
        }
        if p.drive.upper() in blocked:
            raise ValueError(f"Writing to drive {p.drive} is disabled by SUPER_PROMPT_FORBIDDEN_DRIVES.")
    return p


def format_archive_document(title: str, prompt_text: str, engine_used: str = "") -> str:
    ts = datetime.now(KST).strftime("%Y-%m-%d %H:%M:%S KST")
    body = (prompt_text or "").strip()
    if not body:
        raise ValueError("prompt_text must not be empty.")

    meta_lines = [
        ARCHIVE_HEADER.rstrip("\n"),
        f"<!-- generated_at: {ts} | engine: {engine_used or 'isolated'} | title: {title.strip()} -->",
        "",
        body,
        "",
    ]
    return "\n".join(meta_lines)


def save_prompt_atomically(
    work_dir: str,
    title: str,
    prompt_text: str,
    engine_used: str = "",
) -> Path:
    """Atomically saves internal super-prompt under `<work_dir>/prompts/YYYY-MM-DD-<slug>.md`."""
    base = validate_work_dir(work_dir)
    prompts_dir = base / "prompts"
    prompts_dir.mkdir(parents=True, exist_ok=True)

    date_str = datetime.now(KST).strftime("%Y-%m-%d")
    slug = slugify_title(title)
    candidate = prompts_dir / f"{date_str}-{slug}.md"
    idx = 2
    while candidate.exists():
        candidate = prompts_dir / f"{date_str}-{slug}-{idx}.md"
        idx += 1

    content = format_archive_document(title=title, prompt_text=prompt_text, engine_used=engine_used)
    tmp = prompts_dir / f".tmp_{os.getpid()}_{candidate.name}"
    try:
        tmp.write_text(content, encoding="utf-8")
        tmp.replace(candidate)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass
    return candidate
