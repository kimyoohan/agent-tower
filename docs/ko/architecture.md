# 아키텍처

`agent-tower`는 **핵심 로직 하나에 사람용 입구(CLI·대시보드)와 AI용 입구(MCP) 두 개를 둔다**는 원칙 아래 세 개의 기능 패키지와 하나의 온보딩 CLI로 구성됩니다.

## 1. 전체 실행 흐름

```text
사용자 요청 (원문 텍스트)
   │
   ├─► 1단계 · 문맥 격리 명세 설계 (`packages/super-prompt-iso`)
   │     • 입력: 요청 원문 + 순수 방법론 마크다운 4종만 전달
   │     • 차단: 로컬 작업 폴더, 전역 CLAUDE.md/AGENTS.md, 외부 MCP, 과거 프롬프트
   │     • 산출: 질문 없는 실행 프롬프트 (<WORKSPACE>/prompts/ 에 보관 전용 저장)
   │
   └─► 2단계 · 현장 코드 기반 실행 (메인 코딩 에이전트)
         ├── `packages/tower` (`tower` MCP / `tower.py` CLI)
         │     • 등록된 프로그램(`programs/*.json`) 및 `HANDOFF.md` 1초 조회
         │     • 화이트리스트 단계 실행 및 오프라인 연결 검증
         └── `packages/codesym` (`codesym` 2-Tool 코드 모드 MCP)
               • `search` -> 읽기 전용 내장 JS API 9종의 TypeScript 시그니처 조회
               • `execute` -> Boa(`=0.22.0`) 격리 컨텍스트에서 정의·참조 일괄 질의
```

## 2. 언어 선택 기준 (Rust + 무의존성 Python)

- **Rust (Edition 2024)** — 성능·구문 파싱·샌드박스 경계가 핵심인 실행 파일(`cli/agent-tower`, `packages/codesym`):
  - 컴파일 단계 오류 차단, `boa_engine` 런타임 상한 강제, 데몬 없는 즉시 기동, 원자적 설정 파일 교체를 단일 바이너리로 보장합니다.
- **Python 3.11+ (표준 라이브러리 100%)** — 로컬 등록부·대시보드 생성·하위 CLI 래퍼(`packages/tower`, `packages/super-prompt-iso`):
  - 외부 `pip` 패키지를 하나도 쓰지 않아 다른 PC로 옮겨도 가상환경 깨짐 없이 즉시 실행되며, HTML 템플릿과 오케스트레이션 규칙을 읽고 고치기 쉽습니다.

## 3. 순수 코어(Core)와 입출력(I/O) 분리

### 코어 모듈과 입출력 셸의 경계

두 Rust 컴포넌트 모두 순수 도메인 계산과 운영체제 입출력을 모듈 단위로 분리합니다.

- `cli/src/core.rs`: 설정 생성, JSON/TOML 병합, diff 계산, 점검표 포맷팅(`std::fs`, `std::net`, `std::env` 사용 0건).
- `cli/src/io.rs`: 홈·경로 탐색, `.bak-<타임스탬프>` 백업, 임시 파일 기록 후 `fs::rename` 교체, 자식 프로세스 JSON-RPC 핸드셰이크.
- `packages/codesym/crates/core`: 심볼 모델, `SymbolId` 뉴타입, 인메모리 역색인, 글로브 매처(파일·네트워크·환경변수 접근 0건).
- `packages/codesym/crates/app` 및 `crates/mcp`: `.gitignore` 반영 파일 순회, `syn` 및 다중 언어 구문 파서, 증분 캐시, 비밀 파일 차단, Boa JS 샌드박스, stdio MCP 서버.

## 4. 코드 탐색에 2-Tool 코드 모드를 쓴 이유

심볼 검색·참조 조회·줄 읽기 도구를 20~30개씩 개별 MCP 도구로 노출하면 시작부터 수천 토큰의 스키마 비용이 들고, 결과를 걸러내기 위해 에이전트가 여러 턴을 왕복해야 합니다. `codesym`은 `search`와 `execute` 두 도구만 노출해 에이전트가 짧은 동기 JavaScript 한 번으로 정의 조회·참조 필터링·개요 추출을 끝내고 최종 요약 JSON만 돌려받게 합니다.
