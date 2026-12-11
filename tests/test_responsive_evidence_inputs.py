"""Hash-bound companion measurements distinguish observed defects from missing evidence."""
import copy
from datetime import datetime, timedelta, timezone
import json
import shutil
import subprocess
import unittest

import test_loop_responsive_ui as fixtures
from loop_factory import END, REGRESSION_AT, REPLAY_END, SKILL, replace_artifact
from uxloop.contracts import validate_packet
from uxloop.evidence import Evidence
from uxloop.io import GateStop, digest, scoped_revision, timestamp
from uxloop.react_audit import source_failures
from uxloop.responsive import verify_replay


def strict_failure(audit, *codes):
    audit.update(ok=False, violations=[dict(code=code, severity="error") for code in codes],
                 summary=dict(errors=len(codes), totalViolations=len(codes), warnings=0))
    return audit


class ResponsiveEvidenceInputs(unittest.TestCase):
    def setUp(self):
        fixtures.ResponsiveLoopTests.setUp(self)
        self.evidence = Evidence(self.packet, self.root)
        self.replay = self.packet["replays"][0]
        self.regression = self.replay["regression"]["artifact_id"]
        self.journey = self.packet["goal"]["react_ui_journeys"][0]
        self.run = self.evidence.runs["replay-1"]
        self.runtime = self.run["evidence"]["runtime"]
        self.audit = self.evidence.payload(self.regression)["react_audit"]
        self.probe = self.evidence.payload(self.runtime)["design_probe"]

    def verify(self, *, audit=None, probe=None, baseline=END, write=None, workspace=None):
        if audit is not None:
            replace_artifact(self.packet, self.root, self.regression, lambda r: r.update(react_audit=audit))
        if probe is not None:
            replace_artifact(self.packet, self.root, self.runtime, lambda r: r.update(design_probe=probe))
        with self.evidence.adjudicate_replay():
            verify_replay(self.evidence, self.replay, timestamp(baseline), write, workspace=workspace)

    def stopped(self, status, **inputs):
        with self.assertRaises(GateStop) as caught:
            self.verify(**inputs)
        self.assertEqual(caught.exception.status, status, caught.exception.reason)
        return caught.exception.reason

    def test_source_capture_requires_current_replay_revision_and_collection_interval(self):
        for field, value in (("replay_id", "another-replay"), ("code_revision", "0" * 64), ("collected_at", END),
                             ("collected_at", "2029-01-01T00:00:00Z"), ("collected_at", "2026-09-14"),
                             ("collected_at", None)):
            with self.subTest(field=field, value=value):
                audit = copy.deepcopy(self.audit)
                audit["capture"][field] = value
                self.stopped("unknown", audit=audit)
        del self.audit["capture"]
        self.stopped("unknown", audit=self.audit)

    def test_live_source_collection_must_follow_last_write_even_in_current_receipt(self):
        now = datetime.now(timezone.utc)
        self.evidence.artifacts[self.regression]["created_at"] = now.isoformat()
        self.packet["mode"] = "live"
        self.audit["capture"]["collected_at"] = (now - timedelta(minutes=2)).isoformat()
        reason = self.stopped("unknown", audit=self.audit, baseline=(now - timedelta(minutes=3)).isoformat(),
                              write=(now - timedelta(minutes=1)).isoformat())
        self.assertIn("latest write", reason)

    def test_import_requires_minimized_fields_and_consistent_violation_projection(self):
        self.audit["stack"]["vite"] = False
        strict_failure(self.audit, "STACK_MISSING_DEP")
        for change in (
            lambda a: a.update(root="/private/checkout"), lambda a: a["stack"].update(notes="private"),
            lambda a: a["violations"][0].update(file="src/private.tsx"),
            lambda a: a["violations"][0].update(message="private"), lambda a: a["violations"][0].update(severity="warning"),
            lambda a: a["violations"][0].update(code="UNKNOWN"), lambda a: a.update(violations=[None]),
            lambda a: a["summary"].update(errors=True), lambda a: a["summary"].update(totalViolations=2),
            lambda a: a.update(violations=[]), lambda a: a.update(ok=True),
            lambda a: a["routes"]["intro"].update(file="unselected.html"),
        ):
            with self.subTest(change=change.__code__.co_firstlineno):
                audit = copy.deepcopy(self.audit)
                change(audit)
                self.stopped("unknown", audit=audit)

    def test_strict_failure_requires_supporting_field_and_preserves_actual_issue(self):
        reasons = []
        for section, field, value, code in (("stack", "motion", False, "STACK_MISSING_DEP"),
                                            ("stack", "vite", False, "STACK_MISSING_DEP"),
                                            ("surfaceAndResponsive", "effectWaterfallHits", 2, "PERF_EFFECT_FETCH_WATERFALL"),
                                            ("surfaceAndResponsive", "glassOpacityZero", 1, "GLASS_OPACITY_ZERO")):
            with self.subTest(field=field):
                audit = copy.deepcopy(self.audit)
                audit[section][field] = value
                self.stopped("unknown", audit=audit)
                strict_failure(audit, *([code] * (value or 1)))
                reason = self.stopped("failed", audit=audit)
                self.assertIn(code, reason)
                reasons.append(reason)
                del audit[section][field]
                self.stopped("unknown", audit=audit)
        self.assertEqual(len(set(reasons)), len(reasons))

    def test_checked_and_failed_heads_both_require_the_selected_reviewed_html(self):
        self.packet["goal"]["code_paths"].append("other.html")
        for failed in (False, True):
            for file in (None, "other.html", "../index.html", "/index.html", "unreviewed.html"):
                with self.subTest(failed=failed, file=file):
                    audit = copy.deepcopy(self.audit)
                    head = audit["routes"]["landing"]
                    if failed:
                        head.update(status="failed", ogTitle=False)
                        strict_failure(audit, "HEAD_OG_MISSING")
                    if file is None:
                        del head["file"]
                    else:
                        head["file"] = file
                    self.stopped("unknown", audit=audit)
        self.audit["routes"]["landing"] = {"status": "not_verified"}
        self.stopped("unknown", audit=strict_failure(self.audit, "HEAD_MISSING"))

    def test_right_file_distinguishes_wrong_canonical_from_malformed_or_absent_observations(self):
        head = self.audit["routes"]["landing"]
        self.journey["public_origin"] = "https://public.example.test"
        self.assertIn("canonicalOrigin", self.stopped("failed", audit=self.audit))
        head["canonicalOrigin"] = self.journey["public_origin"]
        self.verify(audit=self.audit)
        head.update(canonicalPath="/other", canonicalMatchesOgUrl=False, status="failed")
        strict_failure(self.audit, "HEAD_CANONICAL_MISMATCH")
        reason = self.stopped("failed", audit=self.audit)
        self.assertIn("canonicalPath", reason)
        self.assertIn("HEAD_CANONICAL_MISMATCH", reason)
        for field, value in (("canonicalPath", "/product?private=1"), ("canonicalOrigin", "https://login@site.test"),
                             ("canonicalOrigin", "https://site.test:65536"), ("canonicalOrigin", "https://site.test/private")):
            with self.subTest(field=field, value=value):
                audit = copy.deepcopy(self.audit)
                audit["routes"]["landing"][field] = value
                self.stopped("unknown", audit=audit)
        del head["canonicalOrigin"]
        self.stopped("unknown", audit=self.audit)
        del head["canonicalPath"]
        self.assertIn("HEAD_CANONICAL_MISMATCH", self.stopped("failed", audit=self.audit))

    def test_probe_cannot_be_substituted_between_runs_routes_or_capture_intervals(self):
        for key, value in (("run_id", "replay-tablet"), ("scenario_digest", "0" * 64), ("code_revision", "0" * 64),
                           ("origin", "https://other.example.test"), ("pathname", "/other"), ("pathname", "/product?q=private"),
                           ("collected_at", END), ("collected_at", REPLAY_END), ("collected_at", REGRESSION_AT),
                           ("collected_at", "invalid")):
            with self.subTest(key=key, value=value):
                probe = copy.deepcopy(self.probe)
                probe["capture"][key] = value
                self.stopped("unknown", probe=probe)
        del self.probe["capture"]
        self.stopped("unknown", probe=self.probe)

    def test_coarse_measurements_distinguish_skipped_controls_and_fine_pointers(self):
        for method in ("touch", "coarse-pointer"):
            self.evidence.scenarios[self.run["scenario_id"]]["input_method"] = method
            self.stopped("unknown", probe=self.probe)
        self.probe["viewport"]["isCoarse"] = True
        self.probe["coarseTargetsOutsideViewport"] = 3
        self.verify(probe=self.probe)
        for value in (-1, True, None):
            self.stopped("unknown", probe={**self.probe, "coarseTargetsOutsideViewport": value})
        self.evidence.scenarios[self.run["scenario_id"]]["input_method"] = "mouse"
        self.probe["viewport"]["isCoarse"] = False
        self.stopped("unknown", probe=self.probe)
        self.probe["coarseTargetsOutsideViewport"] = 0
        self.verify(probe=self.probe)
        del self.probe["viewport"]["isCoarse"]
        self.stopped("unknown", probe=self.probe)

    def test_retry_requires_a_concrete_observation_and_identifies_the_failing_check(self):
        self.probe["viewport"]["isCoarse"] = True
        self.probe["ok"] = False
        reason = set()
        for key, valid, invalid in (
            ("coarseTouchTargetFailures", dict(tag="button", text="[redacted]", width=44, height=44),
             [dict(tag="button", text="[redacted]", width=45, height=70), dict(tag="button", width=32, height=20)]),
            ("coarseInputFontFailures", dict(tag="input", fontSize=15.5), [dict(tag="div", fontSize=12), dict(tag="input", fontSize=16)]),
            ("nonOverlayShadowHits", dict(tag="section", className="[redacted]", boxShadow="rgb(0, 0, 0) 0px 2px 1px"),
             [dict(tag="div", className="[redacted]", boxShadow="none")]),
            ("missingAltImages", "img", ["button"]), ("unnamedButtons", "div", ["", "not a tag"]),
        ):
            with self.subTest(check=key):
                observed = self.stopped("failed", probe={**self.probe, key: [valid]})
                self.assertIn(key, observed)
                reason.add(observed)
                for item in [None, *invalid]:
                    self.stopped("unknown", probe={**self.probe, key: [item]})
        self.probe["horizontalOverflow"] = True
        self.probe["viewport"]["scrollWidth"] += 20
        overflow = self.stopped("failed", probe=self.probe)
        self.assertIn("horizontalOverflow", overflow)
        self.assertNotIn(overflow, reason)

    def test_required_safe_area_needs_physical_insets_and_distinct_measured_targets(self):
        self.journey["require_safe_area"] = True
        safe = self.probe["safeArea"]
        row = dict(index=0, tag="button")
        safe.update(status="failed", targetCount=2, failures=[row])
        self.probe["ok"] = False
        self.assertIn("nonzero inset", self.stopped("unknown", probe=self.probe))
        safe["insets"]["top"] = 12.5
        self.assertIn("safeArea", self.stopped("failed", probe=self.probe))
        for rows in ([row, row], [dict(index=True, tag="span")], [dict(index=2, tag="button")], [None], [dict(index=0)]):
            with self.subTest(rows=rows):
                safe["failures"] = rows
                self.stopped("unknown", probe=self.probe)
        safe.update(failures=[], status="checked")
        self.probe["ok"] = True
        self.verify(probe=self.probe)
        safe.update(targetCount=0, status="not_verified")
        self.stopped("unknown", probe=self.probe)

    def test_read_scope_must_be_safe_disjoint_and_attached_to_journeys(self):
        goal = self.packet["goal"]
        goal["react_audit_read_paths"] = ["dist/landing.html"]
        self.journey["head_file"] = "dist/landing.html"
        self.assertEqual(validate_packet(self.packet), [])
        for path in ("../private.key", "index.html", "dist/landing.html"):
            with self.subTest(path=path):
                goal["react_audit_read_paths"] = ["dist/landing.html", path]
                self.assertTrue(validate_packet(self.packet))
        goal["react_audit_read_paths"] = ["dist/landing.html"]
        del goal["react_ui_journeys"]
        self.assertIn("responsive journey", " ".join(validate_packet(self.packet)))

    def test_preflight_binds_extra_file_names_and_candidate_rechecks_their_current_bytes(self):
        goal = self.packet["goal"]
        goal["react_audit_read_paths"] = ["product.html"]
        self.journey["head_file"] = "product.html"
        self.audit["routes"]["landing"]["file"] = "product.html"
        source = self.site / "product.html"
        source.write_text("<title>Product</title>", encoding="utf-8")
        names = sorted(goal["code_paths"] + goal["react_audit_read_paths"])
        capture = self.audit["capture"]
        self.stopped("unknown", audit=self.audit)
        capture.update(audit_scope_sha256=digest(names), audit_revision="not-a-digest")
        self.stopped("unknown", audit=self.audit)
        capture["audit_revision"] = digest({name: (self.site / name).read_text(encoding="utf-8") for name in names})
        self.verify(audit=self.audit, workspace=self.site)
        source.write_text("<title>Changed</title>", encoding="utf-8")
        self.verify(audit=self.audit)
        self.stopped("unknown", audit=self.audit, workspace=self.site)
        capture["audit_scope_sha256"] = digest(goal["code_paths"])
        self.stopped("unknown", audit=self.audit)

    @unittest.skipUnless(shutil.which("jq"), "The companion shell auditor requires jq")
    def test_shipped_source_audits_round_trip_clean_and_missing_dependency(self):
        companion = SKILL.parent / "react-design-system"
        templates = companion / "assets/templates"
        html = (templates / "index.html").read_text(encoding="utf-8").replace('https://example.com/"', 'https://example.test/product"')
        (self.site / "index.html").write_text(html, encoding="utf-8")
        source = self.site / "src"
        (source / "motion").mkdir(parents=True)
        shutil.copyfile(templates / "glass-and-motion.css", source / "motion/motion.css")
        for name in ("route-disclosure.tsx", "route-disclosure.stories.tsx"):
            shutil.copyfile(templates / name, source / name)
        (source / "skeleton.tsx").write_text("export function Skeleton() { return <div aria-busy='true' />; }", encoding="utf-8")
        dependencies = dict.fromkeys(("react", "vite", "@base-ui/react", "motion", "@tanstack/react-query",
                                      "@tanstack/react-router", "@tanstack/react-table", "zustand", "ky", "@storybook/react-vite"), "*")
        goal = self.packet["goal"]
        reads = ["package.json", *sorted(p.relative_to(self.site).as_posix() for p in source.rglob("*") if p.is_file())]
        goal["react_audit_read_paths"] = reads
        revision = scoped_revision(self.site, goal["code_paths"])
        self.replay["regression"]["code_revision"] = revision
        binding = self.root / "collector-binding.json"
        binding.write_text(json.dumps(dict(replay_id=self.replay["id"], code_revision=revision,
                                           code_paths=goal["code_paths"], read_paths=reads)), encoding="utf-8")
        for expected in ([], ["STACK_MISSING_DEP vite"]):
            if expected:
                del dependencies["vite"]
            (self.site / "package.json").write_text(json.dumps({"dependencies": dependencies}), encoding="utf-8")
            before = datetime.now(timezone.utc)
            result = subprocess.run(["bash", str(companion / "scripts/audit-react-ds.sh"), "--root", str(self.site),
                                     "--loop-binding", str(binding)], capture_output=True, text=True, timeout=15)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.evidence.artifacts[self.regression]["created_at"] = datetime.now(timezone.utc).isoformat()
            audit = json.loads(result.stdout)
            failures = source_failures(self.evidence, self.replay, audit, before, self.site)
            self.assertEqual(failures, expected)
