"""Native packet review contracts; these fixtures run no browser or model."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from loop_factory import SKILL, make_packet, replace_artifact, write_json
from test_loop_redefinition import attach_redefinition
from test_loop_responsive_ui import add_viewport
from uxloop.design_checks import DesignChecks
from uxloop.design_review import design_review
from uxloop.io import ContractError, GateStop, sha


class NativeDesignReviewTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.packet = make_packet(self.root)
        attach_redefinition(self.packet, self.root)
        self.path = self.root / "packet.json"

    def save(self):
        write_json(self.path, self.packet)

    def review(self, **options):
        self.save()
        return design_review(self.path, evidence_root=self.root, **options)

    def artifact(self, identifier):
        return next(row for row in self.packet["artifacts"] if row["id"] == identifier)

    def cli(self, *arguments):
        return subprocess.run([sys.executable, str(SKILL / "scripts/ux_loop.py"), *map(str, arguments)],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=20)

    def test_native_checks_keep_catalog_contract_and_explicit_selection(self):
        catalog = DesignChecks()
        entries, offset = [], 0
        while offset is not None:
            page = catalog.page(None, offset)
            entries.extend(page["checks"])
            offset = page["next_offset"]
        self.assertEqual(len(entries), 428)
        self.assertEqual(len({row["id"] for row in entries}), 428)
        numbers = [int(row["id"].removeprefix("VID-")) for row in entries if row["id"].startswith("VID-")]
        self.assertEqual(numbers, list(range(1, len(numbers) + 1)))
        selected = ["UXD-17", "PAT-02", "VID-61", "VID-84", "VID-88", "VID-99", "VID-100", "VID-111", "VID-117", "VID-136", "VID-390"]
        result = self.review(checks=selected)
        self.assertEqual(result["checks"], [catalog.get(name) for name in selected])
        self.assertEqual(self.review()["checks"], [])
        with self.assertRaises(ContractError):
            self.review(checks=["PAT-02", "PAT-02"])

    def test_hashes_bind_actual_inputs_and_review_writes_nothing(self):
        self.save()
        before = {str(path.relative_to(self.root)): (path.read_bytes(), path.stat().st_mtime_ns, path.stat().st_mode)
                  for path in self.root.rglob("*") if path.is_file()}
        result = design_review(self.path, evidence_root=self.root)
        self.assertEqual(result["schema"], "remorswarm-design-review.v2")
        self.assertEqual(result["inputs"]["packet_sha256"], sha(self.path.read_bytes()))
        self.assertEqual(result["product_context"]["artifact_id"], "artifact-context")
        self.assertTrue(result["product_context"]["constraints"])
        actual = {row["id"]: row["sha256"] for row in result["inputs"]["artifacts"]}
        self.assertEqual(actual["artifact-context"], self.artifact("artifact-context")["sha256"])
        self.assertNotIn("artifact-patch", actual)
        self.assertNotIn("artifact-regression", actual)
        for identifier, fingerprint in actual.items():
            self.assertEqual(fingerprint, sha((self.root / self.artifact(identifier)["path"]).read_bytes()))
        self.assertEqual(result, design_review(self.path, evidence_root=self.root))
        after = {str(path.relative_to(self.root)): (path.read_bytes(), path.stat().st_mtime_ns, path.stat().st_mode)
                 for path in self.root.rglob("*") if path.is_file()}
        self.assertEqual(before, after)
        self.assertEqual(result["remorswarm_verdict"], "NOT_RUN")
        self.assertEqual(result["replay_validation"], "NOT_RUN")
        self.assertFalse(result["product_complete"])

    def test_later_healthy_replay_does_not_erase_baseline_failure(self):
        result = self.review()
        before, after = result["runs"]
        self.assertEqual((before["reported_outcome"], after["reported_outcome"]), ("failed", "passed"))
        self.assertEqual([run["receipt_validation"]["status"] for run in result["runs"]], ["PASS", "PASS"])
        self.assertTrue(any(row["source"] == "step" and row["id"] == "step-keyboard" for row in before["concerns"]))
        self.assertFalse(result["product_complete"])

    def test_accessibility_negative_survives_passing_run_summary(self):
        replay = self.packet["browser_runs"][1]
        replay["accessibility"][0].update(status="failed", detail="Focus does not reach the destination control.")
        replace_artifact(self.packet, self.root, "artifact-replay-a11y",
                         lambda value: value.update(results=replay["accessibility"]))
        result = self.review()["runs"][1]
        self.assertEqual(result["reported_outcome"], "passed")
        self.assertTrue(any(row["source"] == "accessibility" and row["reported_status"] == "failed"
                            for row in result["concerns"]))

    def test_visual_region_negative_survives_passing_comparison(self):
        replace_artifact(self.packet, self.root, "artifact-replay-visual",
                         lambda value: value["inspection"]["observations"][0].update(status="failed", observed="The action is obscured."))
        result = self.review()
        replay = result["runs"][1]
        self.assertEqual(replay["reported_outcome"], "passed")
        self.assertEqual(replay["receipt_validation"]["status"], "FAIL")
        self.assertTrue(any(row["source"] == "visual_observation" and row["detail"] == "The action is obscured."
                            for row in replay["concerns"]))
        self.assertTrue(result["missing_evidence"])

    def test_negative_receipt_results_survive_passing_declared_results(self):
        replace_artifact(self.packet, self.root, "artifact-replay-steps",
                         lambda value: value["results"][1].update(outcome="failed", actual="The destination is wrong."))
        replace_artifact(self.packet, self.root, "artifact-replay-a11y",
                         lambda value: value["results"][0].update(status="failed", detail="The focus ring vanished."))
        result = self.review()["runs"][1]
        self.assertEqual(result["receipt_validation"]["status"], "FAIL")
        failures = {(row["source"], row["detail"]) for row in result["concerns"]}
        self.assertIn(("steps_receipt", "The destination is wrong."), failures)
        self.assertIn(("accessibility_receipt", "The focus ring vanished."), failures)

    def test_missing_transcript_cannot_be_reported_as_complete_receipts(self):
        replay = self.packet["browser_runs"][1]
        replay["steps"][0]["artifact_ids"] = []
        self.save()
        process = self.cli("design-review", self.path, "--evidence-root", self.root)
        self.assertEqual(process.returncode, 2)
        self.assertEqual(json.loads(process.stdout)["status"], "invalid")
        replay["steps"][0]["artifact_ids"] = ["artifact-replay-steps"]
        (self.root / self.artifact("artifact-replay-steps")["path"]).unlink()
        result = self.review()
        self.assertEqual(result["runs"][1]["receipt_validation"]["status"], "NOT_RUN")
        self.assertTrue(any(row["artifact_id"] == "artifact-replay-steps" for row in result["missing_evidence"]))

    def test_missing_receipt_does_not_hide_another_reported_failure(self):
        (self.root / self.artifact("artifact-baseline-console")["path"]).unlink()
        replace_artifact(self.packet, self.root, "artifact-baseline-runtime",
                         lambda value: value.update(unexpected_errors=["The selected tab was lost."]))
        result = self.review()
        baseline = result["runs"][0]
        self.assertEqual(baseline["receipt_validation"]["status"], "NOT_RUN")
        self.assertTrue(any(row["detail"] == "The selected tab was lost." for row in baseline["concerns"]))
        self.assertNotIn("artifact-baseline-console", {row["id"] for row in result["inputs"]["artifacts"]})

    def test_tampered_bytes_are_not_recorded_as_hash_verified(self):
        target = self.root / self.artifact("artifact-replay-steps")["path"]
        target.write_bytes(target.read_bytes() + b" ")
        result = self.review()
        self.assertEqual(result["runs"][1]["receipt_validation"]["status"], "FAIL")
        self.assertNotIn("artifact-replay-steps", {row["id"] for row in result["inputs"]["artifacts"]})
        self.assertFalse(result["product_complete"])

    def test_cross_run_and_out_of_interval_receipts_remain_gaps(self):
        replace_artifact(self.packet, self.root, "artifact-replay-runtime", lambda value: value.update(run_id="baseline-1"))
        result = self.review()
        self.assertEqual(result["runs"][1]["receipt_validation"]["status"], "FAIL")
        self.assertTrue(any("Cross-run" in row["reason"] for row in result["missing_evidence"]))
        replace_artifact(self.packet, self.root, "artifact-replay-runtime", lambda value: value.update(run_id="replay-1"))
        self.artifact("artifact-replay-runtime")["created_at"] = "2026-09-14T00:01:00+00:00"
        result = self.review()
        self.assertTrue(any("run interval" in row["reason"] for row in result["missing_evidence"]))

    def test_context_is_required_and_hash_checked(self):
        saved = self.packet["goal"].pop("product_context_artifact_id")
        with self.assertRaises((ContractError, GateStop)):
            self.review()
        self.packet["goal"]["product_context_artifact_id"] = saved
        path = self.root / self.artifact(saved)["path"]
        path.write_bytes(path.read_bytes() + b" ")
        with self.assertRaises(GateStop):
            self.review()

    def test_scenario_scope_is_explicit_and_keeps_every_matching_run(self):
        add_viewport(self.packet, self.root, "tablet", 768, 1024)
        result = self.review(scenario="scenario-tablet", checks=["PAT-02"])
        self.assertEqual(result["scenario_ids"], ["scenario-tablet"])
        self.assertEqual(result["unreviewed_scenario_ids"], ["scenario-1"])
        self.assertEqual([row["run_id"] for row in result["runs"]], ["baseline-tablet", "replay-tablet"])
        with self.assertRaises(ContractError):
            self.review(scenario="foreign-scenario")

    def test_context_references_are_inert_and_artifact_symlinks_are_rejected(self):
        replace_artifact(self.packet, self.root, "artifact-context",
                         lambda value: value["sources"][0].update(ref="../not-a-readable-source.txt"))
        self.assertEqual(self.review()["status"], "advisory")
        target = self.root / self.artifact("artifact-replay-runtime")["path"]
        original = target.with_suffix(".original")
        target.rename(original)
        target.symlink_to(original)
        result = self.review()
        self.assertEqual(result["runs"][1]["receipt_validation"]["status"], "FAIL")
        self.assertTrue(any("Symlink" in row["reason"] for row in result["missing_evidence"]))

    def test_invalid_packet_json_fails_cleanly(self):
        self.save()
        raw = self.path.read_bytes()
        cases = [b'{"duplicate":1,"duplicate":2}', b'{"value":NaN}', b'{"value":1e999}',
                 b'{"schema_version":"foreign.v1"}', raw.replace(b'"reason":', b'"reason": "\\ud800", "extra_reason":', 1),
                 b'{"\\ud800":1,"\\ud800":2}']
        for malformed in cases:
            with self.subTest(malformed=malformed[:60]):
                self.path.write_bytes(malformed)
                process = self.cli("design-review", self.path, "--evidence-root", self.root)
                self.assertEqual(process.returncode, 2, process.stderr)
                self.assertEqual(json.loads(process.stdout)["status"], "invalid")
                self.assertNotIn("Traceback", process.stderr)

    def test_invalid_receipt_text_is_an_explicit_gap(self):
        artifact = self.artifact("artifact-replay-runtime")
        path = self.root / artifact["path"]
        payload = json.loads(path.read_bytes())
        payload["unexpected_errors"] = ["\ud800"]
        raw = json.dumps(payload, ensure_ascii=True).encode()
        path.write_bytes(raw)
        artifact["sha256"] = sha(raw)
        result = self.review()
        self.assertEqual(result["runs"][1]["receipt_validation"]["status"], "FAIL")
        self.assertTrue(any("Unicode" in row["reason"] for row in result["missing_evidence"]))

    def test_removed_options_and_unknown_checks_fail_closed(self):
        self.save()
        process = self.cli("design-review", self.path, "--evidence-root", self.root, "--profile", "retired")
        self.assertEqual(process.returncode, 2)
        process = self.cli("design-review", self.path, "--evidence-root", self.root, "--check", "UNKNOWN-01")
        self.assertEqual(process.returncode, 2)
        self.assertFalse(json.loads(process.stdout)["product_complete"])

    def test_review_is_not_an_improve_packet_or_live_verdict(self):
        result = self.review()
        path = self.root / "review.json"
        write_json(path, result)
        process = self.cli("validate", path)
        self.assertEqual(process.returncode, 1)
        self.assertFalse(json.loads(process.stdout)["valid"])
        self.assertEqual(result["current_product_verification"], "NOT_RUN")
        self.assertEqual(result["source_authenticity"], "unverified")


if __name__ == "__main__":
    unittest.main()
