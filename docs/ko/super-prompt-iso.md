# 문맥 격리형 슈퍼프롬프트 MCP (`packages/super-prompt-iso`)

`packages/super-prompt-iso`는 메인 에이전트가 로컬 파일을 열거나 수정하기 전에, 도구와 외부 문맥이 차단된 별도 헤드리스 CLI 하위 프로세스에서 실행 명세(슈퍼프롬프트)를 먼저 설계합니다.

## 1. 코드로 확인되는 격리 메커니즘

아래 내용은 `packages/super-prompt-iso/core.py`와 `packages/super-prompt-iso/runner.py`가 실제로 수행하는 동작만 기술합니다.

### 생성기 하위 프로세스에 전달되는 것

1. **순수 방법론 규칙 (`core.py:load_pure_super_prompt_rules`)**:
   - `ISOLATION_PREAMBLE`과 내장된 `methodology/SKILL.md`, `methodology/references/domains.md`, `methodology/references/universal.md`, `methodology/references/build-standard.md`만 읽습니다.
   - `if path.name.lower() == "user-env.md": continue` 가드가 있어 `SUPER_PROMPT_SKILL_DIR`로 외부 폴더를 지정하더라도 `user-env.md`는 절대 적재되지 않습니다.
2. **사용자 요청 페이로드 (`core.py:build_user_payload`)**:
   - `generate_super_prompt` 인자로 받은 `request` 문자열과 선택적 `domain_hint` 한 줄만 표준 입력(stdin)으로 넘깁니다.
3. **최소 OS 환경변수 허용 목록 (`runner.py:SAFE_ENV_KEYS`)**:
   - CLI 구동에 필요한 시스템 기본 변수(`PATH`, `HOME`/`USERPROFILE`, `TEMP`/`TMPDIR`, 로케일, 인증서 경로, 선택적 `ANTHROPIC_API_KEY` / `OPENAI_API_KEY`)만 전달하며 임의의 프로젝트 환경변수는 상속하지 않습니다.

### 생성기 하위 프로세스에서 차단되는 것

1. **작업 폴더 및 과거 프롬프트**:
   - 호출마다 새로 만든 빈 `tempfile.TemporaryDirectory`(`work/`)를 `cwd`로 지정합니다.
2. **Claude Code 실행 모드 (`runner.py:_run_claude_isolated`)**:
   - `--tools ""`: 파일 읽기·쓰기·셸·검색 등 모든 내장 도구를 비활성화합니다.
   - `--no-session-persistence` 및 `CLAUDE_CODE_SKIP_PROMPT_HISTORY=1`: 세션 기록을 남기지 않습니다.
   - `--setting-sources local`: 빈 임시 폴더만 설정 원본으로 삼아 사용자의 `~/.claude/CLAUDE.md`를 읽지 않습니다.
   - `--strict-mcp-config --mcp-config <empty_mcp.json>`: 모든 외부 MCP 서버 연결을 차단합니다.
3. **Codex CLI 실행 모드 (`runner.py:_run_codex_isolated`)**:
   - 임시 폴더를 `CODEX_HOME`으로 지정하고 `project_doc_max_bytes = 0`, `skills.include_instructions = false`, `features.plugins = false`, 빈 MCP 설정만 담긴 최소 `config.toml`을 기록합니다.
   - `codex exec -C <empty_work> --sandbox read-only --skip-git-repo-check`로 실행합니다.

## 2. 보장하지 않는 범위 (한계 명시)

- **OS 커널·컨테이너·가상머신 샌드박스가 아님**: 하위 `claude` 또는 `codex` 프로세스는 현재 OS 사용자 권한으로 실행됩니다. 이 모듈의 격리는 **LLM에게 전달되는 문맥과 CLI의 도구·MCP 호출 권한을 차단**하는 것이며, 악성 바이너리 자체를 격리하는 커널 보안 경계가 아닙니다.
- **호출자 인자 오염 주의**: 호출 에이전트가 `request` 문자열 안에 로컬 경로나 비밀값을 직접 섞어 넘기면 그 문자열은 그대로 생성기에 전달됩니다. 반드시 사용자의 요청 원문만 넘겨야 합니다.
- **모델 API 외부 네트워크 통신**: 프롬프트를 생성하기 위해 하위 `claude` 또는 `codex` CLI는 해당 모델 공급자의 HTTPS API와 통신합니다.
- **Codex 인증 파일 임시 복사 수명주기**: Codex CLI 폴백 시 로그인 유지를 위해 `~/.codex/auth.json`이 존재하면 임시 `CODEX_HOME`으로 복사하며, 호출이 끝나 `TemporaryDirectory` 블록을 빠져나갈 때 즉시 삭제됩니다.

## 3. 보관 전용 원자적 저장 (`save_super_prompt`)

`save_super_prompt`는 `<work_dir>/prompts/YYYY-MM-DD-<slug>.md` 경로에 임시 파일(`.tmp_<pid>_*`)을 쓴 뒤 `Path.replace()`로 원자적으로 교체하며, 상단에 `<!-- ARCHIVE ONLY ... -->` 헤더를 붙여 이후 세션에서 참조하지 않는 감사 기록으로만 남깁니다.
