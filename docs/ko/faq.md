# 자주 묻는 질문 (FAQ)

## 1. 세 모듈(`tower`, `super-prompt-iso`, `codesym`)을 반드시 함께 써야 하나요?

아닙니다. 세 패키지 모두 독립된 stdio MCP 서버이자 CLI이므로 필요한 모듈만 골라 등록해도 동작하며, 세 가지를 한 번에 연결하고 싶을 때 `agent-tower register`를 쓰면 됩니다.

## 2. `codesym`은 Serena 같은 LSP 기반 코드 MCP와 무엇이 다른가요?

LSP 기반 도구는 `rust-analyzer`, `pyright`, `gopls` 같은 언어 서버 데몬을 상주시켜 정밀한 타입 추론을 제공하는 대신 수 기가바이트의 메모리와 초기 인덱싱 대기 시간, 수십 개의 개별 도구 스키마 토큰을 소비합니다. `codesym`은 동적 디스패치 수준의 컴파일러 타입 해석을 생략하는 대신 데몬 없는 단일 바이너리 즉시 응답과 2-Tool 코드 모드(`search` + `execute`) 샌드박스를 택해 일상적인 다중 저장소 탐색에서 토큰과 메모리를 크게 아낍니다.

## 3. `super-prompt-iso`를 쓰려면 별도 유료 API 키를 발급받아야 하나요?

로컬 PC에 이미 로그인된 Claude Code(`claude`)나 OpenAI Codex CLI(`codex`)가 설치되어 있다면 별도 API 키 없이 구독 CLI를 헤드리스 모드(`claude -p` 우선, 실패 시 `codex exec` 자동 전환)로 호출해 동작합니다. 비대화형 환경에서는 `ANTHROPIC_API_KEY` 또는 `OPENAI_API_KEY` 환경변수도 지원합니다.

## 4. 왜 보관된 `prompts/*.md` 파일을 다음 작업에서 다시 읽지 말라고 하나요?

예전에 생성된 프롬프트를 새 작업에서 참고하면 ① 이전 작업의 구조·분량·기술 결정에 새 설계가 갇히는 고착(anchoring) 현상이 생기고, ② 서로 다른 프로젝트의 도메인 맥락이 섞입니다. 따라서 `save_super_prompt`가 만드는 파일은 사람용 감사 기록(`ARCHIVE ONLY`)으로만 보관합니다.

## 5. `agent-tower register --apply` 도중 프로세스가 강제 종료되면 기존 설정이 깨지나요?

깨지지 않습니다. `atomic_apply_client_config`(`cli/src/io.rs`)는 먼저 원본을 `<파일명>.bak-<타임스탬프>`로 복사한 뒤, 새 내용을 같은 폴더의 임시 파일(`<파일명>.tmp-<pid>`)에 쓰고 디스크 동기화(`sync_all()`)를 마친 다음 이름 바꾸기(`std::fs::rename`) 한 번으로 교체합니다. 교체 직전에 종료되더라도 원본 설정 파일과 백업 파일은 바이트 단위로 온전히 보존됩니다.
