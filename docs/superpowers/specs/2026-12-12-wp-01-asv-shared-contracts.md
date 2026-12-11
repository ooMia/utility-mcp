# WP-01 — ASV 공통 검증 계약

기준 커밋은 `d11b3db6c0f9d2509c58d6b339525bf0beb5fb41`이다.
WP-02~05는 이 문서를 포함한 커밋을 공통 출발점으로 삼고 WP-07이 실행 경로를 연결한다.
[ADR 0007](../../adr/0007-lab-structured-results.md)의 archive-first 및 JSONL v1 보존 계약과
[ADR 0008](../../adr/0008-git-native-preservation-and-scoped-verification.md)의 변경 단위 검증을 따른다.

## 판정 입력과 소유권

아래 타입은 WP 사이의 교환 형식이다. 각 구현은 기존 코드와 포맷을 재사용할 수 있다.
공유 연결이 필요한 경우 WP-07이 `lab/performance/asv_contracts.py`에 타입을 모은다.
Runner, collector, publisher의 변경 소유권은 WP-07에 있다.

```python
type CaseKey = tuple[str, tuple[str, ...]]
type EnvironmentKey = tuple[str, str]  # machine, ASV env_name
type CaseState = Literal["measured", "executed", "failed", "skipped", "missing"]
type ExpectedCases = Mapping[EnvironmentKey, frozenset[CaseKey]]
type CaseOutcomes = Mapping[EnvironmentKey, Mapping[CaseKey, CaseOutcome]]
type Verdict = Literal["pass", "fail", "unverified"]

class CaseOutcome(NamedTuple):
    state: CaseState
    value: int | float | None = None
    samples: tuple[int | float, ...] | None = None
    stats: Mapping[str, int | float] | None = None

class Decision(NamedTuple):
    verdict: Verdict
    reasons: tuple[str, ...] = ()

def evaluate_acceptance(
    *,
    mode: Literal["check", "smoke", "formal"],
    policy: Literal["strict", "legacy"],
    command_exit: int,
    expected: ExpectedCases,
    outcomes: CaseOutcomes,
    environments: Decision,
    evidence: Decision,
) -> Decision: ...
```

- **WP-05 → WP-02/WP-07.** 프로필 계약은 `mode` (`check`, `smoke`, `formal`), 선택식,
  대상 SHA 결정 방식(고정 또는 시작 HEAD), 수용 정책(`strict` 또는 `legacy`), 기대 사례 집합의
  근거를 제공한다. `CaseKey`의 첫 값은 ASV benchmark 이름이며 두 번째 값은 축 순서를 유지한
  ASV 파라미터 표현이다. 파라미터가 없으면 빈 tuple이다. 숫자 개수와 표시용 문자열은 진단에 사용한다.
- **WP-03 → WP-02/WP-07.** 실행 전에 계산한 환경 목록과 실행 후 검증 결과를 전달한다.
  환경의 식별자는 `EnvironmentKey`다. 기대 환경별 설정(Python ABI, 요구 패키지·버전, 대상 SHA)을
  실제 설치·runtime·native 결과와 맞춘다. 성공 판정은 결과 파일에서 역으로 추정한 환경 목록에 의존할 수 없다.
- **WP-04 → WP-02/WP-07.** 모드별 필수 파일 집합, 대상/harness SHA 및 snapshot 검증 결과를 전달한다.
  WP-03/04는 범위별 `Verdict`와 실패 이유를 제공한다. 증거가 없어서 입증할 수 없는 경우는 `unverified`다.
- **WP-02 → WP-07.** 순수 판정기가 프로필, 기대 사례, 실제 사례, 환경·아카이브 판정과 명령 종료 상태를
  받아 수용 `Decision`을 반환한다. Runner와 offline collector가 동일한 사례 정규화 및 판정을 사용한다.
  JSONL v1의 기존 상태 문자열과 필드 의미는 해당 포맷의 경계에서 유지한다.

기대 사례 집합은 실행 전에 고정한 프로필 또는 대상 SHA의 명시적 호환성 fixture에서 정한다.
Discovery는 집합 일치의 증거다. Native 결과의 미선택 파라미터 자리는 원본에 보존하되 판정에서 제외한다.
기대 환경 또는 사례가 비어 있으면 strict 실행을 성공으로 판정할 수 없다. 중복은 map으로 정규화하기 전에 검출한다.

## 프로필별 성공 조건

| 프로필 | 정책 | 성공에 필요한 근거 |
| --- | --- | --- |
| `check` | 검사 | `asv check`가 의도한 suite 사본을 검사하고 0으로 끝남. 구성·실행 근거 보존. 사례별 실행 증거와 결과 파일은 선택 사항 |
| `measurement-smoke`, `git-best-smoke` | strict smoke | 명령 성공, 기대 환경마다 정확한 사례 집합 실행 완료, 환경·archive 판정 통과. 수치나 영구 native 결과 파일은 요구하지 않음 |
| `rf01-formal`, `git-best` | strict formal | 명령 성공, 기대 환경마다 정확한 사례 집합에서 모두 유한 수치 확보, 프로필에 필요한 stats·samples 및 환경·archive 증거 완비 |
| `baseline*`, `sdk-baseline*`, `target*`, `sdk-target*` | legacy | 기존 이름·선택식·고정 SHA/HEAD·명령 방식과 archive-first 호환성 보존. 검증된 범위만 표시. 미실행 suite/환경을 통과나 성능 기준으로 표시하지 않음 |

Git Best는 기존 프로필의 18개 smoke 및 768개 formal 사례 **식별자**를 사용한다.
Measurement smoke와 RF-01의 현재 9/11은 진단용 교차 확인 값이다. WP-05는 실제 기준 suite의
명시적 사례 집합을 기록한다. 필수 suite가 제공되는 리비전과 WSL 실행을 검증한다.
현행 리비전에 suite가 없는 legacy 조합은 사유와 실제 명령 결과를 남긴다.

### Smoke 실행 증거

ASV 0.6.6은 `--dry-run`에서 in-memory 결과를 만들지만 native Results 저장을 건너뛴다.
프로세스 상태는 benchmark별 오류 정보를 반영하므로 사례별 실행 결과의 대체 증거가 될 수 없다.
WP-07은 실제 실행 경계의 결과에서 사례별 상태를 수집하고 아래 논리 필드를 가진 실행 증거를 보존한다.

- 실행 ID, 측정 대상 SHA, trial-config digest, 환경 식별자, 사례 식별자와 완료 상태
- 필수 사례의 성공 증거에는 실제 실행 결과가 있어야 한다. 미선택, skip, 실패, 결과 누락은
  `executed`로 변환하지 않는다. Discovery, 설치 정보, stdout에 출력된 총계만으로 통과할 수 없다.
- ASV 결과를 수집하는 hook 또는 adapter는 잠긴 버전에서 실연동으로 검증한다. 실행 근거를 수집할 수
  없으면 strict smoke는 `unverified`로 판정한다. 증거에는 수치나 콘솔 로그 파싱이 필요하지 않다.

### Formal 측정 증거

Native v2 parser는 축 순서와 결과 벡터의 대응을 검증한다. 선택된 사례의 결과가 null이면 실패,
ASV NaN이면 skip, 빠진 행 또는 값이면 missing이다. Boolean과 무한대는 수치가 아니다.
정식 시간 측정 프로필은 비어 있지 않은 유한 samples 및 ASV 통계
(`ci_99_a`, `ci_99_b`, `q_25`, `q_75`, `number`, `repeat`)를 확인한다.
대상 SHA, machine, env_name, benchmark version, 실제 사례 집합을 결합하고 같은 환경/사례의
중복과 선택 집합의 예상 밖 결과를 거부한다. WP-08은 잠긴 ASV loader와 정규화 결과의 동등성을 대조한다.

## 실행 출처와 archive

- **기대 환경은 trial 설정에서 확정한다.** 실측 결과의 native machine/env_name과 대상 SHA,
  install-status의 commit_hash, env-info, 격리된 Python의 실행 파일·prefix·free-threaded ABI·실제 설치
  배포판을 같은 실행과 환경에 귀속한다. Python/requirements가 같은 여러 환경도 env_name을 통해
  구분한다. 설치된 프로젝트가 그 환경의 대상 SHA 산출물임을 검증한다. 이웃 환경의 runtime/설치
  증거를 가져왔거나 필요한 환경을 설치하지 않은 경우 strict 입력은 통과할 수 없다.
- **필수 파일 목록은 프로필과 모드에서 계산한다.** manifest와 SHA256SUMS는 기본이다.
  원본 설정과 실행 설정, 해당 runner 및 benchmark snapshot, 명령 결과, 환경별 machine·설치·runtime을
  요구한다. Strict smoke는 실행 완료 증거, strict formal은 native discovery 및 기대 환경별 결과 파일을
  추가로 요구한다. Check에 실행 결과와 설치 결과를 일률적으로 강제하지 않는다.
- **원본 Git과 실제 snapshot을 대조한다.** 깨끗한 harness의 허용된 Git 추적 입력은
  `harness_head`의 기대 경로·바이트와 맞춘다. 측정 대상의 제품 입력은 별도 `source_sha`에 귀속한다.
  Dirty 입력을 허용하는 모드는 실제 snapshot과 차이를 선언하고 clean revision 증거와 구분한다.
  Published checksum 검증은 명시적으로 필요한 파일의 존재 확인을 포함한다. 누락 파일을 manifest와
  checksum 목록 양쪽에서 지우고 재생성해도 통과할 수 없다.

## 연결과 인수 검증

WP-07은 archive를 게시한 뒤 결과 저장소 옵션과 관계없이 같은 수용 판정을 적용한다.
수용 판정, 원래 ASV 종료 상태, append 영속화 결과는 각각 남긴다. Strict `fail` 또는 `unverified`는
성공 종료가 될 수 없다. Legacy는 기존 호출자의 종료 계약을 유지하고 입증된 검증 수준을 별도로 반환한다.
`--result-store`가 요청된 경우 append 실패 역시 성공 종료가 될 수 없다.
실패한 실행과 불완전한 증거는 복구 가능하게 보존한다. 기존 아카이브의 읽기·검증에는 당시 형식과
정책을 적용하고 이후 strict 판정에 필요한 증거가 없으면 그 한계를 표시한다.

| 필수 반례 또는 검증 | 소유 WP |
| --- | --- |
| Exit 0 + 결과 없음, 1 measured + 767 skipped, 같은 개수의 다른 사례, stats 또는 samples 누락 | WP-02 |
| 동일 Python/requirements의 두 환경을 뒤바꿈, 기대 환경 하나 누락, 다른 source SHA 설치 | WP-03 |
| 필수 파일 삭제 뒤 inventory 재생성, copy 후 변조, 다른 harness SHA의 snapshot 혼입 | WP-04 |
| 프로필 이름·선택 범위 및 legacy 실행 호환, 실제 suite 부재를 구분 | WP-05 |
| timed invocation이 잘못된 값이나 변경된 입력으로 끝나면 Oracle 실패 | WP-06 |
| 같은 입력으로 archive-only/publication 판정 일치, smoke 실제 완료 증거의 누락/실패 처리 | WP-07 |
| 잠긴 환경에서 strict smoke·formal, 대표 legacy 실연동, ASV loader 대조, 독립 리뷰 | WP-08 |
