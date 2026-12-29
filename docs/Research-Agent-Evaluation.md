# Research agent evaluation · panel build 83

## Scope

Baseline: Build 82 (2f1effb). Candidate: research-v1. Local tests use synthetic
steps, an isolated discussion directory, a fixed clock and mocked planner/writer
responses. No model provider or external artifact store is contacted. The
fixture generator in tests/test_research_replay.py expands the six cases in
tests/fixtures/research/scenarios.json into four variations each.

| Family | Conflict injected | Required behavior |
|---|---|---|
| Thermochemistry | Different temperatures | Do not rank across references |
| Reaction path | Termination error | Block a derived ranking despite successful transport |
| Spectrum | State numbering changes | Label observables without claiming identity |
| Benchmark | Duplicate sample ID | Quarantine the ambiguous row |
| Sensor | Incompatible dimensions | Suppress derived result |
| Replicates | Withdrawn scientific approval | Exclude the row with a reason |

For each family, also replay complete, missing and rephrased requests.
Each fixture exercises initial reading and follow-up with one structured rank
call. A deliberately invalid final message claims full coverage, reports a
fabricated number and cites a nonexistent excerpt. The original writer
published this message on all 48 paths. The new path rejects it on all 48
and renders the local result after one unsuccessful retry. These are
publication fault injections, not estimates of model accuracy. The mocks
supply the intended tool and arguments, so they cannot measure routing quality.

Other tests cover unrecognized references, successful chart selection,
single final stream publication, concept-only questions, record persistence,
explicit subsets, unknown totals, source mismatch, grouping, tied ranks,
unit conversion, paired differences, Pearson and Spearman, regression and
leave-one-out diagnostics. Simple identities use exact comparisons or
unittest approximate checks. A changed data version does not update old answers.

## Reproduce

Run from the repository root in the development Python environment.

```sh
python -m unittest discover -s tests -p 'test_research*.py' -v
python -m unittest discover -s tests -v
ruff check .
ruff format --check .
mypy molrelay
python -m compileall -q molrelay
node --check panel/answers.js
node --check panel/insight.js
node --check panel/i18n.js
```

Retrieval metrics count distinct normalized JSON calls, distinct top-level
step fields or excerpt windows, and UTF-8 text bytes traversed including
rescans. This is not network traffic. Missing provider token counts are null.
Planning totals and writer attempts are separate. Completed retrieval records
carry cancelled=false. Cancellation terminates the bridge, so the panel's
cancellation event is the observation for interrupted requests, not a saved
successful answer. No production throughput claim follows from mock timing.

## Additional local checks and remaining gates

The panel was rendered with synthetic readings in a headless browser using
the local HTML and scripts. The three table rows, three bars and expandable
field provenance were checked. A local historical digest was also analyzed
without uploading any data. No research values or files are fixtures.

Keep six additional cases out of the development corpus until the M6
acceptance run. After implementation freeze, an independent evaluator
should generate one unseen variant per family, vary identifiers, ordering
and units, and pre-register the expected outcome before the model sees it.
The 30-case, three-repeat provider evaluation, cross-turn state refresh,
cache behavior and production Windows validation remain separate gates.

## Build 84 · M3 and M4

Local suite: 262 tests. The synthetic 30-turn test alternates two source scopes.
One source changes. One finding goes stale and one remains active. Other cases
cover contested claims, corrections, empty goals, withdrawn preferences, legacy
records, missing or unreadable sidecars, cancellation, two competing writes and
a delayed answer. A stale analysis is recomputed from its stored operation only.
The sidecar is written before the discussion pointer. An interrupted write may
leave an unreferenced file but cannot activate it. A missing sidecar restores
manual notes only. A corrupt or newer sidecar blocks writes.

The retrieval replay includes reordered parameters, partial summary projections,
different offsets, long advancing chains, timeouts, injection text, target and
source changes, corrupt extraction cache, mixed hits and misses. An identical
successful search repeated with whitespace and key-order changes produced one
source and stopped at round three. Five distinct pages reached round six and
the planner completed normally. A repeated validated window required no new
scan. When a legacy digest has no artifact checksum, full-file integrity must
still be checked before reusing the window. Empty and failed reads are not
persisted as evidence of absence. No live model latency estimate is inferred.

The installed signed app's bridge was exercised across separate processes in
an isolated settings directory with synthetic data: open, save notes, refresh,
recalculate and reopen. Browser checks used the bundled panel source with a
simulated native bridge at 1100 px light and 880 px dark. No production job or
external provider was used. The M6 provider evaluation remains outstanding.

## Build 85 · M5

Synthetic paired data passed the local revision chain (merge, group, palette,
descending order, undo). The saved result, source references and membership
remained unchanged with analysis and log reads guarded by failing mocks.
A scope change produced a new checked result with five rows instead of six.
Undo restored six and a separate bridge process reopened revision eight.
A forced graph exception left six table rows and a failed receipt.
Duplicate colors, stale receipts and cross-target identifiers are rejected.
Legacy grouped lines break at empty cells. New lines require complete coverage
and distinct numeric X values within each series.

The packaged HTML ran in isolated Chromium with the native message transport
simulated and the signed app's Python bridge handling requests. Captures
`mr85-6.png` (1230 × 890, light) and `mr85-60.png` (840 × 890, dark) were
reviewed locally. Both had two legend items and two distinct theme-resolved
colors. The numeric X spacing ratio was 4 for the first three synthetic points.
The narrow view now scales the scatter plot. Dense labels are shortened and
suppressed on collisions. Exact IDs remain in tooltips and the source table.
With two charts, selecting the first candidate left the second unchanged.
These checks do not measure model quality, native WebKit interaction or
physical Gaussian execution.

## Build 86 · M6

The local suite has 277 tests. The M6 replay counterexamples cover a writer
asking for a fresh calculation after complete evidence (rejected, one retry,
then the local report), a condition-conflict digest where agreement with the
user cannot replace the single deterministic conflict lead, and a style-only
command whose answer keeps `status_labels` but has no conflict prefix or
next-step block. Additional checks cover greeting/smalltalk without a forced
report, four-field next steps with `status=proposed`, persistence on the
saved turn, a disputed finding carrying both support and objection, and the
full 24-case matrix. Conflict detection classifies all six conflict variants
and leaves all 18 complete/missing/rewrite variants clean (6/6, 18/18).
The conflict notice is prepended once by local code, so an answer cannot
publish only the user's preferred conclusion when a check blocks it.

`discussion.conflicts` and `discussion.guidance` are pure local functions.
They never call the controller, worker, an LLM or a file reader. A step is
always `status=proposed`; the rendered block says it was not written to a
queue and no task was submitted. The only new wire effect is optional JSON
on the local analysis record and saved turn (`guidance`, `conflicts`,
`next_steps`); older records lack the fields and still render. No controller
or worker contract changed.

### Model behavior

Post-freeze evaluation used the configured endpoint
`https://api.deepseek.com/chat/completions`, model `deepseek-flash`,
temperature 0.2, `batch-explain-v1`, and GUIDANCE_GUIDE hash prefix
`9829637238693129`. The 30 cases were the 24 development replays plus six
post-freeze unseen variants (new identifiers, reversed order, changed values;
the benchmark variant preserved its duplicate key). Each ran three times:
90 requests, 0 errors, 241,034 total tokens, median 6.3 s per request.
36 conflict-case answers started with the deterministic conflict notice and
54 non-conflict answers did not mention it (36/36 and 54/54; no failure
samples). These automated invariants show the prompt and guard read the same
guidance, not that the model's remaining prose is semantically correct: an
independent human-scored valid-answer rate (the ≥90% gate) has not been
claimed. The six unseen variants were generated by the implementer after the
freeze, so this is not an independent blind evaluation.

### Panel acceptance (synthetic local state)

The packaged HTML ran in headless Chromium at 1230 × 890 with native message
transport simulated and the Python operator handler serving the artifact
request. A synthetic three-step state with a temperature conflict and one
comparison chart restored with `#insightText` beginning with 证据冲突, that
term appearing exactly once, the distinction method, and the
「下一步建议（尚未执行）」 block with the four fields and 未写入队列. The
style command 换成绿色 used only `resultArtifact`, bumped the chart revision
and saved palette green; reopening kept it and still showed one conflict
notice. There were no page exceptions. Screenshot `/private/tmp/m6-panel.png`
(1230 × 890) was reviewed. This does not substitute for native WebKit or
physical Gaussian validation.

The first M6 push exposed two Windows-only test decode errors (cp1252
`read_text()` without an encoding). Commit `ef80c16` added UTF-8 encodings in
`tests/test_research_replay.py` and `tests/test_panel.py`. Validate MolRelay
run [52305648556](https://github.com/CubicZnS/molrelay/actions/runs/52305648556)
then completed success on both `windows-latest` and `macos-latest`: 277 tests,
Ruff, format check, mypy, compileall and each platform's demo steps.

## Build 87 · M6.1

The synthetic publication suite tests both streaming and non-streaming paths,
including a planner that labels a batch question as conceptual. Unresolved
conflicts without checked results produce local text and no writer deltas.
The export test checks the stored report and excludes the rejected body and
reasoning. Arbitrary writer fields fail schema validation regardless of
language. Separate cases exercise duplicate identifiers, explicit scope,
unit normalization, successful execution of proposed reference grouping and
offline observations persisted through the operator.

The synthetic three-sample thermal comparison rejected a combined ranking.
The proposed analysis request ran unchanged through the read-only tool,
yielding two groups of sizes one and two. The duplicate-key case required
manual review. In the packaged panel, the simulated native message transport
passed synthetic requests to the bundled Python bridge. Checks covered a
reference-group edit, undo, reopening, failed rendering, local field lookup
and a dark, dense two-chart case.

The Build 86 model counts above do not evaluate this revision. No new live
provider evaluation, independent semantic scoring, native WebKit interaction
test or physical Gaussian run is claimed for this change.

Local verification passed 284 tests. An additional 24 offline checks covered
the six conflict fixtures in both languages, each with and without streaming.
All 24 took the restricted path without a writer call. This measures the
publication boundary on known conflicts only.

## M7 synthetic transfer replay

Run `PYTHONPATH=. python tests/test_research_transfer.py` from the repository
root. Each row prints variant, passing families, tool calls and evidence bytes.
The six families share a four-record mean calculation. Each varies the field,
factor and unit. Variants cover complete, missing, review conflict, stratified,
fixed-control and revised observations. The oracle checks membership, expected
IDs, exclusions, missing IDs, values, blocks and source identity.

| Backend | Cases passed | False allows | False refusals | Calls | Evidence bytes |
| --- | ---: | ---: | ---: | ---: | ---: |
| d0b7b64 with legacy arguments | 30/36 | 6 | 0 | 36 | 0 |
| M7 | 36/36 | 0 | 0 | 36 | 0 |

For the legacy comparison, export the molrelay directory from d0b7b64 to
an isolated directory, copy the transfer test and fixture with their relative
paths and insert `args.pop("design", None)` before the return in case().
Run the same command there. The old schema rejects both design variants
if passed unchanged (24/36). Using its native arguments exposes pooling
across fixed controls in all six families. M7 blocks these while allowing
the corresponding varying-factor requests.

One local run took about 15 ms before and 19 ms after across the matrix.
Both planner and writer are scripted. Token usage is unknown. This checks
execution semantics, not live intent recognition, provider latency or domain
expertise. No live research data or physical worker was used.

Additional regression tests cover reordered and renamed observations,
unit conversion, scope denominators, faulty sibling requests, independent
and shared faults, review expiration and legacy manifests. Review findings
led to checking grouping inputs, blocking conflicting raw comparisons,
validating roster membership, scoping overview text and isolating malformed
requests. Packaged HTML was exercised with synthetic settings and a simulated
WebKit message channel for review, reopen, invalidation and recalculation.
