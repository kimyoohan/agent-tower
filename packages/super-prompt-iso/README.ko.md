# super-prompt-iso — 문맥 격리형 슈퍼 프롬프트 스킬 & MCP 서버

[English README (README.md)](./README.md)

`super-prompt-iso`는 사용자의 짧은 요청을 **로컬 파일·다른 채팅·과거 프롬프트가 차단된 격리 공간**에서 질문 리스트 없는 전문가 수준의 실행 프롬프트로 변환해 주는 **Python 3.10+ 무의존성 MCP 서버 및 에이전트 스킬**입니다.

- **Rust 빌드 불필요 / `pip install` 불필요** (Python 표준 라이브러리만 사용)
- Claude Code, OpenAI Codex CLI, Antigravity 모두 지원

## 사전 준비

1. **Python `3.10+`** (`python --version` 또는 `python3 --version`)
2. 로그인된 **`claude`(Claude Code CLI)** 또는 **`codex`(OpenAI Codex CLI)** 중 하나 이상

## 1분 설치 가이드

### 1단계 · 저장소 다운로드 및 스킬 설치

저장소를 클론한 뒤 `packages/super-prompt-iso/methodology` 폴더 전체(`SKILL.md` + `references/`)를 본인 에이전트의 스킬 폴더로 복사합니다. (`references/` 폴더가 함께 있어야 분야별 품질 기준이 적용됩니다.)

```powershell
# Windows (PowerShell)
git clone https://github.com/kimyoohan/agent-tower.git
cd agent-tower

# Claude Code용
Copy-Item -Recurse -Force packages\super-prompt-iso\methodology "$env:USERPROFILE\.claude\skills\super-prompt"

# Codex / Antigravity 공용 (사용 중인 경우 함께 복사)
Copy-Item -Recurse -Force packages\super-prompt-iso\methodology "$env:USERPROFILE\.agents\skills\super-prompt"
```

```bash
# macOS / Linux
git clone https://github.com/kimyoohan/agent-tower.git
cd agent-tower

# Claude Code용
mkdir -p ~/.claude/skills && cp -r packages/super-prompt-iso/methodology ~/.claude/skills/super-prompt

# Codex / Antigravity 공용 (사용 중인 경우 함께 복사)
mkdir -p ~/.agents/skills && cp -r packages/super-prompt-iso/methodology ~/.agents/skills/super-prompt
```

### 2단계 · MCP 서버 등록

아래에서 사용 중인 도구에 맞게 등록하세요. `<AGENT_TOWER_PATH>`는 방금 클론한 `agent-tower` 폴더의 절대 경로로 바꿉니다.

- **Claude Code** (명령어 한 줄):
  ```bash
  claude mcp add super-prompt-iso -- python "<AGENT_TOWER_PATH>/packages/super-prompt-iso/server.py"
  ```
- **Codex** (`~/.codex/config.toml`에 추가):
  ```toml
  [mcp_servers.super-prompt-iso]
  command = "python"
  args = ["<AGENT_TOWER_PATH>/packages/super-prompt-iso/server.py"]
  ```
- **Antigravity** (`~/.gemini/antigravity/mcp_config.json`의 `mcpServers` 안에 추가):
  ```json
  "super-prompt-iso": {
    "command": "python",
    "args": ["<AGENT_TOWER_PATH>/packages/super-prompt-iso/server.py"]
  }
  ```

### 3단계 · 정상 동작 확인

```bash
python packages/super-prompt-iso/server.py --status
python -m unittest discover -s packages/super-prompt-iso/tests -v
```

`--status` 출력에서 `claude` 또는 `codex` CLI 경로와 `methodology/SKILL.md` 및 `references/*.md` 로드가 확인되면 준비 완료입니다.

## 사용 방법

새 채팅창을 열고 평소처럼 요청하면 됩니다.

- **자동 2단계 실행 (기본)**:  
  `"병원 소개 랜딩페이지 만들어줘"`, `"CSV 정리 자동화 스크립트 짜줘"`  
  → 격리 공간에서 초전문가 프롬프트 생성 → 작업 폴더 `prompts/`에 보관 → 실제 결과물 제작까지 자동 완료
- **프롬프트만 받기**:  
  `"유튜브 대본 작성용 슈퍼 프롬프트만 만들어줘 (실행하지 마)"`  
  → 실제 작업은 실행하지 않고 완성된 프롬프트만 출력

## 제공되는 MCP 도구

| 도구 이름 | 입력 스키마 | 역할 |
| --- | --- | --- |
| `generate_super_prompt` | `{ "request": string, "domain_hint"?: string, "engine"?: "auto" \| "claude" \| "codex" }` | 도구·MCP·로컬 폴더가 차단된 빈 임시 환경에서 초전문가 실행 프롬프트 생성 |
| `save_super_prompt` | `{ "work_dir": string, "title": string, "prompt_text": string, "engine_used"?: string }` | `<work_dir>/prompts/YYYY-MM-DD-<slug>.md`에 `ARCHIVE ONLY` 헤더와 함께 저장 |
| `isolation_status` | `{}` | `claude`/`codex` CLI 감지 여부 및 로드된 순수 방법론 파일 상태 확인 |
| `lint_super_prompt` | `{ "prompt_text": string }` | 결정론적 `prompt-lint` 규칙으로 프롬프트 구조·품질 검사 |

## 격리 범위 안내

- **차단되는 항목 (1단계 생성 시)**: CLI 내장 파일/셸 도구(`--tools ""`), 외부 MCP 서버(`--strict-mcp-config`), 전역 `CLAUDE.md`/`AGENTS.md`/`GEMINI.md`, `user-env.md`, 로컬 프로젝트 파일.
- **범위 한계**: OS 커널·컨테이너·네트워크 방화벽 수준의 샌드박스는 아니며, 프롬프트 생성 시 문맥 오염과 도구 접근을 차단하는 **LLM 문맥·도구 격리**입니다.
