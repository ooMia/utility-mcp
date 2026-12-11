# 2026-12-11 Lab 및 제품 타입 계약 검증

## 범위와 상태

L04의 타입 진단 교정 기록이다. 독립 worktree의 `feat/lab-adoption-quality`에서 분석과 교정을 수행했다. 기준 커밋은 `72c0e70026f1e5299b4fc8c6fc986d1a88f60820`, 타입 교정 완료 커밋은 `262aa51c2bb1e69b3150bec78de4ffef9b765fe0`이다. 제품 및 benchmark 의존성 lock은 변경하지 않았다. 이 기록은 main 통합, L05 독립 검토 또는 성능 재기준화의 승인 기록이 아니다.

## 분석 결과

CPython 3.15.2 free-threaded WSL2 환경, Pyright 1.1.414, 86개 live Python 파일. 초기 진단 169개(Lab 109, 제품 32, 테스트 28)를 다음과 같이 처리했다.

| 작업 | 서명 커밋 | 잔여 진단 |
| --- | --- | ---: |
| 기준 | 72c0e70 | 169 |
| TY-01 | c6b7b8d | 165 |
| TY-02 | 0643b9f | 160 |
| TY-03a | 41f729b | 136 |
| TY-03b | b5b2c93 | 84 |
| TY-03c | 0eccb9b | 71 |
| TY-03d | a72031a | 58 |
| TY-03e | 15b2ef3 | 52 |
| TY-04a | 6f8df9d | 49 |
| TY-04b | a30c1b2 | 42 |
| TY-04c | 9171fa4 | 26 |
| TY-04d | ff9a882 | 13 |
| TY-05 | 262aa51 | 0 |

167개 진단은 분석 설정·타입 계약·구현·테스트 교정으로 처리했고, 두 건은 행 및 규칙 단위의 명시적 예외로 남겼다. 진단 감소 수를 독립적인 런타임 결함 수정 수로 해석하지 않는다. 마지막 두 예외는 [정적 타입 검사 운영 절차](../reference/operations.md#정적-타입-검사)에 기록한다.

## 확인한 검증 근거

TY-05 실행 ID: `ty05-resume-JNEZaD`. 원시 자료는 해당 worktree의 `lab/performance/.asv/l04-verification/` 아래 실행 ID로 식별한다. 로컬 원시 자료의 존재를 Git 추적 파일의 존재와 동일시하지 않는다.

| 근거 | 결과 |
| --- | --- |
| 분석기 stub 재현 | 별도 1개 파일 분석, 예상 진단 1건, 실행 시 유효한 SQLite 값 |
| 전체 live 분석 | 86개 분석, 오류·경고·정보 모두 0, exit 0 |
| SQLite 전후 비교 | 실행 가능 AST 동일; commit, rollback, schema version, WAL/FULL/foreign keys, 연결 종료 및 비-WAL 거부 확인 |
| 집중 회귀 | 전후 각각 28개 통과, JUnit 식별자 집합 동일 |
| Unit | 473 통과, 9개 historical archive 미설치 skip |
| Integration | 106 통과, 미설정 외부 adapter 2개 skip, non-packaging 범위 |
| Ruff | src/tests lint 및 format 통과 (65개 포맷 검사) |
| ASV check | `check-x4dmn8m2`, 정확한 262aa51 source/harness, clean, exit 0, No problems found |

주요 SHA-256:

- TY-05 `diagnostics.json`: `1b18ef8abd03e2ff97dc596282b7c009eb6d9fb8db494bc06de7f76ed388f9fb`
- `comparison.json`: `84d5f44208a89a686ad964f849c6fb9e0a5843b506158cb22ad08bf7cce37a9d`
- SQLite `before.json` 및 `after.json`: `bc5e1353f4abdb7cd6e4af41908f19c590bd2eaaf414ccf0fe3b9eb32e853998`
- `unit.log`: `7ea783c53e57154d8dfa47d9308472c37766c954756985cf5e94d4912b186f73`
- `integration.log`: `5bdec77f6d2725ccba46de87afdc07ed18214197db80696e4453fd4bf45e2424`
- ASV check `manifest.json`: `b73f71f23a5b5a8dbc884bb4e4e83ce06440d24811e821cd804232b29f7b10e5`
- ASV check `logs/02-check.stdout.log`: `ea6d5915c798e04071decf64035c95e03591b7ca977d9cc168def6721973721d`
- `uv.lock`: `a67a4dc9e9c26865072e48613ac891346851b27bdacc2b8af81c7827cf928012`

## 남은 검증 및 해석 제한

Historical replay에 필요한 기존 `git-best-5nymrw6l` 자료는 별도 보존 worktree에서 무결성 검증 후 재사용한다. 현 커밋의 smoke 및 패키지 빌드, 역사 자료를 포함한 재실행은 별도 결과로 기록한다. 기존 정식 성능 수치는 원래 source/harness에 귀속한다. ASV check와 smoke는 실행 가능성 확인이며 성능 동등성을 입증하지 않는다.

외부 ast-grep CLI/Trail 검증은 해당 adapter 설정이 있어야 실행된다. src/tests Ruff 결과가 Lab 전체 lint 통과를 뜻하지 않는다. 등록된 typecheck recipe를 교체하거나 운영 MCP를 재시작하지 않았다. L05의 독립 채택 검토와 통합 결정은 아직 남아 있다.

## L04 추가 검증과 Lab lint 교정

원본 검증 `l04-final-JoWsND`는 정확한 `262aa51`에서 수행했다. 보존한 `git-best-5nymrw6l` archive 27개 파일을 source/destination에서 재해시하고 재사용하여 historical skip 9건을 해소했다. 전체 unit 482개 통과, integration 106개 통과 및 외부 CLI 설정 부재 2개 skip. 원본 archive replay는 768개 측정값, 3840개 sample, 4608개 통계 필드를 검증했으며 기존 측정의 provenance는 유지했다. Pyright 1.1.414는 86개 파일에서 진단 0건을 재현했다.

- Measurement smoke `measurement-smoke-g6yojjjt`: 9개 사례, archive 18개 파일 재해시, source/harness `262aa51`.
- Git Best smoke `git-best-smoke-kp1wdr0x`: 18개 수치 사례, source/harness `262aa51`, exit 0. manifest SHA-256 `685f13618aae8f666c03ed309b1a65fdc727dcf0d28090a6e5b20b3d183e3ec3`.
- Wheel SHA-256 `813cc7fd851ae12a28e9a45b36bfe24d1f4934cffacaa31600839525469f0740`; sdist SHA-256 `d04f797fbd881c569808b168a0f528cf56d3a8cf905c06fc3645fb7530243af4`. 빌드 확인이며 독립 설치 검증이나 배포는 아니다.
- 별도 Lab 감사에서 21개 포맷 통과, 8개 파일의 미사용 noqa 29건(RUF100)을 확인했다. 비활성 규칙만 제거하고 활성 규칙 및 설명 주석을 보존하는 교정을 수행했다. 전체 8개 실행 AST 동일성으로 범위를 제한했다.

교정 검증 ID: `l04-noqa-CE9wJ4`. Pyright 86개 진단 0건, src/tests/Lab lint·format 통과, unit 482개 통과, integration 106개 통과/2개 skip. AST 비교 SHA-256 `1b77f388823b7fa381b7eb7e7856ebf137cebc495f655cb6570a621a5761840c`. 정식 성능 재측정 및 독립 채택 검토는 별도이며 main 통합은 아직 승인되지 않았다.
