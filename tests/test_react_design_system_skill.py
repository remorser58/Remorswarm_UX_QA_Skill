"""Offline packaging and bounded-lookup integration tests for the react-design-system companion skill."""
from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

import _paths
from uxloop.io import code_snapshot, digest

REPO = _paths.REPO
PRIMARY_SKILL = _paths.SKILL
COMPANION_SKILL = REPO / "skills" / "react-design-system"
REF_SCRIPT = PRIMARY_SKILL / "scripts" / "ref.py"
LOOP_REFERENCE = PRIMARY_SKILL / "references" / "loop" / "react-design-system.md"
READING_JSON = PRIMARY_SKILL / "references" / "reading.json"

spec = importlib.util.spec_from_file_location("remorswarm_ref_check", REF_SCRIPT)
ref = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = ref
spec.loader.exec_module(ref)


class ReactDesignSystemIntegrationTests(unittest.TestCase):
    def test_companion_skill_provenance_matches_all_files(self):
        provenance_path = COMPANION_SKILL / "PROVENANCE.json"
        self.assertTrue(provenance_path.is_file())
        provenance = json.loads(provenance_path.read_text(encoding="utf-8"))
        self.assertEqual(
            provenance["source_repository"],
            "https://github.com/remorser58/react-design-system-skill",
        )
        expected = provenance["files"]
        self.assertIn("scripts/audit_heads.py", expected)
        actual = {
            p.relative_to(COMPANION_SKILL).as_posix()
            for p in COMPANION_SKILL.rglob("*")
            if p.is_file() and p.name not in {"PROVENANCE.json", "VERSION"}
        }
        self.assertEqual(actual, set(expected))
        for rel, receipt in expected.items():
            raw = (COMPANION_SKILL / rel).read_bytes()
            self.assertEqual(len(raw), receipt["bytes"], rel)
            self.assertEqual(hashlib.sha256(raw).hexdigest(), receipt["sha256"], rel)

    def test_companion_skill_frontmatter_pairs_and_eval_cases(self):
        for name in ("SKILL.md", "SKILL.ko.md"):
            raw = (COMPANION_SKILL / name).read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), name)
            text = raw.decode("utf-8")
            self.assertTrue(text.startswith("---\n"), name)
            self.assertIn('name: "react-design-system"', text, name)
        evals = [
            line
            for line in (COMPANION_SKILL / "assets" / "evals" / "react-design-system-cases.jsonl")
            .read_text(encoding="utf-8")
            .splitlines()
            if line.strip()
        ]
        self.assertEqual(len(evals), 20)

    def test_companion_audit_script_runs_strict_clean_and_dirty(self):
        script = COMPANION_SKILL / "scripts" / "audit-react-ds.sh"
        syntax = subprocess.run(["bash", "-n", str(script)], capture_output=True, text=True)
        self.assertEqual(syntax.returncode, 0, syntax.stderr)
        if not shutil.which("jq"):
            self.skipTest("jq not available")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            clean = root / "clean"
            (clean / "src" / "design-system" / "motion").mkdir(parents=True)
            (clean / "src" / "design-system" / "patterns").mkdir(parents=True)
            (clean / ".storybook").mkdir()
            shutil.copy2(COMPANION_SKILL / "assets" / "templates" / "index.html", clean / "index.html")
            shutil.copy2(
                COMPANION_SKILL / "assets" / "templates" / "glass-and-motion.css",
                clean / "src" / "design-system" / "motion" / "motion.css",
            )
            (clean / "src" / "design-system" / "patterns" / "skeleton.tsx").write_text(
                "export function Skeleton(){return <div className='min-h-dvh' />}\n",
                encoding="utf-8",
            )
            for filename in ("route-disclosure.tsx", "route-disclosure.stories.tsx"):
                shutil.copy2(COMPANION_SKILL / "assets/templates" / filename, clean / "src/design-system/patterns" / filename)
            (clean / "package.json").write_text(
                json.dumps(
                    {
                        "dependencies": {
                            "react": "19",
                            "@base-ui/react": "1",
                            "motion": "12",
                            "@tanstack/react-query": "5",
                            "@tanstack/react-router": "1",
                            "@tanstack/react-table": "8",
                            "zustand": "5",
                            "ky": "1",
                        },
                        "devDependencies": {"vite": "6", "@storybook/react-vite": "9"},
                    }
                ),
                encoding="utf-8",
            )
            res = subprocess.run(
                ["bash", str(script), "--root", str(clean), "--strict", "--json"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            clean_report = json.loads(res.stdout)
            self.assertTrue(clean_report["ok"], clean_report["violations"])
            self.assertEqual(clean_report["sourceSignals"], {"tokenDeclarations": True, "baseUiImport": True, "storyPlay": True})
            self.assertEqual(clean_report["routes"]["intro"]["status"], "not_verified")
            self.assertNotIn("canonicalPath", clean_report["routes"]["intro"])
            self.assertEqual(clean_report["routes"]["landing"]["status"], "checked")
            self.assertEqual(clean_report["routes"]["landing"]["canonicalPath"], "/")

            writes = ["src/design-system/patterns/route-disclosure.tsx"]
            reads = sorted(p.relative_to(clean).as_posix() for p in clean.rglob("*")
                           if p.is_file() and p.relative_to(clean).as_posix() not in writes)
            binding = root / "replay.json"
            binding.write_text(json.dumps({"replay_id": "replay-control", "code_paths": writes,
                                           "read_paths": reads, "code_revision": digest(code_snapshot(clean, writes))}))
            bound = json.loads(subprocess.check_output(["bash", str(script), "--root", str(clean), "--loop-binding", str(binding)]))
            self.assertTrue(bound["ok"], bound["violations"])
            self.assertEqual(bound["capture"]["audit_revision"], digest(code_snapshot(clean, writes + reads)))

            # Keep the clean control intact; remove only the reduced-motion fallback.
            dirty = root / "dirty"
            shutil.copytree(clean, dirty)
            motion = dirty / "src/design-system/motion/motion.css"
            motion.write_text(
                motion.read_text(encoding="utf-8").replace(
                    "(prefers-reduced-motion: reduce)", "print"
                ),
                encoding="utf-8",
            )
            res = subprocess.run(
                ["bash", str(script), "--root", str(dirty), "--strict", "--json"],
                capture_output=True, text=True,
            )
            report = json.loads(res.stdout)
            self.assertFalse(report["ok"])
            self.assertEqual(report["summary"]["errors"], 1)
            self.assertEqual(
                [v["code"] for v in report["violations"] if v["severity"] == "error"],
                ["REDUCED_MOTION_MISSING"],
            )

            # A second entry point must serve its own first-response head.
            intro = clean / "intro" / "index.html"
            intro.parent.mkdir()
            landing = (clean / "index.html").read_text(encoding="utf-8")
            intro.write_text(landing, encoding="utf-8")
            command = ["bash", str(script), "--root", str(clean), "--strict", "--json"]
            duplicate = json.loads(subprocess.check_output(command))
            self.assertEqual([v["code"] for v in duplicate["violations"]], ["HEAD_INTRO_DUPLICATES_LANDING"])
            distinct = landing.replace("Concise Value Proposition", "Introduction").replace(
                'https://example.com/"', 'https://example.com/intro/?preview=local#guide"'
            )
            intro.write_text(distinct, encoding="utf-8")
            checked = json.loads(subprocess.check_output(command))
            self.assertTrue(checked["ok"], checked["violations"])
            self.assertEqual(checked["routes"]["intro"]["status"], "checked")
            self.assertEqual(checked["routes"]["intro"]["canonicalPath"], "/intro/")
            self.assertNotIn("preview=local", json.dumps(checked))

            # Neither commented-out metadata nor client-only metadata counts for a crawler.
            intro.write_text(distinct.replace('property="og:title"', 'property="unused"').replace(
                "</head>", '<!-- <meta property="og:title" content="Intro"> --></head>'
            ).replace("</body>", '<meta property="og:title" content="Client title"></body>'), encoding="utf-8")
            (clean / "src" / "intro.jsx").write_text('import { motion } from "motion/react";\n', encoding="utf-8")
            regressed = json.loads(subprocess.check_output(command))
            self.assertFalse(regressed["ok"])
            self.assertEqual(regressed["routes"]["intro"]["status"], "failed")
            self.assertEqual({v["code"] for v in regressed["violations"]}, {"HEAD_OG_MISSING", "MOTION_IMPORT_OUTSIDE_LAYER"})

    def test_loop_reference_is_registered_lookup_only_and_bounded(self):
        self.assertTrue(LOOP_REFERENCE.is_file())
        manifest = json.loads(READING_JSON.read_text(encoding="utf-8"))
        for mode in ("research", "persona-qa", "ergonomics", "loop"):
            self.assertIn("references/loop/react-design-system.md", manifest["modes"][mode]["lookup_only"], mode)
            self.assertNotIn(
                "references/loop/react-design-system.md",
                manifest["modes"][mode]["before_first_action"],
                mode,
            )
        for sec in ("1", "2", "3", "4", "5", "6"):
            with self.subTest(section=sec):
                out = ref.reference_output(LOOP_REFERENCE, sec)
                self.assertIn(f"ID: {sec}\n", out)
                self.assertLessEqual(len(out.encode("utf-8")), ref.MAX_BYTES)


if __name__ == "__main__":
    unittest.main()
