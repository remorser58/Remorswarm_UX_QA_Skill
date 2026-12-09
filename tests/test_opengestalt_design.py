"""Synthetic export contracts; these checks make no browser or model calls."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from loop_factory import SKILL
from uxloop.design_checks import DesignChecks
from uxloop.io import ContractError, sha
from uxloop.opengestalt import design_review


CANDIDATE = "dashboard"
PROFILE = "system-polish"


def dom_report():
    return {
        "schemaVersion": "gestalt-dom-audit-v4.2", "count": 1, "allFloorPass": True,
        "desktopViewport": {"width": 1440, "height": 900},
        "mobileViewport": {"width": 390, "height": 844},
        "items": [{"id": CANDIDATE, "rel": "unopened.html", "domFloorPass": True,
                   "rDomCraft": 90, "metrics": {"desktopOverflowX": 0, "mobileOverflowX": 0,
                   "lowContrastCount": 0, "collisionCount": 0, "smallTargetCount": 0},
                   "domIssues": []}],
    }


def score_report():
    return {
        "schemaVersion": "gestalt-score-v4.5", "evalProfile": PROFILE, "count": 1,
        "items": [{"id": CANDIDATE, "evalProfile": PROFILE, "rPixel": 99,
                   "rDomCraft": None, "rCraftComposite": 99, "domFloorPass": True}],
    }


def epoch_report():
    return {
        "schemaVersion": "gestalt-epoch-v4.5", "evalProfile": PROFILE,
        "judgeMode": "deterministic-human-prep", "converged": True,
        "ranked": [{"id": CANDIDATE, "reward": 99, "floorPass": True, "domFloorPass": True,
                    "positiveOrgans": [{"box_2d": [80, 60, 560, 640], "label": "not observed"}],
                    "slopMasks": [], "domIssues": [], "motionIssues": []}],
    }


def taste_report():
    return {
        "schemaVersion": "gestalt-taste-canvas-inject-v1", "rootTokenCount": 2,
        "rootTokens": {"--surface": "#fff", "--gap": "8px"},
        "numericRules": ["Use the reviewed 8px spacing scale."],
        "source": "must-not-be-opened.html", "rootCssBlock": "OMIT_CSS_BLOCK",
        "builderPromptBlock": "OMIT_BUILDER_INSTRUCTIONS", "pieces": [{"id": "OMIT_TEMPLATE"}],
    }


class OpenGestaltDesignTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()

    def save(self, kind, doc):
        path = self.root / (kind + ".json")
        path.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        return path

    def review(self, **reports):
        return design_review(profile=PROFILE, candidate=CANDIDATE,
                             **{kind: self.save(kind, doc) for kind, doc in reports.items()})

    def cli(self, *args):
        result = subprocess.run([sys.executable, str(SKILL / "scripts/ux_loop.py"), *map(str, args)],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=20)
        self.assertTrue(result.stdout, result.stderr)
        return result.returncode, json.loads(result.stdout)

    def test_profiles_and_card_hash_bind_source_and_context(self):
        catalog = DesignChecks()
        for profile in ("product-ui", "system-polish", "editorial-showcase"):
            page = catalog.page(None, 0, profile=profile)
            self.assertEqual(page["profile"]["id"], profile)
            self.assertTrue(page["checks"])
            for item in page["checks"]:
                card = catalog.get(item["id"])
                self.assertIn(profile, card["profiles"])
                self.assertEqual(card["profile_sha256"][profile], page["profile"]["sha256"])
                self.assertTrue(card["sources"])
                self.assertEqual(len(card["sha256"]), 64)
        doc = json.loads((catalog.root / "opengestalt-design-evidence.json").read_bytes())
        local = self.root / "opengestalt-design-evidence.json"
        local.write_text(json.dumps(doc))
        before = DesignChecks(self.root).get("OG-01")["sha256"]
        doc["profiles"]["system-polish"]["preserve"].append("New product-bound constraint")
        local.write_text(json.dumps(doc))
        self.assertNotEqual(DesignChecks(self.root).get("OG-01")["sha256"], before)

    def test_absent_audits_remain_not_run_despite_high_score_and_convergence(self):
        result = self.review(score=score_report(), epoch=epoch_report())
        self.assertEqual(result["imported"]["dom"]["reported_status"], "NOT_RUN")
        self.assertEqual(result["imported"]["epoch"]["critic_status"], "NOT_RUN")
        self.assertEqual(result["remorswarm_verdict"], "NOT_RUN")
        self.assertFalse(result["product_complete"])
        self.assertNotIn("positiveOrgans", json.dumps(result))
        self.assertNotIn("box_2d", json.dumps(result))

    def test_floor_issue_survives_upstream_true_and_high_reward(self):
        dom = dom_report()
        dom["items"][0]["metrics"]["desktopOverflowX"] = 10
        dom["items"][0]["domIssues"] = [{"severity": "floor", "code": "broken-img", "msg": "Broken image"}]
        result = self.review(dom=dom, score=score_report(), epoch=epoch_report())
        observed = result["imported"]["dom"]
        self.assertEqual(observed["reported_status"], "FAIL")
        self.assertTrue(observed["floor_flag_conflict"])
        self.assertFalse(observed["source_summary_consistent"])
        self.assertTrue(result["concerns"])
        self.assertEqual(result["remorswarm_verdict"], "NOT_RUN")
        self.assertFalse(result["product_complete"])

    def test_reported_clear_dom_is_not_a_remorswarm_pass(self):
        result = self.review(dom=dom_report())
        self.assertEqual(result["imported"]["dom"]["reported_status"], "PASS")
        self.assertEqual(result["imported"]["dom"]["verification"], "NOT_RUN")
        self.assertEqual(result["remorswarm_verdict"], "NOT_RUN")
        self.assertFalse(result["product_complete"])

    def test_declared_failure_cannot_be_erased_by_a_clear_other_report(self):
        score = score_report()
        score["items"][0]["domFloorPass"] = False
        epoch = epoch_report()
        epoch["ranked"][0]["domIssues"] = [{"severity": "floor", "code": "collision", "msg": "Overlap"}]
        result = self.review(dom=dom_report(), score=score, epoch=epoch)
        self.assertTrue(result["imported"]["epoch"]["reported_floor_failure"])
        self.assertTrue(result["imported"]["epoch"]["floor_flag_conflict"])
        self.assertGreaterEqual(len(result["concerns"]), 2)
        self.assertFalse(result["product_complete"])

    def test_native_motion_detail_field_is_imported_and_keeps_its_failure(self):
        epoch = epoch_report()
        epoch["ranked"][0]["motionIssues"] = [
            {"severity": "floor", "code": "CHAOTIC_STROBE_MOTION", "detail": "Peak frame delta 80%"},
            {"severity": "warn", "code": "MISSING_REDUCED_MOTION", "detail": "Continuous motion"},
        ]
        result = self.review(epoch=epoch)
        imported = result["imported"]["epoch"]
        self.assertEqual(imported["issues"][0]["message"], "Peak frame delta 80%")
        self.assertTrue(imported["reported_floor_failure"])
        self.assertEqual(result["remorswarm_verdict"], "NOT_RUN")

    def test_taste_export_emits_only_inert_review_candidates(self):
        result = self.review(taste=taste_report())
        taste = result["imported"]["taste"]
        self.assertEqual(taste["authority"], "unreviewed_proposal")
        self.assertEqual(taste["root_tokens"], taste_report()["rootTokens"])
        rendered = json.dumps(result)
        for forbidden in ("OMIT_CSS_BLOCK", "OMIT_BUILDER_INSTRUCTIONS", "OMIT_TEMPLATE",
                          "must-not-be-opened.html"):
            self.assertNotIn(forbidden, rendered)
        self.assertFalse(result["product_complete"])

    def test_cli_preserves_inputs_and_hashes_exact_bytes(self):
        dom = self.save("dom", dom_report())
        taste = self.save("taste", taste_report())
        raw = dom.read_bytes()
        original_names = set(self.root.iterdir())
        code, result = self.cli("design-review", "--profile", PROFILE, "--candidate", CANDIDATE,
                                "--dom", dom, "--taste", taste)
        self.assertEqual(code, 0, result)
        self.assertEqual(result["inputs"]["dom"]["sha256"], sha(raw))
        self.assertEqual(dom.read_bytes(), raw)
        self.assertEqual(set(self.root.iterdir()), original_names)
        self.assertEqual(result["status"], "advisory")
        self.assertEqual(result["remorswarm_verdict"], "NOT_RUN")

    def test_rejects_wrong_schema_candidate_count_and_boolean(self):
        changes = [
            lambda d: d.update(schemaVersion="future"),
            lambda d: d.update(count=True),
            lambda d: d.update(count=2),
            lambda d: d["items"][0].update(id="other"),
            lambda d: d["items"].append(copy.deepcopy(d["items"][0])),
            lambda d: d["items"][0].update(domFloorPass="true"),
            lambda d: d["items"][0].update(rDomCraft=True),
            lambda d: d["items"][0].update(rDomCraft=10 ** 500),
            lambda d: d["items"][0]["metrics"].update(collisionCount=1.5),
            lambda d: d.update(desktopViewport={"width": True, "height": 900}),
            lambda d: d["items"][0].update(domIssues=[{"severity": "PASS", "code": "a", "msg": "b"}]),
        ]
        for change in changes:
            with self.subTest(change=changes.index(change)):
                doc = dom_report()
                change(doc)
                with self.assertRaises(ContractError):
                    self.review(dom=doc)

    def test_rejects_profile_mismatch_unknown_mode_and_nonfinite_score(self):
        for kind, document, change in [
            ("score", score_report(), lambda d: d.update(evalProfile="product-ui")),
            ("score", score_report(), lambda d: d["items"][0].update(evalProfile="product-ui")),
            ("score", score_report(), lambda d: d["items"][0].update(rPixel=float("nan"))),
            ("score", score_report(), lambda d: d["items"][0].pop("rPixel")),
            ("epoch", epoch_report(), lambda d: d.update(judgeMode="unverified-magic")),
            ("epoch", epoch_report(), lambda d: d.update(converged="yes")),
            ("epoch", epoch_report(), lambda d: d["ranked"][0].update(floorPass=1)),
        ]:
            with self.subTest(kind=kind, change=repr(change)):
                change(document)
                with self.assertRaises(ContractError):
                    self.review(**{kind: document})

    def test_rejects_malformed_taste_contract(self):
        for change in (
            lambda d: d.update(rootTokenCount=9),
            lambda d: d.update(rootTokens={"background": "red"}, rootTokenCount=1),
            lambda d: d["rootTokens"].update({"--gap": 8}),
            lambda d: d.update(numericRules="execute me"),
        ):
            doc = taste_report()
            change(doc)
            with self.assertRaises(ContractError):
                self.review(taste=doc)

    def test_cli_rejects_duplicate_json_keys_and_invalid_filters(self):
        path = self.root / "duplicate.json"
        path.write_text('{"schemaVersion":"gestalt-score-v4.5","count":1,"count":2}')
        code, result = self.cli("design-review", "--profile", PROFILE, "--candidate", CANDIDATE, "--score", path)
        self.assertEqual(code, 2)
        self.assertEqual(result["status"], "invalid")
        for args in (("design-checks", "--profile", "unknown"),
                     ("design-checks", "OG-01", "--profile", PROFILE),
                     ("design-checks", "--profile", PROFILE, "--surface", " "),
                     ("design-checks", "--profile", PROFILE, "--offset", "-1")):
            code, result = self.cli(*args)
            self.assertEqual(code, 2, result)
            self.assertFalse(result["product_complete"])

    def test_cli_rejects_unpaired_unicode_without_a_traceback(self):
        bad_token = taste_report()
        bad_token["rootTokens"]["--gap"] = "\ud800"
        cases = [
            b'{"schemaVersion":"gestalt-taste-canvas-inject-v1","\\ud800":1,"\\ud800":2}',
            json.dumps(bad_token).encode("ascii"),
        ]
        for raw in cases:
            path = self.root / "surrogate.json"
            path.write_bytes(raw)
            result = subprocess.run(
                [sys.executable, str(SKILL / "scripts/ux_loop.py"), "design-review",
                 "--profile", PROFILE, "--candidate", CANDIDATE, "--taste", str(path)],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=20,
            )
            self.assertEqual(result.returncode, 2, result.stderr)
            self.assertNotIn("Traceback", result.stderr)
            self.assertEqual(json.loads(result.stdout)["status"], "invalid")

    def test_imported_review_is_not_an_improve_packet(self):
        path = self.save("review", self.review(dom=dom_report(), epoch=epoch_report()))
        code, result = self.cli("validate", path)
        self.assertEqual(code, 1)
        self.assertFalse(result["valid"])
        self.assertFalse(result["completion_assessed"])


if __name__ == "__main__":
    unittest.main()
