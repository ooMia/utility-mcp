# Dulwich-first Git Backend Migration Implementation Plan

> Execution authority update: user approved autonomous implementation and made meaningful benchmarking between Dulwich and pygit2 the selection criterion. This supersedes the draft's predetermined Dulwich cutover and further routine approval gates. Paired pure/Rust measurements selected pygit2; .pygit2 identities/default dependency retained, Dulwich remains experimental. No merge/push/deployment performed. See lab/performance/reports/2026-12-07-git-backend-selection.md and execution ledger.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task after user approval; superpowers:subagent-driven-development is an optional user-selected alternative. Steps use checkbox syntax for tracking. No implementation, install, commit, merge or publication is authorized by this draft.

**Goal:** Dulwich를 기본 제품 Git 구현으로 수렴시키고 pygit2는 재현 가능한 실험용 비교군으로 남긴다.

**Architecture:** Preserve the existing GitOperations public shape and four MCP endpoints. Implement scoped byte-level reads and public Dulwich patch APIs with a separate private-index transaction helper, then switch product wiring only after correctness and comparison gates. Keep pygit2 solely in laboratory source/dependency environments.

**Tech Stack:** Python >=3.15,<3.16 / 3.15+freethreaded; Dulwich 1.2.22 candidate; existing FastMCP, uv lock, pytest, Ruff, ASV; Git CLI independent oracle only.

**Spec:** [Dulwich-first design](../specs/2026-12-07-dulwich-git-migration-design.md). Read both documents. All detailed choices are proposed; goal approval is not detailed-plan approval.

## Global Constraints

- Python >=3.15,<3.16; .python-version remains 3.15+freethreaded; no downgrade or GIL-enabling workaround accepted silently.
- Complete serialized CallToolResult UTF-8 <=32768 bytes; TTL1800s; ref/cursor <=4096; default/max page100; stage batch1..100.
- Tracked entry cap10000; file/index8MiB; combined old+working or HEAD+index diff64MiB; preflight before patch content materialization.
- Ordinary tracked non-executable text modification MVP only; no filter/attribute conversion, rename/new/deleted/binary/symlink/gitlink staging.
- Preserve four MCP endpoints, opt-in authorized root, allowlist, READ/closed and MUTATE/closed effects and existing annotations/errors.
- No automatic backend fallback or generic multi-backend product runtime. No cross-backend opaque refs.
- Main/remote/other worktrees/operational Measurement DB untouched. Existing changes and raw evidence retained.
- All future commands below are planned, NOT executed. No automatic commits in this draft. During execution, commits require applicable user authorization; no merge/push implicit.
- Use an isolated WSL-native execution worktree based on revalidated feature source, under repository policy; current Windows-mounted checkout holds review docs only. Its executable-bit artifacts are reported separately; use command-local git -c core.fileMode=false diff for content equality, do not change shared Git config. Do not benchmark across different filesystems.
- Existing test policy: direct provider requirements are unit; real Catalog–Measurement/SQLite or stdio boundaries are integration. Parametrize input variants, not implementation mirrors.

## Review Focus

1. Configured clean/smudge commands during a nominal read: D01 test_readonly_never_executes_filter asserts no marker/process side effect before explicit refusal.
2. Linked worktree index versus shared ODB/control directory: D02 test_linked_checkout_uses_own_index asserts common checkout index unchanged and selected checkout index correct.
3. Failure after one private file apply and after real publish: D02 test_stage_mid_batch_failure and test_stage_post_publish_uncertainty distinguish unchanged index from applied_unverified.
4. Existing mandatory/split/sparse index semantics: D02 test_index_extension_policy verifies preserve semantics or explicit prepublish refusal.
5. Alias/allowlist/old measurement rows on cutover: D04 test_git_alias_identity_cutover and stdio allowlist tests preserve historical IDs and deny disabled operations.

## Current baseline and collision domains

See design “Observed repository and authority” for full SHAs, paths and ZIP digest. main63bdcfc; feature fba20cbc (3 commits), clean. The measured implementation is 5f526db43c7f6334ffe20176c0652bf879c4f2ec; later commits fix test isolation/evidence only. Historical 322/6 and36 ASV cases are records, not current reruns.

Final reobservation adds an untracked main archive lab/performance/archive/runs/check-z8dp69hu/ alongside the ZIP. This agent ran no ASV; origin not determined, contents left untouched. All tracked bytes/HEADs unchanged; feature and other preexisting worktrees remain clean. Preserve the latest external state, do not clean it to recover the initial status.

Planning worktree is detached at feature SHA. Only this plan and its design are added; no product edits/install/check execution yet. Before execution reobserve HEAD/status/index and existing worktrees; if any drift, update baseline and collision assessment rather than reset/stash.

PR #3 (dbd01bc6, open Draft) owns docs/reference/measurement.md. Avoid edits there; reference its comparison principles without integrating the PR. PR #4 (c2b81f15, open Draft) owns config.toml, lab/performance/run_asv.py, tests/test_asv_runner.py. This plan uses a separate Git-specific ASV configuration and direct locked CLI; no changes to those three files. If shared runner changes become necessary, stop that portion for explicit coordination, do not rewrite the PR. Existing local docs/measurement-comparison and test/sqlite-migration-regression are clean at main and differ from remote PR branch names.

Dependency graph: D00 → D01 → D02 → D03 → D04 → D06. D05 is a deferred follow-up, not executable scope. Test/runtime/library gates may block later tasks without undoing earlier reviewed work.

## File map and interface ownership

Existing files (feature worktree verified):
- src/utility_mcp/tools/git_operations.py: GitTool, GitOperations, auth/path/ref/response contracts; lines60–118 root/state, 175–266 pagination/status, 325–504 diff/inspect, 529–668 stage/catalog. Replace engine-specific parts incrementally; no broad registry refactor.
- src/utility_mcp/tools/__init__.py:9,25–31: provider wiring; src/utility_mcp/server.py:27–43,46–92,133–145: registration and root configuration. Preserve public signatures; D04 verifies existing alias path rather than changing Measurement schema.
- tests/test_git_operations.py, tests/integration/test_git_stdio.py, tests/integration/fixtures/git_checkout.py, tests/test_server.py: existing requirements and real fixture/transport.
- pyproject.toml / uv.lock: D00 candidate dev group; D04 final default Dulwich plus experimental pygit2 group.
- lab/performance/benchmarks/git_workloads.py / lab/performance/measure_git_stdio.py: historical stable workload plus candidate selection and wire costs.
- docs/reference/git-operations.md, docs/reference/integration-tests.md, README.md, docs/git-operations-plan.md: final actual behavior, test ownership and ledger; do not label planned work implemented.

Create:
- src/utility_mcp/tools/git_index_transaction.py: private-index transaction only; no catalog or backend registry.
- tests/test_git_index_transaction.py: failure injection at preparation/publish/readback boundaries.
- tests/integration/test_git_catalog_boundary.py: real alias/allowlist/temporary Measurement boundary.
- lab/performance/experimental/pygit2_operations.py: exact baseline source retained with provenance, never product-imported.
- lab/performance/experimental/README.md: isolated dependency/source reproduction.
- lab/performance/benchmarks/git_selection.py: git-selection-v1 and backend-only microbench classes, separate from git-text-v1.
- lab/performance/dulwich-migration/asv.conf.json and README.md: independent run configuration/commands, unique result paths.
- lab/performance/dulwich-migration/compatibility.json: D00 environment/API/license/artifact inventory.
- lab/performance/reports/2026-12-07-dulwich-git-migration.md and lab/performance/dulwich-migration/evidence/: final report/raw run manifest, logs/samples/check receipts. Existing final evidence is immutable.

## D00 — Compatibility and baseline freeze

**Files:** pyproject.toml, uv.lock; create compatibility.json, experimental/pygit2_operations.py and README.md; tests/test_git_operations.py baseline assertions retained.
**Consumes:** source fba20cbc and measured provider5f526db; exact tagged upstream sources in spec.
**Produces:** pinned candidate environment; baseline module exporting GitOperations(root: Path, *, budget: int=32768, ttl: float=1800) with existing status/diff/inspect_hunk/stage_hunks signatures; compatibility manifest.

- [ ] Step1: Reobserve all worktree HEAD/status, index digest, ZIP digest and PR heads read-only. Record branch/tree/source/harness SHA and Python executable/filesystem. Create/reuse authorized isolated WSL-native implementation checkout per using-git-worktrees. Do not execute in feature/main or this review checkout. Copy the two review documents only after checking absence/content; no clobber.
- [ ] Step2: Archive exact baseline provider under experimental path with original full SHA and SHA256. Keep its imports optional at harness dispatch time. Run baseline requirements in an isolated existing locked environment and temporary XDG_STATE_HOME; record counts/skips, not merely compare to historical322. Commands: uv run --locked pytest tests/test_git_operations.py tests/integration/test_git_stdio.py -q; uv run --locked pytest -q. Existing feature isolation correction must remain.
- [ ] Step3: Add dulwich==1.2.22 to temporary git-migration dependency group; uv lock; uv sync --locked --group git-migration --group benchmark in candidate environment only. Never change .python-version. Separately create pure wheel and cp315t wheel environments with identical remaining locked dependencies, actual artifact hashes and no cross-environment overwrite. Archive PyPI metadata/wheel filenames, direct/transitive versions, lock hash, installed licenses/notices; do not infer licenses from package name.
- [ ] Step4: Compatibility probes assert version1.2.22, sysconfig Py_GIL_DISABLED truth, sys._is_gil_enabled()==False after imports AND representative Git operations. Record each actually imported Dulwich module file/extension suffix and Rust availability; py3-none-any alone is not proof of pure execution. Verify Repo.index_file, index_path/controldir/commondir, byte parser, cached temporary apply and non-mutating reads on disposable repo.
- [ ] Step5: If installed runtime/API/extension or license conditions fail, preserve diagnostics and stop D01; do not silently switch Python/version/backend. Gate: both intended modes reproducible or explicit user-reviewed reason one mode is unavailable; no product cutover. Review D00 inventory before moving on.

## D01 — Read-only status, scoped diff and inspect

**Files:** git_operations.py; tests/test_git_operations.py; integration/fixtures/git_checkout.py.
**Consumes:** D00 pinned Dulwich and baseline module.
**Produces:** candidate DulwichGitOperations(root: Path, *, budget: int=32768, ttl: float=1800); status(paths: list[str]|None=None, limit:int=100,cursor:str|None=None)->Object; diff(staged:bool=False,paths:list[str]|None=None,limit:int=100,cursor:str|None=None)->Object; inspect_hunk(ref:str)->Object. Existing exported product GitOperations remains pygit2 until D04.
Private interfaces in candidate: _snapshot(repo: Repo, paths: tuple[str,...], staged: bool)->Object; _file_patch(repo:Repo,path:str,staged:bool)->FilePatch; _resolve(repo:Repo,data:Object)->tuple[FilePatch,PatchHunk]. Object is existing registry.Object.

- [ ] Step1 (RED): Add requirement tests with names/assertions:
  - test_dulwich_status_contract: staged/unstaged/untracked/conflicted flags equal independent git status projection; nested untracked paths listed individually; scoped result excludes other paths; raw index unchanged.
  - test_dulwich_scope_before_diff: spy content diff boundary; patches/read bytes of out-of-scope protected/oversized file never materialized; index-entry count/size guards still enforced.
  - test_dulwich_single_diff_pass: one _file_patch call per requested materialized file, no second pass for fingerprint; inspect only referenced file. Paginated request generates only page files plus <=1 lookahead.
  - test_dulwich_staged_diff_no_odb_write: modify/stage a file so its index tree is not stored; snapshot object files/pack metadata, call staged diff and inspect, assert ODB inventory/digests and raw index unchanged, removed HEAD-side budget still enforced. Refuse gitlink dereference before object lookup; public staged porcelain path must never run.
  - test_dulwich_byte_inspection parametrized Unicode/CRLF/no final newline/empty original/insertion at start/end; decode raw_base64 and assert exact raw selected content and line numbers; never equal-engine-boundary assertion.
  - test_readonly_never_executes_filter: configured executable filter writes marker if run; status/diff/inspect reject before marker creation and index/ODB/config/refs mutations.
  - test_dulwich_pagination_envelope: all real envelope bytes <=32768; complete file/hunk items, oversize single item refused; changed scope, staged flag, HEAD/index/input bytes reject cursor; restart/backend mismatch rejected.
- [ ] Step2: Run uv run --locked --group git-migration pytest tests/test_git_operations.py -k 'dulwich or readonly_never' -q. Expected RED for missing candidate/behavior; fix malformed test setup before implementation.
- [ ] Step3: Implement candidate reads with porcelain.status(optional_locks=False,untracked_files="all") only after filter/config screening. Obtain Repo-derived checkout/index/common paths, byte-safe mode/path mapping. Keep candidate Dulwich imports lazy before cutover so no-root server startup does not require candidate installation. Parameterize the test provider factory directly for candidate/baseline runs, without a product backend environment flag. porcelain.diff(...,paths=...,staged=False,outstream=BytesIO) plus parse_unified_diff for ordinary unstaged files. For staged=True, use public Index.changes_from_tree plus read-only HEAD/index object lookup and write_blob_diff/write_object_diff; do not call porcelain staged diff, whose tagged diff_index_to_tree calls commit_index and writes tree objects to ODB. map old_count/new_count to current old_lines/new_lines. Explicitly normalize EOF marker representation into existing raw bytes and coordinate contract.
- [ ] Step4: Reuse path/ref/errors/limits contracts without duplicating a framework. Version/sign refs with Dulwich provenance. Build scope input fingerprint once (not second diff); lazy page file materialization; bounded prefix search for envelope size and final serializer check. No patch cache across calls. Unsupported types labeled read-only; reject unsafe content/config before access.
- [ ] Step5: Run new tests plus existing test_git01_status, test_git02_bytes read assertions, test_git03_budget_refs, test_git03_expiry_restart, test_pagination_stale_and_foreign, test_diff_file_pagination, test_diff_preflight_input_budget, test_gitlink_does_not_break_ordinary_diff, test_staged_head_side_budget, test_readers_preserve_all_git_metadata against candidate where relevant. Gate: contract/oracle parity, no metadata/filter side effects and structural scope checks pass; product wiring unchanged.

## D02 — Exact hunk stage with one private-index publication

**Files:** create git_index_transaction.py / tests/test_git_index_transaction.py; modify candidate git_operations.py and tests/test_git_operations.py.
**Consumes:** D01 authenticated complete inspected refs and FilePatch/PatchHunk; D00 temporary-index API proof.
**Produces:** candidate stage_hunks(refs:list[str])->Object; transaction helper publish_selected(root:Path,index_path:Path,expected_state:tuple[str,...],patches:list[FilePatch],expected_blobs:dict[bytes,bytes],expected_working:dict[Path,bytes],revalidate:Callable[[],None])->Object. revalidate raises RWError before publish on changed HEAD/index/selected working bytes. expected_state is frozen root/control/backend/HEAD/index identity; normalized by provider before call.

- [ ] Step1 (RED): test_stage_selected_bytes_oracle parametrizes one/multi hunk, multi file, already staged same file, Unicode/CRLF/EOF/empty insertions. Assert git show :path exactly expected literal bytes, git ls-files --stage -z equals expected complete entries, unrelated staged bytes/modes preserved, all working bytes and HEAD unchanged.
- [ ] Step2 (RED): test_stage_mid_batch_failure injects second-file cached apply failure; assert real index raw bytes identical, own temp/lock removed, foreign lock untouched. test_stage_revalidation_race mutates index/HEAD/selected working before publish and asserts no provider publication or external-change rollback. test_stage_post_publish_uncertainty injects readback exception/mismatch; assert outcome=="applied_unverified", no automatic retry/rollback. test_stage_external_lock asserts refusal before creating blobs/index edits and existing lock bytes retained.
- [ ] Step3 (RED): test_linked_checkout_uses_own_index creates real git worktree fixture; assert selected checkout index_path differs from commondir/index, original checkout index remains unchanged. test_index_extension_policy parametrizes supported optional extension, mandatory unknown extension, split/sparse index and unsupported version; assert full entry semantics preserved or explicit refusal before ODB/index mutation. test_unborn_index_policy pins explicit no-index refusal and existing-index staged-read behavior.
- [ ] Step4 (RED): test_stage_rejects_unsafe_selection parametrizes duplicate/overlap/stale/index+HEAD mutation/expired/uninspected/foreign-engine/protected/symlink/attributes/filter/binary/rename/gitlink/new/delete/executable/conflict; assert real index unchanged, no working mutation. test_patch_objects_not_reused_after_reverse exercises upstream reverse mutation in disposable objects, ensuring fresh selection objects unaffected; product uses reverse=False only.
- [ ] Step5: Run uv run --locked --group git-migration pytest tests/test_git_index_transaction.py tests/test_git_operations.py -k 'stage or linked or extension or unborn or reverse' -q. Confirm intended failures before code.
- [ ] Step6: Implement transaction A from spec: acquire REAL index.lock with exclusive creation → revalidate/copy → Repo(root,index_file=temp) → apply_patches(cached=True,reverse=False,check=False,three_way=False) for freshly selected FilePatch objects → validate all prepared entries/OIDs/modes and independent expected blobs → final source revalidation → prepared bounded response → fsync owned lock and single replace → full readback. Close Repo/Index resources and clean only invocation-owned files.
- [ ] Step7: Validate hunk source slices and duplicate/overlap including zero-length insertion coordinates before mutation. Exact expected bytes derive from existing index blob, not HEAD. Preserve headers/path stripping semantics using validated normalized FilePatch paths; no client patch input. Test selected hunk coordinates after omitting earlier hunks that change line count.
- [ ] Step8: Run full requirement tests in candidate mode and independent Git CLI readback. If A fails byte/capability/cost gate, record concrete failing fixtures/timing and implement B using apply_patch_hunks/FilePatch plus Index/Blob APIs in the SAME helper contract; remove failed A code, rerun all failure tests. No speculative B branch or fallback.
- [ ] Gate: all prepublish failures leave real index byte-identical; postpublish uncertainty honest; no multi-file atomicity claim for upstream apply itself, no global HEAD/worktree CAS claim, extensions/refusal documented.

## D03 — Requirement suite, actual stdio and comparable performance

**Files:** tests/test_git_operations.py, tests/test_git_index_transaction.py, tests/integration/test_git_stdio.py; create test_git_catalog_boundary.py; git_workloads.py, measure_git_stdio.py; create git_selection.py, dulwich-migration/asv.conf.json, README.md and evidence manifest/report.
**Consumes:** D02 candidate, archived baseline and CLI oracle; existing git-text-v1.
**Produces:** independently correct product-contract and backend-only result sets, raw ASV/stdio/runtime evidence; no default provider cutover yet.

- [ ] Step1 (RED): Add test_git_candidate_stdio_workflow using candidate-only TEST entry fixture plus temporary XDG_STATE_HOME, real transport and four endpoints. Assert discovery, READ denies stage, disabled canonical/legacy names never invoke handler, <=32768 actual full envelopes on every call, complete inspection, partial stage bytes and stale replay refusal. Fixture must use real candidate Catalog/provider, no fake backend. Keep production stdio workflow for D04.
- [ ] Step2 (RED): Add test_git_catalog_uses_temporary_measurement_factory_guard: reject Measurement.from_environment, inject/close explicit temporary Measurement, assert operation/catalog rows only in temp DB and historical default store never opened. Add test_no_git_opt_in_no_git_tools with Dulwich unavailable to ensure non-Git operations still work. Add concurrent same-index provider test: process lock serializes, stale refs refuse; external writers remain outside global transaction.
- [ ] Step3: Run uv run --locked --group git-migration pytest tests/test_git_operations.py tests/test_git_index_transaction.py tests/integration/test_git_stdio.py tests/integration/test_git_catalog_boundary.py -q; implement only transport fixture/harness gaps. Unit owns requirement variations; integration docstrings name actual boundary/real components/assets/ownership.
- [ ] Step4: Preserve git-text-v1 seed20261207,256 lines,3 hunks, original36 baseline cases and reset-on-EVERY-stage timing. Route baseline laboratory import explicitly; add candidate runs without relabeling old measurements. Create git-selection-v1 changed1/16/64/256 × selected1/4/16/all with impossible cells explicitly excluded and one/multi-hunk/batch operations. When a selection exceeds100 refs, publish batches <=100, reacquire fresh refs after EVERY publication, select remaining byte targets by oracle rather than old hunk ordinals, and count all calls. Multi-call workflows are not atomic as a whole. Independent expected blobs do not come from either diff engine. CLI unified patch text/hunk boundaries need not equal Dulwich.
- [ ] Step5: Define separate ASV classes GitSelectionContractBench (full authority/refs/pagination/envelope path) and GitBackendMicroBench (repo/index/diff/apply primitives only). Backend params dulwich-pure/dulwich-rust/pygit2/cli selected only in LAB. Record all-four product-contract common wrapper costs separately if implemented; otherwise label CLI and legacy comparison boundaries honestly. No product runtime selector.
- [ ] Step6: In isolated locked per-backend WSL-native environments, run ASV discovery/check first. Direct CLI templates from repository root:
  uv run --locked --group benchmark --group git-migration asv check --config lab/performance/dulwich-migration/asv.conf.json -E existing:/ABS/ENV/bin/python
  uv run --locked --group benchmark --group git-migration asv run --config lab/performance/dulwich-migration/asv.conf.json -E existing:/ABS/ENV/bin/python --bench '^git_selection[.]' --show-stderr --record-samples --no-pull --set-commit-hash FULL_VERIFIED_SOURCE_SHA
  Replace /ABS/ENV and SHA with observed values; config must point to matching source/import and unique results/env/html paths. Validate supported options via installed ASV help before run. No existing result overwritten; five samples/number1/rounds1/warmup0 match retained baseline when comparable. Run baseline–candidate–candidate–baseline order and report uncontrolled load/cache conditions.
- [ ] Step7: Run measure_git_stdio.py adapted for candidate and unique output file; record per-page response bytes/calls, observed patch materialization counts and serialization calls, RSS/peak memory/FD before and after repeated workflows (no monotonic leak). Pure versus Rust identity and post-import GIL rechecked. Record all versions/source+harness+fixture digests, raw samples/logs/failed cells and process vs connector receipts.
- [ ] Step8: Explain historical64-file10diff pages ×2passes ×64patches =1280 THEORETICAL materializations, not a profiler measurement. Assert structural tests show no second full diff per page, scope-first content work, one-file inspection, unique-file batch resolution and bounded-prefix serialization. Report measured counts as distinct evidence.
- [ ] Gate: exact byte/entry oracles, all safety/side-effect contracts, real stdio and reproducibility pass. Report medians/spread/memory/FD/bytes/calls and custom integration effort/API surface. No arbitrary speedup % target. Material regressions or noisy/unmatched conditions hold D04 until measured tradeoffs are explicitly reviewed; never use missing/failed values as zero.

## D04 — Default provider and dependency cutover

**Files:** git_operations.py, tools/__init__.py, server.py only if existing alias registration actually needs change; pyproject.toml, uv.lock; tests/test_git_operations.py, tests/test_server.py, tests/integration/test_git_catalog_boundary.py, tests/integration/test_git_stdio.py; experimental/README.md; ASV-specific config/harness.
**Consumes:** D03 accepted gates; candidate implementation; existing Tool.aliases and _register_measurement_names.
**Produces:** sole exported product GitOperations on Dulwich; canonical four git.*.dulwich IDs; old git.*.pygit2 aliases with explicit provenance; experimental pinned pygit2 group only.

- [ ] Step1 (RED): test_git_alias_identity_cutover seeds old TIDs in temporary Measurement, records baseline call, closes/reopens with new provider. Assert old tool_id retained, canonical becomes .dulwich, original requested TID retained, old rows/counts unchanged and no pygit2 measurement labeled Dulwich. Test alias conflict fails rather than rebinding an existing distinct identity.
- [ ] Step2 (RED): test_git_cutover_allowlist parametrizes legacy-only/canonical-only/disabled/invalid lists; assert existing allowlist semantics for aliases, no permission broadening through a disabled name; existing four endpoint names unchanged. test_git_backend_ref_provenance asserts old/foreign refs and cursors refused, canonical and alias in same new provider share compatible fresh refs.
- [ ] Step3 (RED): test_product_git_works_without_pygit2 executes built package in default-only clean environment with pygit2 import blocked/absent; assert all Git workflows and no-root server startup work. test_experimental_pygit2_smoke runs explicit experimental environment, original provider and independent blob oracle, without product dispatch.
- [ ] Step4: Run focused tests expecting failure; replace candidate class with final GitOperations, remove old provider implementation from src, keep one tools() factory with TID suffix .dulwich and aliases=(old_tid,). Reuse GitTool annotations. Change default dependency to dulwich==1.2.22, remove temporary git-migration group, add git-experimental=["pygit2==1.21.0"] group and regenerate uv.lock. No pygit2 transitive/default import from src or installed wheel.
- [ ] Step5: Harness uses lazy experimental imports only when explicitly selected. Keep archived provider source+hash and reproducible uv sync --locked --group benchmark --group git-experimental in separate lab environment. Update ASV dependency matrices so historical comparison remains executable without requiring pygit2 in product installation.
- [ ] Step6: Run production test_git_stdio_workflow with .dulwich IDs plus legacy alias use; full unit/integration and build/default wheel smoke. Verify canonical/alias annotations, allowlist reload, temporary DB isolation, operational paths unopened. Gate: product wheel has no pygit2 requirement/import, isolated experiment still runnable, D03 results still apply or relevant comparisons rerun after behavioral changes.

## D05 — Deferred, no implementation in this migration

Unstage, file stage, reverse/three-way application, added/deleted/executable files and attribute conversion require separate requirements/approval. Do not expand support merely because upstream APIs can do it.

## D06 — Evidence, migration/rollback docs and clean verification

**Files:** README.md, docs/reference/git-operations.md, docs/reference/integration-tests.md, docs/git-operations-plan.md, experimental/README.md, new migration report/evidence. Do not rewrite historical report/raw files or docs/reference/measurement.md.
**Consumes:** D04 exact source/dependencies/test results and D03 raw comparisons.
**Produces:** final verified source report, current product reference, manual deployment/rollback instructions, explicit remaining limits.

- [ ] Step1: Update usage to .dulwich canonical IDs and old alias behavior; describe invalid old refs, backend provenance, authority, supported/refused cases, per-file lazy queries, response caps and transaction limitations. Separate library guarantees from wrapper guarantees. Record A/B final choice and evidence, installed wheel/Rust/GIL/license facts.
- [ ] Step2: Document rollback as reinstalling reviewed previous product+lock in a separate environment and restarting with fresh refs; no auto fallback, no Git index/HEAD rewind, no operational DB rollback or alias identity rebinding. Keep old deployment artifact/source available; deployment itself requires separate authorization.
- [ ] Step3: Run clean verification in approved execution checkout after dependencies locked:
  uv run --locked ruff check
  uv run --locked ruff format --check
  uv run --locked pytest -m unit -q
  uv run --locked pytest -m integration -q
  uv build
  git diff --check
  Include new lab code in explicit ruff check/format --check paths because project lint recipe only targets src/tests. Run package install+production stdio test in a new default-only environment; document any intentional skips and reason. Do not assert exact historical322 count after adding tests.
- [ ] Step4: Recheck ASV smoke/raw hashes/actual loaded source after cutover; rerun affected workloads if source/timing boundary changed. Save individual command exit/output and separate connector worktree verification receipt; process0 alone is not clean-source attestation.
- [ ] Step5: Review whole diff for requirement coverage, unnecessary generic refactors, private APIs, accidental operational telemetry, old source deletion from lab, modified historical evidence, unrelated PR files and all default pygit2 references. Confirm main/feature/other checkout HEAD/tracked bytes and ZIP digest match the approved baseline, and all externally added untracked assets (including check-z8dp69hu) remain preserved; report new drift separately. Final implementation checkout source/test files must be clean after authorized commits, evidence only at documented locations. If commits not authorized, report exact uncommitted paths instead of claiming clean source.
- [ ] Gate: all required checks and evidence linked to exact source, no unresolved correctness/authority/data-loss issue. Present result and remaining performance tradeoffs for review; do not merge/publish or delete worktrees automatically.

## Self-review of this draft (completed before handoff)

- Coverage: D00 ABI/version/license/lock; D01 scoped reads/bytes/refs/pagination; D02 private-index atomic publication and failures; D03 existing requirements/stdio/CLI oracle/comparable perf; D04 identities/default dependency/lab; D06 docs/rollback/clean-source. D05 explicitly excluded.
- Repaired gaps: staged porcelain diff can write ODB trees and is replaced with read-only public Index/diff APIs; >100 selections require fresh-ref batches; optional_locks alone does not prevent configured filters; linked checkout uses own index; serialization may fail after mutation, so prepare bounded result first and preserve applied_unverified; final package must work without pygit2 while lab remains executable.
- Type consistency: public status/diff/inspect/stage match current signatures; Object is registry.Object; FilePatch/PatchHunk retain byte payloads; transaction callback raises on stale state. D04 rename replaces candidate rather than maintaining dual product classes.
- Five review-focus conditions each have explicit owning tests; existing assertions retained instead of testing equivalent engine patch text.
- Proportion: this plan names boundaries/test assertions/gates, not full implementation bodies. No arbitrary new backend framework or invented numeric performance promise.
- Collision review: PR #3/#4 source files excluded; no main/other worktree changes. Recheck PR/source drift at execution start.
- Verification status: repository/API/path/PR observation and document review only. No dependency installation, product tests, ASV, runtime compatibility probes, builds or migration executed this turn. Historical results labeled historical.
- Remaining gate: user detailed design/plan approval. Runtime 3.15t/Rust behavior, index formats, upstream patch edge cases and actual performance are D00–D03 investigations, not presently verified facts.

## Execution handoff

Recommended: native inline execution with superpowers:executing-plans, because transaction/ref/identity tasks share tight interfaces and avoiding repeated fresh contexts reduces cost. A whole-change independent review can be requested at completion. If the user prefers subagent-driven execution, use its skill after explicit selection. This draft does not start either flow.

Approval request: confirm this design/plan captures the intended migration and select native or subagent-driven execution. Approval starts isolated implementation and its declared gates, not automatic merge, publication, deployment or operational DB changes.
