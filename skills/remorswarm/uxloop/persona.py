"""Validate frozen persona receipts alongside the loop's independently exercised UI."""
from __future__ import annotations

import re
import time

from uxresearch.canonical import digest
from .io import GateStop, timestamp


ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}")
HASH = re.compile(r"[0-9a-f]{64}")
IDENTITIES = ("product_id", "persona_id", "source_persona_id", "scenario_id", "task_id",
              "baseline_run_id", "baseline_observation_id", "build_id")
HASHES = ("state_sha256", "build_sha256", "code_revision", "profile_sha256", "prd_sha256",
          "journey_sha256", "receipt_sha256", "task_ids_sha256", "scenario_sha256", "baseline_observation_sha256")


def matches(pattern, value):
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def run_id(journey):
    return "persona-" + digest([journey["state_sha256"], journey["task_id"]])


def criterion_proof(row):
    return {"status": row["status"], "observation_sha256": digest(row["observation"]),
            "evidence": [{k: a[k] for k in ("id", "kind", "sha256")} for a in row["evidence"]]}


def _ids(value, *, empty=False):
    return (isinstance(value, list) and (bool(value) or empty) and all(matches(ID, x) for x in value)
            and len(value) == len(set(value)))


def _artifacts(value, observed=True):
    if not observed:
        return value == []
    return (isinstance(value, list) and 0 < len(value) <= 64
            and all(isinstance(a, dict) and set(a) == {"id", "sha256", "kind"}
                    and matches(ID, a["id"]) and matches(HASH, a["sha256"])
                    and a["kind"] in ("execution_log", "screenshot") for a in value)
            and len(value) == len({a["id"] for a in value}))


def run_errors(bundle_run: dict) -> list[str]:
    j = bundle_run.get("persona_journey")
    if (not isinstance(j, dict) or set(j) != set(IDENTITIES + HASHES) | {
            "persona_revision", "attempt", "review_after", "claimed_at_epoch", "status", "requirement_ids", "criteria"}
            or not all(matches(ID, j[k]) for k in IDENTITIES)
            or not all(matches(HASH, j[k]) for k in HASHES)
            or any(type(j[k]) is not int or j[k] < 1 for k in ("persona_revision", "attempt"))
            or type(j["review_after"]) not in (int, float) or j["review_after"] <= 0
            or type(j["claimed_at_epoch"]) not in (int, float) or not 0 < j["claimed_at_epoch"] < j["review_after"]
            or j["status"] not in ("failed", "passed") or not _ids(j["requirement_ids"])
            or j["scenario_id"] != bundle_run.get("scenario_id") or bundle_run.get("id") != run_id(j)
            or bundle_run.get("status") != "completed" or not isinstance(j["criteria"], list)
            or not 1 <= len(j["criteria"]) <= 128):
        return ["Invalid persona journey identity or scoped run binding"]
    seen = set()
    statuses = set()
    for item in j["criteria"]:
        if (not isinstance(item, dict) or set(item) != {"kind", "index", "description", "observation",
                                                        "status", "evidence", "requirement_ids"}
                or item["kind"] not in ("recovery", "success")
                or type(item["index"]) is not int or not 0 <= item["index"] < 64
                or (item["kind"], item["index"]) in seen
                or item["status"] not in ("passed", "failed", "not_run", "not_applicable")
                or (item["status"] == "not_applicable" and item["kind"] != "recovery")
                or not all(isinstance(item[k], str) and item[k].strip() for k in ("description", "observation"))
                or not _artifacts(item["evidence"], item["status"] in ("passed", "failed"))
                or not _ids(item["requirement_ids"], empty=True)
                or not set(item["requirement_ids"]) <= set(j["requirement_ids"])):
            return ["Invalid persona criterion or its original evidence references"]
        seen.add((item["kind"], item["index"]))
        statuses.add(item["status"])
    if ((j["status"] == "failed") != ("failed" in statuses)
            or (j["status"] == "passed" and ("passed" not in statuses or "not_run" in statuses))):
        return ["Persona task status contradicts its observed criteria"]
    return []


def _stop(reason):
    raise GateStop("unknown", reason)


def _priority_review(finding):
    review = finding.get("second_pass") or {}
    if (review.get("finding_id") != finding["id"] or review.get("task_completed") is not True
            or review.get("inconclusive") is not False or review.get("severity") not in ("agree", "disagree")
            or (review["severity"] == "disagree" and not review.get("resolution"))):
        _stop("Priority persona finding lacks an identity-matched resolved review")


def _baseline_capture(evidence, j, ui, observation):
    receipt = observation.get("receipt")
    if not isinstance(receipt, dict):
        _stop("Persona finding lacks its original UI capture in the baseline")
    for check in evidence.packet["visual_checks"]:
        if check["run_id"] != ui["id"]:
            continue
        artifact = evidence.artifacts.get(check["actual_artifact_id"], {})
        if (artifact.get("kind") == "screenshot" and receipt.get("sha256") == artifact["sha256"]
                and receipt.get("artifact_path") == artifact["path"] and receipt.get("build_id") == j["build_id"]
                and receipt.get("surface_url") == evidence.records["runs"][ui["id"]].get("surface_ref")
                and isinstance(receipt.get("captured_at"), str) and timestamp(receipt["captured_at"]) == timestamp(artifact["created_at"])):
            evidence.capture_time(artifact["id"], ui)
            evidence.artifact(artifact["id"])
            return
    _stop("Persona finding lacks its original UI capture in the baseline")


def check_baseline(evidence, round_: dict, revision: str) -> None:
    linked = set(round_.get("persona_run_ids", []))
    runs, observations = evidence.records["runs"], evidence.records["observations"]
    build_bindings = {}
    for rid in linked:
        run = runs.get(rid, {})
        errors = run_errors(run)
        if errors:
            _stop(errors[0])
        j = run["persona_journey"]
        if j["review_after"] <= time.time():
            _stop("The attached persona is past its Library review deadline")
        ui = evidence.runs.get(j["baseline_run_id"], {})
        observation = observations.get(j["baseline_observation_id"], {})
        scenario = evidence.records["scenarios"].get(j["scenario_id"], {})
        legacy = runs.get(j["baseline_run_id"], {})
        build = (j["product_id"], j["build_id"], j["build_sha256"], j["prd_sha256"])
        if build_bindings.setdefault(j["baseline_run_id"], build) != build:
            _stop("Conflicting persona builds or PRDs bound to the same UI baseline")
        if (j["code_revision"] != revision or ui.get("code_revision") != revision
                or ui.get("id") not in round_["baseline_run_ids"] or ui.get("phase") != "baseline"
                or ui.get("epistemic_status") != "observed" or ui.get("scenario_id") != j["scenario_id"]
                or digest(scenario) != j["scenario_sha256"] or digest(observation) != j["baseline_observation_sha256"]
                or ui.get("outcome") not in ("passed", "failed")
                or (j["status"] == "failed" and ui["outcome"] != "failed")
                or any(k in legacy and legacy[k] != j[k] for k in ("product_id", "build_id", "build_sha256", "code_revision"))
                or scenario.get("persona_id") != j["source_persona_id"]
                or observation.get("run_id") != ui["id"] or observation.get("epistemic_status") != "observed"):
            _stop("Persona journey lacks its matching observed UI baseline, persona, scenario or scoped revision")
        full_identity = {"product_id", "build_id", "build_sha256", "code_revision", "started_at", "ended_at"}
        if "scale_reproduction_sha256" in observation:
            if (not matches(HASH, observation["scale_reproduction_sha256"]) or not full_identity <= legacy.keys()
                    or not isinstance(observation.get("receipt"), dict)
                    or observation["receipt"].get("device") != ui["environment"]["device"]):
                _stop("Scale reproduction needs its bound product, device, build and independent UI interval")
        if full_identity <= legacy.keys() and "receipt" in observation:
            if any(timestamp(legacy[k]) != timestamp(ui[k]) for k in ("started_at", "ended_at")):
                _stop("The declared product UI interval differs from the original baseline")
            _baseline_capture(evidence, j, ui, observation)
    fixes = {f["id"]: f for f in evidence.packet["fixes"]}
    for fix_id in round_["fix_ids"]:
        for fid in fixes[fix_id]["finding_ids"]:
            finding = evidence.records["findings"][fid]
            rid, separator, key = fid.partition(".finding.")
            if separator and "persona_journey" in runs.get(rid, {}) and f"{rid}.obs.{key}" not in finding["observation_ids"]:
                _stop("Persona finding lost its original failed criterion observation")
            for oid in finding["observation_ids"]:
                obs = observations[oid]
                run = runs[obs["run_id"]]
                if "persona_journey" not in run and "persona_criterion" not in obs:
                    continue
                if run["id"] not in linked:
                    _stop("Persona finding requires its declared round persona run")
                j = run["persona_journey"]
                ref = obs.get("persona_criterion")
                criteria = [c for c in j["criteria"] if ref == {"kind": c["kind"], "index": c["index"]}]
                if (j["status"] != "failed" or j["scenario_id"] != finding["scenario_id"]
                        or j["baseline_observation_id"] not in finding["observation_ids"] or len(criteria) != 1
                        or criteria[0]["status"] != "failed" or criteria[0]["observation"] != obs.get("result")
                        or criteria[0]["requirement_ids"] != finding.get("requirement_ids")
                        or not criteria[0]["requirement_ids"]):
                    _stop("Finding does not cite its exact failed persona criterion, PRD requirements and UI observation")
                if finding["severity"] in ("P0", "P1"):
                    _priority_review(finding)
                    _baseline_capture(evidence, j, evidence.runs[j["baseline_run_id"]], observations[j["baseline_observation_id"]])


def _fields(row, *keys):
    return isinstance(row, dict) and set(row) == set(keys)


def same_untriggered_recovery(criterion):
    return criterion.get("kind") == "recovery" and all(
        isinstance(criterion.get(side), dict) and criterion[side].get("status") == "not_applicable"
        and criterion[side].get("evidence") == [] for side in ("baseline", "candidate"))


def _paired_tasks(payload):
    tasks = payload.get("tasks")
    if not isinstance(tasks, list) or not 1 <= len(tasks) <= 128:
        _stop("Missing paired persona task evidence")
    pairs = {}
    regressions = []
    for task in tasks:
        if (not _fields(task, "task_id", "persona_id", "persona_revision", "prd_sha256", "profile_sha256", "journey_sha256",
                        "baseline", "candidate", "criteria") or not matches(ID, task.get("task_id")) or task["task_id"] in pairs
                or not matches(ID, task.get("persona_id")) or type(task.get("persona_revision")) is not int
                or task["persona_revision"] < 1 or not all(matches(HASH, task.get(k)) for k in
                    ("prd_sha256", "profile_sha256", "journey_sha256"))):
            _stop("Invalid or duplicate persona comparison task")
        for side in ("baseline", "candidate"):
            row = task.get(side)
            if (not _fields(row, "attempt", "status", "receipt_sha256", "claimed_at_epoch")
                    or type(row["attempt"]) is not int or not 1 <= row["attempt"] <= 3
                    or type(row["claimed_at_epoch"]) not in (int, float) or row["claimed_at_epoch"] <= 0
                    or row.get("status") not in ("failed", "passed") or not matches(HASH, row.get("receipt_sha256"))):
                _stop("Missing persona comparison attempt or receipt identity")
        criteria = task.get("criteria")
        if not isinstance(criteria, list) or not 1 <= len(criteria) <= 128:
            _stop("Missing paired persona criteria")
        seen = set()
        statuses = {side: set() for side in ("baseline", "candidate")}
        for c in criteria:
            if (not _fields(c, "kind", "index", "description_sha256", "baseline", "candidate")
                    or c.get("kind") not in ("success", "recovery") or type(c.get("index")) is not int
                    or not 0 <= c["index"] < 64 or (c["kind"], c["index"]) in seen
                    or not matches(HASH, c.get("description_sha256"))):
                _stop("Missing or duplicate compared criterion identity")
            seen.add((c["kind"], c["index"]))
            conditional = same_untriggered_recovery(c)
            for side in statuses:
                part = c.get(side)
                if (not _fields(part, "status", "evidence", "observation_sha256")
                        or (not conditional and part.get("status") not in ("failed", "passed"))
                        or not _artifacts(part.get("evidence"), not conditional) or not matches(HASH, part.get("observation_sha256"))):
                    _stop("Missing compared persona criterion evidence")
                statuses[side].add(part["status"])
            if c["baseline"]["status"] == "passed" and c["candidate"]["status"] == "failed":
                regressions.append(f"Persona task {task['task_id']} {c['kind']}.{c['index']} regressed")
        if any((task[k]["status"] == "failed") != ("failed" in statuses[k]) or
               (task[k]["status"] == "passed" and "passed" not in statuses[k]) for k in statuses):
            _stop("Compared persona task status contradicts its criteria")
        pairs[task["task_id"]] = task
    return pairs, regressions


def comparison_executions(payload):
    """Identify consumed attempts even when the host attached them to the wrong replay."""
    candidate = payload.get("candidate")
    if (payload.get("kind") != "persona_comparison" or payload.get("schema_version") != "ux-persona-loop-comparison.v1"
            or payload.get("comparison_complete") is not True or not matches(ID, payload.get("replay_id"))
            or not isinstance(candidate, dict) or not matches(HASH, candidate.get("state_sha256"))):
        _stop("Missing earlier replay candidate identity")
    pairs, _ = _paired_tasks(payload)
    return candidate["state_sha256"], {tid: task["candidate"]["receipt_sha256"] for tid, task in pairs.items()}


def _prior_executions(evidence, replay, applied):
    rounds = {r["id"]: r for r in evidence.packet["rounds"]}
    current = rounds[replay["round_id"]]
    earlier = [r for r in evidence.packet["replays"] if rounds[r["round_id"]]["number"] < current["number"]]
    states, receipts = set(), set()
    for old in earlier:
        for aid in old.get("persona_comparison_artifact_ids", []):
            state_sha, task_receipts = comparison_executions(evidence.payload(aid))
            states.add(state_sha)
            receipts.update(task_receipts.values())
    after = None
    if evidence.packet["mode"] == "live":
        runs = [*current["baseline_run_ids"], *(rid for old in earlier for rid in old["run_ids"])]
        moments = [evidence.runs[r]["ended_at"] for r in runs] + [fix["at"] for fix in applied]
        after = max(timestamp(at).timestamp() for at in moments)
    return states, receipts, after


def applied_journeys(state, evidence):
    fixes = {f["id"]: f for f in evidence.packet["fixes"]}
    expected = {}
    for applied in state["applied_fixes"]:
        for fid in fixes[applied["fix_id"]]["finding_ids"]:
            for oid in evidence.records["findings"][fid]["observation_ids"]:
                rid = evidence.records["observations"][oid]["run_id"]
                j = evidence.records["runs"][rid].get("persona_journey")
                if j:
                    expected.setdefault(j["state_sha256"], {})[j["task_id"]] = j
    return expected


def check_replay(state, evidence, replay: dict, revision: str) -> None:
    expected = applied_journeys(state, evidence)
    ids = replay.get("persona_comparison_artifact_ids", [])
    if len(ids) != len(expected):
        _stop("Replay needs one persona comparison per applied baseline source")
    if not ids:
        return
    prior_states, prior_receipts, last_activity = _prior_executions(evidence, replay, state["applied_fixes"])
    failures = []
    candidate_builds = {}
    for aid in ids:
        artifact = evidence.artifacts.get(aid, {})
        if artifact.get("kind") != "persona_comparison":
            _stop("Wrong persona comparison artifact kind")
        p = evidence.payload(aid)
        if (not _fields(p, "kind", "schema_version", "product_id", "baseline", "candidate", "comparison_complete", "replay_id", "tasks")
                or p.get("kind") != "persona_comparison" or p.get("schema_version") != "ux-persona-loop-comparison.v1"
                or p.get("replay_id") != replay["id"] or p.get("comparison_complete") is not True
                or not matches(ID, p.get("product_id"))):
            _stop("Unpaired, incomplete or stale persona comparison")
        for side in ("baseline", "candidate"):
            src = p.get(side)
            if (not _fields(src, "build_id", "state_sha256", "build_sha256", "code_revision")
                    or not matches(ID, src.get("build_id")) or not all(matches(HASH, src.get(k))
                    for k in ("state_sha256", "build_sha256", "code_revision"))):
                _stop("Missing persona source build or scoped revision identity")
        before, after = p["baseline"], p["candidate"]
        journeys = expected.pop(before["state_sha256"], None)
        if (not journeys or after["code_revision"] != revision or any(before[k] == after[k] for k in
                ("build_sha256", "code_revision", "state_sha256"))):
            _stop("Persona comparison does not match the applied source and changed build")
        pairs, regressions = _paired_tasks(p)
        if after["state_sha256"] in prior_states or any(t["candidate"]["receipt_sha256"] in prior_receipts for t in pairs.values()):
            _stop("A previous replay already used this candidate persona execution; execute fresh attempts on the scoped build")
        if last_activity is not None:
            observed_by = timestamp(artifact["created_at"]).timestamp()
            if any(not last_activity <= t["candidate"]["claimed_at_epoch"] <= observed_by for t in pairs.values()):
                _stop("Candidate persona attempt must be claimed after the local fix and round baseline, before comparison")
        failures.extend(regressions)
        for task_id, j in journeys.items():
            task = pairs.get(task_id, {})
            if (j["product_id"] != p["product_id"] or digest(sorted(pairs)) != j["task_ids_sha256"]
                    or any(j[k] != before[k] for k in ("build_id", "build_sha256", "code_revision"))
                    or any(j[k] != task.get(k) for k in ("persona_id", "persona_revision", "prd_sha256", "profile_sha256", "journey_sha256"))
                    or task.get("baseline") != {k: j[k] for k in ("status", "attempt", "receipt_sha256", "claimed_at_epoch")}
                    or task["candidate"]["receipt_sha256"] == j["receipt_sha256"]):
                _stop("Missing failed-to-passed journey on its original task, persona, attempt and PRD")
            criteria = {(c["kind"], c["index"]): c for c in task["criteria"]}
            if len(criteria) != len(j["criteria"]):
                _stop("Changed or missing persona criteria")
            for c in j["criteria"]:
                pair = criteria.get((c["kind"], c["index"]), {})
                if pair.get("description_sha256") != digest(c["description"]) or pair.get("baseline") != criterion_proof(c):
                    _stop("Replay does not match the original observed criterion evidence")
                if pair["candidate"]["status"] == "failed":
                    failures.append(f"Persona task {task_id} {c['kind']}.{c['index']} failed on replay")
            ui = [evidence.runs[r] for r in replay["run_ids"] if evidence.runs[r]["scenario_id"] == j["scenario_id"]]
            if (len(ui) != 1 or ui[0]["outcome"] not in ("failed", "passed") or ui[0]["code_revision"] != revision
                    or ui[0]["phase"] != "replay" or ui[0]["epistemic_status"] != "observed"
                    or timestamp(artifact["created_at"]) < timestamp(ui[0]["ended_at"])):
                _stop("Persona comparison requires the identified, completed same-scenario UI replay")
            ui_id = ui[0]["id"]
            build = (after["build_id"], after["build_sha256"])
            legacy = evidence.records["runs"][ui_id]
            if (candidate_builds.setdefault(ui_id, build) != build
                    or any(k in legacy and legacy[k] != after[k] for k in ("build_id", "build_sha256", "code_revision"))):
                _stop("Candidate build differs from the identified UI replay")
    for reason in sorted(set(failures)):
        evidence.outcome("failed", reason)
