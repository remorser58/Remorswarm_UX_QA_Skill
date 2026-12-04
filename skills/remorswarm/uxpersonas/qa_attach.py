"""Project admitted current swarm observations into a new bundle without exporting private state."""
from __future__ import annotations

from contextlib import ExitStack
import copy
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from ergoqa import png
from ergoqa.qa_attach import _second_pass_records
from scripts.validate_bundle import validate_bundle
from uxloop.io import parse_json, safe_relative, timestamp
from uxloop.persona import HASH, ID, criterion_proof, matches, run_errors, run_id, same_untriggered_recovery
from uxresearch.canonical import byte_digest, digest
from uxresearch.storage import MAX_BYTES, Store, read_bytes, read_json, safe_path
from . import comparison, research_attachment, swarm
from .research_attachment import refuse


def write_new(path, value, protected):
    path = safe_path(path)
    if any(path.is_relative_to(safe_path(p)) for p in protected) or path.exists():
        refuse("Choose an unused output outside the Library and source runs. Existing results are preserved.")
    raw = (json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode()
    if len(raw) > MAX_BYTES:
        refuse("Projection exceeds the readable JSON limit. Narrow the selected task scope.")
    # Publish complete private bytes with exclusive creation, even if two hosts race.
    with NamedTemporaryFile(dir=path.parent) as tmp:
        tmp.write(raw)
        tmp.flush()
        os.fsync(tmp.fileno())
        try:
            os.link(tmp.name, path)
        except FileExistsError:
            refuse("Output already exists. No evidence was overwritten.")
    return byte_digest(raw)


def _public_text(value, quotations):
    research_attachment.check_quotation(value, quotations)
    if swarm.clean(value) != value or research_attachment.LOCAL_PATH.search(value):
        refuse("A selected observation or review contains private text or a local path. Use a privacy-safe source observation.")
    return value


def _criteria(snapshot, task, quotations):
    mapped = task.get("requirement_coverage") or []
    criteria = []
    for kind in ("success", "recovery"):
        for index, description in enumerate(task[kind + "_criteria"]):
            observation = comparison._observation(snapshot["rows"][task["id"]], kind, index, snapshot["root"])
            requirements = [r["requirement_id"] for r in mapped
                if any({"kind": kind, "index": index} in ob["criterion_refs"] for ob in r["obligations"])]
            criteria.append(dict(kind=kind, index=index, description=_public_text(description, quotations),
                                 observation=_public_text(observation["observation"], quotations), status=observation["status"],
                                 evidence=criterion_proof(observation)["evidence"], requirement_ids=sorted(requirements)))
    return criteria


def _baseline_capture(build_id, anchor, ui, captures):
    receipt = anchor.get("receipt") or {}
    if (not receipt or receipt.get("build_id") != build_id or receipt.get("surface_url") != ui.get("surface_ref")
            or not ui.get("started_at") or not ui.get("ended_at")
            or not timestamp(ui["started_at"]) <= timestamp(receipt["captured_at"]) <= timestamp(ui["ended_at"])):
        refuse("A same-build UI capture receipt is required within the recorded baseline interval.")
    # Never resolve/open receipt.artifact_path. Only CLI-selected files may supply capture bytes.
    relative = Path(safe_relative(receipt["artifact_path"]))
    if not any(path.parts[-len(relative.parts):] == relative.parts and sha == receipt["sha256"] for path, sha in captures):
        refuse("Supply the original UI capture with --capture; its digest and relative location must match.")


def _priority(j, fid, anchor, ui, reviews, captures, quotations):
    review = reviews.pop(fid, None)
    if not review or review["inconclusive"] or not review["task_completed"]:
        refuse(f"Priority finding {fid} requires its own completed, conclusive second pass.")
    for text in [review["control_name"], *review["omitted"], review.get("resolution", "")]:
        _public_text(text, quotations)
    _baseline_capture(j["build_id"], anchor, ui, captures)
    return review


def _selected_profile(snapshot, library, selection):
    allowed = {"task_id", "scenario_id", "source_persona_id", "baseline_observation_id", "criteria", "severity", "severities"}
    if not isinstance(selection, dict) or set(selection) - allowed:
        refuse("Unsupported persona attachment binding fields.")
    task_id = selection.get("task_id")
    if not matches(ID, task_id) or task_id not in snapshot["rows"]:
        refuse("Select a task that belongs to the current swarm snapshot.")
    row = snapshot["rows"][task_id]
    if (not row["result"] or row["status"] not in ("failed", "passed") or not row["current_binding_valid"]
            or row["resource_quarantined"]):
        refuse("Only current observed passed or failed attempts with revalidated receipts can attach.")
    # The locked swarm snapshot just validated this current revision and its PRD/research binding.
    return library.get(snapshot["state"]["product_id"], row["persona_id"], row["binding"]["revision"], revalidate=False)


def _project(snapshot, record, bundle, selection, revision, reviews, captures, quotations):
    task_id = selection["task_id"]
    row = snapshot["rows"][task_id]
    records = bundle["records"]
    def lookup(collection, key):
        if not matches(ID, key):
            refuse("Each selected bundle scenario and baseline UI observation needs its exact ID.")
        result = next((r for r in records[collection] if r["id"] == key), None)
        if result is None:
            refuse("Selected scenario or UI observation is absent from the bundle.")
        return result
    scenario = lookup("scenarios", selection.get("scenario_id"))
    anchor = lookup("observations", selection.get("baseline_observation_id"))
    ui = lookup("runs", anchor["run_id"])
    state = snapshot["state"]
    entry = snapshot["entries"][task_id]
    task = entry["task"]
    binding = row["binding"]
    origin = record["provenance"].get("research_export")
    source = selection.get("source_persona_id", row["persona_id"])
    handoff = state.get("scale_reproduction")
    same_goal = scenario.get("task") == task["goal"]
    if handoff is not None:
        # The worker checklist remains part of the paired journey. Only the
        # original goal verified at preparation can name the UI scenario.
        from .scale_handoff import matches_scenario_goal
        same_goal = (matches_scenario_goal(task["goal"], scenario.get("task"))
                     and digest(scenario["task"]) == handoff["scenario_goal_sha256"])
    if (source != scenario.get("persona_id") or source != (origin["source_persona_id"] if origin else row["persona_id"])
            or not same_goal):
        refuse("Scenario must match the selected verified source persona and recorded task goal.")
    motivation = record["provenance"]["claim_ids"]
    if origin:
        original = next((item for item in record["profile"]["research_scenarios"] if item["id"] == scenario["id"]), None)
        if not original or any(original[k] != scenario[k] for k in original.keys() & scenario.keys()):
            refuse("Scenario does not belong to the saved research projection.")
        motivation = original["motivation_claim_ids"]
    elif motivation and not set(scenario.get("motivation_claim_ids", [])) <= set(motivation):
        refuse("The directly authored scenario cites a claim outside this persona's research binding.")
    deadline = record["review_after"]
    valid_until = record["provenance"].get("research", {}).get("valid_until")
    if valid_until:
        deadline = min(deadline, timestamp(valid_until).timestamp())
    if (ui["scenario_id"] != scenario["id"] or ui.get("status") != "completed" or "persona_journey" in ui
            or anchor.get("epistemic_status") != "observed" or not ui.get("surface_ref")
            or ui.get("build_id", state["build"]["id"]) != state["build"]["id"]
            or ui.get("build_sha256", state["build"]["sha256"]) != state["build"]["sha256"]
            or ui.get("product_id", state["product_id"]) != state["product_id"]
            or ui.get("code_revision", revision) != revision):
        refuse("Bind the independent, observed baseline UI run on this exact scenario and build.")
    if handoff is not None:
        if ("scale_reproduction_sha256" in anchor or any((r.get("persona_journey") or {}).get("baseline_observation_id") == anchor["id"]
                for r in records["runs"])):
            refuse("Select a fresh independent observation for this queue reproduction.")
        anchor["scale_reproduction_sha256"] = digest(handoff)
    j = dict(product_id=state["product_id"], task_id=task_id, attempt=row["attempts"], status=row["status"],
             claimed_at_epoch=comparison.claimed_at_epoch(entry, state),
             persona_id=row["persona_id"], persona_revision=binding["revision"], source_persona_id=source,
             profile_sha256=binding["profile_sha256"], prd_sha256=binding["prd_sha256"],
             scenario_id=scenario["id"], baseline_run_id=ui["id"], baseline_observation_id=anchor["id"],
             scenario_sha256=digest(scenario), baseline_observation_sha256=digest(anchor),
             build_id=state["build"]["id"], build_sha256=state["build"]["sha256"], code_revision=revision,
             state_sha256=snapshot["state_sha256"], task_ids_sha256=digest(sorted(snapshot["rows"])),
             receipt_sha256=digest(entry["receipt"]), journey_sha256=digest({k: task.get(k) for k in comparison.JOURNEY_FIELDS}),
             review_after=deadline, requirement_ids=sorted(task["requirement_ids"]), criteria=_criteria(snapshot, task, quotations))
    for existing in records["runs"]:
        other = existing.get("persona_journey")
        if other and other["baseline_run_id"] == ui["id"] and any(other[k] != j[k] for k in
                ("product_id", "build_id", "build_sha256", "code_revision", "prd_sha256")):
            refuse("Conflicting persona builds, scoped revisions or PRDs for the same UI baseline.")
    rid = run_id(j)
    run = dict(id=rid, scenario_id=scenario["id"], status="completed", persona_journey=j)
    errors = run_errors(run)
    if errors:
        refuse(errors[0])
    observed = {f"{c['kind']}.{c['index']}": c for c in j["criteria"] if c["status"] in ("failed", "passed")}
    selected = selection.get("criteria", list(observed))
    if (not isinstance(selected, list) or not selected or any(not isinstance(k, str) or k not in observed for k in selected)
            or len(set(selected)) != len(selected)):
        refuse("Select unique criteria with current, observed evidence on this task.")
    failed = {k for k in selected if observed[k]["status"] == "failed"}
    if handoff is not None:
        key = handoff["criterion"]
        if (handoff["scenario_id"] != scenario["id"] or selected != [key] or key not in failed
                or digest(observed[key]["description"]) != handoff["criterion_sha256"]
                or sorted(handoff["requirement_ids"]) != observed[key]["requirement_ids"]
                or digest(ui["surface_ref"]) != handoff["surface_sha256"]
                or any(ui.get(k) != j[k] for k in ("product_id", "build_id", "build_sha256", "code_revision"))
                or not ui.get("started_at") or timestamp(ui["started_at"]).timestamp() < state["created_at"]):
            refuse("The handoff needs the selected failure reproduced independently on its fresh, matching product UI baseline.")
        _baseline_capture(j["build_id"], anchor, ui, captures)
    if j["status"] == "failed" and not failed:
        refuse("Select at least one observed failed criterion for a failed journey.")
    levels = selection.get("severities")
    if "severity" in selection:
        if levels is not None or not failed:
            refuse("Supply a severity only for an observed failed criterion.")
        levels = dict.fromkeys(failed, selection["severity"])
    if levels is None and not failed:
        levels = {}
    if not isinstance(levels, dict) or set(levels) != failed or any(s not in ("P0", "P1", "P2", "P3") for s in levels.values()):
        refuse("Host-reviewed severity P0–P3 is required for each failed criterion.")
    records["runs"].append(run)
    for key in selected:
        c = observed[key]
        oid = f"{rid}.obs.{key}"
        records["observations"].append(dict(id=oid, run_id=rid, epistemic_status="observed", result=c["observation"],
                                             persona_criterion={k: c[k] for k in ("kind", "index")}))
        if key in failed:
            if not c["requirement_ids"]:
                refuse("A failed criterion needs a recorded PRD requirement mapping before attachment.")
            fid = f"{rid}.finding.{key}"
            finding = dict(id=fid, scenario_id=scenario["id"], observation_ids=[oid, anchor["id"]],
                           epistemic_status="observed", verification_status="verified", severity=levels[key],
                           requirement_ids=c["requirement_ids"], summary=c["observation"])
            if motivation:
                finding["claim_ids"] = list(motivation)
            if levels[key] in ("P0", "P1"):
                finding["second_pass"] = _priority(j, fid, anchor, ui, reviews, captures, quotations)
            records["findings"].append(finding)
    return rid


def attach(library, args):
    root = comparison._existing_run(args.run)
    bundle = parse_json(read_bytes(args.bundle))
    if validate_bundle(bundle):
        refuse("Input must be a valid current ux-evidence-bundle.v1.")
    rows = read_json(args.binding)
    if not isinstance(rows, list) or not 1 <= len(rows) <= 128 or not matches(HASH, args.code_revision):
        refuse("Select 1–128 tasks and the actual scoped baseline code revision SHA-256.")
    if not matches(ID, args.product) or bundle.get("product_id", args.product) != args.product:
        refuse("Bundle and source product identities must match.")
    for run in bundle["records"]["runs"]:
        if "persona_journey" in run and (run_errors(run) or run["persona_journey"]["product_id"] != args.product):
            refuse("Bundle already contains an invalid persona run or another product's journey.")
    reviews = _second_pass_records(read_json(args.second_pass) if args.second_pass else None)
    captures = []
    for path in args.capture:
        raw = read_bytes(path)
        png.decode(raw, max_pixels=16_000_000)
        captures.append((safe_path(path), byte_digest(raw)))
    # Library's inspection guard also makes its existing validation use ResearchView and shared locks.
    inspected = copy.copy(library)
    inspected.reference_guard = library.reference_guard or research_attachment.inspect_reference
    with Store(root, read_only=True), ExitStack() as research_locks:
        snapshot = comparison._snapshot(root, inspected)
        if snapshot["state"]["product_id"] != args.product:
            refuse("Selected run belongs to a different product.")
        snapshot["state_sha256"] = digest(snapshot["state"])
        profiles = [_selected_profile(snapshot, inspected, selection) for selection in rows]
        out, research_roots, quotations = research_attachment.prepare(bundle, profiles, rows, research_locks)
        ids = [_project(snapshot, profile, out, selection, args.code_revision, reviews, captures, quotations)
               for profile, selection in zip(profiles, rows)]
        record_ids = [row["id"] for group in out["records"].values() for row in group]
        if len(record_ids) != len(set(record_ids)) or reviews or validate_bundle(out):
            refuse("Attachment has conflicting records, unrelated reviews or invalid bundle evidence.")
        if any(r["persona_journey"]["review_after"] <= library.clock() for r in out["records"]["runs"] if r["id"] in ids):
            refuse("A selected persona or its research expired before attachment.")
        sha = write_new(args.out, out, [library.root, root, *research_roots])
    return dict(persona_run_ids=ids, bundle_sha256=sha)


def export_comparison(result, args):
    if (not result["tasks"] or not result["build_changed"] or not matches(ID, args.replay_id)
            or not all(matches(HASH, x) for x in (args.code_revision, args.baseline_code_revision))
            or args.code_revision == args.baseline_code_revision):
        refuse("A loop receipt requires a complete paired comparison, changed build bytes and two distinct scoped revisions plus replay ID.")
    receipt = dict(schema_version="ux-persona-loop-comparison.v1", kind="persona_comparison", comparison_complete=True,
                   product_id=result["product_id"], replay_id=args.replay_id, tasks=[])
    for side, rev in (("baseline", args.baseline_code_revision), ("candidate", args.code_revision)):
        source = result["source_runs"][side]
        receipt[side] = dict(build_id=source["build"]["id"], build_sha256=source["build"]["sha256"],
                             state_sha256=source["state_sha256"], code_revision=rev)
    for task in result["tasks"]:
        if not task["comparable"] or not task["criteria"]:
            refuse("An unpaired or unobserved journey cannot produce a loop comparison.")
        binding = task["binding"]
        pair = dict(task_id=task["task_id"], persona_id=binding["persona_id"], persona_revision=binding["revision"],
                    profile_sha256=binding["profile_sha256"], prd_sha256=binding["prd_sha256"],
                    journey_sha256=task["journey_sha256"], criteria=[])
        for side in ("baseline", "candidate"):
            pair[side] = dict(status=task[side + "_status"], attempt=task["attempts"][side],
                              receipt_sha256=task["receipt_sha256"][side], claimed_at_epoch=task["claimed_at_epoch"][side])
        for c in task["criteria"]:
            if c["change"] == "not_compared" and not same_untriggered_recovery(c):
                refuse("Missing or inconsistently triggered recovery/success evidence in the paired journeys.")
            pair["criteria"].append(dict(kind=c["kind"], index=c["index"], description_sha256=digest(c["description"]),
                                         baseline=criterion_proof(c["baseline"]), candidate=criterion_proof(c["candidate"])))
        receipt["tasks"].append(pair)
    sha = write_new(args.loop_receipt, receipt, [args.library, args.baseline, args.run])
    return dict(kind=receipt["kind"], sha256=sha, replay_id=args.replay_id, comparison_complete=True)
