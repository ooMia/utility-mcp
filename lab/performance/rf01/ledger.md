# RF01 execution ledger
Current measured candidate: 04c70c19f4be113ce6bc48e493bdf0c873b3d8b2.
Baseline remote main: 63bdcfc761742158a639a64d79a66b4cf5a3ac1c; tree cad88361e0b7f7e286c8ffd992dded102c7484a2.
Preserve original /home/mia/Github/mcp/utility-mcp, dirty lab/git-best-01 HEAD00a2b182ca6dab4e3af561fbc4d87656a2e46c36.
Local main stays440ab6bacd8079acaea49cf48c3b136c7cfb79ac.
Only worktree C:/Users/user/.codex/worktrees/rf01/utility-mcp, branchlab/rf01-concurrency-poc.
WSL path /mnt/c/Users/user/.codex/worktrees/rf01/utility-mcp.
Runtime /tmp/rf01-concurrency-p01-20261208, env.sh sets privateHOME/XDG/UV/TMP/DB, clears inheritedUTILITY vars.
Use wsl.exe-dUbuntu--execbash env.sh command. Default exec fails0x80070005; require_escalated works.

## Completed
Spec/plan, exact tagged source verification6modules, baseline287passed6skip.
25PoCtests; corrected full312passed6skip; lintformat pass.
Independent reviewers: initial findings fixed (DBoverride, B1worker telemetry, query100oracle, equalrecord telemetry,
actualSymbolsEvent read/write, partialfailure diagnostics). Fresh wholebranch and targetedtransportfix reviews noCritical/Important.
B2 AnyIO/native/repeated cancellation retainsactualworker tokens; prestart reservation leakRED→GREEN.
ActualSymbols bytes/digest/replay/inode/observation; accessschema/alias/legacy, queueddisable, cap1/2/4/8, overload.
NativeFastMCPcancel negative: callerCancelledError, worker notdone, default borrowedtokens0.
Trail2negativecontrols initiallyNOT_VERIFIED because Vitewrapperglobaltrail path rejectstempbuild. No productrepair.
Could optionally locate actual package entrypoint read-only afterperformance and rerun fixture-only negative controls.

## Invalid firstrun
Candidatea4c4eca. DefaultAnyIOlimiter=cap also capsstdioAsyncFileI/O.
B0cap1deadlockedinit; ownchildargv/pathverified thenSIGTERM; initialmatrix exit1.
All evidence/matrix dataINVALID, neveranalyze. Manifest-invalid-transport-cap.json preserves oldsource.
CorrectedNativeBoundedTool applies separateCapacityLimiter aroundnativeFunctionTool.run (entirevalidation/conversion),
doesnotchangetransportdefaultlimiter. Actualworkeridentity counted byget_ident.
Allcapssmoke15sessionspass; thresholds/primary/samplecountsunchanged; specamendment records beforecorrectedrun.

## Current runtime
Corrected matrix evidence/corrected/matrix:75sessionscompleted, rawgzipJSON.
660trialcells=132mode/cap/width/workloadgroups×5trials,256measuredcalls+16warmup/cell.
Primarymixedcap2width4. Capscanmixedonly1/2/4/8; otherworkloads cap2width1/2/4/8.
ASV check+smokepassed. FormalASVcurrentlyrunning under recorded pipeline session29247.
Pipeline then manifestafter; do notmodify measuredcorefiles untilfinished:
lab/performance/rf01/*.py, env.sh, benchmarks/rf01_concurrency.py, src, lock.
New analyze_rf01.py and check_rf01_timeout.py are outside measuredcorehash and NOTyetexecuted.
ASV21parametercases (3modes×7boundaries),repeat5rounds5number16, existing samevenv.
No otherCPUloadtestswhileASVmeasures. ASVrawcurrently/tmp/rf01.../asv/results; copyJSONafterfinish.

## Remaining
1 Waitpipeline, inspectallASVexit/samplecounts, manifestafter sourcehashsame.
2 Run outsidecore post-performance check_rf01_timeout.py (actualFunctionToolmetadata timeout1s,
EventheldactualSymbolsedit, tokensretained, MCPError-32000, actualbytesmutated, replayreceipt).
3 OptionaldirectTrailentrypointfallback withoutoperatingconfigchanges; otherwiseNOT_VERIFIED.
4 Run analyze_rf01.py only correctedraw; it crosschecksRPCwarmupcounts, rawquantiles/throughput, uniqueevents/DB/FK,
domain1/caps, thenpairedmedianratio5trials/bootstrap10000seed6101 againstfrozengates.
Analyzerreviewfoundnopolaritybug. Denseguarduseswidth4; specwidthunder-specified, disclose scope, noallwidthclaim.
5 AnalyzeASVJSONactualresultcolumnschema, noNone/samplescounts; preserve raw/config/versions/commands/exits.
6 Reporthypotheses/support/refute/insufficient/not-run separately; noadoption; primary/serial/dense/RSStradeoffs,
p99n256(~3tailpoints/trial), ASVRunnerstandaloneboundary, resource/byteslimitations.
7 Fullruffcheck/format . (newoutsidecorescriptscurrentlyunformatted), fullpytestappropriate afteranynewchanges;
no extraunchangedbenchmarkreruns.
8 Finishinventory.pyfinish comparesoriginalcontrollerHEAD/main/indexentries/dirtybytes againststart.json;
remoteSHAcheckread-only. Gitverifycommits.
9 Commitonlybranch artifacts/reports (don'tmoveHEADwhileASVusescurrentcommit), pushonlylab/rf01-concurrency-poc,
createGitHubDraftPRbase main, drafttrue; nomerge/ready. VerifyheadSHAanddraftflag.
10 FinalactualPRURL/finalcommitSHA/testASVresults/localreport/rawpaths, Trail/otherlimits.
Deferredminor:manifest.py ignoresRF01_OUTPUT andwritesdefaultE; currentdefaultmanifestvalid,
otheroutputreproductionsneedcollectdefaultmanifest. Reportexplicitly.

No operatingDB/config/server modified. No stash/reset/checkout/fallback. No messagingoutsidetask exceptauthorizedPR.

## Final execution status
Corrected matrix75/75, ASV check/smoke/formal0; source digest identical before/after.
Analysis overallINSUFFICIENT; mixed gain supported; serialbudgetunresolved.
Actual metadata timeout, B1 wrapper cancellation, stdio writer widths1/2/4/8, directTrail negativecontrols verified.
Productdiff0; controllerHEAD/branch/main/indexsame,3externalpaths changed, rawcomparisonpreserved.
IndependentdatareportreviewnoImportantmismatch. Only final artifactcommit/push/DraftPR pending.

## Publication complete
Draft PR https://github.com/ooMia/utility-mcp/pull/5 created with draft=true, base main63bdcfc.
Evidence commit04f2defd21d3105f4881e108fdca22f70abd030a; measured candidate04c70c1.
Worktree retained for review; no merge/ready/cleanup of other checkouts.

Final 02:30 KST snapshot: controller HEAD/main/index unchanged; external changes now four paths (a01/a02/a03 reports plus run_asv.py). Evidence/controller-comparison.json is authoritative.
