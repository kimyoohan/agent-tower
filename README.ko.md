# agent-tower

Claude Code, OpenAI Codex CLI, Antigravity에서 공용으로 쓰는 로컬 전용 관제탑(`tower`), 문맥 격리형 슈퍼프롬프트 생성 MCP(`super-prompt-iso`), 2-Tool 코드 모드 심볼 탐색 엔진(`codesym`) 모노레포입니다.

[English README (README.md)](./README.md) · [시작하기](./docs/ko/getting-started.md) · [아키텍처](./docs/ko/architecture.md) · [보안 및 개인정보](./docs/ko/security-and-privacy.md) · [로드맵](./docs/ROADMAP.ko.md)

## 30초 데모

깨끗한 임시 작업 폴더에서 `agent-tower`를 실제로 실행해 측정한 출력입니다(로컬 경로 접두사만 `<WORKSPACE>`로 표기).

```text
$ agent-tower init <WORKSPACE>
Created <WORKSPACE>/agent-tower.toml (version 1)

$ agent-tower register --client claude-code --scope project --workspace <WORKSPACE>
--- <WORKSPACE>/.mcp.json (before)
+++ <WORKSPACE>/.mcp.json (after)
+ {
+   "mcpServers": {
+     "codesym": {
+       "args": [
+         "mcp",
+         "--root",
+         "<WORKSPACE>"
+       ],
+       "command": "<WORKSPACE>/target/release/codesym"
+     },
+     "super-prompt-iso": {
+       "args": [
+         "<WORKSPACE>/packages/super-prompt-iso/server.py"
+       ],
+       "command": "python3"
+     },
+     "tower": {
+       "args": [
+         "<WORKSPACE>/packages/tower/mcp_server.py"
+       ],
+       "command": "python3"
+     }
+   }
+ }
Dry-run only. Re-run with `--apply` to back up and write <WORKSPACE>/.mcp.json.

$ agent-tower doctor --workspace <WORKSPACE>
Agent Tower Doctor: PASS
CHECK                  STATUS   VERSION / TOOLS          DETAIL
--------------------------------------------------------------------------------------
runtime:python         PASS     Python 3.11.9            python3
binary:codesym         PASS     codesym 0.1.0            <WORKSPACE>/target/release/codesym
mcp:tower              PASS     v0.1.0 (4 tools)         initialize + tools/list ok
mcp:super-prompt-iso   PASS     v0.1.0 (3 tools)         initialize + tools/list ok
mcp:codesym            PASS     v0.1.0 (2 tools)         initialize + tools/list ok
```

## 설치 및 빌드

필수 환경: Rust stable 툴체인(Edition 2024, `rustc 1.85+`) 및 Python `3.11+`(표준 라이브러리만 사용하며 별도 `pip` 패키지 설치가 필요 없습니다).

```bash
git clone https://github.com/kimyoohan/agent-tower.git
cd agent-tower
cargo build --release --workspace
./target/release/agent-tower doctor
```

클라이언트별 MCP 설정 등록은 기본이 미리보기(dry-run)입니다.

```bash
# 실제 파일을 바꾸지 않고 추가될 설정 diff만 출력
./target/release/agent-tower register --client claude-code
./target/release/agent-tower register --client codex
./target/release/agent-tower register --client antigravity

# 원본을 .bak-<타임스탬프>로 백업한 뒤 원자적 교체 및 JSON/TOML 구문 재검증
./target/release/agent-tower register --client claude-code --apply
```

## 세 가지 핵심 모듈

| 패키지 | 실행 환경 | 노출 MCP 도구 | 에이전트 작업 흐름에서의 역할 |
| --- | --- | --- | --- |
| [`packages/tower`](./packages/tower/README.md) | Python 표준 라이브러리(외부 의존성 0개) | `tower_find`, `tower_handoff`, `tower_programs`, `tower_verify`, `tower_pipeline_status` | 로컬 프로그램 등록부(`programs/*.json`), 세션 간 `HANDOFF.md` 인계 조회, 2단계 격리 파이프라인(`pipeline.py`), 오프라인 연결 검증, 스킬 동기화, 단일 파일 `dashboard.html` 생성. |
| [`packages/super-prompt-iso`](./packages/super-prompt-iso/README.md) | Python 표준 라이브러리 + 로컬 `claude`/`codex` CLI | `generate_super_prompt`, `save_super_prompt`, `isolation_status`, `lint_super_prompt` | 문맥 격리 실행 명세 생성, 결정론적 `prompt-lint` 린터(`linter.py`), 양방향 블라인드 평가 하네스(`eval/harness.py`). |
| [`packages/codesym`](./packages/codesym/README.md) | Rust 2024 + 내장 `boa_engine =0.22.0` | `search`, `execute` (2-Tool 코드 모드) | 상주 LSP 데몬 없이 Rust(`syn` AST)·Python·TypeScript/TSX·JavaScript·Go의 정의·참조·개요를 격리된 동기 JavaScript 한 번으로 조회. |
| [`cli`](./cli/Cargo.toml) (`agent-tower`) | Rust 2024 | 온보딩·린트 CLI (`init`, `register`, `doctor`, `lint`) | `agent-tower.toml` 생성, 백업 기반 클라이언트 MCP 설정 등록, 결정론적 프롬프트 린트, 3개 MCP 서버 실제 핸드셰이크 점검. |

## 보안 및 격리 원칙

- **기본 로컬 전용(`local_only = true`)**: `tower`는 기본적으로 클라우드 전송을 차단하며, 로컬 서버 실행 시에도 루프백(`127.0.0.1`)에만 바인딩합니다.
- **안전한 설정 파일 갱신**: `agent-tower register`는 `--apply` 없이는 파일을 수정하지 않으며, 기존 설정 파일의 JSON·TOML 구문이 깨져 있으면 덮어쓰지 않고 즉시 중단합니다.
- **읽기 전용 JavaScript 심볼 샌드박스**: `codesym`은 `execute` 호출마다 새 `boa_engine` 컨텍스트와 `IdleModuleLoader`를 생성하고 루프·재귀·스택·실행 시간 상한을 강제하며 `.env*`·개인키·인증 파일 접근을 차단합니다.
- **검증된 범위만 주장하는 격리 문서화**: `super-prompt-iso`는 하위 CLI 플래그와 빈 임시 폴더를 통해 **프롬프트 생성 문맥과 도구/MCP 접근**을 차단합니다(`runner.py`). OS 커널·컨테이너·네트워크 방화벽 수준의 샌드박스는 보장하지 않습니다. 문장별 코드 대조표는 [`docs/ko/security-and-privacy.md`](./docs/ko/security-and-privacy.md)에서 확인할 수 있습니다.

## 지원 운영체제 및 라이선스

- **운영체제**: Windows 11(1순위 실측 검증), Linux x86_64(2순위 CI 검증). macOS는 CI 빌드만 시험하며 `v0.2.0`에서는 공식 지원 대상이 아닙니다.
- **라이선스**: 사용자 선택에 따라 [`MIT`](./LICENSE-MIT) 또는 [`Apache-2.0`](./LICENSE-APACHE) 이중 라이선스로 제공됩니다.
