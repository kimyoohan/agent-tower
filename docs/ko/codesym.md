# `codesym` — Rust + Boa JS 2-Tool 코드 모드 심볼 엔진

`packages/codesym`은 상주 LSP 데몬 없이 다중 언어 저장소의 심볼 정의·참조·개요를 `search`와 `execute` 단 2개의 MCP 도구로 제공하는 읽기 전용 엔진입니다.

## 1. 순수 Rust 기반 Boa(`boa_engine =0.22.0`)를 선택한 이유

- **C/C++ 빌드 체인 의존 제거**: V8이나 C QuickJS 바인딩은 운영체제별 C 컴파일러·CMake·`libclang` 설정이 필요해 Windows 환경에서 빌드 실패가 잦습니다. `boa_engine`(`default-features = false`)은 100% 순수 Rust 코드로 `cargo build --release` 한 번에 단일 실행 파일로 컴파일됩니다.
- **바이트코드 수준 런타임 상한(`RuntimeLimits`) 내장**: 루프 반복 횟수, 재귀 깊이, 값 스택 크기를 엔진 내부에서 직접 제한해 무한 루프 스크립트가 들어와도 MCP 서버 프로세스를 죽이지 않고 밀리초 안에 구조화된 오류로 중단합니다.
- **기본 I/O 권한 제로**: Node.js나 Deno와 달리 빈 `boa_engine::Context`에는 `fs`, `net`, `process`, `fetch`, `require` 전역 객체가 아예 존재하지 않으며, 호스트가 명시적으로 등록한 읽기 전용 함수 9개만 호출할 수 있습니다.

## 2. 코드 기준 샌드박스 경계 및 상한치

아래 모든 수치는 `packages/codesym/crates/mcp/src/sandbox.rs`, `sandbox_support.rs`, `crates/app/src/security.rs`에 구현된 실제 값입니다.

| 보호 경계 | 강제 값 | 코드 위치 |
| --- | --- | --- |
| 실행별 독립 컨텍스트 | `execute` 호출마다 새 `Context` 생성 후 폐기(전역 상태 잔류 0) | `crates/mcp/src/sandbox.rs:145` |
| ES 모듈 `import` 차단 | `IdleModuleLoader`로 모든 모듈 로드 거부 | `crates/mcp/src/sandbox.rs:150` |
| Strict 모드 및 내부 브리지 은닉 | `"use strict"` 강제 후 사용자 코드 실행 전 `delete globalThis.__cs_*` | `crates/mcp/src/sandbox.rs:208-215` |
| 입력 스크립트 최대 크기 | `65,536` 바이트 (`64 KB`) | `crates/mcp/src/sandbox_support.rs` (`MAX_CODE_BYTES`) |
| 반환 JSON 최대 크기 | `262,144` 바이트 (`256 KB`), 초과 시 자동 절삭 및 `truncated: true` | `crates/mcp/src/sandbox_support.rs` (`MAX_RESULT_BYTES`) |
| 콘솔 로그 상한 | 최대 `200`줄 (`MAX_LOG_LINES`), 줄당 `1,024` 바이트 | `crates/mcp/src/sandbox_support.rs` |
| 루프 반복 상한 | `2,000,000`회 (`ErrorKind::Timeout` 반환) | `crates/mcp/src/sandbox.rs:161` |
| 재귀 및 스택 상한 | 재귀 깊이 `128`, 스택 슬롯 `8,192` (`ErrorKind::Limit` 반환) | `crates/mcp/src/sandbox.rs:162-163` |
| 벽시계(Wall-clock) 타임아웃 | 기본 `5,000 ms`, `1..=30,000 ms` 범위 강제 및 별도 스레드 대기 | `crates/mcp/src/sandbox.rs:22, 78-99` |
| 경로 탈출·심볼릭 링크 방어 | 정규화 경로가 `--root` 내부인지 검증 및 `follow_links(false)` | `crates/app/src/security.rs` |
| 비밀 파일 접근 차단 | `.env`, `.env.*`, `*.pem`, `*.key`, `id_rsa*`, `*.pfx`, `*.p12`, `.secrets`, `auth.json`, `*credentials*` | `crates/app/src/security.rs` |

### 메모리 상한에 대한 정확한 안내

`boa_engine 0.22.0`은 별도 OS 힙 할당자(`GlobalAlloc`) 쿼터 대신 스택 슬롯(`8,192`), 재귀 깊이(`128`), 입력 코드 크기(`64 KB`), 출력 JSON 크기(`256 KB`)로 메모리를 제어하며, 과도한 문자열 연산은 루프 상한과 벽시계 타임아웃 스레드가 함께 제한합니다.

## 3. 언어별 파싱 정밀도와 줄·열 좌표

- **Rust (`precision: "ast"`)**: `syn =2.0.119` 전체 AST 방문자로 함수·메서드(`impl` 컨테이너 연결)·구조체·열거형·트레이트·타입·상수·모듈·필드를 추출하고, `proc-macro2` 토큰 위치로 주석과 문자열 내부 단어를 참조에서 제외합니다.
- **Python, TypeScript/TSX, JavaScript, Go (`precision: "syntax"`)**: 전용 주석·독스트링·백틱 문자열 제거 어휘 분석기(`crates/app/src/lexer.rs`)와 블록·들여쓰기 추적기를 사용합니다.
- **좌표 기준**: 모든 줄(`line`, `end_line`)과 열(`col`)은 **1부터 시작하는 유니코드 문자(`char`) 단위**이며, 한글 경로·한글 식별자·UTF-8 BOM·CRLF 파일에서도 정확한 열 좌표를 유지합니다.
