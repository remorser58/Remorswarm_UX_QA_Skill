"""Redefinition binds the observed task gap, its proposed correction and its replay."""
import copy
import difflib
import json
import tempfile
import unittest
from pathlib import Path

from loop_factory import END, SKILL, append_recovery_round, make_packet, replace_artifact
from test_loop_product_context import _add_artifact, acknowledge, attach_review, bind_context, review_payload
from uxloop.evidence import Evidence
from uxloop.io import GateStop, digest, sha
from uxloop.redefinition import check_round, check_replay, resolve_targets

EXPECTED = "The focused link names the product detail destination and Enter opens it."
BEFORE = 'Link name: 다음. Enter opens the detail.'
AFTER = 'Link name: 상품 상세 보기. Enter opens the detail.'
REQUIREMENT = "Identify the detail destination before activating the result link."


def attach_redefinition(packet, root):
    """Author the targeted make_packet fixture before ingestion. Use attach_review afterwards."""
    if not packet["goal"].get("product_context_artifact_id"):
        bind_context(packet, root)
        acknowledge(packet)
    context_id = packet["goal"]["product_context_artifact_id"]
    prd = ("REQ-detail: " + REQUIREMENT + "\n").encode()
    (root / "fixture-prd.txt").write_bytes(prd)
    source = {"id": "prd", "kind": "project_doc", "ref": "fixture-prd.txt", "version": "fixture-1",
              "checked_at": "2026-09-13", "sha256": sha(prd), "requirements": [{"id": "REQ-detail", "text": REQUIREMENT}]}
    replace_artifact(packet, root, context_id, lambda value: value["sources"].append(source))
    artifacts = {a["id"]: a for a in packet["artifacts"]}
    scenario = packet["scenarios"][0]
    scenario["steps"][1]["expected"] = EXPECTED
    scenario_sha = digest(scenario)
    for run in packet["browser_runs"]:
        if run["scenario_id"] != scenario["id"]:
            continue
        run["scenario_digest"] = scenario_sha
        step = run["steps"][1]
        old = run["id"] == "baseline-1"
        step.update(actual=BEFORE if old else AFTER, outcome="failed" if old else "passed")
        for artifact in artifacts.values():
            if artifact["kind"] not in {"steps", "accessibility", "console", "network", "runtime", "visual_report"}:
                continue
            path = root / artifact["path"]
            receipt = json.loads(path.read_bytes())
            if receipt["run_id"] != run["id"]:
                continue
            updates = {"scenario_digest": scenario_sha}
            if artifact["kind"] == "steps":
                updates["results"] = run["steps"]
            replace_artifact(packet, root, artifact["id"], lambda value: value.update(updates))
    for replay in packet["replays"]:
        if replay.get("intent_review_artifact_id"):
            replace_artifact(packet, root, replay["intent_review_artifact_id"],
                             lambda value: value.update(product_context_sha256=artifacts[context_id]["sha256"]))
    packet["bundle"]["records"]["observations"][0].update(step_id="step-keyboard", result=BEFORE)
    payload = {
        "kind": "ux_redefinition", "goal_id": packet["goal"]["id"], "round_id": "round-1", "prd_source_id": "prd",
        "items": [{"fix_id": "fix-1", "finding_id": "finding-1", "requirement_ids": ["REQ-detail"],
                   "current_behavior": "The focused result link says 다음 before opening the detail.",
                   "target_behavior": "Name the detail destination in the link before the keyboard user commits.",
                   "flow": "Search results → choose a product → product detail", "layer": "Result link accessible and visible name",
                   "research_basis": "claim-1 is an inferred fixture hypothesis that naming the destination could clarify the next action.",
                   "principles": [{"id": "UXD-17", "application": "Use the destination name as the cue at the decision point."}],
                   "visual_baseline": {"check_id": "visual-baseline", "reference_sha256": artifacts["artifact-reference"]["sha256"],
                                       "preserve_aspects": ["alignment", "spacing"]},
                   "allowed_code_paths": ["index.html"],
                   "acceptance": [{"step_id": "step-keyboard", "expected": EXPECTED, "expected_actual": AFTER}]}]}
    packet["rounds"][0]["redefinition_artifact_id"] = _add_artifact(
        packet, root, "artifact-redefinition", "ux_redefinition", payload, END)
    return payload


def attach_corrective_round(packet, root):
    """Extend the redefinition fixture with an actual second patch and differently valued oracle."""
    # First target was not observed on its first replay. Preserve this recorded result.
    failed = packet["browser_runs"][1]
    failed["steps"][1]["actual"] = BEFORE
    replace_artifact(packet, root, "artifact-replay-steps", lambda p: p.update(results=failed["steps"]))
    attach_review(packet, root)
    packet = append_recovery_round(packet, root)
    records = packet["bundle"]["records"]
    records["observations"].append(dict(records["observations"][0], id="observation-2", run_id="baseline-2"))
    records["findings"].append(dict(records["findings"][0], id="finding-2", observation_ids=["observation-2"]))
    records["proposals"].append(dict(records["proposals"][0], id="proposal-2", finding_ids=["finding-2"]))
    first = (SKILL / "examples/loop/site/index.html").read_text().replace(">다음</a>", ">상품 상세 보기</a>")
    final = first.replace(">상품 상세 보기</a>", ">이 상품 상세 정보</a>")
    patch = "".join(difflib.unified_diff(first.splitlines(True), final.splitlines(True),
                                         fromfile="a/index.html", tofile="b/index.html")).encode()
    original_fix = packet["fixes"][0]
    second = dict(original_fix, id="fix-2", finding_ids=["finding-2"], proposal_id="proposal-2",
                  patch_artifact_id="patch-2", before_revision=original_fix["after_revision"], after_revision=digest({"index.html": final}))
    packet["fixes"].append(second)
    baseline, candidate = packet["browser_runs"][-2:]
    at = baseline["ended_at"]
    originals = Evidence(packet, root)
    path = "artifacts/patch-2.patch"
    (root / path).write_bytes(patch)
    packet["artifacts"].append(dict(originals.artifacts[original_fix["patch_artifact_id"]], id="patch-2", path=path,
                                    sha256=sha(patch), created_at=at))
    approved = AFTER.replace("상품 상세 보기", "이 상품 상세 정보")
    candidate["steps"][1]["actual"] = approved
    candidate["code_revision"] = second["after_revision"]
    for artifact in packet["artifacts"]:
        if artifact["kind"] not in {"steps", "accessibility", "console", "network", "runtime", "visual_report"}:
            continue
        receipt = json.loads((root / artifact["path"]).read_bytes())
        if receipt["run_id"] == candidate["id"]:
            update = {"code_revision": candidate["code_revision"]}
            if receipt["kind"] == "steps":
                update["results"] = candidate["steps"]
            replace_artifact(packet, root, artifact["id"], lambda v: v.update(update))
    plan = packet["rounds"][1]
    plan["fix_ids"] = [second["id"]]
    design = originals.payload("artifact-redefinition")
    design["round_id"] = plan["id"]
    item = design["items"][0]
    item.update(fix_id="fix-2", finding_id="finding-2", target_behavior="Name this product explicitly in the focused link.")
    item["visual_baseline"].update(check_id="visual-baseline-2", preserve_aspects=["alignment"])
    item["acceptance"][0].update(expected_actual=approved, supersedes=[{
        "round_id": "round-1", "fix_id": "fix-1", "finding_id": "finding-1", "failed_replay_id": "replay-set-1"}])
    plan["redefinition_artifact_id"] = _add_artifact(packet, root, "design-2", "ux_redefinition", design, at)
    replay = packet["replays"][1]
    replay["regression"]["code_revision"] = candidate["code_revision"]
    replace_artifact(packet, root, replay["regression"]["artifact_id"], lambda p: p.update(code_revision=candidate["code_revision"]))
    review = review_payload(packet, fix_ids=["fix-1", "fix-2"], run_ids=[candidate["id"]], revision=candidate["code_revision"])
    review["replay_id"] = replay["id"]
    preserved = review["constraint_results"][0]
    review["constraint_results"] = [dict(preserved, fix_id=fid, run_id=candidate["id"]) for fid in review["fix_ids"]]
    replay["intent_review_artifact_id"] = _add_artifact(packet, root, "review-2", "intent_review", review, "2026-09-14T00:17:00+00:00")
    return packet


class RedefinitionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.packet = make_packet(self.root)
        attach_redefinition(self.packet, self.root)
        self.round = self.packet["rounds"][0]

    def rows(self):
        return check_round(Evidence(self.packet, self.root), self.round, required=True)

    def edit(self, change):
        replace_artifact(self.packet, self.root, "artifact-redefinition", change)

    def replay(self, rows, number=0):
        check_replay(Evidence(self.packet, self.root), self.round, self.packet["replays"][number], rows)

    def test_research_design_and_scoped_acceptance_are_visible(self):
        rows = self.rows()
        row, = rows
        self.assertEqual(row["requirements"], [{"id": "REQ-detail", "text": REQUIREMENT}])
        self.assertEqual(row["research_claims"][0]["epistemic_status"], "inferred")
        self.assertEqual(row["principles"][0]["title"], "Information scent")
        self.assertEqual(row["product_constraints"][0]["id"], "constraint-action-flow")
        self.assertEqual(row["acceptance"][0]["baseline_actual"], BEFORE)
        self.assertEqual(row["visual_baseline"]["constraints"][0]["region"], "synthetic-text")
        self.replay(rows)

    def test_research_gap_and_goal_scoped_claims_are_distinguished(self):
        records = self.packet["bundle"]["records"]
        records["findings"][0]["claim_ids"] = []
        self.edit(lambda p: p["items"][0].update(research_basis="This proposal follows the reproduced UI gap and PRD."))
        self.assertEqual(self.rows()[0]["research_claims"], [])
        self.edit(lambda p: p["items"][0].update(claim_ids=["claim-1"]))
        self.assertEqual([c["id"] for c in self.rows()[0]["research_claims"]], ["claim-1"])
        self.edit(lambda p: p["items"][0].update(claim_ids=["unknown-claim"]))
        with self.assertRaisesRegex(GateStop, "goal evidence"):
            self.rows()

    def test_no_change_and_legacy_rounds_do_not_require_a_specification(self):
        del self.round["redefinition_artifact_id"]
        evidence = Evidence(self.packet, self.root)
        self.assertEqual(check_round(evidence, self.round), [])
        with self.assertRaisesRegex(GateStop, "requires a ux_redefinition"):
            self.rows()
        self.round["fix_ids"] = []
        self.assertEqual(self.rows(), [])

    def test_design_cannot_borrow_another_rounds_or_finding_ids(self):
        self.edit(lambda p: p.update(round_id="round-2"))
        with self.assertRaisesRegex(GateStop, "wrong goal, round"):
            self.rows()
        self.edit(lambda p: p.update(round_id="round-1"))
        records = self.packet["bundle"]["records"]
        records["findings"].append(dict(records["findings"][0], id="another-finding"))
        records["proposals"][0]["finding_ids"].append("another-finding")
        self.packet["fixes"][0]["finding_ids"].append("another-finding")
        with self.assertRaisesRegex(GateStop, "missing redefinition"):
            self.rows()

    def test_unknown_design_principles_do_not_anchor_the_proposal(self):
        self.edit(lambda p: p["items"][0]["principles"][0].update(id="UXD-37"))
        with self.assertRaisesRegex(GateStop, "unknown design principle"):
            self.rows()

    def test_wrong_paths_and_requirements_are_rejected(self):
        self.edit(lambda p: p["items"][0].update(allowed_code_paths=["unrelated.css"]))
        with self.assertRaisesRegex(GateStop, "code paths"):
            self.rows()
        self.edit(lambda p: p["items"][0].update(allowed_code_paths=["index.html"], requirement_ids=["REQ-other"]))
        with self.assertRaisesRegex(GateStop, "unknown PRD requirement"):
            self.rows()

    def test_unrelated_step_cannot_satisfy_the_design(self):
        step = self.packet["scenarios"][0]["steps"][0]
        self.edit(lambda p: p["items"][0]["acceptance"][0].update(step_id=step["id"], expected=step["expected"]))
        with self.assertRaisesRegex(GateStop, "no observed finding"):
            self.rows()

    def test_criterion_must_agree_with_the_saved_scenario(self):
        self.edit(lambda p: p["items"][0]["acceptance"][0].update(expected="There is a link."))
        with self.assertRaisesRegex(GateStop, "saved scenario"):
            self.rows()

    def test_a_passing_replay_step_must_produce_the_designed_outcome(self):
        rows = self.rows()
        run = self.packet["browser_runs"][1]
        run["steps"][1]["actual"] = BEFORE
        replace_artifact(self.packet, self.root, "artifact-replay-steps", lambda p: p.update(results=run["steps"]))
        with self.assertRaisesRegex(GateStop, "outcome not observed"):
            self.replay(rows)

    def test_old_design_is_checked_on_later_no_change_replays(self):
        self.packet = append_recovery_round(self.packet, self.root)
        self.replay(self.rows(), number=1)
        later = self.packet["browser_runs"][-1]
        later["steps"][1]["actual"] = "The list page loaded."
        aid = later["steps"][1]["artifact_ids"][0]
        replace_artifact(self.packet, self.root, aid, lambda p: p.update(results=later["steps"]))
        with self.assertRaisesRegex(GateStop, "outcome not observed"):
            self.replay(self.rows(), number=1)

    def test_substituted_visual_reference_is_rejected_in_both_policies(self):
        for case in ("happy", "code_first"):
            with self.subTest(case=case):
                self.packet = make_packet(self.root, case)
                attach_redefinition(self.packet, self.root)
                self.round = self.packet["rounds"][0]
                rows = self.rows()
                self.replay(rows)
                self.packet["visual_checks"][1]["reference_artifact_id"] = "artifact-replay-capture"
                with self.assertRaisesRegex(GateStop, "approved reference"):
                    self.replay(rows)
                self.edit(lambda p: p["items"][0]["visual_baseline"].update(reference_sha256="0" * 64))
                with self.assertRaisesRegex(GateStop, "reference SHA-256 mismatch"):
                    self.rows()

    def test_constraint_from_unrelated_region_is_insufficient(self):
        rows = self.rows()
        replace_artifact(self.packet, self.root, "artifact-replay-visual",
                         lambda p: p["inspection"]["observations"][0].update(region="footer"))
        with self.assertRaisesRegex(GateStop, "regional UI constraints"):
            self.replay(rows)

    def test_current_payload_and_hash_are_rechecked(self):
        self.rows()
        path = self.root / "artifacts/artifact-redefinition.json"
        path.write_bytes(path.read_bytes() + b"\n")
        with self.assertRaisesRegex(GateStop, "hash/content mismatch"):
            self.rows()

    def test_persona_findings_bind_the_actual_prd_requirements_and_criterion(self):
        records = self.packet["bundle"]["records"]
        prd_sha = self.rows()[0]["prd"]["sha256"]
        criterion = {"kind": "success", "index": 0, "description": EXPECTED, "status": "failed",
                     "observation": BEFORE, "requirement_ids": ["REQ-detail"]}
        journey = {"prd_sha256": prd_sha, "criteria": [criterion]}
        records["runs"].append({"id": "persona-run", "status": "completed", "scenario_id": "scenario-1", "persona_journey": journey})
        records["observations"].append({"id": "persona-observation", "run_id": "persona-run", "epistemic_status": "observed",
                                        "result": BEFORE, "persona_criterion": {"kind": "success", "index": 0}})
        self.round["persona_run_ids"] = ["persona-run"]
        finding = records["findings"][0]
        finding["requirement_ids"] = ["REQ-detail"]
        finding["observation_ids"].append("persona-observation")
        self.assertIn("persona-run", [o["run_id"] for o in self.rows()[0]["observations"]])
        journey["prd_sha256"] = "0" * 64
        with self.assertRaisesRegex(GateStop, "same PRD"):
            self.rows()
        journey["prd_sha256"] = prd_sha
        finding["requirement_ids"] = ["REQ-other"]
        with self.assertRaisesRegex(GateStop, "persona requirement coverage"):
            self.rows()
        finding["requirement_ids"] = ["REQ-detail"]
        criterion["description"] = "The list opens."
        with self.assertRaisesRegex(GateStop, "omits an observed step or failed persona criterion"):
            self.rows()

    def test_corrective_target_requires_its_failed_replay_and_preserves_prior_visual_constraints(self):
        packet = attach_corrective_round(self.packet, self.root)
        evidence = Evidence(packet, self.root)
        plans, replay = packet["rounds"], packet["replays"][1]
        fix = packet["fixes"][0]
        receipt = {"fix_id": fix["id"], "iteration": 1, "after_revision": fix["after_revision"], "at": END}
        event = {"phase": "replay", "status": "failed", "iteration": 1, "from_status": "running"}
        state = {"require_redefinition": True, "applied_fixes": [receipt], "permissions": {"read_only": {}}, "events": [event]}

        def resolve():
            return resolve_targets(state, Evidence(packet, self.root), plans[1], prewrite=True)

        resolved = resolve()
        old = resolved["round-1"][0]["acceptance"][0]
        self.assertEqual((old["superseded_by"]["fix_id"], old["expected_actual"]), ("fix-2", AFTER))
        only_applied = resolve_targets(state, evidence, plans[1])
        self.assertNotIn("superseded_by", only_applied["round-1"][0]["acceptance"][0])
        second_receipt = dict(receipt, fix_id="fix-2", iteration=2, after_revision=packet["fixes"][1]["after_revision"])
        state["applied_fixes"].append(second_receipt)
        resolved = resolve_targets(state, evidence, plans[1])
        for plan in plans:
            check_replay(evidence, plan, replay, resolved[plan["id"]])
        state["events"].clear()
        with self.assertRaisesRegex(GateStop, "preceding replay failure"):
            resolve()
        state["events"].append(event)
        # A failing privacy/visual check elsewhere cannot retire a value the task already produced.
        packet["browser_runs"][1]["steps"][1]["actual"] = AFTER
        replace_artifact(packet, self.root, "artifact-replay-steps", lambda p: p.update(results=packet["browser_runs"][1]["steps"]))
        with self.assertRaisesRegex(GateStop, "predecessor target's mismatch"):
            resolve()
        packet["browser_runs"][1]["steps"][1]["actual"] = BEFORE
        replace_artifact(packet, self.root, "artifact-replay-steps", lambda p: p.update(results=packet["browser_runs"][1]["steps"]))
        visual = next(v for v in packet["visual_checks"] if v["run_id"] == "replay-2")
        replace_artifact(packet, self.root, visual["comparison_artifact_id"],
                         lambda p: next(o for o in p["inspection"]["observations"] if o["aspect"] == "spacing").update(region="footer"))
        with self.assertRaisesRegex(GateStop, "regional UI constraints"):
            check_replay(Evidence(packet, self.root), plans[0], replay, resolve()["round-1"])

    def test_supersession_cannot_waive_unrelated_requirements_or_name_a_foreign_predecessor(self):
        packet = attach_corrective_round(self.packet, self.root)
        fix = packet["fixes"][0]
        state = {"applied_fixes": [{"fix_id": fix["id"], "iteration": 1, "after_revision": fix["after_revision"], "at": END}],
                 "permissions": {"read_only": {}}, "events": [{"phase": "replay", "status": "failed", "iteration": 1, "from_status": "running"}]}
        def resolve():
            return resolve_targets(state, Evidence(packet, self.root), packet["rounds"][1], prewrite=True)
        original = Evidence(packet, self.root).payload("design-2")
        replace_artifact(packet, self.root, "design-2", lambda p: p["items"][0]["acceptance"][0].pop("supersedes"))
        with self.assertRaisesRegex(GateStop, "conflicting targets"):
            resolve()
        wrong = copy.deepcopy(original)
        wrong["items"][0]["acceptance"][0]["supersedes"][0]["finding_id"] = "foreign-finding"
        replace_artifact(packet, self.root, "design-2", lambda p: p.update(wrong))
        with self.assertRaisesRegex(GateStop, "active, applied predecessor"):
            resolve()
        replace_artifact(packet, self.root, "artifact-context", lambda p: p["sources"][-1]["requirements"].append({"id": "REQ-fees", "text": "Read the fees."}))
        original["items"][0].update(requirement_ids=["REQ-fees"])
        replace_artifact(packet, self.root, "design-2", lambda p: p.update(original))
        with self.assertRaisesRegex(GateStop, "PRD, requirement coverage"):
            resolve()

    def test_withdrawn_research_cannot_remain_as_inferred_support(self):
        records = self.packet["bundle"]["records"]
        records["evidence"].append(dict(records["evidence"][0], id="withdrawn-evidence", source_id="withdrawn-source"))
        records["sources"].append(dict(records["sources"][0], id="withdrawn-source", retention_status="withdrawn"))
        records["claims"][0]["evidence_ids"].append("withdrawn-evidence")
        with self.assertRaisesRegex(GateStop, "unavailable research evidence"):
            self.rows()


if __name__ == "__main__":
    unittest.main()
