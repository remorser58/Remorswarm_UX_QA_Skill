"""Choose the next foreground action from the checkpoint and its immutable rounds."""
from __future__ import annotations

import re

from .io import ContractError
from .storage import event


def _failure_key(packet: dict, stop: dict) -> tuple[str, str]:
    """Compare replay failures by scenario/check and cause, ignoring fresh receipt IDs."""
    number = stop["iteration"]
    round_id = packet["rounds"][number - 1]["id"]
    replay = next((row for row in packet["replays"] if row["round_id"] == round_id), None)
    names = {}
    if replay:
        run_ids = set(replay["run_ids"])
        scenarios = {run["id"]: run["scenario_id"] for run in packet["browser_runs"] if run["id"] in run_ids}
        names.update(scenarios)
        names[replay["id"]] = "replay"
        for visual in packet["visual_checks"]:
            if visual["run_id"] in scenarios:
                aspects = sorted(key for key, outcome in visual["checks"].items() if outcome != "passed")
                names[visual["id"]] = "/".join([scenarios[visual["run_id"]], *aspects])
    def stable_id(match: re.Match[str]) -> str:
        token = match.group().rstrip(":.")
        return names.get(token, token) + match.group()[len(token):]
    normalized = re.sub(r"[A-Za-z0-9_][A-Za-z0-9_.:-]*", stable_id, stop["reason"])
    return stop["phase"], "\n".join(sorted(normalized.splitlines()))


def retry_action(state: dict) -> str:
    """Only an observed replay failure can start an unattended corrective round."""
    if state["pending_intent"] is not None:
        return "reconcile_write"
    if state["status"] != "failed" or state["phase"] != "replay":
        return "inspect_evidence"
    previous = {}
    for item in state["events"]:
        if item["phase"] == "replay" and item["status"] == "failed" and item["from_status"] == "running":
            previous[item["iteration"]] = item
    number = state["iteration"]
    packet = state["packet"]
    if number in previous and number - 1 in previous:
        if _failure_key(packet, previous[number]) == _failure_key(packet, previous[number - 1]):
            return "stop_repeated_failure"
    if number >= packet["goal"]["max_iterations"]:
        return "stop_at_limit"
    return "advance_round" if len(packet["rounds"]) > number else "prepare_round"


def advance(state: dict, *, explicit: bool = False) -> bool:
    """Budget and iteration change together when the engine persists this transition."""
    if explicit:
        if state["status"] not in {"failed", "unknown"}:
            raise ContractError("Explicit retry is only valid after failed/unknown evidence")
        if state["pending_intent"] is not None:
            raise ContractError("Resolve pending write intent before starting a new round")
        action = "stop_at_limit" if state["iteration"] >= state["packet"]["goal"]["max_iterations"] else "advance_round"
    else:
        if not state.get("auto_iterate"):
            return False
        action = retry_action(state)
    if action == "stop_at_limit":
        event(state, state["phase"], "iteration_limit", "Iteration limit reached after " + state["reason"])
    if action != "advance_round":
        return False
    state["iteration"] += 1
    actor = "Operator requested" if explicit else "Automatically started"
    event(state, "plan", "running", f"{actor} next bounded round; earlier results retained")
    return True


def next_action(state: dict) -> dict:
    """Return the host's next action without executing tools or changing the checkpoint."""
    packet = state["packet"]
    number = state["iteration"]
    round_ = next((row for row in packet["rounds"] if row["number"] == number), None)
    status = state["status"]
    if status == "complete":
        action = "complete"
    elif status == "iteration_limit":
        action = "stop_at_limit"
    elif state.get("rollback_events") or state.get("pending_rollback"):
        action = "inspect_rollback"
    elif state["pending_intent"] is not None:
        action = "reconcile_write"
    elif status in {"unknown", "failed"}:
        action = retry_action(state)
        if action in {"advance_round", "prepare_round"}:
            number += 1
    elif status == "interrupted":
        action = "resume"
    elif round_ is None and state["phase"] == "browser":
        action = "prepare_round"
    elif round_ and state["phase"] == "replay" and not any(r["round_id"] == round_["id"] for r in packet["replays"]):
        action = "collect_replay"
    else:
        action = "resolve_blocker" if status == "blocked" else "resume"
    run_ids = list(dict.fromkeys(run_id for row in packet["rounds"] if row["number"] <= number
                                for run_id in row.get("persona_run_ids", [])))
    runs = {row["id"]: row for row in packet["bundle"]["records"]["runs"]}
    tasks = []
    for run_id in run_ids:
        journey = runs[run_id]["persona_journey"]
        tasks.append({"run_id": run_id, "scenario_id": runs[run_id]["scenario_id"],
                      "task_id": journey["task_id"], "persona_id": journey["persona_id"]})
    result = {"action": action, "round_number": number, "phase": state["phase"], "reason": state["reason"],
              "auto_iterate": state.get("auto_iterate", False), "max_iterations": packet["goal"]["max_iterations"],
              "scenario_ids": packet["goal"]["scenario_ids"], "persona_run_ids": run_ids, "persona_tasks": tasks}
    if "react_ui_journeys" in packet["goal"]:
        result["react_ui_journeys"] = packet["goal"]["react_ui_journeys"]
    return result
