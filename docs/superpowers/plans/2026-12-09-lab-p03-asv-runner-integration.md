# LAB-P03 — ASV Runner Integration Plan

> Execute in the current WSL checkout with RED -> GREEN; preserve all other staged and unstaged changes. No commit, branch switch, server restart, or measurement until separately verified.

**Goal:** Connect the accepted P01 collector and P02 writer to the ASV runner without losing the existing archive/recovery contract.

**Spec:** docs/adr/0007-lab-structured-results.md (Accepted, ce2a93f89aa1913feef4096a68dffd202dcb80e059e2e62ce95844f7679f8e73).
**Baseline:** HEAD 00a2b182ca6dab4e3af561fbc4d87656a2e46c36; index 33ef88880e6ef8e4a3b1385ad857ff27c0faf7dc1f0e483cb130bf37d7e52bb4; 14 staged paths. Runner 01f7f63526c9dfee9c683ad4c372445fd1971066ce365c2987010e2ac34b72a5. P02 writer da4d829f728f4abddc04127c6c8d1d80e69b87adc3b0ea0393136c584f12a1e2.

## Approach and constraints

- Direct default switch would risk losing native files and snapshots needed for recovery and ASV publish. Replacing the archive with JSONL now is rejected.
- Adopt an archive-first, explicit opt-in transition. First create an independently executable persistence boundary. Then wire it only after successful archive publication. Preserve the original manifest/checksums, raw run directory and archive even on success during validation. No automatic repair/deletion/rotation or SQLite. Do not claim final ADR migration or reduced retained file count yet.
- Preserve process exit code separately from measurement completeness and storage outcome. Formal measurement success requires process exit 0, complete coverage, at least one measured case, and zero failed cases; explicit skips are allowed. Check/smoke measurement success is not applicable. The offline persistence command exits 0 only for verified persistence, even when a failed run was recorded.
- Store parent must exist on a trusted local POSIX filesystem. Reject a destination inside the recovery archive. Never put full record/raw stdout/stderr/environment variables in the receipt. Keep record bytes identical to P01/P02 output.
- New bridge script uses normal sibling imports with the same interpreter as runner, avoiding a sys.path mutation or runpy module-loading races. Future opt-in runner can use a fixed subprocess invocation and a bounded JSON receipt outside the measurement boundary. Do not permit arbitrary commands or modify current MCP recipes.
- Non-goals: default activation, current store writes, new measurements, historical migration, native reconstruction, archive/log cleanup. Native reconstruction and cleanup require a separate parity/recovery gate.

## P03.1 — Offline persistence boundary

Create lab/performance/publish_asv_record.py and tests/test_asv_record_publication.py.
CLI: python lab/performance/publish_asv_record.py ARCHIVE STORE
API: publish_asv_record(archive: Path, store: Path) -> dict[str, object]
Success: status=persisted, mode, process_exit_code, measurement_state, measurement_succeeded (bool or null), aggregate case_counts, receipt (P02 byte receipt). No full record in stdout.
Expected errors: status=failed, stage=preflight/collect/append, code, recovery_path, may_have_appended. Exit 1. Duplicate refusal remains explicit; do not treat a duplicate as a successful durable write.
- [x] RED: fixture native complete/failed/skipped/incomplete, process failure, check/smoke; exact byte/receipt and recovery evidence.
- [x] RED: corrupt archive, duplicate run ID, invalid existing store, missing destination parent, destination inside archive. Real temporary files and real subprocess.
- [x] GREEN: minimal adapter, actual archive replay (if archive present, verify pinned inventory and unchanged record digest), existing unit and integration suites.
- [x] Review and document outcomes. No runner change in this task.
- [x] P03.1 files observed staged with no unstaged changes at P03.2 resume. Earlier mutation receipt is not independently reconstructed.

## P03.1 verification ledger (2026-12-09 KST)

- RED: 14 expected failures for missing publication bridge (job glhtbmfNSxR3mpddfLY2rumeh4o18_yh); GREEN: 14 passed in 0.83 s (JE_LlWZk-XLHA5gjkzRkVbMbsCTwC0U0).
- Fresh full unit: 403 passed, 108 deselected (9.71 s; 9JO3e7SeUPTzkFBxMGN6nJFqiqtIKUC7); integration: 105 passed, 3 skipped (6.39 s; zypxezyOd5SzHIqMtkftlGwo9AfL3qKn). Registered lint/format checks both exit 0.
- Actual pinned archive replay passed: 768 measured cases and unchanged record SHA-256 db0ca78cc21e8d37562019551b22e3acf6879af0b1ba6bb7116111cf2ad68e6d; all archived file hashes unchanged.
- Utility-MCP compilation and one direct call each to collector and writer verified at bridge version a409f1103ef05deb7c212330e55a9f31f7c32bdc587c1f756ef17cb42d5ca879. Test version a991c04364427dab314cbde9c6e6aa9c511379882eac164e0198b29b72580de4.
- Review: self-review (independent reviewer unavailable). Covered corrupt archives, missing formal results, failed/skip-only measurement, explicit duplicates, invalid store, missing parent, and destination nested in recovery archive. No blocking defect identified within the trusted, quiescent local archive contract. Standalone lab/ Ruff check is not covered by registered recipes. Untrusted concurrent replacement and actual power-failure behavior remain outside this contract.
- Ruling: execute the future runner publication subprocess with Python -B from the captured publication source snapshot — prevent import bytecode from adding files to published evidence — cost if wrong: archive mutation or mismatched code provenance. No current runner change.
- Ruling: use registered WSL recipes and this plan ledger instead of unavailable local skill helper scripts; preserve current topic checkout/index, no commits — cost if wrong: less automated review packaging; explicit version and patch checks compensate.

## P03.2 — Runner opt-in integration

- [x] Review existing _capture_harness, _archive_run and run_profile failure paths; retain current default behavior and fixed recipes.
- [x] Add a controlled opt-in invocation after complete archive publication. Snapshot/hash adapter, collector and writer source alongside the runner when opt-in is enabled; avoid running a different generation than the recorded inputs. Parent directory/ignore policy explicit.
- [x] Tests for archive failure (no invocation), successful persistence, incomplete formal and failed process (different outcomes), storage failure and uncertain writes (nonzero and recovery path), check/smoke and repeated source revision. Use temp checkout and injected ASV executor, real publication boundary. Verify no mutation of archive after publishing.
- [x] Verify compatibility with existing CLI/default tests and dirty product input guard; no startup recipe changes unless separately approved.

## P03.2 verification ledger (2026-12-09 KST)

- Resumed from parallel progress: 17 staged paths, HEAD 00a2b182ca6dab4e3af561fbc4d87656a2e46c36, index 4cb20af375e848940ec75253cc4370c0d81b5101ea94c78fb55d1cef91ea822f. P03.1 files already staged; P03.2 runner and tests had unstaged changes. Initial runner/bridge acceptance run: 68 passed (4.79 s).
- Existing opt-in uses `--result-store PATH` / `run_profile(..., result_store=Path(...))`, publishes only after archive publication, snapshots all three publication modules, and runs the captured publisher with the same Python interpreter (`-E -B`). No archive rewrite after checksum publication. Default execution and startup recipes unchanged.
- Review found malformed success receipts could be accepted and malformed failure receipts could cause uncaught JSON serialization errors. RED: four malformed success receipts returned false exit 0; one malformed failure receipt raised ValueError. GREEN: 73 runner/bridge tests passed (5.10 s). Validate exact receipt fields, numeric/digest shape, process and measurement consistency, failure schema; uncertain receipt returns invalid_publication_receipt and preserves archive. The child writer verifies bytes; the parent validates the receipt contract, not a second independent durability check.
- Final unit: 420 passed, 108 deselected (9.71 s; U1DToYB9wIsqgy1wb79MgBya1x2QfEgo). Integration: 105 passed, 3 skipped in 7.43s (CXcI-AbxPbEq8-R6WDUT-2hm82CabeFf). Registered Ruff lint/format passed (src/ and tests/ only). Utility-MCP exact-version compilation and one direct publication call passed. Runner version 6af287709de274a17aa00bcbd9c16705656bc15c164863943942a07bd45b2bf6; test version 4ac11de88fb4b7e958b62153d93ad3e5c642588740ee645e54e2b2f36e2324b8.
- Real pinned archive replay remains 768 measured cases, 27 verified assets, identical record SHA-256 db0ca78cc21e8d37562019551b22e3acf6879af0b1ba6bb7116111cf2ad68e6d. All new opt-in runner executions in tests used temporary checkouts and injected ASV executor; real publication subprocess and actual writer ran.
- Ruling: use an explicit existing-parent trusted POSIX store outside versioned paths (or verified ignored scratch space) until ignore policy is verified; lab/.gitignore is already modified by another task and does not currently list lab/results/. Do not change it or write the real results store during P03.2.
- Ruling: fixed MCP recipes do not yet expose an opt-in result-store invocation; actual opt-in ASV runs and native reuse/publish parity remain P03.3. Formal HEAD clean-source rule stays in force. No recipe edits, restart, real measurement, deletion or commit.
- Self-review only; independent reviewer unavailable. Standalone lab/ Ruff not covered. Selective staging of runner, tests, and this ledger is a separate final gate; retain index receipt in task handoff.

## P03.3 — Actual execution and evidence parity

- [x] Check current recipe/runtime readiness, clean-source requirement, permissions, and isolation before running ASV. Do not weaken formal clean-source guard.
- [x] Prepare fixed opt-in check/smoke and native-reuse recipes, using existing permissions and an ignored validation-only JSONL path; test recipe configuration.
- [x] Verify retained archive can restore native results and be loaded by actual ASV 0.6.6 with measurement/sample/statistics parity. This is not reconstruction from JSONL alone.
- [ ] Actual opt-in smoke/check then formal if permissible, compare archive and JSONL including environment and snapshot provenance. Verify recovery and ASV native-format reuse/publish requirements. Keep all original evidence.
- [ ] Separately decide default transition and cleanup only after verified native reuse or equivalent backup and recovery. No deletions in P03.1 or P03.2.

## P03.3 readiness and retained-native reuse ledger (2026-12-09 KST)

- Resumed at HEAD 00a2b182ca6dab4e3af561fbc4d87656a2e46c36, index ab9268530b9f61790cc8e94beccb56d28c2f335e56a6c79deba139940b4df1d6, 17 staged paths. P03.2 runner unchanged (6af287709de274a17aa00bcbd9c16705656bc15c164863943942a07bd45b2bf6).
- Ruling: add only fixed disk-config recipes asv_p03_jsonl_check, asv_p03_jsonl_measurement_smoke, asv_p03_native_reuse; reuse uv.run.asv and uv.run.pytest.unit. Existing permission list and recipe definitions unchanged. No restart or live permission changes. Scratch path lab/performance/.asv/p03-validation.jsonl is covered by existing ignore rule and its parent is created by runner; verified with pygit2. Do not edit another task's lab/.gitignore or the production lab/results/runs.jsonl. Cost if wrong: actual run could target wrong path or become accidentally tracked; fixed argv and Git ignore contract tests guard it.
- Ruling: test reuse from retained archive, not an inverse JSONL converter. Copy three exact native assets to a pytest temporary results tree, verify their pinned SHA-256, load with real ASV 0.6.6 iter_results and compare commit, machine, environment, parameter axes, all 768 measurements, samples and stats to the collector record. Verify all 27 source asset hashes before and after. No source mutations or ASV measurements. Cost if wrong: a loader-only test does not prove publish HTML generation or standalone JSONL recovery; both remain outside the verified claim.
- RED: three missing fixed recipes failed, two native-reuse tests passed (qahE7Om9u2KC8-FIRpWQFDxumIQluRg6). GREEN: five passed, zero skipped (4-GDUwEBtrY56W2N-oZzlNVldfCPGtyc). Full suite revealed old profile test assumed final argv was always profile (1 failed, 424 passed, DjDF7KUM5zQDNEAbUsvRKegDCIGunREm). Corrected the test's extraction of the positional profile following the runner path; retained exact active-profile set check. Targeted six passed (E_DlD-6BLcJwrZeBOw_bVwLxTMrn43Kh).
- Final unit: 425 passed, 108 deselected, 9.87 s (iQcwVOfF8y9hgYd5HCPJtjd2E6VlfYIZ). Integration: 105 passed, 3 skipped, 6.71 s (SCL-iwgpQhwbQpiR_jESqi7tPRA8jygy). Registered lint and format check passed. Actual ASV version 0.6.6 native reuse executed in current unit environment, no skip. Existing pinned JSONL replay 276825 bytes, SHA-256 db0ca78cc21e8d37562019551b22e3acf6879af0b1ba6bb7116111cf2ad68e6d.
- Config version 29d5131554b745140466e076e0c7e515a40a80f957fc89ed73b7edb46c48eab7; new test version 4ed7b1855d7dcc496bde78af6243a22de7023f7288999e2851839594d60087d5; runner test version da65527a0746040a04795ce39a479bc0d85c490faf47329a6aa9818a7fac87ab.
- Runtime activation gate BLOCKED: list_project_tasks still reports snapshot 2026-12-07T23:55:00.440587+00:00; none of the three new recipes are registered. No supported live reload or restart action observed. Activate via normal server restart, re-observe snapshot and ready recipe list, run check and measurement-smoke sequentially and inspect ASV_PUBLICATION receipts and source checksums. Do not use a unit-test recipe to invoke an unregistered measurement command.
- Formal HEAD execution BLOCKED independently: tracked product inputs include dirty pyproject.toml, uv.lock, README.md and staged tests. Preserve the clean-product guard; a historical baseline is not a substitute for HEAD measurement. Do not clean or reset parallel changes.
- Pending: actual opt-in check/smoke publication and formal measurement on a clean appropriate source, native HTML publish/recovery parity and final default-switch/cleanup decision. Self-review only, no independent reviewer available. Selective staging of configuration, two test files and this ledger does not imply runtime activation. No dependency, runner, operating-store, original archive, branch, or server process mutation.


## P03.3 retained-native HTML publish acceptance ledger (2026-12-09 KST)

- [x] Run real ASV 0.6.6 publish from three hash-verified native assets using a temporary shared local clone, exact source SHA, --no-pull, and temporary output directory. No new measurement or source archive mutation.
- [x] Compare index benchmark axes, unit, machine, revision identity and all 768 graph measurements (relative tolerance 1e-12, absolute tolerance 0); verify restored native assets and all 27 original assets after execution.
- Evidence: initial acceptance 1 passed in 1.87 s (jCoUH3s3kFvt99hAxLF18uuSBROo0QGr); full unit 426 passed, 108 deselected in 12.39 s (hwudK_bdVmuvr7FSwCSiJ8dDekeU7zZ0). Registered lint exit 0 (ovD0yRsnVm00FxBvYMfjQWzvrl-ZlBy0). Format-only correction; format check exit 0 (yfNKquHaWg-E8TwLuxkEC2SaUPkqlFKJ), final targeted native-reuse 6 passed in 1.64 s (ovPp0t1BoqT1_8wi3XEaWTq14vMJKDbF); integration 105 passed, 3 skipped in 7.35 s (K6oiZYobaeS19AYuqNBMZUI5wKckpahc). No skips in native-reuse target.
- Final test version 60564e98e7c58e2400c474095fb6a9739646f7ed3751e14f29a1d83c245ca45a. Historical inventory SHA-256 89f3e5cd77cc052b945b43c3e7fc7d8d6b50991f641968c4f25155a97f57e9ed; original probe result SHA-256 7390e9491f634e20b8359bd527b487d9f56d66322abde5b7cfc700f05976d548.
- Ruling: characterization test of existing behavior, no artificial RED. Native HTML publish deletes/replaces its output directory, so isolate all generated output under pytest temporary paths. Local Git object availability remains a recovery dependency; no claim of self-contained restoration from JSONL. Self-review only; no independent reviewer. Registered lint/format scope still excludes lab/.
- Runtime activation remains blocked: snapshot 2026-12-07T23:55:00.440587+00:00, no new recipes registered. No actual opt-in ASV measurement, default transition, archive deletion or production store write. JSONL-only feasibility is a separate evidence gate, not implied by this native replay.
- Next: stage only the reviewed native-reuse test delta and this ledger, retaining all other staged/dirty paths; re-observe Index and record staging receipt separately.


## Review focus

- Successful append of failed/incomplete measurement must not look like successful measurement.
- No append from a partial or invalid archive; same-ID retry after uncertain write is not proof of durability.
- Preserve source evidence on every expected error; reject destination within source.
- Current runner manifest and snapshot identity must not be rewritten after checksum publication.
- ASV dry-run/check do not require measured cases; distinguish missing formal output from legitimate no-result modes.

## References

- https://asv.readthedocs.io/en/v0.6.6/dev.html
- https://asv.readthedocs.io/en/v0.6.6/commands.html
- https://asv.readthedocs.io/en/v0.6.6/using.html
- https://github.com/airspeed-velocity/asv/blob/v0.6.6/docs/source/dev.rst
- https://docs.python.org/3.15/library/subprocess.html


## P03.3 actual opt-in execution ledger (2026-12-11 KST; ADL D01)

- Issue [#6](https://github.com/ooMia/utility-mcp/issues/6): R01/R02 re-observed controller `lab/git-best-01`, HEAD `00a2b182ca6dab4e3af561fbc4d87656a2e46c36`, 40-path index fingerprint `60c5eb4617968b37ce0c250a6f880aa6bc4dfcb94132ff9e04d7d9c9cbe6a5ab`. Startup snapshot `2026-12-10T11:06:35.715125+00:00` exposes all three approved recipes. Config and runner SHA-256 match the issue. Native test version `60564e98e7c58e2400c474095fb6a9739646f7ed3751e14f29a1d83c245ca45a` includes the previously recorded HTML publish test.
- R03: fixed scratch destination `lab/performance/.asv/p03-validation.jsonl`, Git-ignore contract verified in native reuse; direct pre-read did not establish absence. Writer validates the existing records under lock, opens the destination without following its final symlink, verifies identity and reads back the append. First receipt offset 0 establishes the prior logical length was zero. No default store invocation or archive deletion.
- R04/R07 native reuse: job `iCOmBRKj1f8vM-gV0Z12QRgZ6SwPslEF`, 6 passed in 1.72 s, exit 0, confirmed termination and complete output. Includes historical archive 27-file checksum validation, native 768-case loader/samples/stats parity and temporary HTML publish without pull.
- R04 actual ASV check: job `817LaNA18PEEE7SKxgvkXPZ-nalTK4jd`, run `check-hzubzvwn`, machine/check exit 0, publication persisted, 3659 bytes at offset 0, SHA-256 `2f481d8c5d6deea2f7f5b5cd04756f9b4be2f98a528ec35ec11d7dc23b5014e9`.
- R04 actual measurement-smoke: job `fyHqE-RJULGJXZjogN1FhnP2gh_JxKEV`, run `measurement-smoke-oiyb52mh`, machine/run exit 0, discovery selected 9 cases, publication persisted, 3623 bytes at offset 3659, SHA-256 `3997cda3196ed4eb87acbba77bd7c320327d6084ff5963bd6bff3532ab0f2ba7`. Both jobs completed with complete output and confirmed termination.
- R05: fresh read-back of exactly two LF-terminated JSONL objects (7282 bytes, SHA-256 `480b2c8cb923c7f07607279b5aacbfb4e5b20913e4ff65f45bfd22d2ee71ce62`). Independently recomputed file and line hashes match receipts; distinct IDs, offsets and lengths agree. JSONL source/harness/config and asset maps match archived manifests and inventories. Both live/archive manifests are byte-identical. Archives under `lab/performance/archive/runs/{check-hzubzvwn,measurement-smoke-oiyb52mh}/`; inventory SHA-256 respectively `786f6f7623ff42f768ba4966d361441b503ea6f1ea3c153fa3a2522a94573d7c` (27 files), `3805e9a6d49a01cf75e85ae3d0ff4ee2b0f58d066149adee470717467d07e048` (21 files). Collector validates each listed checksum before append. Independent post-run readback also verifies config, lock, runner, collector, publisher and writer in each archive (12/12 snapshots); an attempted additional full inventory reread hit the tool-call limit, so no independent post-run 48/48 claim. Native historical archive parity was freshly tested separately.
- Source and harness HEAD for both runs are `00a2b182ca6dab4e3af561fbc4d87656a2e46c36`, with dirty product/harness input explicitly recorded. Both `measurement_state=not_recorded`, `measurement_succeeded=null`, measured cases 0, known environment coverage installed 1 / missing 1. Check/smoke and durable append passed; formal measurement and complete environment matrix are not established.
- Ruling: actual opt-in readiness, execution and read-back verified within the fixed scratch scope. Do not change the accepted ADR 0007 body, default store, historical archives, or adopt JSONL-only retention. R06 remains gated on a clean source and a matched formal profile; independent failure-domain backup remains unverified. No new commit or remote issue mutation. Self-review; no independent reviewer.
