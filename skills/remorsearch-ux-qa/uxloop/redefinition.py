"""Bind a proposed task change to this round's observed problem and replay oracle."""
from __future__ import annotations

import re
from pathlib import Path

from .contracts import index
from .evidence import Evidence
from .io import GateStop, load_json, timestamp
from .product_context import _overlapping, load_context

CATALOG = Path(__file__).resolve().parents[1] / "references/loop/design-principles.json"


def _need(condition, reason):
    if not condition:
        raise GateStop("blocked", "UX redefinition: " + reason)


def _text(value, name):
    _need(isinstance(value, str) and value.strip(), f"missing {name}")
    return value


def _rows(value, name):
    _need(isinstance(value, list) and value and all(isinstance(row, dict) for row in value),
          f"{name} needs nonempty records")
    return value


def _strings(value, name, *, allow_empty=False):
    _need(isinstance(value, list) and (value or allow_empty) and all(isinstance(s, str) and s.strip() for s in value)
          and len(set(value)) == len(value), f"{name} needs distinct nonempty strings")
    return value


def _prd(context, source_id):
    source = next((s for s in context["sources"] if s["id"] == source_id), {})
    _need(source.get("kind") == "project_doc" and isinstance(source.get("sha256"), str)
          and re.fullmatch(r"[0-9a-f]{64}", source["sha256"]),
          "prd_source_id must name a reviewed project document with its PRD byte SHA-256")
    requirements = {}
    for row in _rows(source.get("requirements"), "PRD requirements"):
        rid = _text(row.get("id"), "requirement id")
        _need(rid not in requirements, f"duplicate PRD requirement {rid}")
        requirements[rid] = _text(row.get("text"), "PRD requirement text")
    return {k: source[k] for k in ("id", "ref", "version", "sha256")}, requirements


def _step(evidence, run, step_id):
    result = next((s for s in run["steps"] if s["step_id"] == step_id), None)
    _need(result and result["artifact_ids"], f"{run['id']} needs a transcript for {step_id}")
    for artifact_id in result["artifact_ids"]:
        payload = evidence.payload(artifact_id)
        evidence.identity(payload, run, "steps")
        evidence.capture_time(artifact_id, run)
        _need(payload.get("results") == run["steps"], f"{run['id']} step transcript disagrees")
    return result


def _observations(evidence, round_, finding, baseline, prd, requirement_ids):
    records = evidence.records
    _need(finding.get("verification_status") == "verified" and finding.get("epistemic_status") == "observed",
          f"{finding['id']} needs a verified observed baseline finding")
    observed, steps, criteria = [], set(), []
    for obs_id in finding["observation_ids"]:
        obs = records["observations"][obs_id]
        run = records["runs"][obs["run_id"]]
        _need(obs.get("epistemic_status") == "observed" and run["status"] == "completed"
              and run["scenario_id"] == finding["scenario_id"], f"{obs_id} is not a same-scenario observation")
        result = _text(obs.get("result"), f"{obs_id} observed result")
        observation = {"id": obs_id, "run_id": run["id"], "result": result}
        observed.append(observation)
        if run["id"] == baseline["id"]:
            if "step_id" in obs:
                steps.add(_text(obs["step_id"], f"{obs_id} step_id"))
            else:
                matches = [s["step_id"] for s in baseline["steps"] if s["actual"] == result]
                _need(len(matches) <= 1, f"{obs_id} needs a step_id to distinguish repeated results")
                steps.update(matches)
            continue
        journey = run.get("persona_journey")
        _need(run["id"] in round_.get("persona_run_ids", []) and isinstance(journey, dict)
              and journey.get("prd_sha256") == prd["sha256"],
              f"{obs_id} needs this round's persona evidence for the same PRD")
        key = obs.get("persona_criterion")
        _need(isinstance(key, dict) and type(key.get("index")) is int, f"{obs_id} needs its persona criterion")
        criterion = next((c for c in journey.get("criteria", []) if c["kind"] == key.get("kind")
                          and c["index"] == key["index"]), {})
        _need(criterion.get("status") == "failed" and criterion.get("observation") == result,
              f"{obs_id} must reproduce the failed persona criterion")
        needs = _strings(finding.get("requirement_ids"), "persona finding requirement_ids")
        _need(set(needs) == set(criterion["requirement_ids"]) and set(needs) <= set(requirement_ids),
              f"{obs_id} persona requirement coverage differs from the PRD selection")
        description = _text(criterion.get("description"), f"{obs_id} persona criterion description")
        observation["persona_criterion"] = {**key, "description": description, "requirement_ids": needs}
        criteria.append(description)
    _need(any(o["run_id"] == baseline["id"] for o in observed),
          f"{finding['id']} needs an actual UI observation from the round baseline")
    return observed, steps, criteria


def _acceptance(evidence, item, baseline, anchored_steps, criteria):
    scenario = evidence.scenarios[baseline["scenario_id"]]
    steps = index(scenario["steps"])
    checks = []
    for check in _rows(item.get("acceptance"), "acceptance"):
        step_id = _text(check.get("step_id"), "acceptance step_id")
        step = steps.get(step_id)
        _need(step and check.get("expected") == step["expected"],
              f"{step_id} must use the saved scenario's expected outcome")
        matching_criterion = (step["expected"] in criteria and
                              sum(s["expected"] == step["expected"] for s in steps.values()) == 1)
        _need(step_id in anchored_steps or matching_criterion,
              f"{step_id} has no observed finding or unambiguous failed persona criterion at that step")
        expected_actual = _text(check.get("expected_actual"), f"{step_id} expected observable replay value")
        baseline_step = _step(evidence, baseline, step_id)
        _need(baseline_step["outcome"] in {"passed", "failed"} and baseline_step["actual"] != expected_actual,
              f"{step_id} needs an observed, different baseline result")
        checks.append({"step_id": step_id, "action": step["action"], "expected": step["expected"],
                       "baseline_actual": baseline_step["actual"], "expected_actual": expected_actual})
        if "supersedes" in check:
            links = _rows(check["supersedes"], "supersedes")
            for link in links:
                keys = {"round_id", "fix_id", "finding_id", "failed_replay_id"}
                _need(set(link) == keys and all(isinstance(v, str) and v.strip() for v in link.values()),
                      "supersedes needs exact predecessor and failed replay IDs")
            checks[-1]["supersedes"] = links
    selected = _strings([c["step_id"] for c in checks], "acceptance step IDs")
    _need(anchored_steps <= set(selected) and set(criteria) <= {c["expected"] for c in checks},
          "acceptance omits an observed step or failed persona criterion")
    return checks


def _visual(evidence, item, baseline, fix, visuals, checked_runs):
    choice = item.get("visual_baseline")
    _need(isinstance(choice, dict), "missing visual_baseline")
    check = visuals.get(_text(choice.get("check_id"), "visual_baseline.check_id"))
    _need(check and check["run_id"] == baseline["id"] and check["figma_id"] == fix["figma_id"],
          "visual baseline must compare the affected baseline run to the fix's approved reference")
    reference_id = check["reference_artifact_id"]
    _need(reference_id in evidence.artifacts and choice.get("reference_sha256") == evidence.artifacts[reference_id]["sha256"],
          "approved visual reference SHA-256 mismatch")
    if baseline["id"] not in checked_runs:
        evidence.visual(baseline, must_pass=False)
        checked_runs.add(baseline["id"])
    report = evidence.payload(check["comparison_artifact_id"])
    preserve = _strings(choice.get("preserve_aspects"), "preserve_aspects")
    constraints = [{k: row[k] for k in ("region", "aspect", "expected")} for row in report["inspection"]["observations"]
                   if row["aspect"] in preserve and row["status"] == "passed"]
    _need(all(check["checks"].get(aspect) == "passed" for aspect in preserve)
          and {row["aspect"] for row in constraints} == set(preserve),
          "preserved aspects need passing regional observations for the approved baseline")
    identity = {k: check[k] for k in ("figma_id", "node_ids", "file_key", "branch_key", "baseline_version",
                                       "readback_version", "actual_artifact_id", "reference_artifact_id")}
    return {**identity, "check_id": check["id"], "reference_sha256": choice["reference_sha256"],
            "actual_sha256": evidence.artifacts[check["actual_artifact_id"]]["sha256"], "constraints": constraints}


def _claims(evidence, finding, item):
    scenario = evidence.records["scenarios"][finding["scenario_id"]]
    ids = dict.fromkeys([*finding.get("claim_ids", []), *scenario.get("motivation_claim_ids", [])])
    for cid in _strings(item.get("claim_ids", []), "additional claim_ids", allow_empty=True):
        claim = evidence.records["claims"].get(cid)
        _need(claim and (cid in ids or set(claim["evidence_ids"]) & set(evidence.packet["goal"]["evidence_ids"])),
              f"{cid} must be linked to this finding, scenario or goal evidence")
        ids[cid] = None
    claims = []
    for cid in ids:
        claim = evidence.records["claims"][cid]
        for key in ("evidence_ids", "research_support_evidence_ids", "research_context_evidence_ids",
                    "context_evidence_ids", "counter_evidence_ids"):
            for eid in claim.get(key, []):
                source = evidence.records["sources"][evidence.records["evidence"][eid]["source_id"]]
                _need(source["retention_status"] not in {"withdrawn", "deleted", "redacted"},
                      f"{cid} cites unavailable research evidence {eid}")
        claims.append({"id": cid, "statement": _text(claim.get("statement"), f"{cid} statement"),
                       "epistemic_status": claim["epistemic_status"],
                       "verification_status": claim.get("verification_status", "unverified")})
    return claims


def check_round(evidence: Evidence, round_: dict, *, required=False) -> list[dict]:
    """Check the entire proposed write set before the first write. Return report-ready items."""
    binding = round_.get("redefinition_artifact_id")
    if not round_["fix_ids"] or (binding is None and not required):
        return []
    _need(isinstance(binding, str) and evidence.artifacts.get(binding, {}).get("kind") == "ux_redefinition",
          f"{round_['id']} requires a ux_redefinition artifact before fixing")
    payload = evidence.payload(binding)
    goal = evidence.packet["goal"]
    _need(payload.get("kind") == "ux_redefinition" and payload.get("goal_id") == goal["id"]
          and payload.get("round_id") == round_["id"], "wrong goal, round or artifact kind")
    context = load_context(evidence)
    evidence.research()
    prd, requirements = _prd(context, payload.get("prd_source_id"))
    authored_at = timestamp(evidence.artifacts[binding]["created_at"])
    _need(authored_at >= timestamp(evidence.artifacts[goal["product_context_artifact_id"]]["created_at"])
          and all(authored_at >= timestamp(evidence.runs[rid]["ended_at"]) for rid in round_["baseline_run_ids"]),
          "redefinition predates its context or baseline runs")
    fixes = index(evidence.packet["fixes"])
    remaining = {(fid, finding) for fid in round_["fix_ids"] for finding in fixes[fid]["finding_ids"]}
    catalog = load_json(CATALOG)["principles"]
    visuals = index(evidence.packet["visual_checks"])
    checked_runs = set()
    results = []
    for item in _rows(payload.get("items"), "items"):
        key = (_text(item.get("fix_id"), "fix_id"), _text(item.get("finding_id"), "finding_id"))
        _need(key in remaining, f"duplicate or unrelated fix/finding {key}")
        remaining.remove(key)
        fix, finding = fixes[key[0]], evidence.records["findings"][key[1]]
        matching = [evidence.runs[rid] for rid in round_["baseline_run_ids"]
                    if evidence.runs[rid]["scenario_id"] == finding["scenario_id"]]
        _need(len(matching) == 1 and matching[0]["phase"] == "baseline" and matching[0]["outcome"] in {"passed", "failed"},
              f"{key} needs its observed baseline run")
        baseline = matching[0]
        reqs = _strings(item.get("requirement_ids"), "requirement_ids")
        _need(set(reqs) <= requirements.keys(), f"{key} cites an unknown PRD requirement")
        observations, steps, criteria = _observations(evidence, round_, finding, baseline, prd, reqs)
        aspects = _visual(evidence, item, baseline, fix, visuals, checked_runs)
        visual = visuals[aspects["check_id"]]
        _need(authored_at >= timestamp(evidence.artifacts[visual["comparison_artifact_id"]]["created_at"]),
              "redefinition predates its baseline visual inspection")
        paths = _strings(item.get("allowed_code_paths"), "allowed_code_paths")
        _need(set(paths) == set(fix["changed_paths"]) and set(paths) <= set(goal["code_paths"]),
              f"{key} code paths must match the scoped fix")
        principles = []
        for entry in _rows(item.get("principles"), "applied design principles"):
            pid = _text(entry.get("id"), "principle ID")
            _need(pid in catalog, f"unknown design principle {pid}")
            principles.append({"id": pid, "title": catalog[pid]["title"],
                               "application": _text(entry.get("application"), f"application of {pid}")})
        behavior = {k: _text(item.get(k), k) for k in ("current_behavior", "target_behavior", "flow", "layer", "research_basis")}
        _need(behavior["current_behavior"].strip() != behavior["target_behavior"].strip(), "task behavior must change")
        constraints = _overlapping(evidence.records, context, "constraints", fix, goal)
        results.append({**behavior, "goal_id": goal["id"], "round_id": round_["id"], "artifact_id": binding,
                        "artifact_sha256": evidence.artifacts[binding]["sha256"], "fix_id": key[0], "finding_id": key[1],
                        "scenario_id": finding["scenario_id"], "baseline_run_id": baseline["id"], "observations": observations,
                        "prd": prd, "requirements": [{"id": rid, "text": requirements[rid]} for rid in reqs],
                        "research_claims": _claims(evidence, finding, item), "principles": principles, "allowed_code_paths": paths,
                        "product_constraints": [{k: c[k] for k in ("id", "reason", "source_id")} for c in constraints],
                        "visual_baseline": aspects, "acceptance": _acceptance(evidence, item, baseline, steps, criteria)})
    _need(not remaining, f"missing redefinition for {sorted(remaining)}")
    return results


def _confirm_failed_target(state, evidence, previous, old_check, replacement, failed_replay_id, defer_replay):
    rounds = index(evidence.packet["rounds"])
    replay = next((r for r in evidence.packet["replays"] if r["id"] == failed_replay_id), None)
    _need(replay, "supersedes cites an unknown failed replay")
    number = rounds[replay["round_id"]]["number"]
    _need(rounds[previous["round_id"]]["number"] <= number < rounds[replacement["round_id"]]["number"],
          "supersedes must cite a replay after the predecessor was proposed and before its replacement")
    runs = [evidence.runs[rid] for rid in replay["run_ids"] if evidence.runs[rid]["scenario_id"] == previous["scenario_id"]]
    _need(len(runs) == 1 and runs[0]["phase"] == "replay", "failed replay must exercise the same saved scenario")
    run = runs[0]
    _need(timestamp(evidence.artifacts[previous["artifact_id"]]["created_at"]) <= timestamp(run["started_at"])
          and timestamp(run["ended_at"]) <= timestamp(evidence.runs[replacement["baseline_run_id"]]["started_at"]),
          "supersedes needs a new baseline after the failed replay of the old target")
    if defer_replay is None or not defer_replay(number, replay):
        _need(any(e["iteration"] == number and e["phase"] == "replay" and e["status"] == "failed"
                  and e["from_status"] == "running" for e in state["events"]),
              "supersedes needs a preceding replay failure recorded by the coordinator")
        last_write = next(f for f in reversed(state["applied_fixes"]) if f["iteration"] <= number)
        evidence.browser(run["id"], last_write["after_revision"], False, state["permissions"], last_write["at"])
    actual = _step(evidence, run, old_check["step_id"])
    _need(actual["outcome"] in {"passed", "failed"} and actual["actual"] != old_check["expected_actual"],
          "the earlier replay must have observed the predecessor target's mismatch on this step")


def resolve_targets(state: dict, evidence: Evidence, round_: dict, *, prewrite=False) -> dict[str, list[dict]]:
    """Resolve explicit corrective targets without changing the original artifact or receipt."""
    number = round_["number"]
    return _resolve_targets(state, evidence, number, number if prewrite else number + 1)


def _preflight_replay(state: dict, evidence: Evidence, replay: dict) -> None:
    """Validate a cited pending replay once, using the write history available at intake."""
    from .rounds import current_round, replay_gate, require_matrix

    ready = state["phase"] == "replay" and current_round(state)["id"] == replay["round_id"]
    try:
        if ready:
            # The candidate includes the missing receipt for a build already patched.
            replay_gate(state, evidence)
        else:
            # A prepared round has receipts, but its write time and grants are still unknown.
            require_matrix(evidence.packet, replay["run_ids"], "Replay")
            revision = replay["regression"]["code_revision"]
            with evidence.adjudicate_replay():
                for rid in replay["run_ids"]:
                    evidence.browser_receipts(rid, revision, True)
                evidence.regression(replay, revision)
    except GateStop as stop:
        if stop.status != "failed":
            raise
    else:
        # A redesigned step can miss its target even when all generic browser checks pass.
        _need(not ready, "supersedes needs a failed preceding replay")


def preflight_rounds(state: dict, evidence: Evidence, previous_round_count: int) -> None:
    """Check submitted designs before admitting their immutable round and artifact IDs."""
    from .persona import check_baseline
    from .rounds import require_matrix, revision

    plans = evidence.packet["rounds"][previous_round_count:]
    for plan in plans:
        if state.get("require_redefinition") and plan["fix_ids"] and not plan.get("redefinition_artifact_id"):
            raise GateStop("blocked", f"Round {plan['number']} needs redefinition_artifact_id before intake; "
                                      "supply the UX definition with the fixes")
    designs = [plan for plan in plans if plan["fix_ids"] and plan.get("redefinition_artifact_id")]
    if not designs:
        return
    # A prepared packet may describe several rounds before the coordinator has applied
    # the first fix. Check those proposals together against their cited transcripts.
    # For a finished round, only actual writes and recorded replay failures count.
    stopped = state["status"] in {"failed", "unknown", "iteration_limit"} or state["phase"] == "decision"
    pending_replays_from = state["iteration"] + int(stopped)
    proposed_from = state["iteration"] + int(stopped or state["phase"] == "replay")
    for plan in designs:
        baselines = plan["baseline_run_ids"]
        require_matrix(evidence.packet, baselines, "Baseline")
        if plan["number"] == proposed_from and state["pending_intent"] is None:
            baseline_revision = revision(state)
        else:
            baseline_revision = evidence.runs[baselines[0]]["code_revision"]
        for rid in baselines:
            evidence.browser_receipts(rid, baseline_revision, False)
        check_baseline(evidence, plan, baseline_revision)

    pending = {}

    def defer_replay(number, replay):
        if number < pending_replays_from:
            return False
        pending[replay["id"]] = replay
        return True

    _resolve_targets(state, evidence, plans[-1]["number"], proposed_from, defer_replay)
    for replay in pending.values():
        _preflight_replay(state, evidence, replay)


def _resolve_targets(state, evidence, last_round, proposed_from, defer_replay=None):
    applied = {f["fix_id"] for f in state["applied_fixes"]}
    result = {}
    active = {}
    for plan in evidence.packet["rounds"][:last_round]:
        proposed = plan["number"] >= proposed_from
        if not proposed and not applied.intersection(plan["fix_ids"]):
            continue
        rows = check_round(evidence, plan, required=state.get("require_redefinition", False))
        result[plan["id"]] = [row for row in rows if proposed or row["fix_id"] in applied]
        additions = {}
        for row in result[plan["id"]]:
            for check in row["acceptance"]:
                slot = (row["scenario_id"], check["step_id"])
                identity = (plan["id"], row["fix_id"], row["finding_id"])
                for ref in check.get("supersedes", []):
                    key = (ref["round_id"], ref["fix_id"], ref["finding_id"], *slot)
                    _need(key in active, "supersedes must name an active, applied predecessor on this exact scenario and step")
                    previous, old_check = active.pop(key)
                    requirements = {r["id"]: r["text"] for r in row["requirements"]}
                    prior_requirements = {r["id"]: r["text"] for r in previous["requirements"]}
                    _need(row["prd"] == previous["prd"] and requirements == prior_requirements
                          and check["expected"] == old_check["expected"],
                          "supersedes cannot change the PRD, requirement coverage or saved scenario expectation")
                    _need(check["expected_actual"] != old_check["expected_actual"], "supersedes must change the target value")
                    _confirm_failed_target(state, evidence, previous, old_check, row, ref["failed_replay_id"], defer_replay)
                    old_check["superseded_by"] = {k: row[k] for k in ("round_id", "fix_id", "finding_id")}
                additions[(*identity, *slot)] = (row, check)
        active.update(additions)
        values = {}
        for row, check in active.values():
            slot = (row["scenario_id"], check["step_id"])
            target = check["expected_actual"]
            _need(values.setdefault(slot, target) == target,
                  f"conflicting targets on {slot[0]}/{slot[1]} need explicit scoped supersession")
    return result


def check_replay(evidence: Evidence, round_: dict, replay: dict, rows: list[dict]) -> None:
    """Apply the pinned behavior and preservation checks on the current candidate replay."""
    for row in rows:
        _need(row["round_id"] == round_["id"], "acceptance belongs to another round")
        runs = [evidence.runs[rid] for rid in replay["run_ids"] if evidence.runs[rid]["scenario_id"] == row["scenario_id"]]
        _need(len(runs) == 1 and runs[0]["phase"] == "replay", "need the matching current scenario replay")
        run = runs[0]
        _need(timestamp(run["started_at"]) >= timestamp(evidence.artifacts[row["artifact_id"]]["created_at"]),
              "replay predates the redefinition")
        for expected in row["acceptance"]:
            result = _step(evidence, run, expected["step_id"])
            if result["outcome"] in {"unknown", "blocked"}:
                raise GateStop(result["outcome"], f"Redesigned task lacks an observation at {run['id']}/{expected['step_id']}")
            if result["outcome"] != "passed" or ("superseded_by" not in expected and result["actual"] != expected["expected_actual"]):
                evidence.outcome("failed", f"Redesigned task outcome not observed at {run['id']}/{expected['step_id']}")
        baseline = row["visual_baseline"]
        for check in evidence.packet["visual_checks"]:
            if (check["run_id"] != run["id"] or check["status"] not in {"passed", "failed"} or check["figma_id"] != baseline["figma_id"]
                    or set(check["node_ids"]) != set(baseline["node_ids"])
                    or evidence.artifacts[check["reference_artifact_id"]]["sha256"] != baseline["reference_sha256"]):
                continue
            report = evidence.payload(check["comparison_artifact_id"])
            evidence.identity(report, run, "visual_report")
            _need(report.get("comparison") == check, "replay comparison report disagrees")
            evidence.inspection(report, check)
            observed = report["inspection"]["observations"]
            matched = [[r for r in observed if all(r[k] == v for k, v in constraint.items())]
                       for constraint in baseline["constraints"]]
            if not all(matched):
                continue
            for observations in matched:
                for observed_constraint in observations:
                    if observed_constraint["status"] != "passed":
                        evidence.outcome(observed_constraint["status"], f"UI constraint {observed_constraint['region']}/{observed_constraint['aspect']} on {run['id']}")
            break
        else:
            raise GateStop("unknown", f"{run['id']} lacks the approved reference and matching regional UI constraints")
