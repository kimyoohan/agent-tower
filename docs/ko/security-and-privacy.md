# 보안 및 개인정보 보호

이 문서는 `agent-tower`의 모든 보안·격리·개인정보 보호 주장을 실제 강제 코드 위치 및 자동 테스트와 1:1로 대조하고, **보장하지 않는 한계**를 정직하게 명시합니다.

## 1. 문서 속 보안·격리 주장 대조표

| 문서의 주장 | 실제 강제 코드 위치 | 자동 검증 테스트 |
| --- | --- | --- |
| `agent-tower init`은 기존 `agent-tower.toml`을 절대 덮어쓰지 않음 | `cli/src/io.rs` (`write_init_config`, `OpenOptions::create_new(true)`) | `cli/tests/cli_integration.rs` (`init_creates_versioned_toml_and_refuses_overwrite`) |
| `agent-tower register`는 기본이 미리보기이며 `--apply` 시 백업·임시 파일·원자적 교체·구문 재검증을 수행함 | `cli/src/main.rs` (`handle_register`), `cli/src/io.rs` (`atomic_apply_client_config`) | `cli/tests/cli_integration.rs` (`register_dry_run_apply_broken_config_and_crash_recovery`) |
| `tower`는 기본값이 로컬 전용(`local_only = true`)이며 HTTP 서버를 `127.0.0.1`에만 바인딩함 | `packages/tower/config.py` (`DEFAULT_CONFIG`), `packages/tower/tower.py` (`local_only_enabled`, `serve`) | `packages/tower/tests/test_tower.py` |
| `tower`의 `/files/` 서빙은 비밀 파일명과 등록 루트 밖 경로를 차단함 | `packages/tower/programs.py` (`SENSITIVE_NAME`, `file_allowed`) | `packages/tower/programs.py:317-335` |
| `super-prompt-iso`는 사용자 지정 스킬 폴더에서도 `user-env.md`를 무조건 배제함 | `packages/super-prompt-iso/core.py` (`load_pure_super_prompt_rules`) | `packages/super-prompt-iso/tests/test_super_prompt_iso.py` (`test_loads_bundled_pure_rules_and_excludes_user_env`) |
| `super-prompt-iso`의 Claude 격리 실행은 내장 도구, 외부 MCP, 전역 `CLAUDE.md`를 모두 차단함 | `packages/super-prompt-iso/runner.py` (`_run_claude_isolated`: `--tools ""`, `--setting-sources local`, `--strict-mcp-config`) | `packages/super-prompt-iso/runner.py:139-163` |
| `codesym`의 `core` 크레이트는 파일·네트워크·환경변수 접근이 0건임 | `packages/codesym/crates/core/src/*.rs` | 소스 검사(`std::fs`, `std::net`, `std::env` 0건) |
| `codesym`은 실행마다 새 JS 컨텍스트를 만들고 `require`/`import`·경로 탈출·`.env*` 읽기·무한 루프·재귀·크기 초과를 차단함 | `packages/codesym/crates/mcp/src/sandbox.rs`, `packages/codesym/crates/app/src/security.rs` | `packages/codesym/crates/mcp/tests/integration_suite.rs` (`sandbox_isolation_enforces_all_seven_guards_and_context_reset`) |
| 공개 저장소 내 드라이브 절대경로·사용자 홈·실제 이메일/전화번호·API 토큰·`.env`·이미지 EXIF가 0건임 | `scripts/sanitize/scan.py` + `scripts/sanitize/rules.toml` | `python scripts/sanitize/scan.py` + `.github/workflows/secret-scan.yml` |

## 2. 보장하지 않는 범위 (비보장 항목)

1. **OS 커널·컨테이너 샌드박스 아님**: `super-prompt-iso`와 `tower`는 Linux 네임스페이스/`seccomp`나 Windows AppContainer 같은 OS 커널 격리를 생성하지 않습니다. 신뢰할 수 없는 외부 실행 파일이나 검증되지 않은 `programs/*.json`을 등록해 실행하지 마세요.
2. **로컬 루프백 신뢰 모델**: `tower.py serve`를 띄우면 같은 PC의 같은 사용자 계정에서 도는 로컬 프로세스는 별도 인증 없이 `127.0.0.1:8790`에 요청할 수 있습니다. 다중 사용자 공용 서버나 `0.0.0.0` 바인딩 환경에서는 실행하지 마세요.
3. **감사 로그 기록 방식**: `codesym`은 대상 소스 저장소에 아무 파일도 쓰지 않으며, OS 사용자 로컬 캐시 폴더(`crates/app/src/audit_log.rs`)에 실행 스크립트의 SHA-256 해시·길이·소요 시간만 회전 로그(`10MB x 3`)로 남깁니다.

## 3. 정제 스캐너 로컬 실행 방법

개인 고유 민감어 목록은 반드시 **저장소 바깥** 파일에 두고 환경변수 `AGENT_TOWER_DENYLIST`로 경로를 전달합니다.

```bash
AGENT_TOWER_DENYLIST=/path/outside/repo/denylist.txt python scripts/sanitize/scan.py
```

실수로 민감어 목록 파일을 저장소 폴더 내부에 두면 `scan.py`가 유출 방지를 위해 종료 코드 `2`로 즉시 실행을 거부합니다.
