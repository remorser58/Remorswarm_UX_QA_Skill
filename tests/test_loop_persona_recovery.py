"""Exercise bounded persona replay preparation with real saved runs and loop checkpoints."""
import copy
import json
import shutil
import unittest

import test_persona_loop_bridge as bridge
from loop_factory import SKILL, append_recovery_round, replace_artifact
from uxloop.engine import run
from uxloop.evidence import Evidence
from uxloop.io import GateStop
from uxloop.persona import check_replay
from uxpersonas import swarm
from uxpersonas.library import Library


class LoopPersonaRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.case = bridge.PersonaLoopTests()
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.source = self.case.source
        self.root = self.case.root
        self.checkpoint = self.root / "loop.json"
        self.destination = self.root / "fresh-personas"
        self.packet = self.case.packet
        with Library(self.source.library_path) as library:
            library.import_profiles(self.source.doc)
            swarm.create_plan(library, self.source.baseline, self.source.specs["before"])
        self.source.complete(self.source.baseline, "T1", "failed")
        self.source.complete(self.source.baseline, "T2", "passed")
        self.original = self.replay(self.source.candidate)
        self.source.complete(self.source.candidate, "T1", "passed")
        self.source.complete(self.source.candidate, "T2", "failed")
        self.case.integrate()
        # A complete, hash-bound comparison selects the wrong UI replay. Its attempts still exist.
        replace_artifact(self.packet, self.case.evidence_root, "paired", lambda p: p.update(replay_id="other-replay"))
        self.site = self.root / "site"
        self.site.mkdir()
        shutil.copyfile(SKILL / "examples/loop/site/index.html", self.site / "index.html")
        stopped = run(self.packet, self.checkpoint, self.site, self.case.evidence_root,
                      grants=["code_write"], actor="fixture-host", reason="Apply the owned fixture patch")
        self.assertEqual((stopped["phase"], stopped["status"]), ("replay", "unknown"), stopped["reason"])
        self.newer = append_recovery_round(self.packet, self.case.evidence_root)
        self.round_only = copy.deepcopy(self.newer)
        self.round_only["replays"].pop()

    def replay(self, destination, checkpoint=None, expected=0):
        args = ["--baseline", self.source.baseline, "--run", destination,
                "--build-id", "after", "--artifact", self.source.specs["after"]["build"]["artifact_path"],
                "--isolation-id", "owned-fixture", "--confirm-starting-state", "--confirm-isolation", "--format", "json"]
        if checkpoint:
            args.extend(["--loop-checkpoint", checkpoint])
        result = self.source.command("replay", *args, expected=expected, decode=False)
        return json.loads(result.stderr if expected else result.stdout)

    def advance(self):
        state = run(self.round_only, self.checkpoint, retry=True, pause_after="fix")
        self.assertEqual((state["phase"], state["iteration"]), ("replay", 2), state["reason"])
        return state

    def test_mislabeled_comparison_consumes_attempts_and_explicit_retry_can_recover(self):
        # A caller cannot advance the round by choosing another destination.
        self.assertEqual(self.replay(self.destination, self.checkpoint, 2)["issue"]["code"], "replay_checkpoint")
        state = self.advance()
        prepared = self.replay(self.destination, self.checkpoint)
        self.assertEqual(prepared["counts"]["pending"], 2)
        self.assertTrue({a["resource_id"] for a in self.original["assignments"]}.isdisjoint(
                        a["resource_id"] for a in prepared["assignments"]))
        self.source.complete(self.destination, "T1", "passed")
        self.assertEqual(self.replay(self.destination, self.checkpoint)["counts"]["passed"], 1)
        duplicate = self.root / "duplicate"
        self.assertEqual(self.replay(duplicate, self.checkpoint, 2)["issue"]["code"], "replay_duplicate")
        self.assertFalse(duplicate.exists())
        self.assertEqual(self.replay(self.source.candidate)["counts"]["failed"], 1)

        # Relabeling the original comparison and even its state hash cannot recycle its receipts.
        self.case.packet = self.newer
        replay = self.newer["replays"][-1]
        replay["persona_comparison_artifact_ids"] = []
        self.case.export_pair("relabeled", replay, created_at="2026-09-14T00:16:00Z")
        replace_artifact(self.newer, self.case.evidence_root, "relabeled", lambda p: p["candidate"].update(state_sha256="f" * 64))
        with self.assertRaisesRegex(GateStop, "previous replay"):
            check_replay(state, Evidence(self.newer, self.case.evidence_root), replay, self.case.after)
        self.source.complete(self.destination, "T2", "passed")
        self.source.candidate = self.destination
        replay["persona_comparison_artifact_ids"] = []
        self.case.export_pair("fresh", replay, created_at="2026-09-14T00:16:00Z")
        # Without a trustworthy earlier identity, the fresh comparison must stay unverified.
        malformed = copy.deepcopy(self.newer)
        bad_pair = "artifacts/bad-pair.json"
        shutil.copyfile(self.case.evidence_root / "artifacts/paired.json", self.case.evidence_root / bad_pair)
        next(a for a in malformed["artifacts"] if a["id"] == "paired")["path"] = bad_pair
        replace_artifact(malformed, self.case.evidence_root, "paired", lambda p: p["candidate"].update(state_sha256=None))
        with self.assertRaisesRegex(GateStop, "earlier replay candidate identity"):
            check_replay(state, Evidence(malformed, self.case.evidence_root), replay, self.case.after)
        final = run(self.newer, self.checkpoint)
        self.assertEqual(final["status"], "complete", final["reason"])
        self.assertIn("unknown", [e["status"] for e in final["events"] if e["iteration"] == 1])

    def test_changed_source_unresolved_worker_and_uncompared_attempt_cannot_prepare_a_run(self):
        self.advance()
        path = self.site / "index.html"
        previous = path.read_bytes()
        path.write_bytes(previous + b" changed outside the fix")
        self.assertEqual(self.replay(self.destination, self.checkpoint, 2)["issue"]["code"], "replay_checkpoint")
        path.write_bytes(previous)
        with Library(self.source.library_path) as library:
            swarm.retry(library, self.source.candidate, "T2")
            claim = swarm.claim(library, self.source.candidate, "unresolved-worker", "T2")
        self.assertEqual(self.replay(self.destination, self.checkpoint, 2)["issue"]["code"], "replay_baseline_incomplete")
        # Completion alone does not bind this later attempt to the preceding UI replay.
        with Library(self.source.library_path) as library:
            swarm.record(library, self.source.candidate, self.source.receipt(self.source.candidate, claim, "passed"))
        self.assertEqual(self.replay(self.destination, self.checkpoint, 2)["issue"]["code"], "replay_checkpoint")
        self.assertFalse(self.destination.exists())

    def test_reopening_under_another_goal_cannot_reset_round_reservations(self):
        self.advance()
        self.replay(self.destination, self.checkpoint)
        other_site = self.root / "other-site"
        other_site.mkdir()
        shutil.copyfile(SKILL / "examples/loop/site/index.html", other_site / "index.html")
        other = self.root / "other.json"
        packet = copy.deepcopy(self.packet)
        packet["goal"]["id"] = "other-goal"
        stopped = run(packet, other, other_site, self.case.evidence_root, grants=["code_write"],
                      actor="fixture-host", reason="Apply the separate fixture patch")
        self.assertEqual(stopped["status"], "unknown")
        round_only = copy.deepcopy(self.round_only)
        round_only["goal"] = packet["goal"]
        round_only["rounds"][-1]["id"] = "other-round"
        active = run(round_only, other, retry=True, pause_after="fix")
        self.assertEqual((active["phase"], active["iteration"]), ("replay", 2))
        second = self.root / "other-destination"
        self.assertEqual(self.replay(second, other, 2)["issue"]["code"], "replay_duplicate")
        self.assertFalse(second.exists())

    def test_missing_round_destination_cannot_recreate_an_execution(self):
        self.advance()
        self.replay(self.destination, self.checkpoint)
        self.source.complete(self.destination, "T1", "passed")
        self.destination.rename(self.root / "moved-run")
        self.assertEqual(self.replay(self.destination, self.checkpoint, 2)["issue"]["code"], "replay_incomplete")
        self.assertFalse(self.destination.exists())
