# 호출 관측 통계

## 운영 전환

기본 운영 DB는
`$XDG_STATE_HOME/utility-mcp/production/measurement.sqlite3`다.
`XDG_STATE_HOME`이 비어 있으면 `~/.local/state`를 쓴다.
`UTILITY_MCP_MEASUREMENT_FILE=/state/custom.db`를 지정하면
`/state/production/custom.db`를 사용한다. 바로 위 디렉터리가 이미
`production`이면 그대로 사용하므로 **배포 전에 대상이 새 경로인지 확인한다**.
새 서버는 [v3 계측](measurement.md)을 사용한다. 기존 운영 경로의 지원되는 v1·v2 DB는 첫 시작 때 백업·변환·검증을 거친다.

1. 이전 서버를 모두 정상 종료해 쓰기 큐를 비운다. [보관 절차](observation-migration.md)에 따라 기존 파일의 일관된 SQLite 백업과 SHA-256을 보존한다. 운영 디렉터리 밖의 기존 혼합 기록은 자동으로 가져오지 않는다.
2. 새 실행 파일로 모든 운영 인스턴스를 시작한다. 같은 경로를 쓰는 인스턴스는 기록을 공유한다. 새 경로를 열 수 없으면 설정이나 권한을 수정한다. 이전 DB로 자동 복귀하지 않는다.
3. 실제 사용 후 동일 환경에서 `uv run --locked utility-mcp-usage --format json`으로 확인한다. 조회 전용 CLI는 MCP 호출을 추가하지 않는다. Observer UI의 `NODEPULSE_MEASUREMENT_DB`에는 실제 신규 DB 절대 경로를 지정하고 이력 결합 옵션은 비운다.
4. 복구할 때 새 서버를 모두 종료하고 새 DB를 별도로 보존한 뒤 이전 실행 파일과 설정, 이전 버전 백업의 복사본을 함께 복구한다. 이력을 병합하지 않는다.

## 인스턴스 격리

`UTILITY_MCP_INSTANCE_MODE` 기본값은 `production`이다. 운영 인스턴스에 들어온
통계 조회와 점검도 운영 호출로 집계한다. 계측 경계에 도달하기 전에 거절된 요청이나
기록 누락은 포함되지 않는다. `run_id`는 운영 판정에 쓰지 않는다.

`./utility dev mcp`와 `./utility dev tunnel`은 [개발 전용 설정](development-hmr.md)을 사용한다. 기본 경로는 `.runtime/development/measurement.sqlite3`이고 재시작 후에도 같은 기록을 읽는다. `./utility dev`로 이 DB의 대시보드를 연다.

수동 점검에는 MCP 클라이언트에서 별도 stdio 명령
`uv run --locked utility-mcp-diagnostic`을 실행한다. 임시 관측 DB는 종료 시 삭제된다.
도구가 접근하는 작업공간과 외부 서비스는 별도로 격리해야 한다.
`test`, `benchmark`, `diagnostic` 모드에서 서버를 직접 실행하려면
`UTILITY_MCP_MEASUREMENT_FILE`에 전용 임시 디렉터리의 **새 절대 파일 경로**를 지정한다.
기존 파일이나 운영 디렉터리를 재사용할 수 없다. 테스트 중 운영 모드 시작 자체를
검증할 때도 가상 상태 디렉터리를 사용한다.

## MCP 분석

활성화 목록을 사용한다면 `measurement.read.statistics`를 포함하고 서버를 재시작한다.
`exec_read_tool`에 다음과 같이 전달한다.

```json
{"tid":"measurement.read.statistics","args":{"view":"tools","sort_by":"p95","min_calls":20,"limit":10}}
```

| view | 결과 |
| --- | --- |
| summary (기본) | 기존 호출 수, 결과, endpoint 및 전체 분포. 지연은 ns, cohorts는 빈 객체 |
| tools | 관측된 TID별 순위. sort_by는 calls(기본), errors, failure_rate, p50, p95, total_duration |
| detail | 필수 tid의 tool, endpoints, errors. 표본이 부족하면 tool은 null |
| errors | 오류 코드별 건수 내림차순. 식별자 형식이 아닌 값은 other로 표시 |
| trend | UTC 날짜별 집계. 관측일만 최신순으로 반환 |

`since`와 `until`은 UTC ISO 8601 시각이다. 예를 들어
`{"view":"trend","tid":"fs.read.symbols.search","since":"2026-12-13T00:00:00Z"}`는
시작 시각을 포함하고 종료 시각(기본 조회 시점)을 제외한다. tid는 기록된 문자열과
정확히 대조한다. 별칭은 합치지 않으며 현재 카탈로그의 대응 이름을 canonical_tid로 제공한다.
MCP는 current_only 인자의 값과 관계없이 현재 인스턴스만 읽는다. DB 경로를 받지 않는다.

상세 분석은 TID가 있는 호출만 대상으로 한다. total_calls와 usage_share의 분모는
기간 내 전체 TID 호출 수이며 순위 제한이나 tid 필터에 영향받지 않는다.
failure_rate는 errors / (success + errors)이고 미완료는 제외한다.
p50_ms, p95_ms, max_ms, total_duration_ms는 밀리초다. 분모나 지연 표본이 없으면
해당 지표는 null이다. 누적 시간에는 겹치는 호출이 포함된다.
summary 외에는 min_calls(기본 1)로 집계 그룹의 최소 건수를 지정한다.
limit은 목록별 기본 10, 최대 50이다. matched와 returned는 상위 그룹 수를 나타내고,
truncated는 상세 하위 목록을 포함해 잘린 결과가 있음을 알린다.

조회는 5초 SQLite 실행 제한과 읽기 트랜잭션을 사용한다. 아직 커밋되지 않은 기록은
후속 조회에서 확인한다. 운영 MCP가 과거 DB를 자동으로 결합하지 않는다.
이전 v2 DB는 `utility-mcp-usage --database /state/custom.db --current-only`처럼
명시적으로 읽는다. v3에서 전체 이력을 조회할 때는 CLI로 --database와
--legacy-archive를 지정하거나 설정된 archive를 사용한다.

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

`SOURCE`에는 검증할 v3 파일의 절대 경로를 지정한다. 스냅샷은 새 비공개 작업 디렉터리에 둔다.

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
| 벤치마크 라벨 | Legacy `run_id IS NOT NULL` 호출 수를 포함한다. NULL 라벨은 운영 호출임을 증명하지 않는다. v3 집계에서는 라벨을 계산하지 않는다. 호환 조회에서는 run_id를 확인할 수 있다. |
| Lifecycle | 제공된 목록의 canonical/alias/미등재와 검토된 대체 관계를 표시한다. 호출량이 낮아도 기능, 소비자 및 관측 범위를 확인해야 제거를 판단할 수 있다. |

전체 기간 보고서는 계측 도입 시점이나 workload가 섞일 수 있다.
Provider 간 성능 비교에는 동일 호출 경계와 동일 입력을 사용한다.

- [계측 및 누락 계약](measurement.md)
- [관측 DB archive·convert·verify](observation-migration.md)
- [SQLite Online Backup API](https://sqlite.org/backup.html)
- [SQLite WAL](https://sqlite.org/wal.html)
