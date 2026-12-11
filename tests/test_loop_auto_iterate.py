"""The foreground host supplies new evidence after a failed patch, on the patched tree."""
import copy
import difflib
import json
import selectors
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from loop_factory import SKILL, append_recovery_round, make_packet, replace_artifact, write_json
from uxloop.engine import run
from uxloop.io import digest, sha
from uxloop.iteration import next_action
from uxloop.storage import load


class CorrectiveRounds(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.site = self.root / "site"
        self.site.mkdir()
        self.evidence = self.root / "evidence"
        self.packet = make_packet(self.evidence, "failed_visual")
        self.page = self.site / "index.html"
        self.page.write_bytes((SKILL / "examples/loop/site/index.html").read_bytes())
        self.checkpoint = self.root / "checkpoint.json"
        self.cli = [sys.executable, str(SKILL / "scripts/ux_loop.py")]

    def start(self, **options):
        return run(self.packet, self.checkpoint, self.site, self.evidence, grants=["code_write"],
                   actor="fixture-host", reason="fix the owned fixture", auto_iterate=True, **options)

    def corrective_patch(self):
        newer = append_recovery_round(self.packet, self.evidence)
        before = self.page.read_text()
        after = before.replace("상품 상세 보기", "상품 상세 정보 열기")
        patch = "".join(difflib.unified_diff(before.splitlines(True), after.splitlines(True),
                                             fromfile="a/index.html", tofile="b/index.html")).encode()
        path = "artifacts/label-correction.patch"
        (self.evidence / path).write_bytes(patch)
        newer["artifacts"].append(dict(newer["artifacts"][-2], id="patch-2", kind="code_patch", path=path, sha256=sha(patch)))
        records = newer["bundle"]["records"]
        records["observations"].append(dict(records["observations"][0], id="obs-2", run_id="baseline-2",
                                             result="The action still lacks its opening verb."))
        records["findings"].append(dict(records["findings"][0], id="finding-2", observation_ids=["obs-2"]))
        records["proposals"].append(dict(records["proposals"][0], id="proposal-2", finding_ids=["finding-2"]))
        newer["fixes"].append(dict(newer["fixes"][0], id="fix-2", proposal_id="proposal-2", finding_ids=["finding-2"],
                                   patch_artifact_id="patch-2", before_revision="@auto", after_revision="@auto"))
        newer["rounds"][1]["fix_ids"] = ["fix-2"]
        baseline_run, replay_run = newer["browser_runs"][-2:]
        baseline_run.update(outcome="failed", reason="Opening verb missing on this build")
        new_revision = digest({"index.html": after})
        replay_run["code_revision"] = new_revision
        newer["replays"][-1]["regression"]["code_revision"] = new_revision
        for artifact in newer["artifacts"]:
            if artifact["id"] == "artifact-regression-2" or (
                artifact["id"].endswith("-replay-2") and artifact["kind"] != "screenshot"
            ):
                replace_artifact(newer, self.evidence, artifact["id"], lambda payload: payload.update(code_revision=new_revision))
        draft, filled = self.evidence / "next-draft.json", self.evidence / "next.json"
        write_json(draft, newer)
        fill = subprocess.run([*self.cli, "fill", str(draft), "--evidence-root", str(self.evidence),
                               "--checkpoint", str(self.checkpoint), "--out", str(filled)], capture_output=True, timeout=10)
        self.assertEqual(fill.returncode, 0, fill.stdout + fill.stderr)
        return json.loads(filled.read_bytes()), after

    def test_exchange_rebuilds_then_applies_second_patch_and_preserves_receipts(self):
        packet_path = self.evidence / "packet.json"
        command = [*self.cli, "run", str(packet_path), "--auto-iterate", "--exchange", "--workspace", str(self.site),
                   "--evidence-root", str(self.evidence), "--checkpoint", str(self.checkpoint),
                   "--grant", "code_write", "--actor", "fixture-host", "--reason", "edit the fixture"]
        with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as host:
            self.addCleanup(host.kill)
            # On assertion failure, close stdin so the CLI preserves its checkpoint and exits.
            with host.stdin, selectors.DefaultSelector() as ready:
                ready.register(host.stdout, selectors.EVENT_READ)
                self.assertTrue(ready.select(10), "expected a request after the first failed replay")
                line = host.stdout.readline()
                self.assertTrue(line, "host exited before requesting the next round")
                request = json.loads(line)
                self.assertEqual((request["action"], request["round_number"]), ("prepare_round", 2))
                self.assertIn("상품 상세 보기", self.page.read_text())
                packet, expected = self.corrective_patch()
                complete = copy.deepcopy(packet)
                packet["replays"].pop()
                def send(req, data):
                    host.stdin.write((json.dumps({"request_id": req["request_id"], "packet": data}) + "\n").encode())
                    host.stdin.flush()
                send(request, packet)
                self.assertTrue(ready.select(10), "expected a post-patch replay request")
                replay = json.loads(host.stdout.readline())
                self.assertEqual((replay["action"], replay["round_number"]), ("collect_replay", 2))
                self.assertEqual(self.page.read_text(), expected)
                send(replay, complete)
            result = json.loads(host.stdout.readline())["report"]
            self.assertEqual(host.wait(timeout=10), 0, result)
        self.assertEqual(result["accepted_fix_ids"], ["fix-1", "fix-2"])
        self.assertEqual(result["next_action"]["action"], "complete")
        resumed = run(None, self.checkpoint)
        self.assertEqual(len(resumed["applied_fixes"]), 2)
        self.assertEqual(self.page.read_text(), expected)
        self.assertTrue(any(event["status"] == "failed" and event["iteration"] == 1 for event in resumed["events"]))

    def test_prepared_rounds_honor_step_budget_then_resume_without_retry(self):
        self.packet = append_recovery_round(self.packet, self.evidence)
        state = self.start(max_steps=6)
        self.assertEqual(state["status"], "interrupted")
        self.assertEqual(state["iteration"], 2)
        resumed = run(None, self.checkpoint)
        self.assertEqual(resumed["status"], "complete", resumed["reason"])
        self.assertEqual(len(resumed["applied_fixes"]), 1)

    def test_stale_host_reply_cannot_advance_or_restore_revoked_grant(self):
        from uxloop.io import ContractError
        state = self.start()
        requested = state["events"][-1]["hash"]
        run(None, self.checkpoint, revokes=["code_write"], actor="fixture-host", reason="Pause writes")
        newer = append_recovery_round(self.packet, self.evidence)
        with self.assertRaisesRegex(ContractError, "Checkpoint advanced"):
            run(newer, self.checkpoint, expected_event=requested)
        current = load(self.checkpoint)
        self.assertNotIn("code_write", current["permissions"])
        self.assertEqual((current["iteration"], len(current["applied_fixes"])), (1, 1))

    def test_unsubstantiated_regression_cannot_trigger_a_corrective_patch(self):
        self.packet = make_packet(self.evidence, "regression_failure")
        replace_artifact(self.packet, self.evidence, "artifact-regression", lambda p: p.update(failed_checks=[]))
        self.packet = append_recovery_round(self.packet, self.evidence)
        state = self.start()
        self.assertEqual((state["status"], state["iteration"]), ("unknown", 1))

    def test_unobserved_adjacent_scenario_overrides_failure_in_either_order(self):
        from test_loop_product_context import add_second_scenario
        add_second_scenario(self.packet, self.evidence)
        second = self.packet["browser_runs"][-1]
        second.update(outcome="unknown", epistemic_status="unknown", reason="Second screen was unavailable")
        replay = self.packet["replays"][0]
        original = self.page.read_bytes()
        for index in range(2):
            with self.subTest(order=replay["run_ids"][:]):
                self.page.write_bytes(original)
                self.checkpoint = self.root / f"matrix-{index}.json"
                replace_artifact(self.packet, self.evidence, "artifact-regression", lambda p: p.update(run_ids=replay["run_ids"]))
                state = self.start()
                self.assertEqual((state["status"], state["iteration"]), ("unknown", 1))
                self.assertEqual(next_action(state)["action"], "inspect_evidence")
                replay["run_ids"].reverse()

    def test_different_failing_steps_do_not_trigger_repeated_failure_stop(self):
        self.packet = make_packet(self.evidence)
        self.packet["goal"]["max_iterations"] = 3
        self.packet = append_recovery_round(self.packet, self.evidence)
        for run_index, step_index in [(1, 0), (3, 1)]:
            replay_run = self.packet["browser_runs"][run_index]
            replay_run.update(outcome="failed", reason="Task stopped")
            step = replay_run["steps"][step_index]
            step.update(outcome="failed", actual="The control did not respond")
            replace_artifact(self.packet, self.evidence, step["artifact_ids"][0], lambda p: p.update(results=replay_run["steps"]))
        state = self.start()
        self.assertEqual((state["status"], state["iteration"]), ("failed", 2))
        self.assertEqual(next_action(state)["action"], "prepare_round")
        self.assertIn("step-keyboard", state["reason"])

    def test_exhausted_budget_is_terminal(self):
        self.packet["goal"]["max_iterations"] = 1
        self.assertEqual(self.start()["status"], "iteration_limit")
        self.assertEqual(next_action(load(self.checkpoint))["action"], "stop_at_limit")

    def test_identical_failed_comparisons_stop_before_another_round(self):
        self.packet["goal"]["max_iterations"] = 3
        self.packet = append_recovery_round(self.packet, self.evidence)
        failed = self.packet["visual_checks"][1]
        again = self.packet["visual_checks"][-1]
        again.update(status="failed", reason=failed["reason"], checks=failed["checks"].copy())
        replace_artifact(self.packet, self.evidence, again["comparison_artifact_id"], lambda p: p.update(comparison=again))
        state = self.start()
        self.assertEqual((state["status"], state["iteration"]), ("failed", 2))
        self.assertEqual(next_action(state)["action"], "stop_repeated_failure")
        self.assertEqual(run(None, self.checkpoint)["iteration"], 2)

    def test_missing_evidence_does_not_consume_round_or_duplicate_patch(self):
        self.packet = make_packet(self.evidence, "unknown_evidence")
        original = self.page.read_bytes()
        state = self.start()
        self.assertEqual(next_action(state)["action"], "inspect_evidence")
        self.assertEqual(run(None, self.checkpoint)["iteration"], 1)
        self.assertEqual(self.page.read_bytes(), original)
