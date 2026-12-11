"""Producer-side replay identity, source scope, and head parsing regressions."""
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone

import _paths
from uxloop.io import code_snapshot, digest

SCRIPTS = _paths.REPO / "skills/react-design-system/scripts"
spec = importlib.util.spec_from_file_location("react_audit_heads", SCRIPTS / "audit_heads.py")
heads = importlib.util.module_from_spec(spec)
spec.loader.exec_module(heads)


class BoundProducerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.root = self.base / "product"
        (self.root / "src").mkdir(parents=True)
        self.route = self.root / "index.html"
        self.route.write_bytes(b'<!doctype html><html><meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">\r\n'
                               b'<link rel="canonical" href="https://EXAMPLE.com:443/hello?private=yes#secret">'
                               b'<meta property="og:url" content="https://other.invalid/path">')
        (self.root / "src/private-name.ts").write_bytes('// 긴 레이블\r\n'.encode())
        self.paths = ["src/private-name.ts", "index.html", "deleted.js"]
        self.file = self.base / "binding.json"
        self.review(self.paths)

    def review(self, paths):
        revision = digest(code_snapshot(self.root, paths))
        self.file.write_text(json.dumps(dict(replay_id="replay-1", code_revision=revision, code_paths=paths)))
        return revision

    def invoke(self, *args):
        return subprocess.run(args, capture_output=True, text=True, check=False)

    def audit(self):
        return self.invoke("bash", str(SCRIPTS / "audit-react-ds.sh"), "--root", str(self.root), "--loop-binding", str(self.file))

    @unittest.skipUnless(shutil.which("jq"), "audit needs jq")
    def test_read_only_inputs_are_pinned_separately_from_patch_scope(self):
        (self.root / "package.json").write_text('{"dependencies":{"react":"19"}}')
        writes = ["src/private-name.ts"]
        reads = ["package.json", "index.html", "deleted.js"]
        revision = self.review(writes)
        data = json.loads(self.file.read_text())
        data["read_paths"] = reads
        self.file.write_text(json.dumps(data))
        result = self.audit()
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        capture = report["capture"]
        self.assertTrue(report["stack"]["react"])
        self.assertEqual(capture["code_revision"], revision)
        self.assertEqual(capture["audit_revision"], digest(code_snapshot(self.root, writes + reads)))
        self.assertEqual(capture["audit_scope_sha256"], digest(sorted(writes + reads)))

        helper = [sys.executable, str(SCRIPTS / "loop_binding.py")]
        args = [str(self.file), str(self.root), "index.html", ""]
        started = self.invoke(*helper, "begin", *args)
        self.assertEqual(started.returncode, 0, started.stderr)
        stamp = self.base / "stamp.json"
        stamp.write_text(started.stdout)
        self.route.write_bytes(self.route.read_bytes() + b"\n")
        ended = self.invoke(*helper, "finish", *args, str(stamp))
        self.assertNotEqual(ended.returncode, 0)
        self.assertEqual(ended.stdout, "")
        updated = json.loads(self.audit().stdout)["capture"]
        self.assertEqual(updated["code_revision"], revision)
        self.assertNotEqual(updated["audit_revision"], capture["audit_revision"])
        data["read_paths"] = reads + writes
        self.file.write_text(json.dumps(data))
        self.assertEqual(self.audit().returncode, 2)

    def test_accepts_4096_additional_reviewed_read_paths(self):
        data = json.loads(self.file.read_text())
        data["read_paths"] = [f"optional-{i}.js" for i in range(4096)]
        self.file.write_text(json.dumps(data))
        command = [sys.executable, str(SCRIPTS / "loop_binding.py"), "begin", str(self.file), str(self.root), "index.html", ""]
        accepted = self.invoke(*command)
        self.assertEqual(accepted.returncode, 0, accepted.stderr)
        self.assertEqual(json.loads(accepted.stdout)["audit_scope_sha256"], digest(sorted(self.paths + data["read_paths"])))
        data["read_paths"].append("excess.js")
        self.file.write_text(json.dumps(data))
        rejected = self.invoke(*command)
        self.assertNotEqual(rejected.returncode, 0)
        self.assertEqual(rejected.stdout, "")

    @unittest.skipUnless(shutil.which("jq"), "audit needs jq")
    def test_minimized_source_and_reviewed_revision(self):
        before = datetime.now(timezone.utc)
        result = self.audit()
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)
        self.assertTrue(data["strict"])
        self.assertFalse(data["ok"])
        for private in ("private-name", "private=yes", "#secret", str(self.root), "긴 레이블"):
            self.assertNotIn(private, result.stdout)
        self.assertNotIn("root", data)
        self.assertEqual({frozenset(v) for v in data["violations"]}, {frozenset({"code", "severity"})})
        self.assertEqual(len(data["violations"]), data["summary"]["totalViolations"])
        capture = data["capture"]
        self.assertEqual(set(capture), {"replay_id", "code_revision", "collected_at"})
        self.assertEqual(capture["replay_id"], "replay-1")
        self.assertEqual(capture["code_revision"], digest(code_snapshot(self.root, self.paths)))
        at = datetime.fromisoformat(capture["collected_at"])
        self.assertLessEqual(before, at)
        self.assertLessEqual(at, datetime.now(timezone.utc))
        head = data["routes"]["landing"]
        self.assertEqual((head["file"], head["canonicalOrigin"], head["canonicalPath"], head["status"]),
                         ("index.html", "https://example.com", "/hello", "failed"))
        self.assertTrue(head["deviceWidth"])
        self.assertFalse(head["canonicalMatchesOgUrl"])
        self.assertEqual(data["routes"]["intro"], {"status": "not_verified"})

    @unittest.skipUnless(shutil.which("jq"), "audit needs jq")
    def test_rejects_stale_partial_or_symlinked_scope(self):
        self.route.write_bytes(self.route.read_bytes() + b'\n')
        self.assertEqual(self.audit().returncode, 2)
        for missing in ("index.html", "src/private-name.ts"):
            self.review([p for p in self.paths if p != missing])
            result = self.audit()
            self.assertEqual(result.returncode, 2)
            self.assertEqual(result.stdout, "")
        self.review(self.paths)
        path = self.root / "src/private-name.ts"
        other = self.base / "outside"
        path.rename(other)
        path.symlink_to(other)
        self.assertEqual(self.audit().returncode, 2)

    def test_rejects_restored_bytes_during_collection(self):
        helper = [sys.executable, str(SCRIPTS / "loop_binding.py")]
        args = [str(self.file), str(self.root), "index.html", ""]
        started = self.invoke(*helper, "begin", *args)
        self.assertEqual(started.returncode, 0, started.stderr)
        stamp = self.base / "stamp.json"
        stamp.write_text(started.stdout)
        # Replace the inode with identical bytes, representing a restored edit.
        replacement = self.base / "restored"
        replacement.write_bytes(self.route.read_bytes())
        replacement.replace(self.route)
        ended = self.invoke(*helper, "finish", *args, str(stamp))
        self.assertNotEqual(ended.returncode, 0)
        self.assertEqual(ended.stdout, "")

    def test_implicit_head_ignores_inert_elements_and_body(self):
        self.route.write_text('''<!doctype html><html><title>A title</title>
        <template><link rel="canonical" href="https://wrong.invalid/"></template>
        <noscript><meta property="og:description" content="private"></noscript>
        <meta property="og:title" content="Good"><link rel="canonical" href="https://site.example:8443">
        <div>implicit body starts</div><head><meta property="og:description" content="late"></head>''')
        head, title = heads.inspect(self.root, "index.html")
        self.assertTrue(head["ogTitle"])
        self.assertEqual(title, "Good")
        self.assertFalse(head["ogDescription"])
        self.assertEqual((head["canonicalOrigin"], head["canonicalPath"]), ("https://site.example:8443", "/"))
        for invalid in ("https://name:secret@site.example/a", "https://site.example:99999/a"):
            self.route.write_text(f'<link rel="canonical" href="{invalid}">')
            invalid_head, _ = heads.inspect(self.root, "index.html")
            self.assertNotIn("canonicalOrigin", invalid_head)
            self.assertNotIn("canonicalPath", invalid_head)

    def test_refuses_untrusted_browser_identity(self):
        run = dict(run_id="run-1", code_revision="a" * 64, scenario_digest="b" * 64)
        for changes in ({"run_id": "' + alert(1) + '"}, {"scenario_digest": "short"}, {"origin": "https://untrusted.invalid"}):
            self.file.write_text(json.dumps(run | changes))
            result = self.invoke(sys.executable, str(SCRIPTS / "loop_binding.py"), "probe", str(self.file))
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout, "")
