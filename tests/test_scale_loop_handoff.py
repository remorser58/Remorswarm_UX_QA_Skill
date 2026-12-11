"""Offline product-image fixture, authored callbacks, real queue/claims/attachment/replay.

Each observer opens the selected build's pixels afresh. No browser, model service,
research acquisition or human participant is involved.
"""
import copy
import json
from datetime import datetime, timezone
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import _paths
import test_persona_research_intake as intake_fixture
from ergoqa import png
from test_persona_evidence_admission import command, research_fixture
from test_persona_library import profile_input
from uxloop.demo_factory import make_packet
from uxloop.evidence import Evidence
from uxloop.io import GateStop
from uxloop.persona import check_baseline, check_replay
from uxpersonas import swarm
from uxpersonas.agent_run import CallbackHost, Tool
from uxpersonas.cli import main as personas
from uxpersonas.library import Library
from uxpersonas.scale_entry import ScaleLimits, prepare_scale_goal
from uxpersonas.scale_run import execute_scale
from uxpersonas.swarm_providers import CallbackProvider, ProviderSpec
from uxresearch.canonical import byte_digest, canonical, digest
from uxresearch.storage import Store, atomic, read_json


SURFACE = "https://example.test/product"
GOAL = "Inspect the focus indicator on the action."
EXPECT = "The focus outline differs from the background."


def inspect_image(path):
    raw = path.read_bytes()
    image = png.decode(raw)
    visible = image.pixel(2, 2) != image.pixel(0, 0)
    return raw, "passed" if visible else "failed", (
        "The focus outline differs from its surround." if visible else "The focus outline matches its surround.")


def reply(request, result):
    return {**{k: request[k] for k in ("operation_id", "context_id", "request_sha256")},
            "trace_id": "fixture", "result": result}


class ScaleLoopHandoffTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.product = self.root / "product"
        self.product.mkdir()
        self.doc = profile_input(self.product)
        self.prd = self.product / "PRD.md"
        atomic(self.prd, EXPECT.encode())
        self.doc["context"].update(prd_sha256=byte_digest(self.prd.read_bytes()), requirements=[
            dict(id="R-FOCUS", source_anchor="Focus", excerpt=EXPECT)])
        self.doc["personas"][0].update(requirement_ids=["R-FOCUS"], goals=[GOAL])
        self.build = self.product / "baseline.png"
        self.fixed = self.product / "fixed.png"
        blank = png.new_image(390, 844, fill=(255, 255, 255, 255))
        ink = (0, 0, 0, 255)
        action = png.draw_rect(png.draw_rect(blank, 8, 8, 9, 1, ink), 12, 4, 1, 9, ink)
        atomic(self.build, png.encode(action))
        atomic(self.fixed, png.encode(png.draw_rect(action, 2, 2, 20, 14, ink)))
        self.library = self.root / "library"
        self.baseline = self.root / "reproduce"

    def gated_source(self):
        research, bundle, gate, gated = research_fixture(self.product)
        atomic(self.prd, EXPECT.encode())
        gated["context"] = self.doc["context"]
        gated["personas"][0].update(requirement_ids=["R-FOCUS"], goals=[GOAL])
        self.doc = gated
        return research, bundle, gate

    async def execute(self, *, interrupted=False, imported=False):
        async def model(request):
            observations = request["payload"]["observations"]
            if not observations:
                decision = dict(kind="tool", tool="inspect", arguments={}, decision="Inspect the focused action.")
            else:
                observation = observations[-1]
                status = observation["checks"][0]["status"]
                decision = dict(kind="final", judgment=dict(reason="Observed the authored image fixture.", criteria=[
                    dict(kind="success", index=0, status=status, observation=observation["text"], observation_ids=[observation["id"]]),
                    dict(kind="recovery", index=0, status="not_applicable", observation="No interaction failure occurred.", observation_ids=[])]))
            return {**reply(request, decision), "usage": dict(input_tokens=1, output_tokens=1)}

        async def observe(kind, request):
            if kind == "close":
                return reply(request, dict(stopped=True))
            raw, status, observation = inspect_image(self.build)
            atomic(Path(request["payload"]["evidence_path"]) / "private-capture.png", raw)
            return reply(request, dict(text=observation, facts=dict(url=SURFACE),
                checks=[dict(kind="success", index=0, status=status)],
                captures=[dict(path="private-capture.png", sha256=byte_digest(raw))]))

        host = CallbackHost(info=dict(name="authored-image", mode="fixture", model="authored", adapter_sha256="a" * 64,
                                      isolated_contexts=True, parallel_safe=False), call=observe)
        providers = {"fixture": CallbackProvider(ProviderSpec(key="fixture", protocol="fixture", model="authored"),
                                                model, mode="fixture", adapter_sha256="a" * 64)}
        with Library(self.library) as library:
            if not imported:
                library.import_profiles(self.doc)
            self.queue = prepare_scale_goal(library, self.root / "queue", providers, host, [Tool("inspect", EXPECT, {})],
                product_id="sample", target="authored visual fixture", goal=GOAL, reviewed=True,
                build=dict(id="before", artifact_path=str(self.build), sha256=byte_digest(self.build.read_bytes())),
                limits=ScaleLimits(parallel=1, turns=1 if interrupted else 3))
        report = await execute_scale(self.queue.root, providers, host, reviewed=True, max_idle_seconds=0)
        self.row, = report["tasks"]
        self.assertTrue(self.row["current_valid"], self.row)
        self.assertEqual(self.row["current_ux_outcome"], "failed")

    def handoff(self, *, expected=0, **overrides):
        selections = dict(library=self.library, prd=self.prd, build_artifact=self.build, product="sample",
            job=self.row["job_id"], criterion="success.0", surface=SURFACE, scenario="scenario-1", baseline_out=self.baseline)
        selections.update(overrides)
        args = [str(value) for key, val in selections.items() for value in ("--" + key.replace("_", "-"), val)]
        result = subprocess.run([sys.executable, str(_paths.SKILL / "scripts/ux_swarm.py"), "handoff", "--run",
                                 str(self.queue.root), "--format", "json", *args], capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, expected, result.stderr)
        payload = result.stderr if expected else result.stdout
        for private in (str(self.root), "private-capture.png", "lease_token", "credential_scope", GOAL):
            self.assertNotIn(private, payload)
        return json.loads(payload)

    def classic_observation(self, run):
        with Library(self.library) as library:
            claim = swarm.claim(library, run, "independent-observer")
            raw, status, observation = inspect_image(Path(claim["build"]["artifact_path"]))
            receipt = swarm.receipt_starter(library, run, claim)
            receipt.pop("drafting_guidance")
            receipt.update(schema_version="ux-persona-swarm-receipt.v1", outcome=status, reason=observation)
            for kind, filename, data in (("execution_log", "pixels", observation.encode()), ("screenshot", "focus", raw)):
                path = Path(claim["evidence_path"]) / filename
                atomic(path, data)
                receipt["artifacts"].append(dict(id=filename, kind=kind, path=str(path.relative_to(run)), sha256=byte_digest(data)))
            receipt["steps"].append(dict(action=GOAL, observation=observation, evidence_ids=["pixels", "focus"]))
            receipt["criteria"][0].update(status=status, observation=observation, evidence_ids=["pixels", "focus"])
            receipt["criteria"][1].update(status="not_applicable", observation="No recoverable interaction failure occurred.")
            return swarm.record(library, run, receipt)

    def persona_cli(self, *args, expected=0):
        code, result = command(personas, [args[0], "--library", self.library, *args[1:]])
        self.assertEqual(code, expected, result)
        return result

    async def test_observed_queue_failure_drives_independent_baseline_attach_and_replay(self):
        research, _, _ = self.gated_source()
        intake = intake_fixture.PersonaResearchIntakeTests()
        intake.root, intake.doc = self.root, self.doc
        mapping = intake.exported(research)
        intake.mapping["personas"][0]["requirement_ids"] = ["R-FOCUS"]
        atomic(mapping, canonical(intake.mapping))
        self.persona_cli("import-research", "--research-run", research, "--input", mapping)
        scenario = intake.packet["records"]["scenarios"][0]
        await self.execute(imported=True)
        history = self.queue.report()
        self.handoff(expected=2, reviewed_research_run=research, scenario="unrelated-scenario")
        prepared = self.handoff(reviewed_research_run=research, scenario=scenario["id"])
        self.assertTrue(prepared["source"]["operational_completed"])
        self.assertEqual(prepared["source"]["source_criteria"][-1]["status"], "not_applicable")
        self.assertFalse(prepared["product_ready"])
        task = prepared["task_id"]
        self.assertNotEqual(task, self.row["job_id"])
        state = read_json(self.baseline / "swarm-state.json")["payload"]
        self.assertEqual(state["tasks"][0]["task"]["goal"], self.queue.jobs[self.row["job_id"]]["task"]["goal"])
        self.assertEqual(state["tasks"][0]["binding"], self.queue.jobs[self.row["job_id"]]["binding"])
        self.assertEqual(state["tasks"][0]["attempts"], 0)
        self.assertNotIn("receipt", state["tasks"][0])
        self.assertFalse((self.queue.root / "swarm-state.json").exists())
        self.assertEqual(self.classic_observation(self.baseline)["status"], "failed")

        evidence_dir = self.root / "ui"
        packet = make_packet(evidence_dir)
        bundle = intake.packet
        rec = bundle["records"]
        for ui_run in packet["bundle"]["records"]["runs"]:
            rec["runs"].append(dict(ui_run, scenario_id=scenario["id"]))
        packet["scenarios"][0]["id"] = scenario["id"]
        rec["observations"].append(dict(id="observation-1", run_id="baseline-1", epistemic_status="observed"))
        before, after = [digest({"focus.png": byte_digest(path.read_bytes())}) for path in (self.build, self.fixed)]
        for run, revision in zip(packet["browser_runs"], (before, after)):
            run.update(code_revision=revision, scenario_id=scenario["id"], scenario_digest=digest(packet["scenarios"][0]))
        ui = rec["runs"][0]
        start = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        raw, outcome, observed = inspect_image(self.build)
        capture = evidence_dir / "artifacts" / "independent.png"
        atomic(capture, raw)
        captured = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        ui.update(product_id="sample", build_id="before", build_sha256=byte_digest(raw), code_revision=before,
                  started_at=start, ended_at=captured)
        rec["observations"][0].update(result=observed, receipt=dict(artifact_path="artifacts/independent.png",
            sha256=byte_digest(raw), captured_at=captured, surface_url=SURFACE, build_id="before",
            device=packet["browser_runs"][0]["environment"]["device"], quoted_ui_text="+"))
        art = next(a for a in packet["artifacts"] if a["id"] == packet["visual_checks"][0]["actual_artifact_id"])
        art.update(path="artifacts/independent.png", sha256=byte_digest(raw), created_at=captured)
        packet["browser_runs"][0].update(started_at=start, ended_at=captured, outcome=outcome, reason=observed)
        binding = self.root / "binding.json"
        atomic(binding, canonical([dict(task_id=task, scenario_id=scenario["id"], baseline_observation_id="observation-1",
            criteria=["success.0"], severity="P2", source_persona_id=prepared["source"]["source_persona_id"])]))
        bundle_file, out = self.root / "bundle.json", self.root / "attached.json"
        args = ("attach", "--run", self.baseline, "--product", "sample", "--binding", binding,
                "--bundle", bundle_file, "--code-revision", before, "--out", out, "--capture", capture)
        for field, wrong in (("surface_ref", "https://example.test/another"), ("started_at", "2020-01-01T00:00:00Z")):
            original = ui[field]
            ui[field] = wrong
            atomic(bundle_file, canonical(bundle))
            self.persona_cli(*args, expected=2)
            self.assertFalse(out.exists())
            ui[field] = original
        atomic(bundle_file, canonical(bundle))
        attached = self.persona_cli(*args)
        packet["bundle"] = read_json(out)
        fid = packet["bundle"]["records"]["findings"][-1]["id"]
        packet["rounds"][0]["persona_run_ids"] = attached["persona_run_ids"]
        packet["fixes"][0]["finding_ids"] = [fid]
        self.assertEqual(packet["bundle"]["records"]["findings"][-1]["claim_ids"], self.doc["personas"][0]["claim_ids"])
        check_baseline(Evidence(packet, evidence_dir), packet["rounds"][0], before)
        for change in ("visual", "marker", "identity"):
            modified = copy.deepcopy(packet)
            records = modified["bundle"]["records"]
            if change == "visual":
                modified["visual_checks"][0]["actual_artifact_id"] = packet["visual_checks"][1]["actual_artifact_id"]
            elif change == "marker":
                del records["observations"][0]["scale_reproduction_sha256"]
            else:
                del records["runs"][0]["build_id"]
            with self.subTest(change=change), self.assertRaises(GateStop):
                check_baseline(Evidence(modified, evidence_dir), modified["rounds"][0], before)
        candidate = self.root / "candidate"
        self.persona_cli("replay", "--baseline", self.baseline, "--run", candidate, "--artifact", self.fixed,
                         "--build-id", "after", "--isolation-id", "fresh", "--confirm-starting-state", "--confirm-isolation", "--format", "json")
        self.assertEqual(self.classic_observation(candidate)["status"], "passed")
        replay_ui = packet["browser_runs"][1]
        replay_start = datetime.now(timezone.utc).isoformat()
        replay_raw, replay_status, replay_observation = inspect_image(self.fixed)
        atomic(evidence_dir / "artifacts/replayed.png", replay_raw)
        replay_end = datetime.now(timezone.utc).isoformat()
        replay_ui.update(started_at=replay_start, ended_at=replay_end, outcome=replay_status, reason=replay_observation)
        replay_art = next(a for a in packet["artifacts"] if a["id"] == packet["visual_checks"][1]["actual_artifact_id"])
        replay_art.update(path="artifacts/replayed.png", sha256=byte_digest(replay_raw), created_at=replay_end)
        self.assertEqual(replay_status, "passed")
        pair = evidence_dir / "artifacts" / "pair.json"
        replay = packet["replays"][0]
        result = self.persona_cli("compare", "--baseline", self.baseline, "--run", candidate, "--loop-receipt", pair,
                         "--baseline-code-revision", before, "--code-revision", after, "--replay-id", replay["id"])
        packet["artifacts"].append(dict(id="pair", path="artifacts/pair.json", kind="persona_comparison",
                                      sha256=result["sha256"], provenance="fixture", created_at=datetime.now(timezone.utc).isoformat()))
        replay["persona_comparison_artifact_ids"] = ["pair"]
        check_replay(dict(applied_fixes=[dict(fix_id="fix-1")]), Evidence(packet, evidence_dir), replay, after)
        self.assertEqual(read_json(pair)["tasks"][0]["criteria"][1]["candidate"]["status"], "not_applicable")
        self.assertEqual(self.queue.report(), history)

    async def test_partial_failure_retains_gap_and_rejects_wrong_sources(self):
        await self.execute(interrupted=True)
        for change in (dict(criterion="recovery.0"), dict(product="another"), dict(library=self.root / "wrong"),
                       dict(prd=self.fixed), dict(build_artifact=self.fixed), dict(surface=SURFACE + "/other"),
                       dict(surface=SURFACE + "?token=private")):
            self.handoff(expected=2, **change)
            self.assertFalse(self.baseline.exists())
        source = self.handoff()["source"]
        self.assertFalse(source["operational_completed"])
        self.assertEqual(source["source_criteria"][-1]["status"], "not_run")
        atomic(self.prd, b"Changed requirement")
        self.assertEqual(self.handoff(expected=2, baseline_out=self.root / "changed")["error"]["code"], "stale_prd")

    async def test_changed_capture_or_resealed_result_cannot_prepare_a_baseline(self):
        await self.execute()
        result = self.row["result"]
        capture = next(a for a in result["receipt"]["artifacts"] if a["kind"] == "screenshot")
        path = Path(result["evidence_root"]) / capture["path"]
        original = path.read_bytes()
        atomic(path, self.fixed.read_bytes())
        self.assertEqual(self.handoff(expected=2)["error"]["code"], "evidence_integrity")
        atomic(path, original)
        changed = copy.deepcopy(result)
        changed["receipt"]["criteria"][0]["observation"] = "Different observation after completion."
        with self.queue._db(write=True) as db:
            db.execute("UPDATE jobs SET result=?, result_sha=? WHERE id=?",
                       (canonical(changed).decode(), digest(changed), self.row["job_id"]))
        self.assertIn("completion event", self.handoff(expected=2)["error"]["reason"])
        self.assertFalse(self.baseline.exists())

    async def test_gated_handoff_requires_reviewed_current_source_and_blocks_withdrawal(self):
        research, bundle, _ = self.gated_source()
        await self.execute()
        self.handoff(expected=2)
        self.handoff(expected=2, reviewed_research_run=self.root / "another")
        source = self.handoff(reviewed_research_run=research)["source"]
        self.assertEqual(source["basis"], "gated_research")
        self.assertTrue(source["research_gate_sha256"])
        bundle["records"]["sources"][0]["captures"][0]["metadata"]["retention_status"] = "withdrawn"
        with Store(research) as store:
            store.publish("test-withdrawal", {"bundle.json": bundle})
        self.assertEqual(self.handoff(expected=2, reviewed_research_run=research,
            baseline_out=self.root / "withdrawn")["error"]["code"], "persona_retention_due")
