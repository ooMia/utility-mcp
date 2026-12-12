# 호출 관측 통계

WSL에서 서버와 같은 환경으로 다음 명령을 실행하면 활성 DB의 전체 통계를
바로 볼 수 있다. 별도의 스냅샷이나 결과 파일을 만들 필요가 없다.

```bash
uv run --locked utility-mcp-usage
```

MCP에서는 `exec_read_tool`로 `measurement.read.statistics`를 호출한다.

```json
{"tid":"measurement.read.statistics","args":{}}
```

MCP 요약은 전체 및 endpoint별 호출 수와 결과, 전체 지연·크기 분포를 보여준다.
CLI는 여기에 TID별 집계, 오류 코드와 캡처 상태를 포함하며 `--format json`도 지원한다.
둘 다 SQLite 읽기 트랜잭션에서 커밋된 WAL까지 집계한다.
조회가 시작될 때 아직 커밋되지 않은 계측 이벤트는 이후 조회에 나타난다.
활성화 목록을 쓰는 서버에서는 `measurement.read.statistics`를 추가하고 새 서버
프로세스에서 검색 또는 호출한다.

v2 writer에서는 활성 v2 DB의 전체 기록을 읽는다. v3에서는
`UTILITY_MCP_LEGACY_ARCHIVE` 또는 활성 DB 옆의 `measurement-legacy.sqlite3`를
사용한다. 없으면 MCP는 `legacy_archive_required`를 반환한다.
v3만 확인하려면 MCP의 `current_only: true` 또는 CLI의 `--current-only`를 사용한다.
별도 후보를 확인하려는 경우에만 CLI에서 `--database`로 경로를 지정한다.
현재 DB만 조회한 보고서에는 해당 범위가 표시된다.

## 증거용 스냅샷

기본 보고 범위는 보존된 legacy 원본과 v3 스냅샷에 기록된 전체 호출이다.
최신 표본은 도구 검증에 쓰고, 집계에는 행 제한을 적용하지 않는다.
집계 SQL은 보고 모듈에서 버전 관리한다. 보고 명령은 두 입력을 읽기 전용으로
열고 해당 연결에만 `TEMP VIEW`를 만든다. 운영 writer의 스키마는 그대로 유지된다.

## Legacy 영구 보존

v3 미만은 legacy로 취급한다. v2 최종 archive를 운영 DB와 별도의 비공개
장기 보존 경로에 두고 삭제 또는 순환 보관 대상에서 제외한다. 이미 만든 전환
archive가 있으면 해당 원본을 재사용한다. v2 최종 원본만 남아 있으면
[archive 절차](observation-migration.md)로 장기 보존 경로에 일관된 사본을 만든다.
archive SHA-256, 전환 시각, 보유한
conversion manifest와 ID 매핑을 함께 보존한다. v1 자산도 원본을 보존한다.
v2가 v1에서 이어진 DB라면 v2 최종 archive가 legacy 입력 전체를 대표한다.
이력 일부가 v1에만 있고 v2에 없는 별도 계보는 이 명령 하나로 합산되지 않는다.

기준 지표는 archive가 고정된 시점에 한 번 산출해 같은 경로에 저장할 수 있다.
집계 규칙을 변경하거나 새 구간을 분석할 때는 기존 archive로 다시 계산한다.
전체 p50·p95는 두 버전의 행을 합친 분포에서 계산한다. 따라서 legacy 기준 지표
파일은 보고서 비교에 쓰며 전체 집계에는 행 수준의 archive를 사용한다.

```bash
umask 077
# legacy_dir와 LEGACY_ARCHIVE에 보존 디렉터리와 최종 archive 경로를 지정한다.
uv run --locked python -m utility_mcp.observation.usage \\
  --snapshot "$LEGACY_ARCHIVE" --format json > "$legacy_dir/usage-v2.json"
sha256sum "$LEGACY_ARCHIVE" "$legacy_dir/usage-v2.json"
```

## 스냅샷 보고 실행

서버 프로세스에 설정된 `UTILITY_MCP_MEASUREMENT_FILE`을 확인해
`SOURCE`에 실제 v3 운영 파일의 절대 경로를 지정한다. 명시 경로가 없으면 서버의
`XDG_STATE_HOME` 또는 `~/.local/state` 아래 `utility-mcp/measurement.sqlite3`를
확인한다. 스냅샷은 새 비공개 작업 디렉터리에 둔다.

```bash
umask 077
run_dir=$(mktemp -d)
uv run --locked python -m utility_mcp.observation.migration archive \\
  --source "$SOURCE" --archive "$run_dir/usage.sqlite"
uv run --locked python -m utility_mcp.observation.usage \\
  --snapshot "$run_dir/usage.sqlite" --legacy-archive "$LEGACY_ARCHIVE" \\
  > "$run_dir/usage-issue.md"
uv run --locked python -m utility_mcp.observation.usage \\
  --snapshot "$run_dir/usage.sqlite" --legacy-archive "$LEGACY_ARCHIVE" \\
  --format json > "$run_dir/usage.json"
sha256sum "$LEGACY_ARCHIVE" "$run_dir/usage.sqlite" "$run_dir/usage.json"
git rev-parse HEAD
```

전체 보고서는 legacy 원본의 미완료 호출을 포함한다. v3로 변환된 완료 호출은
legacy에 남은 원본으로 한 번만 센다. 변환 ID를 원본과 대조하며 누락된 ID가 있으면
보고 생성을 중단한다. 별도로 표시되는 `legacy_v2`와 `native_v3` 집단으로
버전 간 비교를 수행한다. v3만 진단할 때는 `--snapshot-only`로 범위를 명시한다.
기간을 나눠 해석할 때는 전환 시각과 관측 경계를 기록하고 전체 집계를 함께 유지한다.

SQLite Online Backup은 커밋된 WAL 행까지 반영한다. 실행 명령, Git revision,
UTC 실행 시각, 두 입력의 SHA-256과 집계 규칙 버전을 함께 남긴다. 같은 입력,
저장소 revision 및 SQLite 버전에서는 출력이 일치한다. SQLite 파일은 요청 본문을
포함할 수 있으므로 운영 데이터와 같은 범위로 보관하고, GitHub 이슈에는 검토한
집계 Markdown만 사용한다.

현재 도구와 대조하려면 관측 시각과 대상 서버를 기록한 `list_tools`의
structured result를 JSON으로 저장한 뒤 두 보고 명령에
`--inventory "$run_dir/catalog.json"`을 추가한다. JSON 형태는
`{"tools":[{"tid":"new","aliases":["old"]}],"replacements":{"retired":"new"}}`다.
`replacements`는 이미 검토한 대응만 입력한다. 발견 결과는 현재 **활성 목록**이므로
`unlisted`만으로 미등록, 비활성, 배포 차이, 입력 오류를 구별할 수 없다.
W01 이후 alias 호환을 비교할 때는 W01 이전 목록을 같은 근거로 보존한다.

## 지표 계약

| 항목 | 정의 |
| --- | --- |
| 호출 건수 | 스냅샷의 전체 호출, 실제 endpoint, 실제 endpoint × TID 문자열별 결과. NULL TID도 집계한다. |
| 시각 | 최초·최후 및 UTC 활성 일수. 해석할 수 없는 시각은 일수에서 제외하고 별도로 센다. |
| 결과 | Legacy는 응답 행이 없는 호출을 미완료로 센다. 오류율의 분모는 응답이 기록된 호출이다. v3는 완료 행만 표현하며 미수집·진행 중 호출은 이 데이터에서 추정할 수 없다. |
| 크기·지연 | NULL을 제외한 표본 수와 최솟값·최댓값·nearest-rank p50·p95. 0은 유효한 관측값이다. 지연은 ns, 크기는 bytes다. 표본이 없으면 해당 분포 행이 없다. |
| 원문 | Legacy는 요청·응답 원문을 저장하지 않는다. v3 요청 본문은 스냅샷 내 CAS 데이터 유무를 보고하고 최초 capture 상태도 함께 집계한다. 응답 원문은 저장하지 않는다. |
| 벤치마크 라벨 | Legacy `run_id IS NOT NULL` 호출 수를 포함한다. NULL 라벨은 운영 호출임을 증명하지 않는다. v3에는 같은 라벨 필드가 없다. |
| Lifecycle | 제공된 목록의 canonical/alias/미등재와 검토된 대체 관계를 표시한다. 호출량이 낮아도 기능, 소비자 및 관측 범위를 확인해야 제거를 판단할 수 있다. |

전체 기간 보고서는 계측 도입 시점이나 workload가 섞일 수 있다.
Provider 간 성능 비교에는 동일 호출 경계와 동일 입력을 사용한다.

- [계측 및 누락 계약](measurement.md)
- [관측 DB archive·convert·verify](observation-migration.md)
- [SQLite Online Backup API](https://sqlite.org/backup.html)
- [SQLite WAL](https://sqlite.org/wal.html)
