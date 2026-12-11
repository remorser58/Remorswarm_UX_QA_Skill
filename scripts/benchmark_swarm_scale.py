#!/usr/bin/env python3
"""Compare two local swarm engines on authored work. No provider, browser or network calls."""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch

HERE = Path(__file__).resolve()
SKILL = HERE.parents[1] / "skills/remorswarm"


def process(arguments):
    return subprocess.run([sys.executable, *map(str, arguments)], check=True,
                          stdout=subprocess.PIPE, env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1")).stdout


def elapsed(call, *args):
    start = time.perf_counter()
    value = call(*args)
    return value, time.perf_counter() - start


def copy_runtime(source, destination):
    for package in ("uxpersonas", "uxresearch", "ergoqa"):
        shutil.copytree(source / package, destination / package, ignore=shutil.ignore_patterns("__pycache__"))
    for relative in ("examples/agents/scale_fixture.py", "scripts/ux_swarm.py"):
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source / relative, target)


def runtimes(source, output):
    """Freeze equivalent hosts and fixture code. Overlay only the two measured engine files."""
    before, after = output / "before", output / "after"
    copy_runtime(source, before)
    fixture = before / "examples/agents/scale_fixture.py"
    lines = fixture.read_text().splitlines(keepends=True)
    waits = {"await asyncio.sleep(0.002)", "await asyncio.sleep(0.003)"}
    if Counter(line.strip() for line in lines if line.strip() in waits) != Counter(waits):
        raise ValueError("Expected the two documented artificial delays in the baseline fixture.")
    fixture.write_text("".join(line for line in lines if line.strip() not in waits))
    shutil.copytree(before, after)
    for name in ("swarm_queue.py", "scale_report.py"):
        shutil.copyfile(SKILL / "uxpersonas" / name, after / "uxpersonas" / name)
    return {"before": before, "after": after}


def dispatch_runtimes(output):
    """Compare identical release behavior with and without dispatch-time envelope reuse."""
    before, after = output / "before", output / "after"
    copy_runtime(SKILL, after)
    shutil.copytree(after, before)
    module = before / "uxpersonas/scale_run.py"
    source = module.read_text()
    binding = 'with VerifiedLibraryReader(self.plan["library_path"], envelopes=self._library_envelopes) as library:'
    reader = "from .scale_report import VerifiedLibraryReader"
    if source.count(binding) != 1 or source.count(reader) != 1:
        raise ValueError("The dispatch reader changed. Review the equivalent uncached control before benchmarking.")
    module.write_text(source.replace(reader, "from .library import Library")
                      .replace(binding, 'with Library(self.plan["library_path"]) as library:'))
    return {"before": before, "after": after}


def mixed_session(queue, claim, index, fixture):
    """Author evidence on the session's own paths and persist all transitions through the queue."""
    job = claim["job"]
    task = job["task"]
    session = queue.root / "sessions" / job["id"]
    evidence = session / "evidence" / task["id"] / "1"
    for directory in (session, session / "evidence", evidence.parent, evidence):
        directory.mkdir(mode=0o700)
    outcome = "failed" if index % 4 == 0 else "passed"
    color = (index % 256, index * 37 % 256, index * 97 % 256, 255)
    png = fixture.encode(fixture.new_image(12, 12, fill=color))
    log = fixture.canonical(dict(scenario=task["persona_id"], condition="fresh rejection then recovery", status=outcome))
    artifacts = []
    for name, kind, raw in (("recovery.png", "screenshot", png), ("steps.json", "execution_log", log)):
        path = evidence / name
        fixture.atomic(path, raw)
        artifacts.append(dict(id=kind.replace("_", "-"), kind=kind, path=str(path.relative_to(session)),
                              sha256=fixture.byte_digest(raw)))
    ids = [a["id"] for a in artifacts]
    criteria = [dict(kind="success", index=0, status=outcome, observation="Draft lost after rejection." if outcome == "failed"
                     else "Draft remained after rejection.", evidence_ids=ids),
                dict(kind="recovery", index=0, status="passed", observation="Recovered draft saved.", evidence_ids=ids)]
    judgment = dict(reason="Authored diagnostic observations of input recovery.", criteria=criteria)
    receipt = dict(schema_version="ux-persona-swarm-receipt.v1", task_id=task["id"], worker_id=claim["owner"],
                   lease_token=claim["lease_token"], build_sha256=queue.plan["build"]["sha256"],
                   persona_revision=job["binding"]["revision"], profile_sha256=job["binding"]["profile_sha256"],
                   outcome=outcome, reason=judgment["reason"], criteria=criteria, artifacts=artifacts,
                   steps=[dict(action="Observe rejection and correct the draft", observation="Recovered draft saved.", evidence_ids=ids)])

    def settle(kind, payload, value):
        request = queue.begin(claim, kind, 0, payload)["request"]
        reply = {k: request[k] for k in ("operation_id", "context_id", "request_sha256")}
        reply.update(trace_id="authored-" + request["operation_id"], result=value)
        if kind in ("model", "review"):
            reply["usage"] = dict(input_tokens=100, output_tokens=40)
        queue.finish(claim, request, reply)

    from uxpersonas import swarm
    swarm._receipt(session, dict(task=task, attempts=1), receipt)
    settle("model", dict(task=task, phase="model", observations=[]), dict(kind="tool", tool="inspect", arguments={}))
    settle("tool", dict(task=task, name="inspect"), dict(text="Inspected the retained draft before recovery.", artifacts=artifacts))
    seal = fixture.digest(judgment)
    observation = dict(id="obs-recovery", text="Recovered draft saved.", action="inspect", facts=dict(status=outcome),
                       checks=criteria, artifacts=artifacts)
    queue.checkpoint(claim, dict(phase="review", turn=2, first_judgment=judgment, first_judgment_sha256=seal,
                                 receipt_preview=receipt, observations=[observation]))
    if index % 11 == 0:
        request = queue.begin(claim, "review", 0, dict(phase="review", first_judgment=judgment))["request"]
        queue.uncertain(claim, request["operation_id"], "offline_unknown_outcome")
    elif index % 13 == 0:
        queue.block(claim, "offline_tool_stopped")
    else:
        settle("review", dict(phase="review", first_judgment=judgment), dict(kind="final", judgment=judgment))
        settle("close", dict(reason="completed"), dict(stopped=True))
        queue.complete(claim, dict(operational_completed=True, ux_outcome=outcome, receipt=receipt, mode="fixture",
                                   first_judgment=judgment, first_judgment_sha256=seal, evidence_root=str(session),
                                   review=dict(same_persona=True, independent_rater=False)))


def seed(root, count):
    import scale_fixture as fixture
    queue, *_ = fixture.prepare(root, count, 16)
    for index in range(count - 8):
        claim = queue.claim("offline-worker-" + str(index % 8))
        if index >= count - 12:
            continue  # Active leases, still unassessed.
        if index % 19 == 0:
            queue.block(claim, "offline_missing_context")
        else:
            mixed_session(queue, claim, index, fixture)
    job = queue.plan["jobs"][1]
    image = queue.root / "sessions" / job["id"] / "evidence" / job["task"]["id"] / "1/recovery.png"
    original = image.stat()
    raw = bytearray(image.read_bytes())
    raw[-1] ^= 1
    fixture.atomic(image, bytes(raw))
    os.utime(image, ns=(original.st_atime_ns, original.st_mtime_ns))
    with fixture.Library(root / "library") as library:
        library.retire("scale-fixture", "PER-SCALE-0002", "Authored retirement after the recorded run")
        state = library._state()
        state["entries"]["scale-fixture/PER-SCALE-0003"][-1]["review_after"] = time.time() - 1
        library._save(state)


def create(run, directory, counted):
    from uxpersonas import swarm_queue
    from uxpersonas.library import Library
    from uxpersonas.scale_report import current_report
    from uxresearch.canonical import digest
    plan = json.loads((run / "plan.json").read_bytes())["plan"]
    counts = Counter()
    def count_digest(value):
        if isinstance(value, dict) and value.get("schema_version") == swarm_queue.SCHEMA and "jobs" in value:
            counts["full_plan_digests"] += 1
        return digest(value)
    state = Library._state
    def count_state(library):
        counts["whole_library_decodes"] += 1
        return state(library)
    with tempfile.TemporaryDirectory(dir=directory) as temp:
        def make():
            return swarm_queue.Queue.create(Path(temp) / "queue", plan, clock=lambda: 1000.0)
        if counted:
            with patch.object(swarm_queue, "digest", count_digest):
                make()
            with patch.object(Library, "_state", count_state):
                current_report(swarm_queue.Queue(run))
            return counts
        queue, duration = elapsed(make)
        report = queue.report()
        assert queue.audit_events() == report["event_chain_head"]
        return dict(seconds=duration, digest=digest(report))


def worker():
    action, skill, root, extra = sys.argv[1:]
    sys.path[:0] = [skill, str(Path(skill) / "examples/agents")]
    result = seed(Path(root), int(extra)) if action == "_seed" else create(Path(root), Path(extra), action == "_counts")
    print(json.dumps(result))


def paired(runners, trials, sample):
    times = {key: [] for key in runners}
    expected = None
    for trial in range(trials):
        order = list(runners) if trial % 2 == 0 else list(reversed(runners))
        for key in order:
            seconds, value = sample(runners[key])
            if expected is None:
                expected = value
            assert value == expected, "Comparison arms produced different work"
            times[key].append(seconds)
    medians = {key: statistics.median(values) for key, values in times.items()}
    return dict(samples=times, medians=medians, ratio=medians["before"] / medians["after"]), expected


def measure(runners, out, count, trials):
    root = out / f"input-{count}"
    _, setup = elapsed(process, [HERE, "_seed", runners["before"], root, count])
    run = root / "run"
    def readback(skill):
        raw, seconds = elapsed(process, [skill / "scripts/ux_swarm.py", "status", "--run", run, "--format", "json"])
        return seconds, raw
    def durable(skill):
        result = json.loads(process([HERE, "_create", skill, run, out]))
        return result["seconds"], result["digest"]
    status, raw = paired(runners, trials, readback)
    creation, initial_sha = paired(runners, trials, durable)
    report = json.loads(raw)
    issues = Counter(row["current_issue"]["code"] for row in report["tasks"] if row["current_issue"])
    assert issues == {"evidence_integrity": 1, "persona_retired": 1, "persona_review_due": 1}
    assert len({row["persona_id"] for row in report["tasks"]}) == count and report["actual_model_calls"] == 0
    return dict(sessions=count, setup_seconds=setup, status=status, create=creation, historical=report["counts"],
                validation=report["evidence_validation"], issues=issues, operations=len(report["operations"]),
                stdout_bytes=len(raw), stdout_sha256=hashlib.sha256(raw).hexdigest(), initial_report_sha256=initial_sha,
                counts={k: json.loads(process([HERE, "_counts", skill, run, out])) for k, skill in runners.items()})


def pipeline(runners, out, count, trials):
    def sample(skill):
        with tempfile.TemporaryDirectory(dir=out) as directory:
            target = Path(directory) / "run"
            raw, seconds = elapsed(process, [skill / "examples/agents/scale_fixture.py", "--out", target,
                                             "--stages", count, "--parallel", 8])
            stage = json.loads(raw)
            report = json.loads((target / f"stage-{count}/report.json").read_bytes())
            sessions = [[row["persona_id"], row["status"], row["current_ux_outcome"], row["result"]["operational_completed"],
                         [[c["kind"], c["index"], c["status"], c["observation"]] for c in row["result"]["receipt"]["criteria"]],
                         [a["sha256"] for a in row["result"]["receipt"]["artifacts"] if a["kind"] == "screenshot"]]
                        for row in report["tasks"]]
            signature = hashlib.sha256(json.dumps(sorted(sessions), sort_keys=True).encode()).hexdigest()
            facts = {k: stage[k] for k in ("counts", "outcomes", "unique_contexts", "actual_model_calls", "actual_browser_calls",
                                           "authored_model_calls", "tool_and_close_calls", "readback_added_calls", "original_library_unchanged")}
            return seconds, dict(facts, session_criteria_and_png_sha256=signature, validation=report["evidence_validation"])
    timing, output = paired(runners, trials, sample)
    return dict(timing, **output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    comparison = parser.add_mutually_exclusive_group(required=True)
    comparison.add_argument("--baseline", type=Path, help="Extracted, unmodified baseline remorswarm skill folder")
    comparison.add_argument("--dispatch-only", action="store_true", help="Measure dispatch reuse on the complete current workflow")
    parser.add_argument("--out", type=Path, required=True, help="New study directory")
    parser.add_argument("--sessions", type=int, nargs="+", default=[128, 384])
    parser.add_argument("--pipeline-sessions", type=int, default=32)
    parser.add_argument("--trials", type=int, default=3)
    args = parser.parse_args()
    if not all(16 <= n <= 1000 for n in args.sessions) or not 1 <= args.pipeline_sessions <= 1000 or args.trials < 1:
        parser.error("Use 16–1000 mixed sessions, 1–1000 pipeline sessions and at least one trial.")
    out = args.out.resolve()
    out.mkdir(mode=0o700, parents=True)
    if args.dispatch_only:
        result = {"pipeline": pipeline(dispatch_runtimes(out), out, args.pipeline_sessions, args.trials), "python": sys.version}
    else:
        runners = runtimes(args.baseline.resolve(), out)
        result = dict(mixed=[measure(runners, out, n, args.trials) for n in args.sessions],
                      pipeline=pipeline(runners, out, args.pipeline_sessions, args.trials), python=sys.version)
    with (out / "measurements.json").open("x") as handle:
        json.dump(result, handle, indent=2)
    print(json.dumps(result))


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] in {"_seed", "_create", "_counts"}:
        worker()
    else:
        main()
