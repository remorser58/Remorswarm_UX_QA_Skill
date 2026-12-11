"""Exercise the public review entry point with local, synthetic files only."""
import base64
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from loop_factory import SKILL, make_packet, write_json
from test_loop_redefinition import attach_redefinition
from ergoqa import png
from uxloop.io import sha


class VisualReviewTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.red = png.encode(png.new_image(18, 18, 3, (255, 0, 0)))
        (self.root / "candidate.png").write_bytes(self.red)
        (self.root / "peer.png").write_bytes(self.red)

    def cli(self, *args, code=0):
        command = [sys.executable, "-B", str(SKILL / "scripts/ux_loop.py"),
                   "visual-review", "--asset-root", str(self.root)]
        proc = subprocess.run(command + list(map(str, args)), cwd=self.root, timeout=30,
                              capture_output=True, text=True)
        self.assertEqual(proc.returncode, code, proc.stderr or proc.stdout[:500])
        self.assertEqual(proc.stderr, "")
        data = json.loads(proc.stdout)
        self.assertIs(data["product_complete"], False)
        if code == 0:
            self.assertEqual(data["status"], "advisory")
            self.assertEqual(data["remorswarm_verdict"], "NOT_RUN")
        else:
            self.assertEqual(data["status"], "invalid")
        return data

    def test_one_review_preserves_packet_findings_and_separate_input_receipts(self):
        packet = make_packet(self.root)
        attach_redefinition(packet, self.root)
        write_json(self.root / "packet.json", packet)
        (self.root / "widget.tsx").write_text("if (loading) return null;\nreturn <button/>;")
        (self.root / "theme.css").write_text(":root { --ink: #eee; --canvas: #fff; --gap: 4px; }")
        before = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        data = self.cli("--source", "widget.tsx", "--tokens", "theme.css",
                        "--capture", "candidate.png", "--reference", "peer.png",
                        "--packet", "packet.json", "--evidence-root", self.root, "--check", "PAT-02")
        self.assertEqual(data["schema"], "remorswarm-visual-review.v1")
        self.assertEqual(data["inputs"]["capture"]["sha256"], sha(self.red))
        self.assertEqual(data["surface"]["platform"], "web")
        self.assertEqual(data["comparison"]["changed_fraction"], 0)
        self.assertIn("token_gap: CGFloat", data["tokens"]["swift_source"])
        self.assertEqual([q["id"] for q in data["journey"]["checks"]], ["PAT-02"])
        self.assertTrue(any(row["reported_outcome"] == "failed" for row in data["journey"]["runs"]))
        reasons = {item["reason"] for item in data["review_queue"]}
        self.assertTrue({"blank_pending", "verify_actual_text_pair", "inspect_recorded_outcome"} <= reasons)
        self.assertTrue(data["checkpoint"]["requires_human_review"])
        self.assertNotIn("widget.tsx", json.dumps(data))
        self.assertEqual(before, {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()})

    def test_candidate_does_not_change_existing_palette_or_peer_indices(self):
        (self.root / "blue.png").write_bytes(png.encode(png.new_image(9, 9, 3, (0, 0, 255))))
        peers = ("--peer-icon", "blue.png", "--peer-icon", "peer.png")
        baseline = self.cli(*peers)
        data = self.cli("--icon", "candidate.png", "--icon-sheet", *peers)
        self.assertEqual(data["existing_icons"], baseline["existing_icons"])
        self.assertEqual(data["icon"]["similar_peers"], [{"role": "peer_icon_1", "distance": 0}])
        self.assertNotIn("sheet_png_base64", self.cli("--icon", "candidate.png")["icon"])
        sheet = png.decode(base64.b64decode(data["icon"]["sheet_png_base64"], validate=True))
        self.assertEqual(sheet[:2], (480, 240))

    def test_perimeter_separates_fill_from_outline_and_pending_is_advisory(self):
        frame = bytearray(png.decode(self.red).data)
        frame[(9 * 18 + 9) * 3] = 0
        path = self.root / "focus.png"
        path.write_bytes(png.encode(png.make_image(18, 18, 3, frame)))
        args = ("--capture", "candidate.png", "--focused", "focus.png",
                "--pending", "peer.png", "--focus-box", 2, 2, 14, 14)
        result = self.cli(*args)
        self.assertEqual(result["focus"]["changed_pixels"], 0)
        self.assertTrue(result["pending"]["sampled_uniform"])
        frame[(9 * 18 + 1) * 3] = 0
        path.write_bytes(png.encode(png.make_image(18, 18, 3, frame)))
        self.assertEqual(self.cli(*args)["focus"]["changed_pixels"], 1)
        self.cli(*args[:-1], 19, code=2)
        self.cli(*args[:-5], code=2)

    def test_mismatched_screen_is_never_ranked_as_identical(self):
        (self.root / "wide.png").write_bytes(png.encode(png.new_image(18, 9, 3, (255, 0, 0))))
        data = self.cli("--capture", "candidate.png", "--peer-capture", "wide.png",
                        "--peer-capture", "peer.png")
        self.assertEqual(data["peer_screens"][0]["role"], "peer_capture_1")
        self.assertEqual(data["peer_screens"][1]["alignment"], "aspect_mismatch")
        self.assertIsNone(data["peer_screens"][1]["mean_rgb_delta"])

    def test_rejects_partial_requests_traversal_symlinks_and_unbounded_text(self):
        (self.root / "linked.png").symlink_to(self.root / "peer.png")
        (self.root / "nested").mkdir()
        (self.root / "nested" / "image.png").write_bytes(self.red)
        (self.root / "alias").symlink_to(self.root, target_is_directory=True)
        self.cli("--asset-root", "alias", "--icon", "peer.png", code=2)
        self.cli("--asset-root", "alias/nested", "--icon", "image.png", code=2)
        (self.root / "large.css").write_bytes(b" " * 262145)
        for args in [(), ("--capture", "candidate.png"), ("--reference", "peer.png"),
                     ("--check", "PAT-02"), ("--packet", "packet.json"),
                     ("--icon-sheet",), ("--icon", "linked.png"), ("--icon", "../peer.png"),
                     ("--source", "large.css"), ("--source", "peer.png"),
                     ("--peer-icon", "peer.png") * 33]:
            with self.subTest(args=args):
                self.cli(*args, code=2)

    def test_keyed_transparency_and_corrupt_images_are_never_scored(self):
        offset = self.red.index(b"IDAT") - 4
        keyed = self.red[:offset] + png._chunk(b"tRNS", b"\x00\xff\0\0\0\0") + self.red[offset:]
        for raw in (keyed, self.red[:-4], self.red + b"unexpected", b"bad"):
            (self.root / "bad.png").write_bytes(raw)
            result = self.cli("--icon", "bad.png", code=2)
            self.assertNotIn("icon", result)
