---
name: security-review
description: Utility-MCP의 권한, 개발 HMR, SQLite와 배포 경계 변경을 검토할 때 사용한다.
---

[저장소 승인 범위](../../../AGENTS.md)를 확인하고 변경 경로에 해당하는 검사를 고른다.

- `registry.py`와 `server.py`에서는 별칭과 정식 ID에 같은 활성 목록을 적용한다. 읽기 전용 호출로 쓰기 처리기가 실행되지 않는지 `tests/integration/test_mcp_catalog_boundary.py`에서 허용한 경우와 대조한다.
- `hmr.py`와 `utility`에서는 운영 모드의 HMR 거절, 잘못된 후보 뒤 현재 세대 유지, 활성 목록 변경 즉시 반영을 `tests/test_dev_hmr.py`와 `scripts/check live`로 확인한다. 외부 터널 자격 증명은 사용하지 않는다.
- `observation/migration.py`에서는 원본과 출력의 경로 충돌, 진행 중인 WAL, 중복 ID를 `tests/integration/observation/test_O04_archive_migration.py`의 임시 DB로 확인한다.
- `deploy/`에서는 [격리 스모크](../../../deploy/README.md#운영-접속-없이-이미지-확인)로 운영 볼륨과 키를 연결하지 않고 확인한다. 보고에는 재현 명령과 집계 결과만 남긴다.
