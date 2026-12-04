# Local swarm coordinator performance, 2026-12-04

The complete 32-persona offline workflow took a median of **7.029 s on the original engine and 5.007 s on the final candidate** (1.404×). Both produced the same 24 passes and eight deliberate failures. The earlier queue and status changes alone measured 6.206 s before and 6.352 s after, with overlapping ranges. All measurements used authored local callbacks. Live provider throughput, cost and product UX outcomes remain unmeasured.

## Paired measurements

The baseline was commit `4abc52e903b7cc84c7919dc03592e540ba2d7bd7`. The candidate overlaid `swarm_queue.py` and `scale_report.py` on that revision. Each cell is the median of three gross wall-clock samples, alternating comparison order. The host ran macOS 27.3 arm64, Python 3.14.7 and SQLite 3.53.4. Filesystem caches were warm from preparation. Each status and complete workflow started a fresh Python process.

| Finished workload | Distinct sessions | Baseline | Candidate | Baseline / candidate |
| --- | ---: | ---: | ---: | ---: |
| Durable queue creation | 128 | 0.3233 s | 0.02128 s | 15.20× |
| Durable queue creation | 384 | 2.8111 s | 0.05007 s | 56.14× |
| Full JSON status CLI | 128 | 0.6853 s | 0.3515 s | 1.95× |
| Full JSON status CLI | 384 | 4.2505 s | 0.7882 s | 5.39× |
| Prepare, execute, reread and write reports | 32 | 6.2059 s | 6.3523 s | 0.977× |

**Queue creation** started with an identical prepared plan and a nonexistent queue directory. Timings include input normalization, plan and SQLite writes, reopening and the creation event. Context IDs, initial reports and event-chain heads matched. Computing the immutable plan SHA once removed repeated hashes from the context-ID loop. Full-plan digest calls fell from 131 to 2 at 128 sessions and from 387 to 2 at 384. The reopened queue still verifies the plan.

**Status** included process startup, event and operation audits, result and checkpoint hashes, current evidence validation, JSON serialization and stdout capture. Both arms consumed the same durable input. Building those inputs took 3.27 s and 16.97 s respectively. Each persona’s short shared lock covers a fresh private Library read. Equal bytes permit reuse of the verified decoded envelope for that report. Persona binding, review deadlines, research freshness and retention, PRD and artifact checks still run per relevant session. Whole-Library decodes fell from 109 to 1 and from 352 to 1.

| Sessions | Queued / running / complete / blocked / uncertain | Operations | Currently valid / invalid / unassessed | Identical JSON stdout |
| ---: | --- | ---: | --- | ---: |
| 128 | 8 / 4 / 91 / 15 / 10 | 410 | 106 / 3 / 19 | 696,861 bytes |
| 384 | 8 / 4 / 295 / 45 / 32 | 1,326 | 349 / 3 / 32 | 2,230,533 bytes |

**Complete workflow** started from an absent output directory with eight parallel worker slots. Each arm prepared 32 profiles, ran 128 authored model and 96 tool/close callbacks, reread the result with zero additional dispatches and wrote the reports. Per-persona criteria, PNG hashes, 24 passing and eight deliberately failing sessions matched. Only the fixture’s two artificial callback delays were removed in both arms. Dispatch still checks the reviewed engine manifest.

## Freshness, concurrency and limits

- Each mixed report excluded three current outcomes for a changed PNG, retired persona and expired review. The PNG retained its previous size and modification time. A concurrent same-length Library edit with its original timestamp and claimed hash blocked the next row. A review deadline reached between rows also blocked the next row.
- Two invented gated-research profiles exercised the real research validators. Both arms returned 2, 1, 0 and 2 valid profiles across the original report, a retention change published between rows, the next read and restoration. Historical results and event heads matched.
- A separate 128-session observation-protocol check computed the same disagreement aggregation in both arms. Full CLI medians were 0.6622 s and 0.3120 s (2.12×) with identical 717,246-byte output. Four in-process reads and JSON serializations on existing Queue objects took 1.938 s and 0.594 s in total (3.26×). The reports matched through a same-length PRD edit with restored timestamps, PRD restoration with a second retired profile, and settlement of an uncertain operation. When source validation blocked all sessions, the disagreement disappeared.
- An experimental SQLite query selected one eligible claim inside the database. It processed 330 distinct sessions through provider cooldown and safe/uncertain lease expiry, with 345 retained operations audited. One-worker medians were 1.741 s and 1.653 s (1.05×). Four-worker medians were 1.101 s and 1.002 s (1.10×), with overlapping samples. The existing claim implementation was retained.
- Profiling the complete 16-session authored fixture counted 544 worker/dispatch validations and 547 engine-manifest checks. Only two of 580 whole-Library decodes came from final status reads.

## Dispatch on the integrated release candidate

With the same observations, current release behavior, factory delays and eight worker slots, switching only the dispatch Library reader improved the median for 32 sessions from 7.576 s to 5.933 s (1.277×). At 16 sessions the corresponding medians were 3.402 s and 3.308 s (1.029×). Each comparison used three alternating runs on Python 3.12.14. At 32 sessions both arms recorded 128 authored model callbacks, 96 tool and close calls, and identical session outcomes, criteria and PNG hashes. This comparison measures the additional dispatch change separately from the queue preparation and status optimizations above. It does not establish a live-provider speedup or 1,000× end-to-end performance.

Each dispatch still obtains its own Library lock and verifies the current private bytes. Identical bytes can reuse the decoded envelope within a single execution. The original persona, PRD, research, code manifest, lease, approval and budget checks run at their original boundaries. The dispatch regression exercises an expired persona after a cache hit and a same-size corrupt file with a restored mtime before a model send.

Reproduce the current comparison in a fresh directory with `python3.12 scripts/benchmark_swarm_scale.py --dispatch-only --out dist/dispatch-comparison --pipeline-sessions 32 --trials 3`. A separate directory and `--pipeline-sessions 16` exercise the smaller workload.

## Complete engines on the same workload

Both comparisons used Python 3.12.14, the same fixture bytes and delays, eight worker slots and a fresh process and output directory for every run. The timer covered preparation, execution, readback and report writing. Each pair ran three times in alternating order.

| Comparison | Before, median (range) | After, median (range) | Before / after |
| --- | ---: | ---: | ---: |
| Original engine at `4abc52e` and final candidate | 7.029 s (6.961–7.547) | 5.007 s (4.845–5.149) | 1.404× |
| Release candidate at `e8a33ab` and the same code with direct system-alias lookup | 5.639 s (5.555–5.840) | 4.501 s (4.424–4.531) | 1.253× |

Every run completed 32 distinct sessions, made 128 authored model callbacks and 96 tool and close callbacks, and added zero calls on readback. Both comparisons produced identical per-persona criteria, observations, validation counts and PNG hashes. The path change identifies `/tmp` and `/var` from their first two POSIX path components and still checks the path and its parents for symlinks each time. Nineteen path cases returned identical normalized paths or error payloads, including lookalike prefixes, broken links, ancestor links, traversal and a symlinked root.

A 1,000× reduction from 7.029 s would require the entire command to complete in 7.03 ms. The fixture itself rules this out. Each of the 128 authored model callbacks waits 3 ms, and with eight worker slots each of the two fixture providers allows at most four concurrent calls. Those waits alone take at least 128 × 3 ms ÷ 8 = 48 ms, even with zero coordinator overhead and before the 2 ms wait in each tool and close callback. Separately, 15 launches of `python3.12 -c pass` on this host took a median of 20.9 ms.

## Reproduce

Run from the repository root with Python 3.10+. The driver builds two private runtime copies and writes all samples, work counts, report digests and equivalence results to `results/measurements.json` in the new study directory. Paths, clocks and lease tokens vary between studies. Equality is checked within each pair. [Benchmark driver](../../scripts/benchmark_swarm_scale.py)

```sh
mkdir -p dist
study=$(mktemp -d "dist/swarm-scale-study.XXXXXX")
mkdir "$study/base"
git archive 4abc52e903b7cc84c7919dc03592e540ba2d7bd7 \
  skills/remorswarm/uxpersonas skills/remorswarm/uxresearch skills/remorswarm/ergoqa \
  skills/remorswarm/examples/agents/scale_fixture.py skills/remorswarm/scripts/ux_swarm.py \
  | tar -x -C "$study/base"
PYTHONDONTWRITEBYTECODE=1 python3 scripts/benchmark_swarm_scale.py \
  --baseline "$study/base/skills/remorswarm" --out "$study/results" \
  --sessions 128 384 --pipeline-sessions 32 --trials 3
(cd tests && PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  test_swarm_queue test_swarm_queue_current_sources test_scale_report)
```

The benchmark and the 38 targeted queue/report tests exited 0. Candidate SHA-256 values were `a6c7159de66e6b8d025ce6e58629ac7596ebc525788f74b073c5c95439667a53` for the queue and `5867745eeeccdeb810f74fecc0d396a01ac66c16a1af0a0c88ea4a3626775271` for the report. [Queue](../../skills/remorswarm/uxpersonas/swarm_queue.py) · [Report](../../skills/remorswarm/uxpersonas/scale_report.py) · [Freshness regressions](../../tests/test_swarm_queue_current_sources.py)

To reproduce the full-engine row, use the unmodified baseline extracted above. The comparison checks that the same work finishes before reporting the times.

```sh
PYTHONDONTWRITEBYTECODE=1 python3.12 - "$study" <<'PY'
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, "scripts")
from benchmark_swarm_scale import SKILL, copy_runtime, pipeline

study = Path(sys.argv[1]).resolve()
with tempfile.TemporaryDirectory(dir=study) as temporary:
    root = Path(temporary)
    arms = {name: root / name for name in ("before", "after")}
    copy_runtime(study / "base/skills/remorswarm", arms["before"])
    copy_runtime(SKILL, arms["after"])
    print(json.dumps(pipeline(arms, root, 32, 3), indent=2))
PY
```
