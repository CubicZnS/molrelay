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
