# 시작하기

소스를 빌드하고 새 작업 폴더를 초기화한 뒤, 클라이언트 MCP 설정 diff 미리보기와 3개 MCP 서버 실제 핸드셰이크 점검까지 5분 안에 끝내는 절차입니다.

## 1. 사전 준비

- **Rust**: Edition 2024를 지원하는 stable 툴체인(`rustc 1.85+`), `cargo`, `rustfmt`, `clippy`.
- **Python**: `PATH`에서 실행 가능한 Python `3.11+`(`python3` 또는 `python`). 이 모노레포의 Python 패키지 두 개는 모두 표준 라이브러리만 사용하므로 별도 `pip install`이나 가상환경 설정이 필요 없습니다.
- **선택 사항(프롬프트 실시간 생성 시)**: `super-prompt-iso`의 `generate_super_prompt`를 실제로 호출하려면 로그인된 `claude`(Claude Code CLI) 또는 `codex`(OpenAI Codex CLI)가 설치되어 있어야 합니다.

## 2. 워크스페이스 빌드

클론한 `agent-tower` 루트에서 release 바이너리를 빌드합니다.

```bash
cargo build --release --workspace
```

빌드가 끝나면 `target/release/` 아래에 `agent-tower`와 `codesym`(Windows에서는 `.exe`) 두 실행 파일이 생성됩니다.

## 3. 작업 폴더 초기화 (`init`)

대상 작업 폴더에 버전 필드가 포함된 `agent-tower.toml`을 생성합니다.

```bash
./target/release/agent-tower init <WORKSPACE> --suite-root .
```

- `init`은 `version = 1`과 `[tower]`, `[mcp.*]` 기본 설정을 기록합니다.
- `agent-tower.toml`이 이미 있으면 기존 파일을 덮어쓰지 않고 종료 코드 `1`로 중단합니다.

## 4. 클라이언트 MCP 설정 미리보기 및 적용 (`register`)

`register`는 기본값이 미리보기(dry-run)이며, `--apply`를 명시할 때만 백업 생성 후 파일을 갱신합니다.

### 클라이언트별 공식 설정 파일 위치

| 클라이언트 옵션 | `--scope user` (기본값) | `--scope project` | 형식 |
| --- | --- | --- | --- |
| `--client claude-code` | `~/.claude.json` | `<WORKSPACE>/.mcp.json` | JSON (`mcpServers`) |
| `--client codex` | `~/.codex/config.toml` | `<WORKSPACE>/.codex/config.toml` | TOML (`[mcp_servers.<name>]`) |
| `--client antigravity` | `~/.gemini/antigravity/mcp_config.json` | `<WORKSPACE>/.gemini/antigravity/mcp_config.json` | JSON (`mcpServers`) |

### 미리보기 후 `--apply` 실행

```bash
# 1. 변경될 diff만 미리보기 (파일 쓰기 0건)
./target/release/agent-tower register --client claude-code --scope project --workspace <WORKSPACE>

# 2. 기존 파일을 .bak-<타임스탬프>로 백업한 뒤 원자적 교체 및 구문 재검증
./target/release/agent-tower register --client claude-code --scope project --workspace <WORKSPACE> --apply
```

테스트용 별도 파일에 시험해 보려면 `--config <FILE>` 옵션을 지정하면 됩니다.

## 5. 상태 및 핸드셰이크 점검 (`doctor`)

Python 런타임, `codesym` 바이너리, 세 MCP 서버의 JSON-RPC 2.0 `initialize` 및 `tools/list` 응답을 한 번에 확인합니다.

```bash
./target/release/agent-tower doctor --workspace <WORKSPACE>
```

모든 하위 명령(`init`, `register`, `doctor`)은 `--json` 플래그를 지원합니다.

## 6. 슈퍼 프롬프트 스킬 설치 (선택)

`super-prompt-iso` MCP 서버가 등록된 상태에서 에이전트가 자동으로 2단계 슈퍼 프롬프트 파이프라인을 실행하도록 하려면 `packages/super-prompt-iso/methodology` 폴더(`SKILL.md` + `references/`)를 스킬 폴더에 복사합니다.

```powershell
# Windows (PowerShell)
Copy-Item -Recurse -Force packages\super-prompt-iso\methodology "$env:USERPROFILE\.claude\skills\super-prompt"
Copy-Item -Recurse -Force packages\super-prompt-iso\methodology "$env:USERPROFILE\.agents\skills\super-prompt"
```

```bash
# macOS / Linux
mkdir -p ~/.claude/skills && cp -r packages/super-prompt-iso/methodology ~/.claude/skills/super-prompt
mkdir -p ~/.agents/skills && cp -r packages/super-prompt-iso/methodology ~/.agents/skills/super-prompt
```
