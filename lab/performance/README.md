# Performance

제품 동작과 정확성을 유지하면서 실행 시간과 SQLite writer 처리량을 관찰한다.

- [Benchmarks](benchmarks/README.md): 활성 측정 suite와 실행 방법.
- [보존 증거](archive/README.md): 과거 SQLite·pytest 실험, 검증 계약, ASV snapshot 및 원격 복구 근거.
- [R00–R03 실행 기록](R00-R03.md): 구조 변경·검증·승인 경계.

ASV 설정은 이 관심사의 `asv.conf.jsonc`에 둔다. suite discovery는 `benchmarks/`만 사용한다.
과거 실험 증거와 검증 코드는 암호화 아카이브에서 복원할 수 있다.
실제로 재사용할 검증 인프라가 생길 때 별도 `tests/`를 추가한다.

## 측정 정책

제품 commit, dirty suite의 파일 해시, lock, interpreter, 설치 wheel 출처, OS·파일시스템,
선택된 pytest node ID, 실행 명령 및 종료 상태를 함께 보존한다. 원시 결과는 비재생성 데이터다.
정식 측정 전 기존 결과와 대응 소스/config/lock을 별도 snapshot하고 해시를 대조한다.

`Windows`는 기존 machine label이며 실제 측정 OS는 WSL2 Linux다.
과거 CSV와 ASV는 측정 경계·파일시스템·의존성이 달라 직접 성능 비교하지 않는다.
SQLite `track_*`는 조건당 값 하나이며 반복 분포를 제공하지 않는다.
SQLite 임시 DB의 파일시스템은 실행 환경의 임시 디렉터리에 의존한다.
알고리즘·반복 정책·정확성 개선(R04)은 이번 변경에 포함하지 않는다.
