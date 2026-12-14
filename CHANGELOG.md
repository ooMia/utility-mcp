# 변경 사항

## Unreleased

### Added

- `./utility dev start`로 설정 파일 없이 로컬 터널과 Observer를 함께 시작합니다. 격리 배포는 기존 운영 프로필과 외부 키 파일을 인식합니다.
- 개발 CLI와 로컬 터널에서 달력 도구를 같은 세션에 다시 읽는 `--hmr` 옵션을 제공합니다. 기본 실행은 고정 모드입니다.
- 기존 Compose와 함께 격리 배포 후보 및 운영 연결 없이 실행할 수 있는 스모크 검사를 제공합니다.

### Changed

- 완료된 호출을 SQLite v3에 기록합니다. 기존 v1·v2 DB는 첫 시작 시 백업하고 검증 후 이전합니다. [호환 조회와 복구](docs/reference/measurement.md)를 참고하세요.
- 제품 검사는 `scripts/check`로 실행합니다. [실험 재현 코드와 이전 근거](https://github.com/ooMia/utility-mcp/issues/22)는 별도로 관리합니다.
