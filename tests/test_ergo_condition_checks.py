"""CLI comparisons using constructed captures and explicit synthetic profiles."""
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from _paths import SKILL
from ergoqa import analyze, png
from test_ergo_fixes import el, profile
from test_ergo_pipeline import bind_fixture_profile, make_run


def prepare_case(root):
    run_dir = make_run(root)
    owner = profile("EP-01", cvd="deutan")
    control = profile("EP-zero", cvd="deutan")
    control["attributes"]["vision"]["cvd_severity"] = 0
    bind_fixture_profile(run_dir, owner)
    (root / "profiles.json").write_text(json.dumps([owner, control]))
    for path in run_dir.glob("S-*.json"):
        snap = json.loads(path.read_text())
        # The capped browser rectangle can locate the viewport intersection.
        # A rotated or masked target instead carries unsupported geometry.
        for name, y, fields in (
            ("unsupported", 20, {"visible_geometry": "unsupported", "visible_box": None}),
            ("supported", 20, {}),
            ("disabled", 20, {"enabled": False}),
        ):
            snap["elements"].append(el(name, "button", (0, y, 12, 12), interactive=True,
                                       roles=("primary",), tag="button", **fields))
        snap["elements"].append(el("edge", "button", (330, 200, 360, 44), interactive=True,
                                   roles=("primary",), tag="button", visible_geometry="measured",
                                   visible_box={"x": 330, "y": 200, "w": 30, "h": 44}))
        path.write_text(json.dumps(snap))
    return run_dir


def android_case(root, before_width=47, *, cli=SKILL / "scripts/ergo_qa.py"):
    root.mkdir()
    xml = root / "controls.xml"
    # Same density and task state, with one neighbouring 48 dp target as a control.
    nodes = (
        f'<node class="android.widget.Button" resource-id="submit" clickable="true" visible-to-user="true" bounds="[0,0][{before_width * 3},144]"/>',
        '<node class="android.widget.Button" resource-id="cancel" clickable="true" visible-to-user="true" bounds="[180,0][324,144]"/>',
    )
    xml.write_text('<hierarchy rotation="0">' + ''.join(nodes) + '</hierarchy>')
    shot = root / "source.png"
    png.write_png(shot, png.new_image(1080, 2340, 3, (240, 240, 240)))
    capture = root / "S-R-android-000.json"
    subprocess.run([sys.executable, "-B", str(cli), "android-snapshot", "--xml", str(xml), "--png", str(shot),
                    "--device", "galaxy-s24", "--density", "480", "--out", str(capture)], check=True, capture_output=True)
    snap = json.loads(capture.read_text())
    (root / "run.json").write_text(json.dumps({
        "schema_version": "ergo-run.v1", "run_id": "R-android", "scenario_id": "SC-native", "profile_id": "EP-01",
        "driver": {"name": "constructed-xml", "version": "1", "browser": None}, "device": snap["device"], "mode": "scripted",
        "started_at": snap["captured_at"], "ended_at": snap["captured_at"], "status": "completed", "success": None, "steps": [],
    }))
    (root / "profiles.json").write_text(json.dumps([profile("EP-01")]))
    return root


class ConditionChecks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.run = prepare_case(self.root)

    def command(self, *args):
        return subprocess.run([sys.executable, "-B", str(SKILL / "scripts/ergo_qa.py"), *map(str, args)],
                              capture_output=True, text=True)

    def analyze(self):
        out = self.root / "analysis.json"
        result = self.command("analyze", "--profiles", self.root / "profiles.json", "--runs", self.run,
                              "--cross-profile", "--no-gaze", "--out", out)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(out.read_text())["analyses"][0]

    def test_reach_geometry_and_cvd_strength_on_same_capture(self):
        analysis = self.analyze()
        self.assertEqual(analysis["profile_binding_status"], "matched")
        rows = analysis["observations"]
        reach = {o["selectors"][0]: o for o in rows if o["check_id"] == "RH-01" and o["profile_id"] == "EP-01"}
        self.assertEqual(reach["#supported"]["severity"], "P2")
        self.assertNotIn("#disabled", reach)
        self.assertIsNone(reach["#unsupported"]["measurement"]["value"])
        self.assertEqual(reach["#unsupported"]["extra"]["verdict"], "inconclusive")
        self.assertEqual(reach["#edge"]["extra"]["point_basis"], "measured_viewport_visible_easiest")
        self.assertTrue(any(o["check_id"] == "PT-02" and "#supported" in o["selectors"] for o in rows))
        self.assertFalse(any(o["check_id"] in {"PT-01", "PT-02", "PT-03", "PT-04"}
                             and "#unsupported" in o["selectors"] for o in rows))
        colours = [o for o in rows if o["check_id"] == "PC-03"]
        self.assertEqual([(o["profile_id"], o["measurement"]["cvd_severity"]) for o in colours], [("EP-01", 1.0)])
        self.assertEqual(colours[0]["basis"], "model")
        self.assertNotEqual(analysis["evaluated_profile_sha256"]["EP-01"], analysis["evaluated_profile_sha256"]["EP-zero"])
        self.assertEqual(analysis["analysis_model_revision_sha256"], analysis["recorded_profile_binding"]["model_revision_sha256"])
        snap = json.loads((self.run / f"{colours[0]['snapshot_id']}.json").read_text())
        self.assertEqual(colours[0]["capture_sha256"], snap["screenshot"]["sha256"])
        self.assertEqual(colours[0]["capture_condition"]["viewport_css"], snap["device"]["viewport_css"])

    def test_contradictory_live_density_requires_explicit_rescore(self):
        path = self.run / "S-R-1-000.json"
        snap = json.loads(path.read_text())
        snap["device"]["dpr"] = 2.5
        path.write_text(json.dumps(snap))
        out = self.root / "analysis.json"
        args = ("analyze", "--runs", self.run, "--profiles", self.root / "profiles.json", "--no-gaze", "--out", out)
        denied = self.command(*args)
        self.assertEqual(denied.returncode, 2)
        self.assertIn("capture_condition_mismatch", denied.stderr)
        self.assertFalse(out.exists())
        self.assertEqual(self.command(*args, "--analytical-rescore").returncode, 0)
        analysis = json.loads(out.read_text())["analyses"][0]
        self.assertIsNone(analysis["verified_owner_profile_id"])
        self.assertFalse(any(o["snapshot_id"] == snap["snapshot_id"] and o["check_id"] in ("PT-02", "PT-03", "PT-04")
                             for o in analysis["observations"]))
        self.assertTrue(any("physical scale unavailable" in g for g in analysis["limitations"]))

    def test_zero_severity_view_preserves_colours_and_rejects_mismatched_profile(self):
        path = self.run / "S-R-1-000.json"
        snap = json.loads(path.read_text())
        snap["device"]["dpr"] = 1
        image = png.new_image(2, 2, 3, (186, 36, 49))
        png.write_png(self.root / "small.png", image)
        snap["screenshot"] = {"path": "small.png"}
        path = self.root / "snapshot.json"
        path.write_text(json.dumps(snap))
        out = self.root / "preview.png"
        args = ("view", "--snapshot", path, "--profiles", self.root / "profiles.json", "--profile", "EP-zero", "--out", out)
        result = self.command(*args)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(png.read_png(out), image)
        snap["device"]["orientation"] = "landscape"
        path.write_text(json.dumps(snap))
        self.assertEqual(self.command(*args).returncode, 2)
        self.assertEqual(png.read_png(out), image)

    def test_native_dp_threshold_and_adjacent_control(self):
        for width in (47, 48):
            case = android_case(self.root / f"android-{width}", width)
            report = self.root / f"report-{width}"
            result = self.command("swarm", "--runs", case, "--profiles", case / "profiles.json", "--no-gaze", "--allow-degraded", "--out", report)
            self.assertEqual(result.returncode, 0, result.stderr)
            findings = json.loads((report / "findings.json").read_text())["findings"]
            self.assertFalse(any(f["check_id"] == "PT-01" for f in findings))
            native = [f for f in findings if f["check_id"] == "PT-07"]
            if width == 48:
                self.assertEqual(native, [])
                continue
            item, = native
            self.assertEqual(item["selectors"], ["resource-id=submit"])
            self.assertEqual(item["measurement"]["value"], [47, 48])
            self.assertEqual((item["measurement"]["unit"], item["measurement"]["hit_area"], item["tier"]),
                             ("dp", "unverified", "hypothesis"))

    def test_focus_replay_binds_used_child_capture_only(self):
        child_dir = self.run / "probes" / "detail"
        child_dir.mkdir(parents=True)
        parent = json.loads((self.run / "run.json").read_text())
        # The declared entry and actual walk may reference different captures.
        # Reuse the local snapshot and element IDs across the two runs to ensure
        # the child's selector and screenshot cannot be supplied by the parent.
        sids = ["S-R-1-000", "S-R-1-001"]
        child = {**parent, "run_id": "R-focus-detail", "steps": [], "focus_walks": [{
            "phase": "detail", "snapshot_id": sids[1], "stops": [{"selector": "#child-pay", "dom_id": "child-pay",
            "name": "Pay", "indicator_px": 0, "in_viewport": True}, {"selector": "#delete", "dom_id": "delete",
            "obscured_fraction": 1, "obscured_by": "sticky", "in_viewport": True}],
        }]}
        (child_dir / "run.json").write_text(json.dumps(child))
        parent["probe_replays"] = [{"id": "detail", "status": "observed", "run_id": child["run_id"],
                                   "run_path": "probes/detail/run.json", "source_snapshot_id": sids[0], "snapshot_id": sids[0]}]
        (self.run / "run.json").write_text(json.dumps(parent))
        for sid in sids:
            snap = json.loads((self.run / f"{sid}.json").read_text())
            snap["run_id"] = child["run_id"]
            next(e for e in snap["elements"] if e["id"] == "pay")["selector"] = "#child-pay"
            if sid == sids[0]:
                snap["device"]["dpr"] = 2  # unused capture
            shutil.copyfile(self.run / snap["screenshot"]["path"], child_dir / snap["screenshot"]["path"])
            (child_dir / f"{sid}.json").write_text(json.dumps(snap))
        args = ("swarm", "--runs", self.run, "--profiles", self.root / "profiles.json", "--no-gaze", "--bundle", "--allow-degraded")
        report = self.root / "matched"
        result = self.command(*args, "--out", report)
        self.assertEqual(result.returncode, 0, result.stderr)

        def focus_results(directory):
            records = json.loads((directory / "bundle.json").read_text())["records"]
            focus = {o["check_id"]: o for o in records["observations"] if o.get("check_id") in ("SM-05", "SM-06")}
            return focus, {f["verification_status"] for f in records["findings"] if f.get("check_id") in focus}

        focus, statuses = focus_results(report)
        self.assertEqual(set(focus), {"SM-05", "SM-06"})
        self.assertEqual(focus["SM-05"]["selectors"], ["#child-pay"])
        self.assertEqual(statuses, {"verified"})
        self.assertEqual({o["capture_run_id"] for o in focus.values()}, {"R-focus-detail"})
        self.assertEqual({o["analysis_kind"] for o in focus.values()}, {"owner_execution"})
        used = child_dir / f"{sids[1]}.json"
        original = json.loads(used.read_text())
        for key, value in (("dpr", 2), ("viewport_css", [320, 780])):
            with self.subTest(key=key):
                used.write_text(json.dumps({**original, "device": {**original["device"], key: value}}))
                denied = self.command(*args, "--out", self.root / "blocked")
                self.assertEqual(denied.returncode, 2)
                self.assertIn("capture_condition_mismatch", denied.stderr)
                self.assertFalse((self.root / "blocked").exists())
                report = self.root / key
                rescore = self.command(*args, "--analytical-rescore", "--out", report)
                self.assertEqual(rescore.returncode, 0, rescore.stderr)
                focus, statuses = focus_results(report)
                self.assertEqual(statuses, {"unverified"})
                self.assertEqual({o["analysis_kind"] for o in focus.values()}, {"analytical_cross_profile"})
                self.assertEqual(focus["SM-05"]["capture_condition"][key], value)

    def test_verified_legacy_capture_digest_and_separate_native_screens(self):
        case = android_case(self.root / "legacy")
        path = case / "S-R-android-000.json"
        snap = json.loads(path.read_text())
        snap["screenshot"].pop("sha256")
        snap["surface"]["title"] = "Checkout"
        path.write_text(json.dumps(snap))
        snap["snapshot_id"] = "S-R-android-001"
        snap["step_index"] = 1
        snap["surface"]["title"] = "Order details"
        node = next(e for e in snap["elements"] if e["selector"] == "resource-id=submit")
        node["box"]["w"] = 20
        node["native"]["bounds_px"][2] = 60
        (case / "S-R-android-001.json").write_text(json.dumps(snap))
        digest = hashlib.sha256((case / "source.png").read_bytes()).hexdigest()
        report = self.root / "native-report"
        run = self.command("swarm", "--runs", case, "--profiles", case / "profiles.json", "--no-gaze", "--allow-degraded", "--bundle", "--out", report)
        self.assertEqual(run.returncode, 0, run.stderr)
        found = [f for f in json.loads((report / "findings.json").read_text())["findings"] if f["check_id"] == "PT-07"]
        self.assertEqual({(tuple(f["snapshot_ids"]), tuple(f["measurement"]["value"])) for f in found},
                         {(("S-R-android-000",), (47, 48)), (("S-R-android-001",), (20, 48))})
        self.assertEqual(len({f["screen_key"] for f in found}), 2)
        records = json.loads((report / "bundle.json").read_text())["records"]
        self.assertEqual({o["capture_sha256"] for o in records["observations"] if o["check_id"] == "PT-07"}, {digest})
        self.assertTrue(all(f["verification_status"] == "unverified" for f in records["findings"]))
        self.assertNotIn("sha256", json.loads(path.read_text())["screenshot"])
        (case / "source.png").unlink()
        offline = analyze.analyze_run(case, json.loads((case / "profiles.json").read_text()), gaze_enabled=False, verify_screenshots=False)
        self.assertEqual({o["capture_sha256"] for o in offline["observations"] if o["check_id"] == "PT-07"}, {None})
