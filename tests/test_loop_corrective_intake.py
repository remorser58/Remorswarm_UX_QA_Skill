"""Submitting a corrective design must leave rejected round and artifact IDs reusable."""
import copy
import tempfile
import unittest
from pathlib import Path

from loop_factory import SKILL, make_packet, replace_artifact
from test_loop_redefinition import AFTER, attach_corrective_round, attach_redefinition
from uxloop.engine import run
from uxloop.evidence import Evidence
from uxloop.io import GateStop, sha


class CorrectiveIntakeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        self.evidence = root / "evidence"
        self.checkpoint = root / "checkpoint.json"
        self.page = root / "site/index.html"
        self.page.parent.mkdir()
        self.original = (SKILL / "examples/loop/site/index.html").read_bytes()
        self.page.write_bytes(self.original)
        self.first = make_packet(self.evidence)
        attach_redefinition(self.first, self.evidence)

    def start(self, packet):
        return run(packet, self.checkpoint, self.page.parent, self.evidence, grants=["code_write"],
                   actor="test-host", reason="patch the fixture", require_product_context=True, max_steps=20)

    def test_rejected_corrections_can_be_replaced_under_original_goal_and_budget(self):
        # Both requirements and documents are known before the immutable first round.
        prd = self.evidence / "fixture-prd.txt"
        prd.write_bytes(prd.read_bytes() + b"REQ-keyboard: Identify the destination using the keyboard.\n")

        def extend_prd(context):
            source = context["sources"][-1]
            source["requirements"].append({"id": "REQ-keyboard", "text": "Identify the destination using the keyboard."})
            source["sha256"] = sha(prd.read_bytes())
            other = self.evidence / "other-prd.txt"
            other.write_bytes(prd.read_bytes() + b"Another product.\n")
            context["sources"].append(dict(source, id="other-prd", ref=other.name, sha256=sha(other.read_bytes())))

        replace_artifact(self.first, self.evidence, "artifact-context", extend_prd)
        replace_artifact(self.first, self.evidence, "artifact-redefinition",
                         lambda p: p["items"][0]["requirement_ids"].append("REQ-keyboard"))
        candidate = attach_corrective_round(self.first, self.evidence)
        design = Evidence(candidate, self.evidence).payload("design-2")
        failed = self.start(self.first)
        self.assertEqual((failed["status"], failed["iteration"]), ("failed", 1), failed["reason"])
        original_checkpoint, first_patch = self.checkpoint.read_bytes(), self.page.read_bytes()
        missing = copy.deepcopy(candidate)
        del missing["rounds"][1]["redefinition_artifact_id"]
        with self.assertRaisesRegex(GateStop, "Round 2 needs redefinition_artifact_id before intake"):
            run(missing, self.checkpoint, retry=True)
        self.assertEqual(self.checkpoint.read_bytes(), original_checkpoint)

        for error, change in (
            ("conflicting targets", lambda p: p["items"][0]["acceptance"][0].pop("supersedes")),
            ("active, applied predecessor", lambda p: p["items"][0]["acceptance"][0]["supersedes"][0].update(fix_id="unapplied")),
            ("requirement coverage", lambda p: p["items"][0]["requirement_ids"].pop()),
            ("cannot change the PRD", lambda p: p.update(prd_source_id="other-prd")),
        ):
            with self.subTest(error=error):
                draft = copy.deepcopy(candidate)
                invalid = copy.deepcopy(design)
                change(invalid)
                replace_artifact(draft, self.evidence, "design-2", lambda p: p.update(invalid))
                with self.assertRaisesRegex(GateStop, error):
                    run(draft, self.checkpoint, retry=True)
                self.assertEqual(self.checkpoint.read_bytes(), original_checkpoint)
                self.assertEqual(self.page.read_bytes(), first_patch)

        replace_artifact(candidate, self.evidence, "design-2", lambda p: p.update(design))
        self.page.write_bytes(first_patch + b"<!-- newer host build -->")
        with self.assertRaisesRegex(GateStop, "different scoped code revision"):
            run(candidate, self.checkpoint, retry=True)
        self.assertEqual(self.checkpoint.read_bytes(), original_checkpoint)

        self.page.write_bytes(first_patch)
        complete = run(candidate, self.checkpoint, retry=True)
        self.assertEqual((complete["status"], complete["iteration"], complete["run_id"]),
                         ("complete", 2, failed["run_id"]), complete["reason"])
        self.assertEqual(complete["accepted_fix_ids"], ["fix-1", "fix-2"])
        self.assertEqual(complete["applied_fixes"][:1], failed["applied_fixes"])
        self.assertIn(">이 상품 상세 정보</a>", self.page.read_text())

    def test_preloaded_correction_needs_a_mismatch_before_the_coordinator_runs(self):
        candidate = attach_corrective_round(self.first, self.evidence)
        draft = copy.deepcopy(candidate)
        replay_run = draft["browser_runs"][1]
        replay_run["steps"][1]["actual"] = AFTER
        replace_artifact(draft, self.evidence, "artifact-replay-steps", lambda p: p.update(results=replay_run["steps"]))
        with self.assertRaisesRegex(GateStop, "predecessor target's mismatch"):
            self.start(draft)
        self.assertFalse(self.checkpoint.exists())
        self.assertEqual(self.page.read_bytes(), self.original)

        replace_artifact(candidate, self.evidence, "artifact-replay-steps",
                         lambda p: p.update(results=candidate["browser_runs"][1]["steps"]))
        incomplete = copy.deepcopy(candidate)
        incomplete["replays"][0]["regression"]["status"] = "unknown"
        with self.assertRaisesRegex(GateStop, "Regression is unknown"):
            self.start(incomplete)
        self.assertFalse(self.checkpoint.exists())
        self.assertEqual(self.page.read_bytes(), self.original)

        complete = self.start(candidate)
        self.assertEqual(complete["accepted_fix_ids"], ["fix-1", "fix-2"], complete["reason"])
        self.assertTrue(any(e["iteration"] == 1 and e["status"] == "failed" for e in complete["events"]))

    def test_correction_can_arrive_with_preceding_replay_receipt(self):
        candidate = attach_corrective_round(self.first, self.evidence)
        self.first["replays"].clear()
        waiting = self.start(self.first)
        self.assertEqual((waiting["status"], waiting["phase"]), ("blocked", "replay"), waiting["reason"])
        saved = self.checkpoint.read_bytes()
        inconclusive = copy.deepcopy(candidate)
        inconclusive["replays"][0]["regression"]["status"] = "unknown"
        with self.assertRaisesRegex(GateStop, "Regression is unknown"):
            run(inconclusive, self.checkpoint)
        self.assertEqual(self.checkpoint.read_bytes(), saved)

        complete = run(candidate, self.checkpoint, max_steps=20)
        self.assertEqual(complete["accepted_fix_ids"], ["fix-1", "fix-2"], complete["reason"])
        self.assertEqual(complete["applied_fixes"][:1], waiting["applied_fixes"])

    def test_unknown_prior_replay_cannot_authorize_a_new_target_on_explicit_retry(self):
        candidate = attach_corrective_round(self.first, self.evidence)
        for packet in (self.first, candidate):
            packet["replays"][0]["regression"]["status"] = "unknown"
        unknown = self.start(self.first)
        self.assertEqual((unknown["status"], unknown["phase"]), ("unknown", "replay"), unknown["reason"])
        saved = self.checkpoint.read_bytes()
        with self.assertRaisesRegex(GateStop, "replay failure recorded by the coordinator"):
            run(candidate, self.checkpoint, retry=True)
        self.assertEqual(self.checkpoint.read_bytes(), saved)
