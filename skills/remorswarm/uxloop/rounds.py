"""Verify the original UI failure and replay every accepted change on the current build."""
from __future__ import annotations

from pathlib import Path

from . import persona, redefinition
from .contracts import index
from .evidence import Evidence
from .io import ContractError, GateStop, scoped_revision, timestamp
from .product_context import context_binding, load_context, verify_intent_review
from .responsive import verify_replay as verify_responsive_replay


def current_round(state: dict) -> dict:
    for item in state["packet"]["rounds"]:
        if item["number"] == state["iteration"]:
            return item
    raise GateStop("blocked", f"Round {state['iteration']} is missing: supply QA baseline/plan receipts; no live browser launcher is configured")


def current_replay(state: dict) -> dict:
    round_id = current_round(state)["id"]
    for replay in state["packet"]["replays"]:
        if replay["round_id"] == round_id:
            return replay
    applied = state["applied_fixes"]
    start = f", starting after the last applied fix ({applied[-1]['at']})" if applied else ""
    raise GateStop("blocked", f"No replay receipt for {round_id}; run the same scenarios against the changed build{start}, then append evidence")


def revision(state: dict) -> str:
    return scoped_revision(Path(state["workspace"]), state["packet"]["goal"]["code_paths"])


def require_matrix(packet: dict, run_ids: list[str], label: str) -> None:
    runs = index(packet["browser_runs"])
    scenarios = [runs[x]["scenario_id"] for x in run_ids]
    if len(scenarios) != len(set(scenarios)) or set(scenarios) != set(packet["goal"]["scenario_ids"]):
        raise GateStop("blocked", f"{label} must exercise every goal scenario exactly once; missing/duplicate coverage")


def plan(state: dict) -> None:
    records = state["packet"]["bundle"]["records"]
    state["prioritized_findings"] = [x["id"] for x in sorted(records["findings"], key=lambda x: (x["severity"], x["id"]))]


def baseline(state: dict, evidence: Evidence) -> None:
    round_ = current_round(state)
    require_matrix(state["packet"], round_["baseline_run_ids"], "Baseline")
    rev = revision(state)
    for run_id in round_["baseline_run_ids"]:
        evidence.browser(run_id, rev, False, state["permissions"])
    if state["iteration"] > 1:
        previous = state["packet"]["rounds"][state["iteration"] - 2]
        previous_replay = next((row for row in state["packet"]["replays"] if row["round_id"] == previous["id"]), None)
        if previous_replay:
            end = max(timestamp(evidence.runs[key]["ended_at"]) for key in previous_replay["run_ids"])
            if any(timestamp(evidence.runs[key]["started_at"]) < end for key in round_["baseline_run_ids"]):
                raise GateStop("unknown", "The new baseline predates the preceding round's replay")
    persona.check_baseline(evidence, round_, rev)
    baseline_ids = set(round_["baseline_run_ids"]) | set(round_.get("persona_run_ids", []))
    fixes = index(state["packet"]["fixes"])
    for fix_id in round_["fix_ids"]:
        for finding_id in fixes[fix_id]["finding_ids"]:
            finding = evidence.records["findings"][finding_id]
            if finding.get("verification_status") != "verified" or finding["epistemic_status"] != "observed":
                raise GateStop("unknown", f"Fix requires verified observed finding: {finding_id}")
            observed_run_ids = {evidence.records["observations"][x]["run_id"] for x in finding["observation_ids"]}
            if not observed_run_ids <= baseline_ids:
                raise GateStop("unknown", f"Finding {finding_id} lacks this round's baseline reproduction")


def replay_gate(state: dict, evidence: Evidence) -> None:
    with evidence.adjudicate_replay():
        covered_findings = _verify_replay(state, evidence)
    missing = set(evidence.records["findings"]) - covered_findings
    if missing:
        raise GateStop("blocked", "Unresolved scoped findings: " + ", ".join(sorted(missing)))


def _verify_replay(state: dict, evidence: Evidence) -> set[str]:
    replay = current_replay(state)
    packet = state["packet"]
    require_matrix(packet, replay["run_ids"], "Replay")
    rev = revision(state)
    baseline_ids = current_round(state)["baseline_run_ids"]
    if set(baseline_ids) & set(replay["run_ids"]):
        raise GateStop("unknown", "A baseline run cannot also serve as its own replay")
    baseline_end = max((timestamp(evidence.runs[x]["ended_at"]) for x in baseline_ids), default=None)
    if baseline_end and any(timestamp(evidence.runs[x]["started_at"]) < baseline_end for x in replay["run_ids"]):
        raise GateStop("unknown", "Replay predates the round's baseline execution")
    if state["pending_intent"] is not None:
        raise GateStop("blocked", "Interrupted code write has not been reconciled")
    after = state["applied_fixes"][-1]["at"] if state["applied_fixes"] else None
    if state["applied_fixes"] and rev != state["applied_fixes"][-1]["after_revision"]:
        raise GateStop("unknown", "Scoped source changed after the recorded fix; old replay cannot complete")
    for run_id in replay["run_ids"]:
        evidence.browser(run_id, rev, True, state["permissions"], after)
    evidence.regression(replay, rev)
    verify_responsive_replay(evidence, replay, baseline_end, after, workspace=Path(state["workspace"]))
    if context_binding(packet):
        # No-change rounds and retries obey the same intent checks: completion always
        # needs a fresh, same-round replay-linked review of every preserved constraint.
        verify_intent_review(state, evidence, replay, rev, load_context(evidence))
    fixes = index(packet["fixes"])
    covered_findings: set[str] = set()
    for applied in state["applied_fixes"]:
        fix = fixes[applied["fix_id"]]
        authorization = next((x for x in state["permission_events"] if x["id"] == applied["authorization_event"]), {})
        if authorization.get("capability") != fix["kind"] or authorization.get("decision") != "grant" or timestamp(authorization["at"]) > timestamp(applied["at"]):
            raise GateStop("blocked", f"Fix {fix['id']} has no preceding explicit authorization")
        evidence.artifact(fix["patch_artifact_id"])
        for finding_id in fix["finding_ids"]:
            for observation_id in evidence.records["findings"][finding_id]["observation_ids"]:
                run_id = evidence.records["observations"][observation_id]["run_id"]
                if run_id in evidence.runs:
                    evidence.browser(run_id, evidence.runs[run_id]["code_revision"], False, state["permissions"])
        covered_findings.update(fix["finding_ids"])
        affected = {evidence.records["findings"][x]["scenario_id"] for x in fix["finding_ids"]}
        for run_id in replay["run_ids"]:
            if fix["figma_id"] is not None and evidence.runs[run_id]["scenario_id"] in affected:
                compared = {x["figma_id"] for x in packet["visual_checks"] if x["run_id"] == run_id}
                if fix["figma_id"] not in compared:
                    raise GateStop("unknown", f"Replay does not use fix {fix['id']}'s approved Figma baseline")
    persona.check_replay(state, evidence, replay, rev)
    targets = redefinition.resolve_targets(state, evidence, current_round(state))
    applied_rounds = {fix["iteration"] for fix in state["applied_fixes"]}
    for round_ in packet["rounds"]:
        if round_["number"] not in applied_rounds:
            continue
        if round_.get("persona_run_ids"):
            recorded_revision = evidence.runs[round_["baseline_run_ids"][0]]["code_revision"]
            persona.check_baseline(evidence, round_, recorded_revision)
        rows = targets.get(round_["id"], [])
        if rows:
            redefinition.check_replay(evidence, round_, replay, rows)
    return covered_findings


def design_report(state: dict) -> list[dict]:
    evidence = Evidence(state["packet"], Path(state["evidence_root"]))
    reports = []
    for round_ in evidence.packet["rounds"]:
        artifact_id = round_.get("redefinition_artifact_id")
        if not artifact_id:
            continue
        report = {"round_id": round_["id"], "artifact_id": artifact_id}
        try:
            report["items"] = redefinition.check_round(evidence, round_, required=True)
        except (ContractError, GateStop, OSError, UnicodeError) as exc:
            report["unavailable"] = str(exc)
        reports.append(report)
    return reports
