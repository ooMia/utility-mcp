# W04: 선택적 요청 CAS Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 허용한 요청의 canonical 내용만 제한된 비용으로 저장하고 같은 내용의 body를 공유한다.
**Architecture:** 권한/입력 검증 뒤 handler 전 bounded JCS snapshot을 만든다. Writer는 immutable canonical bytes에서 digest·codec을 정하고 observation과 CAS를 같은 transaction에 저장한다.
**Tech Stack:** `rfc8785==0.1.4`, Python 3.15 `compression.zstd`, SHA-256, SQLite; fixture 외 실제 provider는 opt-in하지 않는다.
**Spec:** [ADR 0005](../../adr/0005-opt-in-request-cas.md), [공통 계획](README.md).

## Global Constraints

받은 args만 JCS로 정규화한다. 저장 data 하드 상한 4096B, 목표 3968B, JCS/누적 decode 40960B, 압축 시도 128B 이상/level3, dictionary 없음, 불변 body·NULL→body 보완만 허용한다. Depth64(root=1), key 포함 nodes8192, decode window64KiB는 구현 초기값이다. 정책 미저장과 observation 유실은 다르다.

## Review Focus

기존 CAS가 있어도 불허 호출은 참조하지 않는다. 거대한 key/value를 sort/escape/copy한 뒤 크기 검사하지 않는다. Hash는 전체 canonical bytes가 확보된 경우에만 생성한다. Decode 한 번의 max_length만 검사하거나 추가 frame을 무시하지 않는다.

## Task W04.1 — opt-in과 mutation 전 bounded JCS

**Files:** Modify `registry.Tool`, `tools/registration.entry`, `Catalog.execute`, `observation/{models,invocation,bounds}.py`, `pyproject.toml`, `uv.lock`, `lab/performance/asv.conf.jsonc`; Create `observation/payloads.py`, `tests/test_observation_payloads.py`; Extend O01/neutral assets.

**Interfaces:** `Tool.capture_request: bool=False`, entry의 keyword-only `capture_request=False`. `Catalog.execute(..., before_invoke:Callable[[Tool,Object],None]|None=None)`는 resolve·allowlist·exact behavior·비변형 schema validation 뒤 handler 직전에 hook을 호출한다. `capture_received_args(tool:Tool,args:Object,limits:CaptureLimits)->MetadataOnly|PendingPayload`. Snapshot 결과는 canonical bytes이며 완성되지 않은 입력에 ID를 부여하지 않는다.

- [ ] **Step 1 — unit과 실제 전달 반례를 작성한다.** Query/discovery·unknown·denied·invalid input은 `not_allowed`, hash 함수는 호출하지 않는다. 허용된 handler가 nested args를 수정한 뒤 실패해도 수신 snapshot을 보존한다. Literal RFC vector와 UTF-16 key 순서를 사용한다.

```python
def test_jcs_key_order_and_numeric_identity(capture_case):
    cap = capture_case.allowed({"\ue000": 1, "😀": 2, "n": -0.0})
    assert cap.canonical == '{"n":0,"😀":2,"\ue000":1}'.encode("utf-8")
    assert capture_case.allowed({"n": 1.0}).canonical == b'{"n":1}'


def test_received_args_are_snapshotted_before_handler_mutation(capture_boundary):
    capture_boundary.dispatch_mutating_handler({"x": [1]})
    assert capture_boundary.captured.canonical == b'{"x":[1]}'
    assert capture_boundary.handler_received == {"x": [1, 2]}
```

첫 case는 unit이다. 두 번째는 실제 dispatch→capture hook과 기록 수신 double로 snapshot 전달을 검증한다. 이 단계에서는 아직 CAS를 저장하지 않는다. JCS unit은 arrays 순서, 숫자/escape, invalid surrogate/nonfinite/지원 밖 정수, 40960/+1B, depth/node와 거대한 key/container의 조기 거부를 parameterize한다. 실제 FK 저장은 W04.3으로 둔다.

- [ ] **Step 2 — dependency/runtime 확인 후 RED를 기록한다.** 구현 worktree에서 `uv add 'rfc8785==0.1.4'`로 lock을 갱신한다. `uv run --locked python -c 'import rfc8785; from compression import zstd; print("zstd-ready")'`로 설치 가능성과 실제 optional module을 확인한다. 없으면 codec 테스트를 skip하거나 다른 형식으로 저장하지 않고 환경 준비 문제로 기록한다. 이어 `uv run --locked pytest -q tests/test_observation_payloads.py tests/integration/observation/test_O01_execution_recorder.py`의 새 cases를 실행한다.
- [ ] **Step 3 — guard와 capture hook을 구현한다.** `rfc8785.dump(args, bounded_sink)`를 사용한다. 먼저 depth/node/문자열·container 길이와 큰 integer bit length를 제한해 라이브러리가 거대한 sort/escape buffer를 만들지 않게 한다. Bounded sink는 초과 chunk를 저장하기 전에 거절한다. 40KiB는 canonical bytes 상한이며 전체 process 메모리 상한이 아니다. 최대 문자열 escaping 같은 임시 buffer도 preflight 입력 한계로 유한하게 묶고 ASV에 peak를 기록한다. 미완료 hash를 저장하지 않는다.

Validation은 args에 기본값을 주입하지 않는다. 향후 변형 validation이 필요하면 받은 입력과 handler용 입력을 분리한다. Capture hook 자체의 ordinary exception은 invocation에서 `capture_failed`와 독립 진단으로 처리한다. 도구 입력/결과는 바꾸지 않는다. 실제 provider는 기본 false이며 caller 인자로 허용을 바꿀 수 없다. JCS 부적합은 `canonicalization_failed`, 순회/출력 budget 초과는 `source_size_limit`이다.

- [ ] **Step 4 — GREEN과 의존성 비용을 확인한다.** 같은 tests와 handler 실패+mutation의 캡처 경계 case를 실행한다. ASV가 wheel을 `--no-deps`로 설치하므로 matrix에 `rfc8785=0.1.4`를 추가하고 pip check/discovery를 확인한다. 기존 dependency를 불필요하게 업그레이드하지 않는다.
- [ ] **Step 5 — 커밋한다.** `feat: capture explicitly allowed requests as bounded JCS`.

## Task W04.2 — 표현 선택과 엄격한 bounded decode

**Files:** Extend `payloads.py`, `tests/test_observation_payloads.py`.

**Interfaces:** `PayloadCandidate(id:bytes,codec:int|None,data:bytes|None)` frozen; `encode_payload(canonical:bytes,limits:CaptureLimits)->PayloadCandidate`; `decode_payload(id:bytes,codec:int,data:bytes,limits:CaptureLimits)->bytes`는 검증된 canonical bytes를 반환한다. `parse_jcs_json(canonical:bytes)->Object`는 아래 숫자 의미를 보존하며 query도 사용한다. `PayloadUnavailable`은 관련 데이터 실패다. Codec import는 lazy하여 일반 도구 startup을 막지 않는다.

- [ ] **Step 1 — 경계 정책 테스트를 작성한다.** Unit용 compression collaborator는 더 작음/같음/더 큼을 제어하고, 실제 stdlib codec 왕복은 고정 Unicode canonical bytes로 검사한다.

```python
def test_encoder_keeps_raw_when_compression_does_not_help(codec_case):
    raw = b'{"value":1}'
    candidate = codec_case.encode(raw)
    assert candidate.codec == 0
    assert candidate.data == raw
    assert candidate.id == hashlib.sha256(raw).digest()


@pytest.mark.parametrize(
    "fault",
    [
        "truncated",
        "trailing",
        "second_frame",
        "oversized_window",
        "over_output_budget",
        "wrong_hash",
    ],
)
def test_decoder_rejects_incomplete_or_unbounded_content(codec_case, fault):
    candidate = codec_case.corrupt_fixture(fault)
    with pytest.raises(PayloadUnavailable):
        decode_payload(candidate.id, candidate.codec, candidate.data, codec_case.limits)
```

추가 cases는 127/128B 임계, 선택3968/+1B, 압축하면 들어가는 입력, RAW noncanonical/중복 키/잘못된 UTF-8, dictionary frame, unknown codec이다. 실제 `1e20`·safe integer 경계·exponent 숫자의 capture→codec→parse 왕복도 확인한다. DB4096/+1B 제약은 W02가 소유한다.

- [ ] **Step 2 — RED를 확인한다.** `uv run --locked pytest -q tests/test_observation_payloads.py`.
- [ ] **Step 3 — codec을 구현한다.** 완전한 canonical bytes의 SHA-256이 ID다. 128B 이상이면 Zstd level3로 시도하고 더 작을 때만 codec1, 그 외 codec0을 택한다. 선택 data가 3968B보다 크면 codec/data NULL인 hash-only 후보를 반환한다. 압축 자체의 예상 밖 실패를 `stored_size_limit`으로 위장하지 않는다.

Decode는 data 최대4096B와 codec을 확인한다. ZSTD는 `ZstdDecompressor(options={DecompressionParameter.window_log_max:16})`로 단일 dictionary 없는 frame을 처리한다. 매 호출의 남은 누적 출력 예산을 갱신하고, `needs_input`/`eof`/`unused_data`를 확인한다. 전체 입력 소비·정상 EOF·추가 frame/bytes 부재·누적40960B 이하가 모두 필요하다. RAW도 canonical JSON과 digest를 검증한다. 제한된 decode→parse→JCS 재정규화 결과가 원래 canonical bytes와 같아야 한다. 숫자나 malformed 내용을 조용히 바꾸지 않는다.

파싱은 I-JSON binary64 숫자를 해석한다. Safe 범위 정수는 int, 그 밖의 정수형 토큰은 finite float로 해석해 재정규화한다. 허용 float `1e20`의 JCS는 `100000000000000000000`이므로 일반 `json.loads`의 큰 int를 rfc8785에 다시 넘기면 정상 body를 거절한다. 입력 Python int의 strict 제한과 저장된 canonical 숫자의 읽기 의미를 구분한다. 반올림으로 내용이 달라지면 canonical byte 비교에서 거절한다.

- [ ] **Step 4 — GREEN을 확인한다.** 같은 unit과 actual stdlib Unicode round-trip. Decoder가 허용한 window/output 형식은 이후 설정 변경 시 기존 body 읽기 호환 조건이다. 한 번의 `max_length`나 one-shot 다중 frame decode로 대체하지 않는다.
- [ ] **Step 5 — 커밋한다.** `feat: bound request payload encoding and decoding`.

## Task W04.3 — CAS transaction·보완·queue 예산

**Files:** Extend `store.py`, `recorder.py`, O01/O02, `tests/test_observation_recorder.py`; Update 현재 기능 문서는 W05 전환 전까지 목표/검증 상태로 표시한다.

**Interfaces:** `resolve_payload(connection,candidate,canonical)->tuple[bytes,CaptureStatus]`는 store 내부에서 호출한다. W02의 `write_batch`가 PendingPayload를 인코딩/조회/보완하고 최종 observation status를 같은 transaction에서 정한다. Writer admission은 canonical bytes의 실제 길이를 queued+in-flight에 계속 부과한다.

- [ ] **Step 1 — dedup·보완 rollback·기존 호출 상태 불변을 작성한다.** 작은 주입 상한으로 hash-only를 만든 뒤 같은 bytes를 큰 허용 상한에서 저장한다. 서로 다른 TID/endpoint의 같은 args는 같은 payload ID지만 observation은 별개다.

```python
def test_enrichment_is_atomic_and_preserves_old_capture_status(cas_case):
    old = cas_case.commit_hash_only()
    with pytest.raises(sqlite3.IntegrityError):
        cas_case.enrich_then_fail_observation_insert()
    assert cas_case.payload(old.payload_id)["data"] is None
    cas_case.commit_same_content_with_body()
    assert cas_case.payload(old.payload_id)["data"] is not None
    assert cas_case.observation(old.id)["request_capture_status"] == "stored_size_limit"
    assert cas_case.latest_observation()["request_capture_status"] == "stored"
```

O02 fixture는 actual DB에 observation INSERT를 거절하는 조건을 주입한다. Hash collision collaborator로 같은 digest/다른 canonical bytes를 제공했을 때 기존 body를 보존하고 batch를 실패시키는 case도 둔다. 기존 body를 다시 다른 codec/level로 덮지 않는다. Body 예산 부족과 count 포화는 서로 다른 witness/status를 가진다.

O01은 같은 args의 opt-in/불허 descriptor를 차례로 호출한다. 행을 TID로 선택해 허용 호출만 payload FK가 있고 불허 호출은 NULL/`not_allowed`인지 검사한다. Opt-in handler 실패·mutation도 실제 저장된 수신 bytes와 비교한다. SQL의 암묵적 행 순서에 기대지 않는다.

- [ ] **Step 2 — RED를 확인한다.** `uv run --locked pytest -q tests/integration/observation/test_O02_writer_store.py tests/integration/observation/test_O01_execution_recorder.py tests/test_observation_recorder.py`의 새 cases.
- [ ] **Step 3 — transactional CAS와 budget을 연결한다.** 완전 body가 없으면 hash-only INSERT, 있으면 bounded decode와 digest·canonical bytes 동일성을 확인하고 재사용한다. NULL→body만 조건부 UPDATE한다. Observation INSERT 실패 시 보완도 rollback된다. 기존 full body 재사용은 `stored`로 기록하고 과거 capture 상태를 갱신하지 않는다. 허용되지 않은 호출은 CAS를 조회해서 FK를 찾아 붙이지 않는다.

8MiB 부족 시 PendingPayload 참조를 버리고 MetadataOnly(`resource_exhausted`)로 count admission을 다시 시도한다. 이 경우 metadata 행은 남을 수 있고 capture 진단을 낸다. Count까지 부족하면 observation 유실을 알린다. Queue에서 꺼낸 시점에 byte 예약을 미리 해제하지 않는다. Capture/codec 예상 밖 실패는 metadata-only와 신호로 격리하되, 실제 SQL 실패는 batch rollback/loss이며 정상 capture skip으로 바꾸지 않는다.

- [ ] **Step 4 — GREEN과 전체 관련 경계를 확인한다.** 위 tests, payload unit, O01–O04를 실행한다. 기본 false와 opt-in 사례, metadata-only와 hash-only, 두 실패 종류의 구분을 확인한다. Per-row body cap이 전체 DB 크기 cap이라는 설명을 하지 않는다.
- [ ] **Step 5 — 커밋한다.** `feat: persist deduplicated request payloads atomically`.

## 근거와 완료 gate

[rfc8785 maintainer README](https://github.com/trailofbits/rfc8785.py)에서 UTF-8 sink API를, [PyPI 0.1.4](https://pypi.org/project/rfc8785/0.1.4/)에서 선택 버전을 확인했다. [Python 3.15 Zstandard](https://docs.python.org/3.15/library/compression.zstd.html)는 optional module과 증분 decode/window/frame API를 제공한다. 실제 target runtime import와 표준 벡터 통과는 위 task에서 확인할 사항이다. Capture·codec·CAS의 각 정책이 자기 계층에서 검증되면 W05로 진행한다.
