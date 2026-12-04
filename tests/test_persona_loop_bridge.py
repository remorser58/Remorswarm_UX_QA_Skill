"""Real persisted swarm receipts and authored UI fixtures, without a browser or network."""
import copy
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
import io
import json
import os
import shutil
import unittest
from unittest.mock import patch

import _paths
import test_persona_comparison as swarm_fixture
import test_persona_research_intake as research_fixture
from uxloop.contracts import validate_packet
from uxloop.demo_factory import append_recovery_round, make_packet, REGRESSION_AT
from uxloop.engine import run
from uxloop.evidence import Evidence
from uxloop.io import GateStop
from uxloop.persona import check_baseline, check_replay
from uxpersonas import swarm
from uxpersonas.cli import main
from uxpersonas.library import Library
from uxresearch import ledger, scope
from uxresearch.canonical import byte_digest, canonical, digest, timestamp
from uxresearch.merge import import_identity
from uxresearch.storage import atomic, read_json


class PersonaLoopTests(unittest.TestCase):
    def setUp(self):
        self.source = swarm_fixture.PersonaComparisonTests()
        self.source.setUp()
        self.addCleanup(self.source.doCleanups)
        self.root = self.source.root
        self.evidence_root = self.root / "ui"
        self.packet = make_packet(self.evidence_root)
        records = self.packet["bundle"]["records"]
        persona = self.source.doc["personas"][0]
        records["personas"][0]["id"] = persona["persona_id"]
        records["scenarios"][0].update(persona_id=persona["persona_id"], task=persona["goals"][0])
        self.rows = [dict(task_id="T1", scenario_id="scenario-1", baseline_observation_id="observation-1", severity="P2")]
        self.out = self.root / "attached.json"
        self.before, self.after = [r["code_revision"] for r in self.packet["browser_runs"]]

    def cli(self, *args, expected=0):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main([str(a) for a in args])
        self.assertEqual(code, expected, err.getvalue() or out.getvalue())
        return json.loads((err if expected else out).getvalue())

    def record(self, *, regression=False):
        self.source.prepare()
        self.source.complete(self.source.baseline, "T1", "failed")
        self.source.complete(self.source.baseline, "T2", "passed")
        self.source.complete(self.source.candidate, "T1", "passed")
        self.source.complete(self.source.candidate, "T2", "failed" if regression else "passed")

    def attach(self, *args, expected=0):
        return self.cli("attach", "--library", self.source.library_path, "--run", self.source.baseline,
                        "--bundle", self.source.write_input("input.json", self.packet["bundle"]), "--product", "sample",
                        "--binding", self.source.write_input("binding.json", self.rows), "--code-revision", self.before,
                        "--out", self.out, *args, expected=expected)

    def integrate(self, artifact_id="paired"):
        result = self.attach()
        self.packet["bundle"] = read_json(self.out)
        records = self.packet["bundle"]["records"]
        fid = records["findings"][-1]["id"]
        records["proposals"][0]["finding_ids"].append(fid)
        self.packet["fixes"][0]["finding_ids"].append(fid)
        self.packet["rounds"][0].setdefault("persona_run_ids", []).extend(result["persona_run_ids"])
        return self.export_pair(artifact_id, self.packet["replays"][0])

    def export_pair(self, artifact_id, replay, *, created_at=REGRESSION_AT):
        relative = f"artifacts/{artifact_id}.json"
        path = self.evidence_root / relative
        result = self.cli("compare", "--library", self.source.library_path, "--baseline", self.source.baseline,
                          "--run", self.source.candidate, "--loop-receipt", path, "--baseline-code-revision", self.before,
                          "--code-revision", self.after, "--replay-id", replay["id"])
        self.packet["artifacts"].append(dict(id=artifact_id, path=relative, kind="persona_comparison", sha256=result["sha256"],
                                             provenance="fixture", created_at=created_at))
        replay.setdefault("persona_comparison_artifact_ids", []).append(artifact_id)
        return path

    def test_projected_receipts_drive_fix_through_normal_ui_entrypoint(self):
        self.record()
        source_state = (self.source.baseline / "swarm-state.json").read_bytes()
        comparison = self.integrate()
        rec = self.packet["bundle"]["records"]
        self.assertEqual(rec["findings"][-1]["requirement_ids"], ["local-results"])
        self.assertEqual(rec["runs"][-1]["persona_journey"]["criteria"][1]["evidence"][0]["sha256"],
                         byte_digest((self.source.baseline / "evidence/T1/1/log").read_bytes()))
        for content in (comparison.read_bytes(), self.out.read_bytes()):
            self.assertNotIn(str(self.root).encode(), content)
            self.assertNotIn(b"lease_token", content)
        self.assertEqual((self.source.baseline / "swarm-state.json").read_bytes(), source_state)
        self.assertEqual(len(read_json(self.root / "input.json")["records"]["findings"]), 1)
        site = self.root / "site"
        site.mkdir()
        shutil.copyfile(_paths.SKILL / "examples/loop/site/index.html", site / "index.html")
        state = run(self.packet, self.root / "checkpoint.json", site, self.evidence_root,
                    grants=["code_write"], actor="test-host", reason="Apply the isolated fixture patch")
        self.assertEqual(state["status"], "complete", state["reason"])
        self.assertEqual(state["accepted_fix_ids"], ["fix-1"])

    def test_reject_regression_in_unselected_control_task(self):
        self.record(regression=True)
        self.integrate()
        with self.assertRaisesRegex(GateStop, "regressed"):
            check_replay({"applied_fixes": [{"fix_id": "fix-1"}]}, Evidence(self.packet, self.evidence_root),
                         self.packet["replays"][0], self.after)

    def test_multiple_baselines_require_their_own_comparison_even_with_the_same_task_id(self):
        self.record()
        self.integrate()
        self.source.baseline = self.root / "other-before"
        with Library(self.source.library_path) as library:
            swarm.create_plan(library, self.source.baseline, self.source.specs["before"])
        self.source.complete(self.source.baseline, "T1", "failed")
        self.source.complete(self.source.baseline, "T2", "passed")
        self.out = self.root / "two-sources.json"
        self.integrate("other-pair")
        state = {"applied_fixes": [{"fix_id": "fix-1"}]}
        replay = self.packet["replays"][0]
        evidence = Evidence(self.packet, self.evidence_root)
        check_replay(state, evidence, replay, self.after)
        replay["persona_comparison_artifact_ids"].pop()
        with self.assertRaisesRegex(GateStop, "per applied baseline source"):
            check_replay(state, evidence, replay, self.after)
        replay["persona_comparison_artifact_ids"].append("paired")
        with self.assertRaisesRegex(GateStop, "does not match the applied source"):
            check_replay(state, evidence, replay, self.after)


    def test_paired_artifact_cannot_substitute_attempt_criteria_build_or_replay(self):
        self.record()
        path = self.integrate()
        original = read_json(path)
        edits = {
            "wrong-attempt": lambda r: r["tasks"][0]["baseline"].update(attempt=2),
            "wrong-criteria": lambda r: r["tasks"][0]["criteria"][1].update(description_sha256="0" * 64),
            "wrong-artifact": lambda r: r["tasks"][0]["criteria"][1]["baseline"]["evidence"][0].update(sha256="0" * 64),
            "absent-capture": lambda r: r["tasks"][0]["criteria"][1]["candidate"].update(evidence=[]),
            "missing-task": lambda r: r["tasks"].pop(),
            "same-build": lambda r: r["candidate"].update(build_sha256=r["baseline"]["build_sha256"]),
            "stale-revision": lambda r: r["candidate"].update(code_revision="b" * 64),
            "other-replay": lambda r: r.update(replay_id="R-another"),
            "raw-private-path": lambda r: r["candidate"].update(run_path="../../private/source"),
        }
        for name, edit in edits.items():
            with self.subTest(name=name):
                value = copy.deepcopy(original)
                edit(value)
                atomic(path, canonical(value))
                self.packet["artifacts"][-1]["sha256"] = byte_digest(path.read_bytes())
                with self.assertRaises(GateStop):
                    check_replay({"applied_fixes": [{"fix_id": "fix-1"}]}, Evidence(self.packet, self.evidence_root),
                                 self.packet["replays"][0], self.after)

    def test_failed_journey_requires_observed_same_persona_scenario_and_revision(self):
        self.record()
        self.integrate()
        edits = {
            "source": lambda packet: packet["bundle"]["records"]["scenarios"][0].update(persona_id="PER-another"),
            "changed-task": lambda packet: packet["bundle"]["records"]["scenarios"][0].update(task="Open another screen"),
            "changed-observation": lambda packet: packet["bundle"]["records"]["observations"][0].update(result="Different UI evidence"),
            "past-review": lambda packet: packet["bundle"]["records"]["runs"][-1]["persona_journey"].update(review_after=1),
            "wrong-scope": lambda packet: packet["bundle"]["records"]["runs"][-1]["persona_journey"].update(code_revision=self.after),
            "no-ui-failure": lambda packet: packet["browser_runs"][0].update(outcome="passed"),
            "missing-baseline": lambda packet: packet["rounds"][0].update(baseline_run_ids=[]),
            "missing-journey": lambda packet: packet["rounds"][0].update(persona_run_ids=[]),
            "missing-anchor": lambda packet: packet["bundle"]["records"]["findings"][-1]["observation_ids"].pop(),
        }
        for name, change in edits.items():
            with self.subTest(name=name):
                packet = copy.deepcopy(self.packet)
                change(packet)
                with self.assertRaises(GateStop):
                    check_baseline(Evidence(packet, self.evidence_root), packet["rounds"][0], self.before)

    def test_untriggered_recovery_on_both_builds_stays_unobserved(self):
        for spec in self.source.specs.values():
            spec["tasks"][0]["recovery_criteria"].append("Optional offline fallback when connection drops")
        self.source.prepare()
        for path, outcome in ((self.source.baseline, "failed"), (self.source.candidate, "passed")):
            with Library(self.source.library_path) as library:
                claim = swarm.claim(library, path, "worker", "T1")
                receipt = self.source.receipt(path, claim, outcome)
                receipt["criteria"].append(dict(kind="recovery", index=1, status="not_applicable", evidence_ids=[],
                                               observation="The connection remained available."))
                swarm.record(library, path, receipt)
            self.source.complete(path, "T2", "passed")
        traditional = self.source.comparison()
        self.assertFalse(traditional["comparison_complete"])
        path = self.integrate()
        expected = read_json(path)
        condition = expected["tasks"][0]["criteria"][-1]
        self.assertEqual(condition["candidate"]["status"], "not_applicable")
        self.assertEqual(condition["candidate"]["evidence"], [])
        state = {"applied_fixes": [{"fix_id": "fix-1"}]}
        replay = self.packet["replays"][0]
        check_replay(state, Evidence(self.packet, self.evidence_root), replay, self.after)
        for status in ("not_run", "passed"):
            value = copy.deepcopy(expected)
            value["tasks"][0]["criteria"][-1]["candidate"]["status"] = status
            if status == "passed":
                value["tasks"][0]["criteria"][-1]["candidate"]["evidence"] = expected["tasks"][0]["criteria"][0]["candidate"]["evidence"]
            atomic(path, canonical(value))
            self.packet["artifacts"][-1]["sha256"] = byte_digest(path.read_bytes())
            with self.subTest(status=status), self.assertRaisesRegex(GateStop, "criterion evidence"):
                check_replay(state, Evidence(self.packet, self.evidence_root), replay, self.after)

    def test_next_replay_requires_new_candidate_execution_even_on_same_build(self):
        self.record()
        self.integrate()
        self.packet = append_recovery_round(self.packet, self.evidence_root)
        replay = self.packet["replays"][-1]
        replay["persona_comparison_artifact_ids"] = []
        later = "2026-09-14T00:16:00Z"
        renamed = self.export_pair("renamed", replay, created_at=later)
        state = {"applied_fixes": [{"fix_id": "fix-1"}]}
        with self.assertRaisesRegex(GateStop, "previous replay"):
            check_replay(state, Evidence(self.packet, self.evidence_root), replay, self.after)
        # Repackaging the same task receipts under a new state identity is still reuse.
        relabeled = read_json(renamed)
        relabeled["candidate"]["state_sha256"] = "f" * 64
        atomic(renamed, canonical(relabeled))
        self.packet["artifacts"][-1]["sha256"] = byte_digest(renamed.read_bytes())
        with self.assertRaisesRegex(GateStop, "previous replay"):
            check_replay(state, Evidence(self.packet, self.evidence_root), replay, self.after)
        self.source.candidate = self.root / "fresh-attempts"
        with Library(self.source.library_path) as library:
            swarm.create_plan(library, self.source.candidate, self.source.specs["after"])
        for task in ("T1", "T2"):
            self.source.complete(self.source.candidate, task, "passed")
        replay["persona_comparison_artifact_ids"] = []
        self.export_pair("fresh", replay, created_at=later)
        check_replay(state, Evidence(self.packet, self.evidence_root), replay, self.after)

    def test_live_candidate_claim_precedes_export_and_follows_fix_and_current_baseline(self):
        self.record()
        receipt = read_json(self.integrate())
        claims = [t["candidate"]["claimed_at_epoch"] for t in receipt["tasks"]]
        self.packet["mode"] = "live"
        def iso(value):
            return datetime.fromtimestamp(value, timezone.utc).isoformat()
        self.packet["artifacts"][-1]["created_at"] = iso(max(claims) + 1)
        state = {"applied_fixes": [{"fix_id": "fix-1", "at": iso(min(claims) - 1)}]}
        replay = self.packet["replays"][0]
        check_replay(state, Evidence(self.packet, self.evidence_root), replay, self.after)
        state["applied_fixes"][0]["at"] = iso(max(claims) + 0.5)
        with self.assertRaisesRegex(GateStop, "claimed after the local fix"):
            check_replay(state, Evidence(self.packet, self.evidence_root), replay, self.after)
        state["applied_fixes"][0]["at"] = iso(min(claims) - 1)
        self.packet["browser_runs"][0]["ended_at"] = iso(max(claims) + 0.5)
        with self.assertRaisesRegex(GateStop, "round baseline"):
            check_replay(state, Evidence(self.packet, self.evidence_root), replay, self.after)


    def test_attach_revalidates_bytes_product_persona_task_and_protects_output(self):
        self.source.prepare()
        receipt = self.source.complete(self.source.baseline, "T1", "failed")
        row = self.rows[0]
        for args in (("--product", "unrelated"), ("--code-revision", "unknown")):
            self.attach(*args, expected=2)
            self.assertFalse(self.out.exists())
        for field, value in (("source_persona_id", "PER-other"), ("severity", "critical"), ("task_id", "T2")):
            self.rows = [{**row, field: value}]
            self.attach(expected=2)
            self.assertFalse(self.out.exists())
        self.rows = [row]
        original = self.attach()
        self.attach(expected=2)
        self.assertEqual(byte_digest(self.out.read_bytes()), original["bundle_sha256"])
        atomic(self.source.baseline / receipt["artifacts"][0]["path"], b"changed evidence")
        self.out = self.root / "next.json"
        error = self.attach(expected=2)
        self.assertEqual(error["issue"]["code"], "evidence_integrity")
        self.assertFalse(self.out.exists())

    def test_priority_needs_review_and_original_ui_capture(self):
        self.source.prepare()
        receipt = self.source.complete(self.source.baseline, "T1", "failed")
        self.rows[0]["severity"] = "P1"
        error = self.attach(expected=2)
        fid = error["issue"]["reason"].split()[2]
        reviews = [dict(finding_id=fid, reviewer="self", task_completed=True, control_name="Saved choice",
                        omitted=[], severity="agree", inconclusive=False)]
        review_path = self.source.write_input("review.json", reviews)
        self.attach("--second-pass", review_path, expected=2)
        rec = self.packet["bundle"]["records"]
        ui = rec["runs"][0]
        run = self.packet["browser_runs"][0]
        ui.update(started_at=run["started_at"], ended_at=run["ended_at"])
        capture = self.source.baseline / receipt["artifacts"][1]["path"]
        rec["observations"][0]["receipt"] = dict(artifact_path=receipt["artifacts"][1]["path"],
                    sha256=byte_digest(capture.read_bytes()), captured_at=run["started_at"].replace("+00:00", "Z"), surface_url=ui["surface_ref"],
                    build_id="before", device="fixture", quoted_ui_text="Saved choice")
        self.attach("--second-pass", review_path, expected=2)
        self.attach("--second-pass", review_path, "--capture", capture)
        self.assertEqual(read_json(self.out)["records"]["findings"][-1]["second_pass"], reviews[0])

    def test_selected_pass_coverage_emits_no_finding_and_rejects_superseded_bindings(self):
        self.source.prepare()
        self.source.complete(self.source.baseline, "T1", "passed")
        self.rows[0].pop("severity")
        self.rows[0]["criteria"] = ["success.0"]
        self.attach()
        rec = read_json(self.out)["records"]
        self.assertEqual(rec["findings"], self.packet["bundle"]["records"]["findings"])
        self.assertEqual([o["persona_criterion"] for o in rec["observations"] if "persona_criterion" in o],
                         [{"kind": "success", "index": 0}])
        self.source.doc["personas"][0]["label"] = "Updated current persona"
        with Library(self.source.library_path) as library:
            library.import_profiles(self.source.doc)
        self.out = self.root / "superseded.json"
        self.assertIn("current observed", self.attach(expected=2)["issue"]["reason"])
        self.assertFalse(self.out.exists())

    def test_unmapped_legacy_criteria_remain_unassessed(self):
        for task in self.source.specs["before"]["tasks"]:
            del task["requirement_coverage"]
        self.source.prepare()
        self.source.complete(self.source.baseline, "T1", "failed")
        self.assertIn("recorded PRD requirement mapping", self.attach(expected=2)["issue"]["reason"])
        self.assertFalse(self.out.exists())
        self.source.complete(self.source.baseline, "T2", "passed")
        second = self.source.doc["personas"][1]
        records = self.packet["bundle"]["records"]
        records["personas"][0]["id"] = second["persona_id"]
        records["scenarios"][0].update(persona_id=second["persona_id"], task=second["goals"][0])
        self.rows[0].update(task_id="T2")
        del self.rows[0]["severity"]
        self.attach()
        criteria = read_json(self.out)["records"]["runs"][-1]["persona_journey"]["criteria"]
        self.assertEqual([c["requirement_ids"] for c in criteria], [[], []])

    def research_attachment_input(self):
        source = research_fixture.PersonaResearchIntakeTests()
        source.setUp()
        self.addCleanup(source.doCleanups)
        checked_on = datetime.now(timezone.utc).date() - timedelta(days=scope.MAX_CHECK_AGE_DAYS - 1)
        build_policy = ledger.build_policy
        def reviewed_policy(brief, overrides):
            brief["access_policy"] = {"terms_checked": [dict(host="example.test", terms_url="https://example.test/terms",
                    checked_on=checked_on.isoformat(), result="permits_this_reading")]}
            return build_policy(brief, overrides)

        with patch.object(ledger, "build_policy", reviewed_policy):
            research = swarm_fixture.factory.fixture.build(source.root / "research")
        imports = read_json(research / "sanitized-imports.json")
        counter_text = b"Illustrative comparison: the second group did not complete the lookup."
        atomic(research / "counter.txt", counter_text)
        counter_import = dict(imports["imports"][0], artifact_ref="counter.txt", content_sha256=byte_digest(counter_text))
        counter_import["import_id"] = import_identity(counter_import)
        imports["imports"].append(counter_import)
        atomic(research / "sanitized-imports.json", canonical(imports))
        path = research / "returns/editors.json"
        returned = read_json(path)
        provenance = dict(kind="import", import_id=counter_import["import_id"], content_sha256=counter_import["content_sha256"])
        returned["sources"].append(dict(returned["sources"][0], local_id="counter-source", provenance=provenance))
        returned["excerpts"].append(dict(returned["excerpts"][0], local_id="counter", source_local_id="counter-source",
                capture_ref=counter_import["import_id"], excerpt="the second group did not complete the lookup.",
                summary="The comparison group had a different outcome."))
        returned["candidate_claims"][0]["counter_excerpt_ids"] = ["counter"]
        atomic(path, canonical(returned))
        source.research_command(research, "merge", "--manifest", research / "axes.json", "--search-ledger",
                                research / "search-ledger.jsonl", "--imports", research / "sanitized-imports.json", "--returns", path)
        bundle = read_json(research / "bundle.json")
        for row in bundle["records"]["sources"]:
            row["summary"] = "Invented measurements from a separate offline group."
        stamp = ledger.Run(research).now_iso()
        bundle["research"]["summary_attestations"] = [dict(record_id=r["id"], field=k, content_sha256=digest(r[k]),
                reviewed_by="self", reviewed_at=stamp) for group in bundle["records"].values()
                for r in group for k in ("summary", "statement") if k in r]
        atomic(research / "bundle.json", canonical(bundle))
        source.research_command(research, "gate", "--bundle", research / "bundle.json", "--write-bundle")
        mapping_path = source.exported(research)
        source.command("import-research", "--input", mapping_path, "--research-run", source.research)
        with Library(source.library_path) as library:
            swarm.create_plan(library, source.baseline, source.specs["before"])
            claim = swarm.claim(library, source.baseline, "fixture", "T1")
            swarm.record(library, source.baseline, source.receipt(source.baseline, claim, "failed"))
            second = swarm.claim(library, source.baseline, "another-worker", "T2")
            swarm.record(library, source.baseline, source.receipt(source.baseline, second, "passed"))
        self.source = source
        mapping = source.mapping["personas"][0]
        sid = source.packet["records"]["scenarios"][0]["id"]
        records = self.packet["bundle"]["records"]
        records["personas"][0]["id"] = mapping["source_persona_id"]
        records["scenarios"][0].update(id=sid, persona_id=mapping["source_persona_id"])
        for item in records["runs"] + records["findings"]:
            item["scenario_id"] = sid
        self.rows[0]["scenario_id"] = sid
        self.attach(expected=2)
        self.rows[0]["source_persona_id"] = mapping["source_persona_id"]
        self.assertIn("current minimized research bundle", self.attach(expected=2)["issue"]["reason"])
        ui = records["runs"][0]
        observed = records["observations"][0]
        observed["step_id"] = "step-keyboard"
        self.packet["bundle"] = copy.deepcopy(source.packet)
        supplied = self.packet["bundle"]["records"]
        supplied["runs"].append(ui)
        supplied["observations"].append(observed)
        supplied["figma"].extend(records["figma"])
        supplied["findings"].append(dict(records["findings"][0], severity="P2", figma_id=records["figma"][0]["id"],
                                         claim_ids=[supplied["claims"][0]["id"]]))
        supplied["proposals"].extend(records["proposals"])
        # The correct research graph alone cannot authorize a different source persona.
        self.rows[0].pop("source_persona_id")
        self.assertIn("source persona", self.attach(expected=2)["issue"]["reason"])
        self.rows[0]["source_persona_id"] = mapping["source_persona_id"]
        second_scenario = supplied["scenarios"][1]
        supplied["runs"].append(dict(ui, id="second-ui", scenario_id=second_scenario["id"]))
        supplied["observations"].append(dict(observed, id="second-observation", run_id="second-ui"))
        self.rows.append(dict(task_id="T2", scenario_id=second_scenario["id"], source_persona_id=second_scenario["persona_id"],
                              baseline_observation_id="second-observation"))
        return source, supplied

    def test_research_attachment_rejects_changed_claim_support_counter_and_source(self):
        source, supplied = self.research_attachment_input()
        claim = supplied["claims"][0]
        self.assertTrue(claim["counter_evidence_ids"])
        counter = next(e for e in supplied["evidence"] if e["id"] in claim["counter_evidence_ids"])
        support = next(e for e in supplied["evidence"] if e["id"] in claim["evidence_ids"])
        self.assertNotEqual(support["source_id"], counter["source_id"])
        counter_source = next(s for s in supplied["sources"] if s["id"] == counter["source_id"])
        for row, field, forged in [(claim, "statement", "Changed meaning."), (claim, "counter_evidence_ids", []),
                (support, "summary", "Changed support."), (counter, "summary", "Invented qualification."),
                (counter_source, "public_scope", "changed")]:
            with self.subTest(field=field):
                original = row[field]
                row[field] = forged
                self.assertIn("committed research", self.attach(expected=2)["issue"]["reason"])
                self.assertFalse(self.out.exists())
                row[field] = original
        observed = supplied["observations"][0]
        observed["scope"] = {"raw": counter["excerpt"]}
        self.assertIn("raw research", self.attach(expected=2)["issue"]["reason"])
        del observed["scope"]
        finding = supplied["findings"][0]
        finding["summary"] = {"private_notes": "unreviewed internal details"}
        self.assertIn("field shape", self.attach(expected=2)["issue"]["reason"])
        del finding["summary"]
        figma = supplied["figma"][0]
        figma["raw_document"] = "Full design export"
        self.assertIn("supported product QA fields", self.attach(expected=2)["issue"]["reason"])
        del figma["raw_document"]
        source.research_command(source.research, "minimize", "--bundle", source.research / "bundle.json",
                                "--gate", source.research / "gate.json")
        minimized = read_json(source.research / "bundle.min.json")
        for group in ("personas", "scenarios", "runs", "observations", "findings", "proposals", "figma"):
            minimized["records"][group].extend(supplied[group])
        self.packet["bundle"] = minimized
        projected_source = minimized["records"]["sources"][0]
        original = projected_source["summary"]
        projected_source["summary"] = "Changed source metadata on minimized input."
        self.assertIn("committed research", self.attach(expected=2)["issue"]["reason"])
        projected_source["summary"] = original
        permissions = minimized["permissions"]
        minimized["permissions"] = dict(requested=["code_write"], granted=["code_write"], blocked=[])
        self.assertIn("permissions", self.attach(expected=2)["issue"]["reason"])
        minimized["permissions"] = permissions
        self.attach()
        out = read_json(self.out)
        self.assertEqual(out["records"]["claims"], minimized["records"]["claims"])
        self.assertEqual(out["records"]["sources"], minimized["records"]["sources"])
        self.assertEqual(out["records"]["evidence"], minimized["records"]["evidence"])

    def test_renamed_research_persona_uses_exact_import_mapping(self):
        source, supplied = self.research_attachment_input()
        claim = supplied["claims"][0]
        ui = supplied["runs"][0]
        old_page = source.research / "pages/unused.txt"
        atomic(old_page, b"Owned research cache, outside attachment scope.")
        os.utime(old_page, (0, 0))
        attached = self.attach()
        self.assertTrue(old_page.exists())
        out = read_json(self.out)
        self.assertEqual(out["bundle_id"], source.packet["bundle_id"])
        self.assertEqual(out["permissions"], source.packet["permissions"])
        self.assertEqual(out["minimized_from"]["bundle_input_sha256"], source.packet["persona_export"]["gate_bundle_input_sha256"])
        self.assertNotIn("research", out)
        self.assertNotIn("persona_export", out)
        self.assertNotIn(b'"captures"', self.out.read_bytes())
        for e in supplied["evidence"]:
            self.assertNotIn(e["excerpt"].encode(), self.out.read_bytes())
        records = out["records"]
        self.assertEqual(records["observations"][0]["step_id"], "step-keyboard")
        self.assertEqual(records["findings"][0], supplied["findings"][0])
        self.assertEqual(records["figma"], supplied["figma"])
        self.assertEqual(records["proposals"], supplied["proposals"])
        journeys = [r["persona_journey"] for r in records["runs"] if "persona_journey" in r]
        self.assertEqual([(j["source_persona_id"], j["persona_id"]) for j in journeys],
                         [(m["source_persona_id"], m["persona_id"]) for m in source.mapping["personas"]])
        self.assertEqual(records["findings"][-1]["claim_ids"], source.packet["records"]["scenarios"][0]["motivation_claim_ids"])
        self.assertEqual(records["claims"][0]["counter_evidence_ids"], claim["counter_evidence_ids"])
        gate = read_json(source.research / "gate.json")
        expires = timestamp(gate["valid_until"]).timestamp()
        self.assertEqual([j["review_after"] for j in journeys], [expires, expires])

        # Exercise public loop intake with a live-mode contract envelope only, without executing a UI.
        packet = self.packet
        packet.update(bundle=out, mode="live", fixes=[], replays=[], visual_checks=[])
        scenarios = [dict(packet["scenarios"][0], id=s["id"]) for s in records["scenarios"]]
        packet["scenarios"] = scenarios
        packet["goal"].update(scenario_ids=[s["id"] for s in scenarios], evidence_ids=claim["evidence_ids"])
        for browser, ui_id, sc in zip(packet["browser_runs"], [ui["id"], "second-ui"], scenarios):
            browser.update(id=ui_id, scenario_id=sc["id"], scenario_digest=digest(sc), phase="baseline",
                           execution="live", code_revision=self.before)
        for artifact in packet["artifacts"]:
            artifact["provenance"] = "live"
        round_ = packet["rounds"][0]
        round_.update(baseline_run_ids=[ui["id"], "second-ui"], persona_run_ids=attached["persona_run_ids"], fix_ids=[])
        self.assertEqual(validate_packet(packet), [])
        with patch("uxloop.persona.time.time", return_value=expires):
            with self.assertRaisesRegex(GateStop, "deadline"):
                check_baseline(Evidence(packet, self.evidence_root), round_, self.before)
