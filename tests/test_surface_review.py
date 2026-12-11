"""Offline review prompts and static candidates. No browser or product execution."""
import json
import unittest

import _paths  # noqa: F401
from uxloop.design_checks import DesignChecks
from uxloop.io import ContractError
from uxloop.surface_review import surface_review


class SurfaceReviewTests(unittest.TestCase):
    def test_no_source_stays_unresolved_without_a_verdict(self):
        report = surface_review("auto")
        self.assertEqual((report["platform"], report["platform_basis"]), ("unknown", "unknown"))
        self.assertEqual(report["patterns"], [])
        self.assertEqual(report["signals"], [])
        self.assertTrue(any("No source" in note for note in report["limitations"]))
        self.assertEqual(report["runtime_status"], "NOT_RUN")
        self.assertNotIn("PASS", json.dumps(report))
        self.assertNotIn("verdict", report)
        with self.assertRaises(ContractError):
            surface_review("desktop")

    def test_first_checks_change_with_surface_and_resolve_to_catalog(self):
        cases = [
            ("<nav><a /></nav>", "PAT-02"),
            ("<dialog><form><input /></form></dialog>", "PAT-05"),
            ('<input type="search">', "PAT-07"),
            ('<button aria-pressed="false"></button>', "PAT-04"),
            ("<IconButton />", "PAT-03"),
            ("<Toast />", "VID-99"),
            ("<form />", "PAT-06"),
            ("onSwipeLeft()", "PAT-10"),
        ]
        catalog = DesignChecks()
        for source, first in cases:
            with self.subTest(source=source):
                rows = surface_review("web", source)["priorities"]
                self.assertEqual(first, rows[0]["id"])
                self.assertEqual(len(rows), len({row["id"] for row in rows}))
                for row in rows:
                    self.assertEqual(row["title"], catalog.get(row["id"])["title"])
                    self.assertTrue(row["review"] and row["reason"])

    def test_native_platforms_and_adaptive_form_checks(self):
        for target, code, expected in (
            ("ios", "import SwiftUI\nTextField().sheet(isPresented: $editing)", ["VoiceOver", "Dynamic Type"]),
            ("android", "@Composable fun Profile() { OutlinedTextField() }", ["TalkBack", "system Back"]),
            ("android", '<EditText android:layout_height="wrap_content"/>', ["TalkBack", "insets"]),
        ):
            with self.subTest(target=target):
                report = surface_review("auto", code)
                self.assertEqual((report["platform"], report["platform_basis"]), (target, "inferred"))
                rows = {row["id"]: row["review"] for row in report["priorities"]}
                self.assertIn("PAT-06", rows)
                self.assertIn("PAT-14", rows)
                for clue in expected:
                    self.assertIn(clue, json.dumps(rows))
                self.assertNotIn("Shift+Tab", json.dumps(rows))

    def test_mixed_platforms_do_not_silently_default_to_web(self):
        code = "import UIKit\nimport androidx.compose.ui.Modifier\nbutton:focus { outline: 0 }"
        auto = surface_review("auto", code)
        self.assertEqual((auto["platform"], auto["platform_basis"]), ("unknown", "ambiguous"))
        self.assertEqual(auto["signals"], [])
        explicit = surface_review("web", code)
        self.assertEqual((explicit["platform"], explicit["platform_basis"]), ("web", "explicit"))
        self.assertEqual(explicit["signals"][0]["id"], "focus_reset")

    def test_icon_hit_target_guidance_keeps_platform_units_and_web_exceptions(self):
        for platform, unit in (("ios", "44 pt"), ("android", "48 dp"), ("web", "24 CSS px")):
            code = "<button><svg /></button>" if platform == "web" else "IconButton()"
            check = surface_review(platform, code)["priorities"][0]
            self.assertEqual(check["id"], "PAT-03")
            self.assertIn(unit, check["review"])
            if platform == "web":
                self.assertIn("exceptions", check["review"])

    def test_source_line_checks_are_minimized_ordered_and_bounded(self):
        code = """/* ignored
        prefers-reduced-motion */
        <nav>private_source_marker</nav>
        if (query.isLoading) return null
        <Skeleton />
        .action:focus-visible { outline: none }
        .spinner { animation: spin 2s infinite }
        .another:focus { outline: 0px }"""
        report = surface_review("auto", code)
        self.assertEqual(report["platform"], "web")
        self.assertNotIn("private_source_marker", json.dumps(report))
        self.assertEqual(report["runtime_status"], "NOT_RUN")
        self.assertEqual([(s["id"], s["line"]) for s in report["signals"]],
                         [("blank_pending", 4), ("skeleton_geometry", 5),
                          ("focus_reset", 6), ("reduced_motion", 7)])
        keys = [row["id"] for row in report["priorities"]]
        self.assertEqual(keys[:3], ["UXD-02", "PAT-04", "VID-62"])
        self.assertEqual(keys.count("UXD-02"), 1)
        self.assertTrue(all(s["observation"] and s["verify"] and s["check_id"] in keys
                            for s in report["signals"]))

    def test_comments_and_local_size_hints_do_not_raise_signals(self):
        code = """// if (isPending) return null
        <!-- <Skeleton /> -->
        /* .a:focus { outline: none } */
        <Skeleton height={48}/>
        <div className="skeleton h-12"></div>
        <Skeleton style={{ aspectRatio: 1 }}/>
        if (!loading) return null
        if (isPending) return <Progress />
        button:focus-visible { outline: 0.2rem solid black }
        .spinner { animation: none }"""
        self.assertEqual(surface_review("auto", code)["signals"], [])
        later = surface_review("web", code + '\n<div class="skeleton"></div>')
        self.assertEqual(later["signals"][0]["id"], "skeleton_geometry")

    def test_skeleton_size_stays_local_to_candidate(self):
        for code in (".skeleton { line-height: 1.4; height:auto }",
                     "<Skeleton height={0}/>", '<div class="skeleton h-0" />'):
            with self.subTest(code=code):
                report = surface_review("auto", ".skeleton { min-height: 80px }\n" + code)
                self.assertEqual(report["signals"][0]["line"], 2)
                self.assertEqual(report["signals"][0]["id"], "skeleton_geometry")

    def test_blank_pending_and_focus_forms(self):
        for code in ("isLoading ? null : <View />", "<Suspense fallback={null}>",
                     "query.isPending ? null : <Result />", 'if (status === "loading") return (null)',
                     "if (pending) {\nreturn <></> }", "if isLoading { EmptyView() }"):
            with self.subTest(code=code):
                self.assertEqual(surface_review("auto", code)["signals"][0]["id"], "blank_pending")
        code = '<button className="focus-visible:outline-none" />'
        self.assertEqual(surface_review("auto", code)["signals"][0]["id"], "focus_reset")

    def test_motion_hook_removes_only_textual_gap_and_keeps_runtime_review(self):
        for target, code, hook in (
            ("web", ".x { transition: opacity 0.2s }", "@media (prefers-reduced-motion: reduce) {}"),
            ("web", "<motion.div />", "useReducedMotion()"),
            ("ios", "withAnimation { open.toggle() }", "UIAccessibility.isReduceMotionEnabled"),
            ("android", "AnimatedVisibility(visible)", "ValueAnimator.areAnimatorsEnabled()"),
        ):
            with self.subTest(code=code):
                candidate = surface_review("auto", code)
                self.assertEqual(candidate["platform"], target)
                self.assertEqual(candidate["signals"][0]["id"], "reduced_motion")
                report = surface_review(target, code + "\n" + hook)
                self.assertEqual(report["signals"], [])
                self.assertIn("VID-62", [row["id"] for row in report["priorities"]])
                self.assertEqual(report["runtime_status"], "NOT_RUN")
