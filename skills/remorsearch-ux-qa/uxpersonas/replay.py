"""Prepare a new build's journeys from verified prior evidence; never execute them."""
from __future__ import annotations

import copy
from contextlib import ExitStack
from pathlib import Path
import re
import shlex
import sys

from uxloop import persona as loop_persona
from uxloop.evidence import Evidence
from uxloop.io import ContractError, GateStop
from uxloop.rounds import current_round, require_matrix, revision
from uxloop.storage import load as load_checkpoint, lock as loop_lock
from uxresearch.canonical import EngineError, byte_digest, canonical, digest
from uxresearch.storage import Store, atomic, read_bytes, read_json, safe_path
from . import swarm
from .comparison import JOURNEY_FIELDS, LIMIT_FIELDS, _existing_run, _snapshot

ORIGIN_SCHEMA = "ux-persona-replay-origin.v1"
INDEX_SCHEMA = "ux-persona-replay-index.v1"
ROUND_ORIGIN_SCHEMA = "ux-persona-round-replay-origin.v1"
ROUND_INDEX_SCHEMA = "ux-persona-round-replay-index.v1"
LIMITATIONS = swarm.LIMITATIONS + [
    "Replay prepares pending work only; it does not execute journeys or copy previous observations.",
    "Starting-state equivalence and isolation are host attestations, not independently verified facts or permission grants.",
    "Generated resource identifiers preserve sharing groups but do not create, reset or inspect actual fixtures.",
    "Duplicate prevention covers this library's replay command, not manually authored plans or remote side effects.",
]


def _fail(code, reason, next_step="Preserve existing runs and correct the replay input."):
    raise EngineError(code, reason, next_step=next_step)


def _hash(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value):
        _fail("replay_integrity", "Replay provenance contains an invalid digest.")
    return value


def _key(baseline, candidate_sha256, round_binding=None):
    # A different checkpoint, round label or isolation alias cannot mint another slot.
    identity = dict(baseline_run=str(baseline), candidate_sha256=candidate_sha256)
    if round_binding is not None:
        identity["round_number"] = round_binding["number"]
    return digest(identity)


def _check_round(binding):
    if (not isinstance(binding, dict) or set(binding) != {"goal_id", "scope_sha256", "round_id", "number"}
            or not all(loop_persona.matches(loop_persona.ID, binding[k]) for k in ("goal_id", "round_id"))
            or type(binding["number"]) is not int or not 2 <= binding["number"] <= 10):
        _fail("replay_integrity", "The replay round binding is invalid.")
    _hash(binding["scope_sha256"])


def _journey_digest(state):
    return digest(dict(
        product_id=state["product_id"],
        limits={key: state[key] for key in LIMIT_FIELDS},
        tasks=[dict(id=entry["task"]["id"], binding=entry["binding"],
                    journey={key: entry["task"].get(key) for key in JOURNEY_FIELDS})
               for entry in sorted(state["tasks"], key=lambda e: e["task"]["id"])],
    ))


def validate_origin(state):
    """Lineage is audit provenance, never an execution authority or a result."""
    origin = state["replay_origin"]
    fields = {"schema_version", "baseline_run", "baseline_state_sha256", "baseline_build",
              "candidate_sha256", "journey_sha256", "replay_key", "isolation"}
    schema = origin.get("schema_version") if isinstance(origin, dict) else None
    if schema == ROUND_ORIGIN_SCHEMA:
        fields.add("loop_round")
        _check_round(origin.get("loop_round"))
    if schema not in (ORIGIN_SCHEMA, ROUND_ORIGIN_SCHEMA) or set(origin) != fields:
        _fail("replay_integrity", "Replay provenance has an unsupported shape.")
    for key in ("baseline_state_sha256", "candidate_sha256", "journey_sha256", "replay_key"):
        _hash(origin[key])
    baseline = Path(swarm.text(origin["baseline_run"]))
    if not baseline.is_absolute() or ".." in baseline.parts or str(baseline) != origin["baseline_run"]:
        _fail("replay_integrity", "Replay baseline identity is not an absolute normalized path.")
    build = origin["baseline_build"]
    if not isinstance(build, dict) or set(build) != {"id", "sha256"}:
        _fail("replay_integrity", "Replay baseline build is invalid.")
    swarm.ident(build["id"])
    _hash(build["sha256"])
    isolation = origin["isolation"]
    if (not isinstance(isolation, dict)
            or set(isolation) != {"id", "starting_state_confirmed", "isolated_resources_confirmed", "verification"}
            or isolation["starting_state_confirmed"] is not True
            or isolation["isolated_resources_confirmed"] is not True
            or isolation["verification"] != "host_attestation_only"):
        _fail("replay_integrity", "Replay host attestations are missing or invalid.")
    swarm.ident(isolation["id"])
    if swarm.clean(isolation["id"]) != isolation["id"]:
        _fail("replay_integrity", "Use a synthetic isolation identifier.")
    if (origin["candidate_sha256"] != state["build"]["sha256"]
            or build["sha256"] == state["build"]["sha256"] or build["id"] == state["build"]["id"]
            or origin["journey_sha256"] != _journey_digest(state)
            or origin["replay_key"] != _key(baseline, state["build"]["sha256"], origin.get("loop_round"))):
        _fail("replay_integrity", "Replay provenance does not match the bound build and journeys.")
    return origin


def _index_path(library, rounds):
    return safe_path(library.root / ("round-replay-index.json" if rounds else "replay-index.json"))


def _index(library, rounds=False):
    path = _index_path(library, rounds)
    schema = ROUND_INDEX_SCHEMA if rounds else INDEX_SCHEMA
    if not path.exists():
        return {"schema_version": schema, "entries": {}}
    envelope = read_json(path, private=True)
    state = envelope.get("state") if isinstance(envelope, dict) else None
    if (not isinstance(state, dict) or set(state) != {"schema_version", "entries"}
            or state["schema_version"] != schema or digest(state) != envelope.get("sha256")
            or not isinstance(state["entries"], dict) or len(state["entries"]) > 4096):
        _fail("replay_integrity", "The replay reservation index is invalid; nothing was reset.")
    fields = {"baseline_run", "candidate_sha256", "run_path", "intent_sha256"}
    if rounds:
        fields.add("loop_round")
    for key, entry in state["entries"].items():
        _hash(key)
        if not isinstance(entry, dict) or set(entry) != fields:
            _fail("replay_integrity", "The replay reservation entry is invalid.")
        if rounds:
            _check_round(entry["loop_round"])
        _hash(entry["candidate_sha256"])
        _hash(entry["intent_sha256"])
        for field in ("baseline_run", "run_path"):
            path = Path(swarm.text(entry[field]))
            if not path.is_absolute() or ".." in path.parts or str(path) != entry[field]:
                _fail("replay_integrity", "The replay reservation path is invalid.")
        if key != _key(entry["baseline_run"], entry["candidate_sha256"], entry.get("loop_round")):
            _fail("replay_integrity", "The replay reservation identity is invalid.")
    return state


def _save_index(library, state):
    raw = canonical(dict(state=state, sha256=digest(state)))
    if len(raw) > 16 * 1024 * 1024:
        _fail("replay_index_full", "The replay reservation index reached its storage bound.")
    atomic(_index_path(library, state["schema_version"] == ROUND_INDEX_SCHEMA), raw)


def _identifier(kind, isolation_id, key, original):
    # Letters-only digest avoids phone/account-like identifiers in privacy checks.
    suffix = digest([isolation_id, key, original])[:32].translate(
        str.maketrans("0123456789abcdef", "abcdefghijklmnop"))
    return "replay-" + kind + "-" + suffix


def _result(library, root, state, status):
    args = ["--library", str(library.root), "--run", str(root)]
    steps = [
        dict(action="claim", argv=["claim", *args, "--worker", "replay-worker"],
             note="Verify the assigned owned fixtures first. Save the returned claim privately and perform the journey."),
        dict(action="receipt-starter", argv=["receipt-starter", *args, "--claim", "private-claim.json"],
             note="This draft is not a result. Fill it with fresh actual observations and artifacts."),
        dict(action="record", argv=["record", *args, "--input", "private-receipt.json"],
             note="Repeat claim and record for every available journey; preserve lease and retry rules."),
        dict(action="report", argv=["report", *args], note="Inspect current observations and remaining work."),
        dict(action="compare", argv=["compare", *args, "--baseline", state["replay_origin"]["baseline_run"]],
             note="Compare only after new observations exist; no real-user effect is inferred."),
    ]
    counts = {name: sum(e["status"] == name for e in state["tasks"])
              for name in ("pending", "running", "passed", "failed", "blocked", "inconclusive", "skipped")}
    return dict(
        schema_version="ux-persona-replay.v1", status=status, run_path=str(root),
        task_count=len(state["tasks"]), persona_count=len({e["task"]["persona_id"] for e in state["tasks"]}),
        counts=counts, replay_origin=copy.deepcopy(state["replay_origin"]),
        assignments=[dict(task_id=e["task"]["id"], data_namespace=e["task"]["data_namespace"],
                          resource_id=e["task"]["resource_id"]) for e in state["tasks"]],
        next_steps=steps, product_ready=False, measured_ux_improvement=False, limitations=LIMITATIONS,
    )


def _load_round(locks, checkpoint):
    path = safe_path(checkpoint)
    state = load_checkpoint(path)
    workspace = safe_path(state["workspace"])
    for lock_path in (workspace / ".ux-loop" / "workspace.lock", path.with_suffix(".lock")):
        if not safe_path(lock_path).is_file():
            _fail("replay_checkpoint", "An existing loop checkpoint and its workspace locks are required.")
        locks.enter_context(loop_lock(lock_path))
    state = load_checkpoint(path)
    number, packet = state["iteration"], state["packet"]
    if (state["workspace"] != str(workspace) or number < 2 or state["phase"] != "replay"
            or state["status"] not in ("running", "interrupted", "blocked") or state["pending_intent"] is not None
            or state.get("rollback_events") or state.get("pending_rollback") or not state["applied_fixes"]):
        _fail("replay_checkpoint", "Fresh attempts require an applied fix and a later round awaiting replay.")
    current = current_round(state)
    if any(row["round_id"] == current["id"] for row in packet["replays"]):
        _fail("replay_checkpoint", "The current round already has an immutable replay.")
    transitions = [e for e in state["events"] if e["iteration"] == number and e["phase"] == "plan"
                   and e["from_phase"] == "replay" and e["from_status"] in ("failed", "unknown")]
    if len(transitions) != 1:
        _fail("replay_checkpoint", "The previous replay must have failed or been explicitly retried after unknown evidence.")
    scope = digest([state["run_id"], state["workspace"], state["evidence_root"], packet["goal"]])
    binding = dict(goal_id=packet["goal"]["id"], scope_sha256=scope, round_id=current["id"], number=number)
    return state, binding, transitions[0]["from_status"]


def _completed(snapshot):
    for tid, entry in snapshot["entries"].items():
        row = snapshot["rows"][tid]
        if (not row["current_binding_valid"] or entry["status"] not in {"passed", "failed"}
                or not isinstance(entry.get("receipt"), dict) or entry["receipt"]["outcome"] != entry["status"]
                or row["resource_quarantined"] or "settlement" in entry):
            _fail("replay_baseline_incomplete", "Every source journey must have a current validated passed or failed observation.",
                  "Finish or inspect the original run using its existing limits. Replay cannot resolve active, missing or uncertain execution.")


def _previous_reservation(entries, original, binding, root):
    if not original:
        _fail("replay_checkpoint", "A same-build round requires the original public replay reservation.")
    previous = original
    for item in entries.values():
        if (item["baseline_run"], item["candidate_sha256"]) != (original["baseline_run"], original["candidate_sha256"]):
            continue
        old = item["loop_round"]
        if old["scope_sha256"] != binding["scope_sha256"] or old["number"] > binding["number"]:
            _fail("replay_duplicate", "This candidate already has a reservation under a different goal or a later round.")
        if old["number"] < binding["number"] and old["number"] > previous.get("loop_round", {}).get("number", 0):
            previous = item
        if old["number"] != binding["number"] and root.is_relative_to(Path(item["run_path"])):
            _fail("replay_path", "Use a separate directory outside every prior attempt.")
    if root.is_relative_to(Path(original["run_path"])):
        _fail("replay_path", "Use a separate directory outside the original candidate run.")
    return previous


def _check_previous(state, prior_status, before, peer, reservation, build):
    prior = peer["state"]
    _completed(peer)
    source_hash = digest(before["state"])
    origin = prior.get("replay_origin", {})
    peer_spec = dict(schema_version=swarm.SCHEMA, product_id=prior["product_id"], build=prior["build"],
                     tasks=[entry["task"] for entry in prior["tasks"]], **{field: prior[field] for field in LIMIT_FIELDS})
    if (prior["build"] != build or origin.get("baseline_run") != str(before["root"])
            or origin.get("baseline_state_sha256") != source_hash or origin.get("loop_round") != reservation.get("loop_round")
            or reservation["intent_sha256"] != digest(dict(spec=peer_spec, origin=origin))
            or origin.get("journey_sha256") != _journey_digest(before["state"])):
        _fail("replay_conflict", "The previously reserved run must retain this exact source, candidate build and journeys.")
    packet = state["packet"]
    evidence = Evidence(packet, safe_path(state["evidence_root"]))
    journeys = loop_persona.applied_journeys(state, evidence).get(source_hash, {})
    if not any(j["status"] == "failed" and before["entries"][tid]["status"] == "failed"
               and j["receipt_sha256"] == digest(before["entries"][tid]["receipt"]) for tid, j in journeys.items()):
        _fail("replay_checkpoint", "The applied findings do not bind this failed baseline snapshot.")
    rev = revision(state)
    if rev != state["applied_fixes"][-1]["after_revision"]:
        _fail("replay_checkpoint", "The scoped source differs from the applied revision.")
    prior_round = packet["rounds"][state["iteration"] - 2]
    replay = next((r for r in packet["replays"] if r["round_id"] == prior_round["id"]), None)
    if replay is None:
        _fail("replay_checkpoint", "The preceding round has no identified replay.")
    require_matrix(packet, replay["run_ids"], "Previous replay")
    scenarios = {j["scenario_id"] for j in journeys.values()}
    peer_build = dict(build_id=build["id"], build_sha256=build["sha256"], code_revision=rev)
    for rid in replay["run_ids"]:
        ui = evidence.runs[rid]
        recorded = evidence.records["runs"][rid]
        if (ui["code_revision"] != rev or (ui["scenario_id"] in scenarios and any(
                recorded.get(k, value) != value for k, value in peer_build.items()))):
            _fail("replay_checkpoint", "The preceding UI replay used another scoped revision or candidate build.")
    comparisons = [evidence.payload(aid) for aid in replay.get("persona_comparison_artifact_ids", [])]
    comparisons = [p for p in comparisons if p.get("baseline", {}).get("state_sha256") == source_hash]
    if len(comparisons) != 1:
        _fail("replay_checkpoint", "The preceding replay must identify one comparison from the selected baseline.")
    p = comparisons[0]
    _, receipts = loop_persona.comparison_executions(p)
    expected = {tid: digest(entry["receipt"]) for tid, entry in peer["entries"].items()}
    source_build = before["state"]["build"]
    if (p.get("product_id") != prior["product_id"] or (p.get("replay_id") != replay["id"] and prior_status != "unknown")
            or any(p["baseline"] != dict(state_sha256=source_hash, code_revision=j["code_revision"],
                                         build_sha256=source_build["sha256"], build_id=source_build["id"]) for j in journeys.values())
            or p["candidate"] != dict(state_sha256=digest(prior), **peer_build)
            or receipts != expected):
        _fail("replay_checkpoint", "The preceding comparison does not identify the reserved attempts on this scoped build.")


def prepare(library, baseline_path, run_path, *, build_id, artifact_path, isolation_id,
            confirm_starting_state=False, confirm_isolation=False, loop_checkpoint=None):
    """Reserve and create one pending replay, or return its existing unchanged run."""
    library._state()  # Require the same exclusive Library context used by all CLI writers.
    if library.root.stat().st_mode & 0o077:
        _fail("unsafe_mode", "Replay requires a private existing persona library directory.")
    if confirm_starting_state is not True or confirm_isolation is not True:
        _fail("replay_confirmation", "Confirm equivalent starting conditions and owned fixture isolation.",
              "Review the starting data, device/input conditions and isolation, then supply both confirmation flags. These do not grant permissions.")
    swarm.ident(isolation_id)
    if swarm.clean(isolation_id) != isolation_id:
        _fail("replay_confirmation", "Use a synthetic isolation identifier.")
    artifact = safe_path(artifact_path)
    build = swarm._build(dict(id=build_id, artifact_path=str(artifact), sha256=byte_digest(read_bytes(artifact))))
    baseline, root = _existing_run(baseline_path), safe_path(run_path)
    if (root.is_relative_to(baseline) or baseline.is_relative_to(root)
            or root.is_relative_to(library.root) or library.root.is_relative_to(root)):
        _fail("replay_path", "Use a separate run directory outside the baseline and persona library.")
    if not root.parent.is_dir():
        _fail("replay_path", "The new run's parent directory must already exist.")
    with ExitStack() as locks:
        try:
            loop = _load_round(locks, loop_checkpoint) if loop_checkpoint is not None else None
            return _prepare_reserved(library, baseline, root, build, isolation_id, loop)
        except (ContractError, GateStop) as exc:
            _fail("replay_checkpoint", str(exc))


def _prepare_reserved(library, baseline, root, build, isolation_id, loop):
    index = _index(library)
    binding = loop[1] if loop else None
    key = _key(baseline, build["sha256"], binding)
    previous = None
    if loop:
        original = index["entries"].get(_key(baseline, build["sha256"]))
        index = _index(library, rounds=True)
        previous = _previous_reservation(index["entries"], original, binding, root)
    reservation = index["entries"].get(key)
    if reservation and reservation["run_path"] != str(root):
        _fail("replay_duplicate", "This baseline and candidate build already have a reserved replay destination.",
              "Use the original replay destination and its existing claim, retry or settlement flow; do not create a new budget.")
    if root.exists() and not reservation:
        _fail("run_exists", "Run folder already exists; no existing folder may be reused.")
    existing = root.exists()
    if binding and reservation and not existing:
        _fail("replay_incomplete", "The reserved round destination is missing. Its previous execution cannot be ruled out.")
    if existing and (not root.is_dir() or not all((root / name).is_file() for name in ("engine.lock", "swarm-state.json"))):
        _fail("replay_incomplete", "The reserved run was only partially created; its files were preserved.",
              "Inspect the original destination. Do not delete it, overwrite evidence or create a second replay to bypass uncertain state.")
    roots = [baseline] + ([root] if existing else [])
    if previous:
        roots.append(Path(previous["run_path"]))
    # Preflight every existing file before Store can create or chmod a lock.
    for path in roots:
        _existing_run(path)
        if path.stat().st_mode & 0o077:
            _fail("unsafe_mode", "Replay requires private existing run directories.")
    with ExitStack() as locks:
        for path in sorted(roots):
            locks.enter_context(Store(path))
        before = _snapshot(baseline, library)
        old = before["state"]
        if build["id"] == old["build"]["id"] or build["sha256"] == old["build"]["sha256"]:
            _fail("replay_build_unchanged", "Replay requires both a different build ID and different artifact bytes.")
        _completed(before)
        if previous:
            peer = _snapshot(Path(previous["run_path"]), library)
            _check_previous(loop[0], loop[2], before, peer, previous, build)
        tasks = []
        original_ids = {e["task"][field] for e in old["tasks"] for field in ("data_namespace", "resource_id")}
        for entry in old["tasks"]:
            task = copy.deepcopy(entry["task"])
            task["data_namespace"] = _identifier("n", isolation_id, key, task["data_namespace"])
            task["resource_id"] = _identifier("r", isolation_id, key, task["resource_id"])
            if task["data_namespace"] in original_ids or task["resource_id"] in original_ids:
                _fail("replay_isolation", "Generated isolation identifiers overlap the baseline.")
            tasks.append(task)
        spec = dict(schema_version=swarm.SCHEMA, product_id=old["product_id"], build=build, tasks=tasks,
                    **{field: old[field] for field in LIMIT_FIELDS})
        state = swarm._prepare_plan(library, spec)
        if any(new["binding"] != previous["binding"] for new, previous in zip(state["tasks"], old["tasks"])):
            _fail("stale_persona", "The replay must retain the exact validated persona versions.")
        state["replay_origin"] = dict(
            schema_version=ORIGIN_SCHEMA, baseline_run=str(baseline), baseline_state_sha256=digest(old),
            baseline_build={field: old["build"][field] for field in ("id", "sha256")},
            candidate_sha256=build["sha256"], journey_sha256=_journey_digest(state), replay_key=key,
            isolation=dict(id=isolation_id, starting_state_confirmed=True, isolated_resources_confirmed=True,
                           verification="host_attestation_only"),
        )
        if binding:
            state["replay_origin"].update(schema_version=ROUND_ORIGIN_SCHEMA, loop_round=binding)
        validate_origin(state)
        swarm._state_bytes(state)  # Check the final envelope limit before consuming a reservation.
        intent = dict(baseline_run=str(baseline), candidate_sha256=build["sha256"], run_path=str(root),
                      intent_sha256=digest(dict(spec=spec, origin=state["replay_origin"])))
        if binding:
            intent["loop_round"] = binding
        if reservation and reservation != intent:
            _fail("replay_conflict", "The reserved replay's immutable preparation inputs have changed.")
        if existing:
            current = _snapshot(root, library)["state"]  # Never expire a lease on an idempotent replay call.
            if (current.get("replay_origin") != state["replay_origin"]
                    or current["build"] != state["build"]
                    or [e["task"] for e in current["tasks"]] != tasks
                    or [e["binding"] for e in current["tasks"]] != [e["binding"] for e in state["tasks"]]
                    or any(current[field] != state[field] for field in LIMIT_FIELDS)):
                _fail("replay_conflict", "Existing replay does not match its original preparation; nothing was reset.")
            return _result(library, root, current, "existing")
        if not reservation:
            if len(index["entries"]) >= 4096:
                _fail("replay_index_full", "The replay reservation index reached its entry bound.")
            index["entries"][key] = intent
            _save_index(library, index)
        # Reservation first: an interrupted creation cannot mint a second attempt budget.
        # Legacy preparation can resume an absent path. A missing round run requires inspection.
        swarm._create_plan(root, state)
        return _result(library, root, state, "prepared")


def render_text(result):
    origin = result["replay_origin"]
    lines = [
        "Remorsearch: next-build journey replay",
        "Status: " + result["status"] + "; no journey was executed by this command.",
        f"Journeys: {result['task_count']}; persistent persona versions reused: {result['persona_count']}",
        "Current states: " + ", ".join(f"{name}={count}" for name, count in result["counts"].items() if count),
        "Run: " + result["run_path"], "Baseline: " + origin["baseline_run"],
        "Verify these owned fixture assignments before claim:",
    ]
    for assignment in result["assignments"]:
        lines.append("  " + assignment["task_id"] + ": " + assignment["data_namespace"] + " / " + assignment["resource_id"])
    scripts = Path(__file__).resolve().parents[1] / "scripts"
    launcher = scripts / "remorsearch.py"
    prefix = ([sys.executable, str(launcher), "personas"] if launcher.is_file()
              else [sys.executable, str(scripts / "ux_personas.py")])
    lines.extend(["", "Next steps (save claim/draft JSON privately; filenames below are placeholders):"])
    for step in result["next_steps"]:
        lines.extend(["  " + shlex.join(prefix + step["argv"]), "  " + step["note"]])
    lines.extend(["", *LIMITATIONS])
    return "\n".join(lines)
