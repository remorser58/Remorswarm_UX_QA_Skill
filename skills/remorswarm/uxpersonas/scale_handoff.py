"""Prepare one unclaimed classic journey from a current queue failure. No dispatch."""
from __future__ import annotations

import copy
import json
import re
from contextlib import ExitStack
from pathlib import Path

from uxloop.persona import ID, matches
from uxresearch.canonical import EngineError, byte_digest, canonical, digest, loads
from uxresearch.privacy import profile_href
from uxresearch.storage import Store, read_bytes, safe_path
from . import swarm
from .library import Library
from .research_access import ReferenceScope, ResearchView
from .research_attachment import LOCAL_PATH
from .scale_report import _library_view, _receipt


def refuse(reason):
    raise EngineError("scale_handoff", reason)


def matches_scenario_goal(worker_goal, scenario_goal):
    return isinstance(scenario_goal, str) and (worker_goal == scenario_goal
        or worker_goal.startswith(scenario_goal + "\n\n기준별 필수 단계 체크리스트:\n"))


def _current_failure(queue, job, criterion, surface):
    # Read this job as a single snapshot. A full current_report also opens the
    # source paths of other jobs, which the caller has not selected for review.
    queue.audit_events()
    queue.audit_operations()
    with queue._db() as db:
        db.execute("BEGIN")
        row = db.execute("SELECT * FROM jobs WHERE id=?", (job["id"],)).fetchone()
        if row is not None and row["result"] is not None:
            event = dict(job_id=job["id"], result_sha256=row["result_sha"], mode=queue.plan["mode"])
            if not db.execute("SELECT 1 FROM events WHERE kind='session_completed' AND body=?",
                              (canonical(event).decode(),)).fetchone():
                refuse("The selected result differs from the original completion event.")
        replies = {"obs-" + r["slot"]: json.loads(r["reply"])["result"] for r in db.execute(
            "SELECT slot,reply FROM operations WHERE job_id=? AND kind='tool' AND state='done'", (job["id"],))}
    if row is None or row["status"] not in {"complete", "blocked", "cancelled"}:
        refuse("Select a finished or stopped job with retained evidence. Resolve active or uncertain execution first.")
    checkpoint = json.loads(row["checkpoint"])
    result = json.loads(row["result"]) if row["result"] else None
    if digest(checkpoint) != row["checkpoint_sha"] or (result is not None and digest(result) != row["result_sha"]):
        refuse("The selected job's result or checkpoint changed.")
    receipt = result["receipt"] if result is not None else checkpoint.get("receipt_preview")
    selected = dict(job_id=job["id"], first_judgment_sha256=checkpoint.get("first_judgment_sha256"))
    if _receipt(queue, selected, receipt, result, checkpoint) != "failed":
        refuse("The selected job has no current evidence-backed failure.")
    failed = next((c for c in receipt["criteria"] if f"{c['kind']}.{c['index']}" == criterion), None)
    if not failed or failed["status"] != "failed":
        refuse("Select the exact observed failed success or recovery criterion.")
    task = job["task"]
    slot = {k: failed[k] for k in ("kind", "index")}
    requirements = [r["requirement_id"] for r in task.get("requirement_coverage", [])
                    if any(slot in ob["criterion_refs"] for ob in r["obligations"])]
    if not requirements:
        refuse("The failed criterion has no authored PRD obligation mapping.")
    artifacts = {a["id"]: a for a in receipt["artifacts"] if a["id"] in failed["evidence_ids"]}
    root = queue.root / "sessions" / job["id"]
    scope = root / "evidence" / task["id"] / "1"
    # Only the selected criterion's own original logs and their same-observation
    # PNGs may identify the surface. Never project log text, paths or raw URLs.
    saved_observations = {o["id"]: o for o in checkpoint["observations"]}
    surfaces = []
    checked_failures = []
    for log in artifacts.values():
        if log["kind"] != "execution_log":
            continue
        raw = read_bytes(root / log["path"], root=scope, private=True)
        if byte_digest(raw) != log["sha256"]:
            refuse("A cited observation log changed during review.")
        envelope = loads(raw)
        obs = envelope["observation"]
        saved = saved_observations.get(obs["id"], {})
        reply = replies.get(obs["id"], {})
        if (envelope["schema_version"] != "ux-agent-observation.v1" or envelope["context_id"] != row["context_id"]
                or envelope["binding"] != job["binding"] or log not in saved.get("artifacts", [])
                or obs != {k: v for k, v in saved.items() if k != "artifacts"}
                or any(reply.get(k) != obs[k] for k in ("text", "facts", "checks"))
                or [a["sha256"] for a in reply.get("captures", [])] != [a["sha256"] for a in obs["captures"]]):
            refuse("A cited observation does not match the selected session checkpoint.")
        if not any(a["kind"] == "screenshot" and artifacts.get(a["id"]) == a for a in obs["captures"]):
            refuse("The failed criterion needs a capture from each cited observation.")
        url = obs["facts"].get("url")
        surfaces.append(url)
        if any(c["kind"] == slot["kind"] and c["index"] == slot["index"] and c["status"] == "failed" for c in obs["checks"]):
            checked_failures.append(url)
    # A multi-step model judgment cannot identify a failure route among several
    # pages unless a native failure actually identifies the reviewed checkpoint.
    matched = all(url == surface for url in surfaces)
    if checked_failures or result is None:
        matched = surface in checked_failures
    if not surfaces or not matched:
        refuse("The selected failure needs a cited capture and observation log on the exact reviewed surface.")
    provenance = queue.plan.get("tool_provenance", "unspecified")
    if provenance not in {"authored_fixture", "reviewed_host_tools", "owned_browser", "unspecified"}:
        refuse("The selected queue has an unsupported tool evidence origin.")
    return dict(plan_sha256=queue.plan_sha256, job_id=job["id"], source_mode=queue.plan["mode"],
                source_task_sha256=digest(task), tool_provenance=provenance,
                job_status=row["status"], operational_completed=bool(row["status"] == "complete" and result
                    and result["operational_completed"] is True), receipt_sha256=digest(receipt),
                criterion=criterion, requirement_ids=requirements, criterion_sha256=digest(task[failed["kind"] + "_criteria"][failed["index"]]),
                surface_sha256=digest(surface), evidence=[dict(kind=a["kind"], sha256=a["sha256"]) for a in artifacts.values()],
                source_criteria=[{k: c[k] for k in ("kind", "index", "status")} for c in receipt["criteria"]])


def prepare(queue, args):
    plan = queue.plan
    library_path, prd, build = (safe_path(p) for p in (args.library, args.prd, args.build_artifact))
    if (plan["product_id"] != args.product or plan["library_path"] != str(library_path)
            or plan["build"]["artifact_path"] != str(build) or args.job not in queue.jobs):
        refuse("Select the reviewed product, library, build artifact and job from the same queue.")
    if not matches(ID, args.scenario):
        refuse("Select the reviewed product UI scenario by its exact ID.")
    if (not re.fullmatch(r"https?://[A-Za-z0-9.-]+(?::[0-9]{1,5})?(?:/[A-Za-z0-9._~/-]*)?", args.surface)
            or any(part in {".", ".."} for part in args.surface.split("/")) or LOCAL_PATH.search(args.surface)
            or profile_href(args.surface) or swarm.clean(args.surface) != args.surface):
        refuse("Review an explicit privacy-safe HTTP surface without credentials, query, fragment or personal locator.")
    research = safe_path(args.reviewed_research_run) if args.reviewed_research_run else None
    output = safe_path(args.baseline_out)
    protected = [library_path, queue.root, prd.parent, build.parent, Path(__file__).resolve().parents[1]]
    if research:
        protected.append(research)
    if any(output.is_relative_to(p) for p in protected):
        refuse("Choose a fresh reproduction directory outside product inputs, Library, queue, research and installation.")
    job = queue.jobs[args.job]
    scope = ReferenceScope(dict(source=str(prd.parent), inputs=[prd.name]), [str(research)] if research else [])
    if not library_path.is_dir() or library_path.stat().st_mode & 0o077:
        refuse("Use the original private persona library.")
    library = Library(library_path, reference_guard=scope)
    with _library_view(library), ExitStack() as locks:
        profile = library.get(args.product, job["task"]["persona_id"], job["binding"]["revision"], revalidate=False)
        if profile["context"]["prd_path"] != str(prd) or (profile["provenance"]["mode"] == "gated_research") != bool(research):
            refuse("The selected persona needs its exact reviewed PRD and research scope.")
        if research:
            if profile["provenance"]["research"]["run"] != str(research):
                refuse("The reviewed research run differs from the selected persona's source.")
            research_lock = locks.enter_context(Store(research, read_only=True))
        binding, profile = swarm._binding(library, args.product, job["task"], expected=job["binding"])
        swarm._build(plan["build"])
        origin = _current_failure(queue, job, args.criterion, args.surface)
        task = copy.deepcopy(job["task"])
        # The recorded worker goal includes its executable checklist. Keep the
        # whole journey intact and separately bind the original scenario title.
        goal = task["goal"]
        if matches_scenario_goal(goal, plan["goal"]):
            goal = plan["goal"]
        provenance = profile["provenance"]
        exported = provenance.get("research_export")
        if exported:
            from .research_intake import _snapshot
            _snapshot(ResearchView(research), research_lock,
                      dict(bundle_id=exported["qa_bundle_id"], sha256=exported["packet_sha256"]))
            if not any(s["id"] == args.scenario and s["task"] == goal for s in profile["profile"]["research_scenarios"]):
                refuse("The chosen exported scenario must be this persona's exact recorded goal.")
        origin.update(schema_version="ux-scale-reproduction.v1", scenario_id=args.scenario, scenario_goal_sha256=digest(goal),
                      source_persona_id=exported["source_persona_id"] if exported else task["persona_id"],
                      basis=provenance["mode"], research_gate_sha256=(provenance.get("research") or {}).get("process_input_sha256"))
        # Fresh isolation labels keep the original queue's owned resources separate.
        suffix = digest([origin, str(output)])[:24].translate(str.maketrans("0123456789abcdef", "abcdefghijklmnop"))
        task.update(id="repro-" + suffix, data_namespace="data-" + suffix, resource_id="resource-" + suffix)
        state = swarm._prepare_plan(library, dict(schema_version=swarm.SCHEMA, product_id=args.product, build=plan["build"],
                    max_attempts=1, max_parallel=1, lease_seconds=300, tasks=[task]))
        state["scale_reproduction"] = origin
        swarm._create_plan(output, state)
    return dict(status="pending_independent_baseline", product_id=args.product, task_id=task["id"], **binding,
                build_sha256=plan["build"]["sha256"], source=origin, product_ready=False, real_user_evidence=False,
                next_action="Independently exercise the pending classic journey and observe its failed UI baseline on the reviewed surface. Attach the reproduced criterion with the original UI capture, then replay the same journey on the changed build.")
