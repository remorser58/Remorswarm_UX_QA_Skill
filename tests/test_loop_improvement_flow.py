"""A saved persona failure must reach the UX definition, patch and final replay through the public CLI."""
import copy
import json
import shutil
import subprocess
import sys
import unittest

import test_persona_loop_bridge as persona_fixture
from loop_factory import SKILL, append_recovery_round, replace_artifact, write_json
from test_loop_product_context import attach_review
from test_loop_redefinition import EXPECTED, attach_redefinition
from uxloop.contracts import validate_packet
from uxloop.io import sha
from uxpersonas import swarm
from uxpersonas.library import Library


class ImprovementFlow(unittest.TestCase):
    def test_gated_persona_retains_its_minimized_research_at_loop_intake(self):
        case = persona_fixture.PersonaLoopTests()
        case.setUp()
        self.addCleanup(case.doCleanups)
        packet = case.packet
        source = case.source
        research = source.gated_fixture()
        source.research_command(research, "minimize", "--bundle", research / "bundle.json", "--gate", research / "gate.json")
        projected = json.loads((research / "bundle.min.json").read_bytes())
        fixture_records = packet["bundle"]["records"]
        for group in ("personas", "scenarios", "observations", "runs", "figma"):
            projected["records"][group].extend(fixture_records[group])
        packet["bundle"] = projected
        case.record()
        ids = case.attach()["persona_run_ids"]
        attached = json.loads(case.out.read_bytes())
        finding = attached["records"]["findings"][-1]
        self.assertEqual(finding["claim_ids"], source.doc["personas"][0]["claim_ids"])
        self.assertEqual(attached["records"]["claims"], projected["records"]["claims"])
        self.assertEqual(attached["minimized_from"], projected["minimized_from"])
        self.assertTrue(all("excerpt" not in row for row in attached["records"]["evidence"]))
        packet["bundle"] = attached
        packet["goal"]["evidence_ids"] = [row["id"] for row in attached["records"]["evidence"]]
        packet["fixes"] = []
        packet["rounds"][0].update(fix_ids=[], persona_run_ids=ids)
        # Structurally exercise the research consumer's live envelope. No live run is claimed or accepted.
        packet["mode"] = "live"
        for row in packet["browser_runs"]:
            row["execution"] = "live"
        for row in packet["artifacts"]:
            row["provenance"] = "live"
        self.assertEqual(validate_packet(packet), [])

    def test_attached_persona_and_design_remain_required_after_first_replay_fails(self):
        case = persona_fixture.PersonaLoopTests()
        case.setUp()
        self.addCleanup(case.doCleanups)
        root, evidence, packet = case.root, case.evidence_root, case.packet
        attach_redefinition(packet, evidence)
        # Both tools review the same PRD and bind the keyboard user's task to the same criterion.
        source = case.source.doc["context"]
        for spec in case.source.specs.values():
            spec["tasks"][0]["recovery_criteria"] = [EXPECTED]
        def bind_prd(payload):
            prd = next(row for row in payload["sources"] if row["id"] == "prd")
            prd.update(ref="PRD.md", sha256=source["prd_sha256"], requirements=[
                {"id": row["id"], "text": row["excerpt"]} for row in source["requirements"]])
        replace_artifact(packet, evidence, "artifact-context", bind_prd)
        with Library(case.source.library_path) as library:
            library.import_profiles(case.source.doc)
            swarm.create_plan(library, case.source.baseline, case.source.specs["before"])
        case.source.complete(case.source.baseline, "T1", "failed")
        case.source.complete(case.source.baseline, "T2", "passed")
        build = case.source.specs["after"]["build"]
        def prepare_personas(destination, isolation, *options):
            return case.cli("replay", "--library", case.source.library_path, "--baseline", case.source.baseline,
                            "--build-id", build["id"], "--artifact", build["artifact_path"], "--run", destination,
                            "--isolation-id", isolation, "--confirm-starting-state", "--confirm-isolation",
                            "--format", "json", *options)
        for assignment in prepare_personas(case.source.candidate, "round-one")["assignments"]:
            case.source.complete(case.source.candidate, assignment["task_id"], "passed")
        case.integrate()
        finding = packet["bundle"]["records"]["findings"][-1]
        def link_task(payload):
            item = payload["items"][0]
            item["requirement_ids"] = finding["requirement_ids"]
            payload["items"].append(dict(copy.deepcopy(item), finding_id=finding["id"]))
        replace_artifact(packet, evidence, "artifact-redefinition", link_task)
        attach_review(packet, evidence)
        visual = packet["visual_checks"][1]
        visual.update(status="failed", reason="Fixture: the action is unclear on first replay")
        visual["checks"]["interaction_states"] = "failed"
        replace_artifact(packet, evidence, visual["comparison_artifact_id"], lambda p: p.update(comparison=visual))
        site = root / "product"
        site.mkdir()
        shutil.copyfile(SKILL / "examples/loop/site/index.html", site / "index.html")
        checkpoint = root / "checkpoint.json"
        cli = [sys.executable, str(SKILL / "scripts/ux_loop.py")]
        def invoke(*args, expected=0):
            process = subprocess.run([*cli, *map(str, args)], capture_output=True, text=True, timeout=15)
            self.assertEqual(process.returncode, expected, process.stdout + process.stderr)
            return json.loads(process.stdout)
        initial = root / "initial.json"
        write_json(initial, packet)
        failed = invoke("improve", initial, "--workspace", site, "--evidence-root", evidence, "--checkpoint", checkpoint,
                        "--actor", "test-host", "--reason", "edit owned fixture", "--grant", "code_write", expected=5)
        self.assertEqual(failed["next_action"]["persona_tasks"][0]["task_id"], "T1")
        self.assertEqual(invoke("next", "--checkpoint", checkpoint)["action"], "prepare_round")
        self.assertIn("상품 상세 보기", (site / "index.html").read_text())
        newer = append_recovery_round(packet, evidence)
        replay = newer["replays"][-1]
        second_run = root / "second-persona-replay"
        partial = copy.deepcopy(newer)
        partial["replays"].pop()
        partial_path = root / "second-round-baseline.json"
        write_json(partial_path, partial)
        awaiting = invoke("resume", "--checkpoint", checkpoint, "--input", partial_path, expected=3)
        self.assertEqual(awaiting["next_action"]["action"], "collect_replay")
        for assignment in prepare_personas(second_run, "round-two", "--loop-checkpoint", checkpoint)["assignments"]:
            case.source.complete(second_run, assignment["task_id"], "passed")
        pair = evidence / "artifacts/pair-2.json"
        paired = case.cli("compare", "--library", case.source.library_path, "--baseline", case.source.baseline,
                          "--run", second_run, "--loop-receipt", pair, "--baseline-code-revision", case.before,
                          "--code-revision", case.after, "--replay-id", replay["id"])
        newer["artifacts"].append(dict(id="pair-2", kind="persona_comparison", sha256=paired["sha256"],
             path="artifacts/pair-2.json", provenance="fixture", created_at="2026-09-14T00:16:00+00:00"))
        replay["persona_comparison_artifact_ids"] = ["pair-2"]
        review = json.loads((evidence / "artifacts/artifact-intent-review.json").read_bytes())
        review.update(replay_id=replay["id"], run_ids=replay["run_ids"])
        review["constraint_results"][0]["run_id"] = replay["run_ids"][0]
        review_path = evidence / "artifacts/review-2.json"
        write_json(review_path, review)
        newer["artifacts"].append(dict(id="review-2", kind="intent_review", sha256=sha(review_path.read_bytes()),
             path="artifacts/review-2.json", provenance="fixture", created_at="2026-09-14T00:17:00+00:00"))
        replay["intent_review_artifact_id"] = "review-2"
        candidate = root / "candidate.json"
        write_json(candidate, newer)
        result = invoke("resume", "--checkpoint", checkpoint, "--input", candidate)
        self.assertEqual((result["iteration"], result["accepted_fix_ids"]), (2, ["fix-1"]))
        design = next(row for row in result["redefinitions"][0]["items"] if row["finding_id"] == finding["id"])
        self.assertEqual(design["prd"]["sha256"], source["prd_sha256"])
        self.assertEqual(design["acceptance"][0]["expected"], EXPECTED)
        self.assertTrue(result["intent_verified"])
        self.assertFalse(result["product_complete"])
