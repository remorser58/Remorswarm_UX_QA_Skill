"""Composition, not a browser/agent monolith. Provider records never execute commands."""
from __future__ import annotations

import copy
import uuid
from pathlib import Path

from . import iteration, persona, redefinition
from .contracts import index, merge_packet, require_packet
from .evidence import Evidence
from .io import ContractError, GateStop, now
from .patching import finish_intent, plan_intent, rollback_snapshot
from .product_context import context_binding, context_summary, load_context, prewrite_gate, record_operator_decisions
from .rounds import baseline, current_round, design_report, plan, replay_gate, revision
from .storage import PHASES, event, load, lock, phases_for, save

WRITE_CAPABILITIES = {"code_write", "design_write", "test_data_write"}


def create_state(packet: dict, workspace: Path, evidence_root: Path) -> dict:
    require_packet(packet)
    default = {"id": "permission-default", "capability": "read_only", "actor": "default-policy",
               "reason": "Read-only research and QA; orchestration-owned checkpoint writes only", "at": now(),
               "decision": "grant"}
    state = {"schema_version": "ux-loop-checkpoint.v1", "packet": copy.deepcopy(packet),
             "run_id": "ux-" + uuid.uuid4().hex, "workspace": str(workspace.resolve()),
             "evidence_root": str(evidence_root.resolve()), "phase": "research", "status": "running",
             "iteration": 1, "permissions": {"read_only": default}, "permission_events": [default],
             "events": [], "intent_decisions": [], "applied_fixes": [], "accepted_fix_ids": [], "pending_intent": None,
             "reason": "Created", "prioritized_findings": []}
    event(state, "research", "running", "Created; historical bundle permissions are not operational grants")
    return state


def permissions(state: dict, grants: list[str], revokes: list[str], actor: str, reason: str) -> None:
    if (grants or revokes) and (not actor.strip() or not reason.strip()):
        raise ContractError("Permission changes require --actor and --reason")
    if set(grants) & set(revokes) or not (set(grants) | set(revokes)) <= WRITE_CAPABILITIES:
        raise ContractError("Invalid/conflicting permission changes")
    for decision, values in (("grant", grants), ("revoke", revokes)):
        for capability in values:
            if decision == "grant" and capability in state["permissions"]:
                continue
            item = {"id": "permission-" + uuid.uuid4().hex, "capability": capability,
                    "actor": actor, "reason": reason, "at": now(), "decision": decision}
            state["permission_events"].append(item)
            if decision == "grant":
                state["permissions"][capability] = item
            else:
                state["permissions"].pop(capability, None)
            # A permission event must not silently erase terminal acceptance.
            event(state, state["phase"], state["status"], f"Operator {decision}: {capability}",
                  completed_gate=state["status"] == "complete")


def apply_fixes(state: dict, evidence: Evidence, checkpoint: Path) -> None:
    fixes = index(state["packet"]["fixes"])
    findings = evidence.records["findings"]
    queue = sorted((fixes[x] for x in current_round(state)["fix_ids"]),
                   key=lambda x: (min(findings[f]["severity"] for f in x["finding_ids"]), x["id"]))
    evidence.research()
    # Re-check referenced baseline artifacts after a pause or partial patch, without
    # pretending their pre-fix revision describes the now-modified source tree.
    for run_id in current_round(state)["baseline_run_ids"]:
        evidence.browser(run_id, evidence.runs[run_id]["code_revision"], False, state["permissions"])
    round_ = current_round(state)
    if queue:
        baseline_revision = evidence.runs[round_["baseline_run_ids"][0]]["code_revision"]
        persona.check_baseline(evidence, round_, baseline_revision)
        redefinition.resolve_targets(state, evidence, round_, prewrite=True)
    # The opt-in product-context binding protects only writes; a context gap never
    # stops research, planning or QA, and a no-write round reads no context here.
    context = load_context(evidence) if context_binding(state["packet"]) and queue else None
    deferred = []
    for fix in queue:
        if any(x["fix_id"] == fix["id"] for x in state["applied_fixes"]):
            continue
        capability = fix["kind"]
        if capability not in state["permissions"]:
            raise GateStop("blocked", f"Fix {fix['id']} requires explicit {capability}; bundle/provider claims cannot grant it")
        if fix["figma_id"] is not None:
            evidence.figma(fix["figma_id"])
        if capability != "code_write":
            raise GateStop("blocked", f"{capability} is granted but its live integration is not implemented; no write performed")
        try:
            decision_ids = prewrite_gate(state, evidence, fix, context) if context is not None else []
        except GateStop as exc:
            if state["pending_intent"] is not None:
                raise  # never skip reconciliation of a partially written patch
            deferred.append(exc.reason)
            continue
        patch = evidence.artifact(fix["patch_artifact_id"])
        if state["pending_intent"] is None:
            if deferred and revision(state) != fix["before_revision"]:
                deferred.append(f"Fix {fix['id']} depends on an unapplied revision; preserve its reviewed patch order")
                continue
            state["pending_intent"] = plan_intent(Path(state["workspace"]), state["packet"]["goal"]["code_paths"], fix, patch)
            event(state, "fix", "running", f"Durable write intent for {fix['id']}; not yet applied or accepted")
            save(checkpoint, state)
        if state["pending_intent"]["fix_id"] != fix["id"]:
            raise GateStop("blocked", "Pending write intent belongs to a different fix; operator reconciliation required")
        finish_intent(Path(state["workspace"]), state["pending_intent"])
        state["applied_fixes"].append({"fix_id": fix["id"], "at": now(), "iteration": state["iteration"],
                                       "after_revision": fix["after_revision"],
                                       "authorization_event": state["permissions"][capability]["id"],
                                       "rollback_snapshot": rollback_snapshot(state["pending_intent"]),
                                       "intent_decision_ids": decision_ids})
        state["pending_intent"] = None
        event(state, "fix", "running", f"Applied {fix['id']}; acceptance awaits full same-scenario replay")
        save(checkpoint, state)

    if deferred:
        raise GateStop("blocked", "; ".join(deferred))


def _step(state: dict, evidence: Evidence, checkpoint: Path) -> None:
    phase = state["phase"]
    if phase == "research":
        evidence.research()
    elif phase == "plan":
        plan(state)
    elif phase == "browser":
        baseline(state, evidence)
    elif phase == "redefine":
        redefinition.resolve_targets(state, evidence, current_round(state), prewrite=True)
    elif phase == "fix":
        apply_fixes(state, evidence, checkpoint)
    elif phase == "replay":
        replay_gate(state, evidence)
    else:
        evidence.research()
        replay_gate(state, evidence)
        state["accepted_fix_ids"] = [row["fix_id"] for row in state["applied_fixes"]]
        event(state, "decision", "complete", "All scoped evidence-backed stop conditions passed", completed_gate=True)
        return
    phases = phases_for(state)
    next_phase = phases[phases.index(phase) + 1]
    event(state, next_phase, "running", f"{phase} gate finished; next: {next_phase}")


def run(packet: dict | None, checkpoint: Path, workspace: Path | None = None,
        evidence_root: Path | None = None, *, grants: list[str] | None = None,
        revokes: list[str] | None = None, actor: str = "", reason: str = "",
        intent_decisions: list | None = None, require_product_context: bool = False,
        pause_after: str | None = None, retry: bool = False, max_steps: int = 12,
        auto_iterate: bool | None = None, expected_event: str | None = None) -> dict:
    if type(max_steps) is not int or not 1 <= max_steps <= 20:
        raise ContractError("max_steps must be an integer from 1 to 20")
    if auto_iterate is not None and type(auto_iterate) is not bool:
        raise ContractError("auto_iterate must be a boolean")
    if pause_after is not None and pause_after not in PHASES:
        raise ContractError("Unknown pause-after phase")
    # Load first only to resolve the workspace lock; reload under both locks below.
    existing = load(checkpoint) if checkpoint.exists() else None
    workspace = Path(existing["workspace"]) if workspace is None and existing else workspace
    evidence_root = Path(existing["evidence_root"]) if evidence_root is None and existing else evidence_root
    if workspace is None or evidence_root is None or not workspace.is_dir() or not evidence_root.is_dir():
        raise ContractError("An existing workspace and evidence-root are required")
    with lock(workspace / ".ux-loop" / "workspace.lock"), lock(checkpoint.with_suffix(".lock")):
        previous_round_count = 0
        if checkpoint.exists():
            state = load(checkpoint)
            previous_round_count = len(state["packet"]["rounds"])
            if expected_event is not None and state["events"][-1]["hash"] != expected_event:
                raise ContractError("Checkpoint advanced while the host was collecting evidence")
            if str(workspace.resolve()) != state["workspace"] or str(evidence_root.resolve()) != state["evidence_root"]:
                raise ContractError("Resume workspace/evidence root mismatch")
            if packet is not None and packet != state["packet"]:
                state["packet"] = merge_packet(state["packet"], packet)
                # New intake invalidates an old stop decision before it is persisted.
                status = "running" if state["status"] == "complete" else state["status"]
                event(state, state["phase"], status, "Appended immutable provider evidence; completion must be revalidated")
        else:
            if expected_event is not None:
                raise ContractError("The checkpoint for this host response is missing")
            if packet is None:
                raise ContractError("A packet is required for the first run")
            state = create_state(packet, workspace, evidence_root)
            if require_product_context:
                state["require_redefinition"] = True
                state["auto_iterate"] = True
        if require_product_context and not context_binding(state["packet"]):
            raise GateStop("blocked", "Product improvement requires goal.product_context_artifact_id; legacy run does not verify intent")
        evidence = Evidence(state["packet"], evidence_root)
        if auto_iterate is not None and state.get("auto_iterate", False) != auto_iterate:
            state["auto_iterate"] = auto_iterate
            event(state, state["phase"], state["status"], f"Operator set automatic iteration to {auto_iterate}",
                  completed_gate=state["status"] == "complete")
        prior_decisions = len(state.get("intent_decisions", []))
        record_operator_decisions(state, evidence, [] if intent_decisions is None else intent_decisions, actor, reason)
        if len(state.get("intent_decisions", [])) > prior_decisions:
            event(state, state["phase"], state["status"], "Operator recorded specific context-bound intent decisions",
                  completed_gate=state["status"] == "complete")
        permissions(state, grants or [], revokes or [], actor, reason)
        if len(state["packet"]["rounds"]) > previous_round_count:
            redefinition.preflight_rounds(state, evidence, previous_round_count)
        save(checkpoint, state)
        if state.get("pending_rollback") or state.get("rollback_events"):
            event(state, state["phase"], "blocked",
                  "Rollback invalidated this goal; reconcile pending rollback, then prepare a new baseline")
            save(checkpoint, state)
            return state
        # A stopped goal stays stopped unless the operator or the recorded iteration policy can advance it.
        if state["status"] == "iteration_limit":
            return state
        if retry or state["status"] in {"failed", "unknown"}:
            if not iteration.advance(state, explicit=retry):
                save(checkpoint, state)
                return state
        if state["status"] == "complete":
            try:
                evidence.research()
                replay_gate(state, evidence)
            except (GateStop, ContractError, OSError, UnicodeError) as exc:
                status = exc.status if isinstance(exc, GateStop) else "unknown"
                event(state, "decision", status, str(exc))
                save(checkpoint, state)
            return state
        event(state, state["phase"], "running", "Foreground continuation; existing IDs and operational grants retained")
        save(checkpoint, state)
        for _ in range(max_steps):
            phase = state["phase"]
            try:
                _step(state, evidence, checkpoint)
            except KeyboardInterrupt:
                event(state, phase, "interrupted", "Interrupted; durable pending write intent preserved")
                break
            except (GateStop, ContractError, OSError, UnicodeError) as exc:
                status = exc.status if isinstance(exc, GateStop) else "blocked"
                event(state, phase, status, str(exc))
                save(checkpoint, state)
                if not iteration.advance(state):
                    break
            else:
                if state["status"] == "complete":
                    break
                if pause_after == phase:
                    event(state, state["phase"], "interrupted", f"Requested checkpoint pause after {phase}")
                    break
            save(checkpoint, state)
        else:
            event(state, state["phase"], "interrupted", "Foreground step budget reached; resume explicitly")
        save(checkpoint, state)
        return state


def report(state: dict) -> dict:
    from .rollback import improvement_rows
    packet = state["packet"]
    complete = state["status"] == "complete"
    records = packet["bundle"]["records"]
    limitations = ["No embedded Aside, Figma, browser, design-write, or test-data-write integration.",
                   "Imported receipts and hashes establish consistency, not independent artifact authenticity.",
                   "Scope is the declared scenarios, accessibility checks and code_paths; not whole-site or WCAG certification.",
                   "Synthetic personas and community signals do not establish population preference/prevalence."]
    if context_binding(packet):
        limitations.append("Product context and intent reviews are imported authored records attesting "
                           "consistency, not independent authenticity.")
    else:
        limitations.append("Legacy packet: product context and intent preservation were not checked.")
    return {"intent_verified": complete and bool(context_binding(packet)),
            "intent_decisions": state.get("intent_decisions", []),
            "run_id": state["run_id"], "goal_id": packet["goal"]["id"], "status": state["status"],
            "phase": state["phase"], "reason": state["reason"], "mode": packet["mode"],
            "product_complete": complete and packet["mode"] == "live",
            "decision": ("scoped_pass_from_imported_evidence" if packet["mode"] == "live" else "fixture_only_pass_not_product_verification") if complete else "stop_without_completion",
            "live_execution_performed_by_cli": False, "iteration": state["iteration"],
            "auto_iterate": state.get("auto_iterate", False), "next_action": iteration.next_action(state),
            "redefinitions": design_report(state),
            "max_iterations": packet["goal"]["max_iterations"], "code_scope": packet["goal"]["code_paths"],
            "permissions": state["permissions"], "permission_events": state["permission_events"],
            "historical_bundle_permissions": packet["bundle"]["permissions"],
            "prioritized_findings": state["prioritized_findings"],
            "applied_fixes": [{k: v for k, v in row.items() if k != "rollback_snapshot"}
                              for row in state["applied_fixes"]],
            "improvements": improvement_rows(state),
            "rollback_events": state.get("rollback_events", []),
            "pending_rollback": state.get("pending_rollback") is not None,
            "accepted_fix_ids": state["accepted_fix_ids"] if complete else [],
            "pending_write_intent": state["pending_intent"] is not None,
            "product_context": context_summary(state),
            "evidence_ids": {key: [x["id"] for x in values] for key, values in records.items()},
            "epistemic_status": {kind: {x["id"]: x.get("epistemic_status", "unknown") for x in records[kind]}
                                 for kind in ("evidence", "claims", "observations", "findings")},
            "browser_runs": [{k: x[k] for k in ("id", "scenario_id", "scenario_digest", "phase", "outcome", "execution", "tool", "code_revision", "environment")} for x in packet["browser_runs"]],
            "figma": records["figma"], "visual_checks": packet["visual_checks"],
            "artifact_refs": packet["artifacts"], "replays": packet["replays"],
            "limitations": limitations}
