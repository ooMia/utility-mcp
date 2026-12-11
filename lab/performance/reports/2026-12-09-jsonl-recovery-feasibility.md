# LAB-P03.4.1 — JSONL standalone recovery feasibility

- Date: 2026-12-09 KST
- Verdict: LOSS_IDENTIFIED; numeric query parity verified; standalone native recovery limited and unverified beyond the observed record.
- Scope: historical ASV 0.6.6 archive, not a production migration or deletion authorization.
- Source: git-best-5nymrw6l; HEAD/source 00a2b182ca6dab4e3af561fbc4d87656a2e46c36.
- Collector SHA-256: ba512e1687bd8abc576d1cdae934c741d17a976caf85a8cae38190577bb80744.
- Inventory SHA-256: 89f3e5cd77cc052b945b43c3e7fc7d8d6b50991f641968c4f25155a97f57e9ed.
- Audit: ../probes/test_jsonl_recovery_audit.py; SHA-256 7c17cdc837f5cf471f4800f8ed4c1baf8dca66ed9914b0d457f85029e20c013d.
- WSL job tCjXpomLs0wDaHt5YER3aNZVwc742urk: 3 passed in 0.19 s, exit 0, complete output and confirmed termination.

## Observations

The real collector and durable writer generate a temporary 276,825-byte JSONL record (SHA-256 db0ca78cc21e8d37562019551b22e3acf6879af0b1ba6bb7116111cf2ad68e6d). The audit compares its decoded contents directly to native JSON. One measured native row, 12 of 13 columns, 768 measured cases, 3,840 samples and 4,608 populated statistical entries match. All 27 original assets match the pinned inventory before and after every experiment. There are 31 discovery definitions (22 time and 9 track); normalized environment contains 116 additional unselected cases. No profiling data, env_vars entries or native duration-map entries in this historical native file.

| Source group | Files | Bytes |
|---|---:|---:|
| env | 2 | 773 |
| logs | 4 | 61,388 |
| manifest | 1 | 6,781 |
| results | 5 | 204,475 |
| snapshot | 15 | 267,267 |
| Total, excluding checksum list | 27 | 540,684 |
| Native result + discovery + machine only | 3 (subset) | 197,475 |
| JSONL | 1 (derived) | 276,825 |

Native three-file sizes: result 144,697, discovery 52,562, machine 216 bytes. JSONL is 48.8% smaller than the listed full archive, but 40.2% larger than the native trio. These are uncompressed sizes for one run, not general storage ratios.

## Mapping and loss

| Native source | v1 mapping | Recovery |
|---|---|---|
| commit_hash, date, env_name, python, requirements | environment fields | observed exact |
| native params | machine_info + requirements + python | all 12 keys match in this run; not a general rule |
| machine.json | six known fields; schema version implicit | observed values, not arbitrary metadata or byte identity |
| result, axes, benchmark version, start/duration | per-benchmark cases and metadata | numeric parity observed |
| stats and samples | case stats and samples | observed values; missing vector/presence structure normalized |
| result_columns, row length, native row presence | normalized schema | original serialization and omitted/null shapes not preserved |
| env_vars, profile | omitted | unavailable from v1 |
| durations | build/setup only | other keys omitted |
| discovery | params, param_names, unit, version | name derivable; code/type omitted in all 31; min_run_count/number/repeat/rounds/sample_time/warmup_time omitted in 22; timeout omitted in 9 |
| manifest, trial config, snapshots, env/install records | selected provenance + hashes | hashes do not recover original content; dirty harness had two entries |

CE-01: insert a synthetic public env_vars entry into a temporary native file, recompute inventory, collect. Records excluding assets are identical; the changed native asset digest differs. CE-02: narrow selector to 128 cases, alter one excluded case to null vs NaN in temporary copies, clear its stats/samples, refresh inventory; both records show unselected/null and are identical excluding assets. These are concrete counterexamples to invertibility of the semantic projection, not SHA-256 collisions. Neither proves information loss in selected measured values. Raw environment variables are intentionally omitted; do not solve recovery by exposing arbitrary secrets.

## Recovery levels

R0 numeric query parity PASS. R1 native-compatible reconstruction possible for the fully measured historical row; loader verification needed. R2 standalone HTML publish not established: benchmark type/code, other definition fields, environment parameters, and Git object availability matter. R3 execution reproduction needs snapshot, configuration, source Git objects and environment provenance; hashes alone insufficient. R4 byte-exact full archive recovery impossible from the projected payload alone without additional information.

Ruling: prefer JSONL for query/analysis plus verified retention of necessary native and reproducibility assets, rather than inflate v1 with raw metadata. This is a proposal, not an ADR amendment or approval to delete. Preserve all originals pending actual opt-in runner validation and separate recovery/retention decisions. For P03.4.2 use a throwaway research PoC outside ordinary tests: materialize a new native result and machine file solely from decoded JSONL for the complete measured row; ASV 0.6.6 loader must agree with the original oracle on identity, axes, measurements, samples and stats. Explicitly document assumptions (empty env_vars, no profile, no missing/failed/skipped selected cases); do not claim byte equality or complete publish parity.


## P03.4.2/3 — Restricted native reconstruction and loader parity

Research implementation: ../probes/jsonl_native_reconstruction.py (SHA-256 fec879a13d6ae4b6a2b54eb12806ffc46628aa329c2eca48e683e13436ed3078); test: ../probes/test_jsonl_native_reconstruction.py (SHA-256 f049664df480cbbbb399005ae99e69d8dfba5e8c4d6980b91b0aad2d6b859dcb). RED job Atl6HfBraPxObTOwqPm0HQDsl6MgFwWz: 9 failed in 0.65 s because the reconstruction implementation was absent. GREEN job OWyU8nQRQ7rhZR5xe-VMW0BIjUoroiDU: 9 passed in 0.50 s, exit 0, complete output and termination confirmed.

The actual collector/writer produces the pinned JSONL record. The pure reconstruction function consumes only its decoded object, with no filesystem access. An independent oracle loads the original native result with ASV 0.6.6. Reconstructed native and machine JSON objects match the originals; ASV iter_results loads the new temporary tree, and commit, environment, params, axes, 768 values, 3840 samples, and 4608 statistical entries match. All 27 original assets are rehashed after every test. No new measurement.

| Asset | Original bytes | Reconstructed bytes | Reconstructed SHA-256 |
|---|---:|---:|---|
| Native result | 144697 | 135341 | 3489b539e806f805e20f34da5fff9fb08dc8d5c1072d136531b0ac64d8576f3e |
| Machine | 216 | 173 | a82c4115278cf505f4a7a605ff225478230b4d35f4505f0caf854b3bd85cb237 |

Eight negative cases reject failed/missing/skipped values, reordered axes cases, truncated case array, extra partial row, smoke mode and missing statistical field. This is intentionally a single-environment, single-complete-measured-row research spike, not a general v1 decoder. Empty env_vars, absent profiles and the fixed ASV v2 columns are assumptions verified only against this historical oracle; the v1 envelope cannot attest those omissions for other runs. The original benchmark definitions file is not reconstructed. A matching decoded object is not byte equality. No claim of generic lossless recovery, publish parity, or deletion safety.

Ruling: retain the restricted prototype under lab/performance/probes, outside normal product test collection; no production changes, no new dependencies. P03.4.4 should determine whether explicitly synthetic discovery metadata can support numeric graph publish, distinguishing it from original discovery metadata and full publish parity. Keep native assets until a separate retention decision.



## P03.4.4 — Synthetic discovery and actual HTML publish

Research versions: reconstruction c9a315c106aef0ec2f27acae3dacb2172ab16c0a6c78cfa2945147a6f4ec1da0; test adea0c72e39f0798753674844bce7adf6bdad07d9c5bcfc7a6d2c04c979c3e39. RED W2GU3XJFYuaZeziuOiJm_UQOWRiBLv5L: 1 failed in 0.19 s (synthetic discovery generator absent). GREEN ScRFDCALy7KyBA1pH8kqJH-NUnNq_7FG: 10 passed in 3.17 s, exit 0, complete output and confirmed termination.

Two isolated temporary results trees are published with actual ASV 0.6.6 and --no-pull, sharing only a temporary local Git clone. Reconstruction uses the decoded JSONL and explicit benchmark_type="time" assumption. It synthesizes one discovery definition with a placeholder code field; no original discovery file is consulted until preparing the separate native oracle. Graph JSON paths and decoded contents match for all three graph files, including 768 measured values. Index revision_to_hash, revision_to_date, params, machines and graph_param_list match. Source archive retains all 27 pinned asset hashes.

Original discovery: 31 definitions, 52,562 bytes. Synthetic discovery: 1 definition, 869 bytes. The measured definition has matching name, type (explicitly supplied assumption), params, param_names, unit and version, but different code and lacks min_run_count, number, repeat, rounds, sample_time, timeout and warmup_time. Therefore graph parity is verified, complete discovery/index/site parity is not. No benchmark was rerun. Git objects and ASV 0.6.6 are still external prerequisites. A graph rendering itself was not visually inspected.

Ruling: synthetic discovery is appropriate only for this numerical recovery experiment, not as a replacement for original metadata. Do not infer benchmark type generically from a unit or name. Preserve native assets and reproducibility snapshots pending P03.4.5. No production behavior, dependency, store, recipe, original archive or index change. Source references: https://github.com/airspeed-velocity/asv/blob/v0.6.6/asv/commands/publish.py and https://github.com/airspeed-velocity/asv/blob/v0.6.6/asv/benchmarks.py (Firecrawl).



## P03.4.5 — Retention policy proposal (not adopted)

Research: ../probes/test_archive_retention_inventory.py (SHA-256 18a6e5055a0ad65ef1dc497ecebd4b19c0ad1e8b84d2ef61099ef42a8e13a53a). Job BcMlfgPoVkrUz-1yMqq8QES1mtyPhyQ3: 1 passed in 0.14 s. Full P03.4 research rerun Ut9TIk0hCN6vGZJKVKIepgnDHfmuOI8q: 14 passed in 3.54 s, exit 0, no skips, complete output and confirmed termination.

Two pinned inventories: git-best-5nymrw6l (27 entries, inventory SHA-256 89f3e5cd77cc052b945b43c3e7fc7d8d6b50991f641968c4f25155a97f57e9ed) and check-rr2cx4_v (24 entries, inventory SHA-256 e4cc25236589a36243dddfbee020bfea116a1376866f665bf59b1dcae8301563). Independent byte hashes match all 51 entries; both checksum files are included in the size comparison. 53 named files, 37 distinct content hashes, 16 redundant references (12 snapshot, 1 env, 3 zero-byte logs). Total duplicate content 87,548 B, of which snapshot 87,022 B and env 526 B.

| Approach | Content bytes | Reduction | Qualification |
|---|---:|---:|---|
| Existing named files | 834661 | 0% | logical file size, excluding filesystem overhead |
| Exact-content deduplication | 747113 | 10.49% | theoretical uncompressed CAS payload floor, no index/GC overhead |
| Per-run tar.gz, level 6 | 238694 | 71.40% | actual in-memory pack round trip |
| Combined tar.gz, level 6 | 238807 | 71.39% | actual in-memory pack round trip |

Formal archive: 543813 B -> 153879 B; check archive: 290848 B -> 84815 B. All pack members restore the original path names and bytes in memory; original archive inventories are verified before and after. No filesystem extraction, persisted pack, permission/timestamp parity, fsync, backup restoration or cleanup was tested. JSONL storage is additional in every alternative. These two runs are a bounded sample, not a repository-wide inventory (ignored directory listings omit archives). Compressed CAS was not measured.

### Proposed authority split

- JSONL v1: structured query/analysis authority for captured fields; not a lossless archive, not the authority for execution source or absent native metadata.
- Native result files, original benchmarks.json and machine.json where present: evidence and original ASV reuse authority.
- Original manifest and checksum list: run identity and file integrity authority. Retain full manifest; never rewrite an existing checksum list to make removed files appear verified.
- Trial config, env/install metadata, source and dirty harness snapshots (including dependency locks): reproducibility evidence. Preserve reachable source Git objects and required tool versions separately; a SHA does not keep an object reachable.
- Logs: diagnostic rather than routine long-term query data, consistent with ADR 0007. Retain all current inventory members until a separately approved retention format can represent their disposition. Missing/failed/incomplete/ambiguous runs remain on hold. Do not treat arbitrary env vars or log contents as safe for public sharing.
- Generated HTML, build/env caches and scratch directories: candidates for regeneration or cleanup only once prerequisites and evidence retention are verified. Do not confuse archived env metadata with disposable environment caches.

### Approaches and recommendation

A: keep the current immutable archive and opt-in JSONL publication unchanged. Lowest operational risk; acceptable immediately. B: after separate approval, evaluate lossless per-run compressed evidence packs with an independent durable backup and verified restore. No new database or CAS dependency; existing archive verifier can operate on a validated restored directory. Prefer this over a custom CAS at current scale if packing is needed. C: content-addressed storage with durable reference/index management, concurrency, repair, and garbage collection. Defer until measured corpus growth and deduplication justify this additional failure surface. The 10.49% uncompressed theoretical saving does not establish the value of a compressed CAS. Do not introduce an automatic rotation/compression or migration workflow under this research task; ADR 0007 keeps those outside current scope.

### Transition gate (proposed, no destructive execution)

1. Activate new MCP recipes in a separately authorized normal server restart and verify actual opt-in check/smoke publication. Formal execution requires its clean-source precondition. Reconcile uncertain append receipts by inspecting the durable store; never silently append duplicate run IDs. Distinguish process exit, measurement completeness and persistence success.
2. Freeze each eligible archive and verify every inventoried file, original inventory digest, run ID and exact corresponding JSONL record. Keep failed, incomplete, unverified or concurrent/active runs out of automatic cleanup.
3. If pack/backup design is approved, stage a new destination without replacing the original; verify destination durability and integrity, including receipt and inventory digest. A same-disk copy alone is not independent backup. Access and retention controls must account for sensitive native/log metadata.
4. Restore to a fresh isolated directory with path/link/duplicate-member and resource bounds. Verify exact member set and bytes against the original inventory; re-run Collector and compare the stored JSONL, and for measured runs verify real ASV loader and original discovery/publish where relevant. Verify source object availability and harness inputs separately.
5. Record independent review and explicit scoped cleanup authorization. Only then may a separately implemented cleanup operate on the approved run/path set under quiescent-writer protection with fresh identity checks and recoverable receipts. No modification of the original inventory. Failure or ambiguous recovery => retain original. Existing archive verifier requires every inventoried file, so selective log removal is incompatible without a new explicit contract.
6. No retention duration, GC budget, automatic deletion, default switch, or migration is approved here. Determine actual workload and storage requirements before adding them.

Ruling: retain the current architecture and propose the simplest recoverable backup representation before CAS. This research report is a draft refinement of the accepted ADR, not an ADR amendment. Product code, existing staged 18 paths, original archive, and operational JSONL are unchanged. Next: quality/self-review and scoped staging of the research evidence, then real opt-in verification after normal runtime activation. A pack implementation or deletion requires a separate approved design and verification gate.



## Final quality and integration gate — 2026-12-09 KST

- Full product unit: job 2r_YOzePuu_Lbwq4428dDZiqMDEBLXTj, 426 passed, 108 deselected, 12.20 s.
- Full integration: job sMl5EVw_7FAR0V1dNnsPKidE1IDL4B8a, 105 passed, 3 skipped, 6.39 s.
- Registered lint PPF1uSw5Kxe8FCM5PvHS2MmPa3-s3T84 and format xVUwbVCu13VoIkZYw9WVI_oRKlkHY5Pt: exit 0. Scope is src/ and tests/ only, not the research probes.
- Fresh explicit research rerun vupk2ZAuS8uu20dmoGJ5r8w0wdY35M6E: 14 passed in 3.36 s, no skips. All four probe Python files pass Utility-MCP version-bound compilation and the selected syntactic direct-call checks. This does not certify runtime call binding or sandboxing.
- Product pytest configuration uses testpaths=["tests"]; the probes are deliberately outside normal collection. To repeat, use the registered unit recipe with these three explicit paths (or the equivalent project pytest invocation), retaining the pinned historical archives and ASV 0.6.6:
  - lab/performance/probes/test_jsonl_recovery_audit.py
  - lab/performance/probes/test_jsonl_native_reconstruction.py
  - lab/performance/probes/test_archive_retention_inventory.py
  A skipped test when local evidence or ASV is unavailable is not an acceptance pass.
- Review: self-review only, no independent reviewer available. The reconstruction is intentionally a restricted research spike on a pinned known record, not a general untrusted-input parser; missing envelope keys can raise KeyError and type/semantic validation is not exhaustive. Do not expose it as a product converter. The in-memory compression audit does not implement safe filesystem extraction or crash-durable backup. These limitations are acceptable for the bounded experiments, not for migration/cleanup. Preserve source versions to keep earlier evidence reproducible; research-wide Ruff/style and index-only checkout verification remain unperformed.
- Ruling: stage only the four research sources and this report, separate from any product or ADR changes. Do not adopt the retention proposal, create a pack or delete assets. Actual opt-in runner execution remains gated on normal runtime activation; the historical replay is not that execution. Independent review and any default transition remain separate gates.


## References

- https://github.com/airspeed-velocity/asv/blob/v0.6.6/docs/source/dev.rst (Context7)
- https://github.com/airspeed-velocity/asv/blob/v0.6.6/asv/results.py (Firecrawl)
- https://asv.readthedocs.io/en/stable/dev.html (TinyFish)
- ../../../docs/adr/0007-lab-structured-results.md
