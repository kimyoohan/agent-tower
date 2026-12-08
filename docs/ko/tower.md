# 코어 관제탑 (`packages/tower`)

`packages/tower`는 여러 AI 에이전트 세션이 공유하는 로컬 프로그램 등록부, 세션 간 작업 인계(`HANDOFF.md`) 검색기, 화이트리스트 실행기, 단일 파일 HTML 대시보드 생성기입니다.

## 1. 설정 파일 (`tower.config.json`)

모든 사용자별 주소·저장소 경로·감시 규칙은 코드 밖의 `<DATA_DIR>/tower.config.json`에만 둡니다(`python packages/tower/tower.py init --dir <DATA_DIR>`로 초기 생성).

| 필드 | 기본값 | 설명 |
| --- | --- | --- |
| `tower_name` | `"Agent Tower"` | `dashboard.html` 및 `CATALOG.md` 상단 표시 이름 |
| `port` | `8790` | `tower.py serve` 실행 시 바인딩할 로컬 루프백(`127.0.0.1`) 포트 |
| `local_only` | `true` | `true`일 때 클라우드 동기화·배포 요청을 원천 차단 |
| `health_urls` | `[]` | `tower.py collect` 시 상태를 점검할 선택적 URL 목록 |
| `git_repos` | `[]` | 미커밋 변경 건수를 점검할 로컬 Git 저장소 경로 목록 |
| `process_watchers` | `[]` | 상주 프로세스 하트비트 파생 규칙(`{"match", "tag", "hb_id"}`) |

## 2. 새 프로그램 등록 (`programs/<id>.json`)

프로그램이나 MCP 서버 하나당 `<DATA_DIR>/programs/<kebab-id>.json` 파일 하나를 작성합니다. `{tower}`는 현재 데이터 루트로, `{project}`는 `project` 필드로 자동 치환됩니다.

```json
{
  "id": "my-service",
  "name": "My Local Service",
  "project": "<WORKSPACE>/my-service",
  "group": "Code · CLI · Developer Tools",
  "mcp": "codesym",
  "desc": "자가 점검 단계를 갖춘 로컬 서비스 예시입니다.",
  "tags": ["service", "cli", "rust"],
  "steps": [
    {
      "id": "selftest",
      "name": "자가 점검 실행",
      "kind": "python",
      "cwd": "{project}",
      "target": "{project}/check.py",
      "args": ["--json"]
    }
  ],
  "verify": "selftest"
}
```

등록 후 오프라인 연결 검증과 카탈로그·대시보드 갱신을 실행합니다.

```bash
AGENT_TOWER_DATA_DIR=<DATA_DIR> python packages/tower/tower.py verify my-service --no-url
AGENT_TOWER_DATA_DIR=<DATA_DIR> python packages/tower/tower.py build
```

## 3. 세션 연속 작업 인계 (`HANDOFF.md`)

등록된 프로젝트 폴더 안에 `HANDOFF.md`를 두면 새 채팅창이나 다른 에이전트에서 CLI 또는 `tower_handoff` MCP 도구로 1초 안에 지난 작업과 다음 할 일을 조회할 수 있습니다.

```bash
AGENT_TOWER_DATA_DIR=<DATA_DIR> python packages/tower/tower.py handoff my-service
```

## 4. 에이전트 공용 스킬 동기화 (`sync_skills.py`)

`packages/tower/sync_skills.py`는 `~/.claude/skills`(`AGENT_TOWER_CLAUDE_SKILLS_DIR`로 변경 가능)를 정본으로 삼아 `~/.agents/skills`(`AGENT_TOWER_SHARED_SKILLS_DIR`로 변경 가능)로 단방향 동기화하며, 삭제된 스킬은 `<DATA_DIR>/state/skill_backups/`에 타임스탬프 백업을 남긴 뒤 정리합니다.
