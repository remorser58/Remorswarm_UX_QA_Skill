"""A status read must observe source changes between distinct persona sessions."""
from concurrent.futures import ThreadPoolExecutor
import os
import unittest
from unittest.mock import patch

import _paths
import test_scale_run as support
from uxpersonas import scale_report
from uxpersonas.library import Library
from uxpersonas.scale_run import ScaleExecution
from uxresearch.canonical import EngineError
from uxresearch.storage import atomic


class CurrentSourcesDuringReadbackTests(unittest.IsolatedAsyncioTestCase):
    setUp = support.ScaleRunTests.setUp
    run_scale = support.ScaleRunTests.run_scale

    def test_dispatch_rechecks_source_bytes_and_deadline_after_a_cache_hit(self):
        worker = ScaleExecution(self.queue, {"fixture": self.provider}, self.host)
        claim = self.queue.claim("current-source-worker")
        record = worker.validate(claim)
        self.assertEqual(worker.validate(claim), record)
        with patch("uxpersonas.library.time.time", return_value=record["review_after"]):
            with self.assertRaises(EngineError) as expired:
                worker.validate(claim)
        self.assertEqual(expired.exception.issue["code"], "persona_review_due")
        path = self.root / "library/library.json"
        stat = path.stat()
        raw = path.read_bytes()
        with Library(self.root / "library"):
            modified = raw.replace(b'"basis":"synthetic"', b'"basis":"sXnthetic"', 1)
            self.assertNotEqual(modified, raw)
            atomic(path, modified)
            os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        with self.assertRaises(EngineError) as changed:
            worker.validate(claim)
        self.assertEqual(changed.exception.issue["code"], "persona_integrity")
        self.assertEqual(self.queue.report()["operations"], [])

    async def test_concurrent_same_size_library_edit_with_original_mtime_blocks_the_next_row(self):
        before = await self.run_scale()
        self.assertEqual(before["evidence_validation"]["current_valid_sessions"], 2)
        original_receipt = scale_report._receipt
        first_job = before["tasks"][0]["job_id"]
        library_root = self.root / "library"

        def change_library():
            with Library(library_root):
                path = library_root / "library.json"
                stat = path.stat()
                data = path.read_bytes()
                # Keep the envelope's claimed SHA, byte count and timestamps.
                changed = data.replace(b'"basis":"synthetic"', b'"basis":"sXnthetic"', 1)
                self.assertNotEqual(changed, data)
                atomic(path, changed)
                os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))

        with ThreadPoolExecutor(max_workers=1) as pool:
            def receipt(queue, row, *args):
                if row["job_id"] == first_job:
                    pool.submit(change_library).result(timeout=3)
                return original_receipt(queue, row, *args)

            with patch.object(scale_report, "_receipt", receipt):
                current = scale_report.current_report(self.queue)
        self.assertTrue(current["tasks"][0]["current_valid"])
        self.assertEqual(current["tasks"][1]["current_issue"]["code"], "persona_integrity")
        self.assertEqual(current["tasks"][1]["result"], before["tasks"][1]["result"])
        self.assertEqual(current["event_chain_head"], before["event_chain_head"])

    async def test_persona_review_deadline_crossed_between_rows_is_rechecked(self):
        before = await self.run_scale()
        first, second = before["tasks"]
        with Library(self.root / "library") as library:
            record = library.get("agent-fixture", second["persona_id"])
        now = record["created_at"]
        original_receipt = scale_report._receipt

        def receipt(queue, row, *args):
            nonlocal now
            if row["job_id"] == first["job_id"]:
                now = record["review_after"]
            return original_receipt(queue, row, *args)

        with patch("uxpersonas.library.time.time", lambda: now), patch.object(scale_report, "_receipt", receipt):
            current = scale_report.current_report(self.queue)
        self.assertTrue(current["tasks"][0]["current_valid"])
        self.assertEqual(current["tasks"][1]["current_issue"]["code"], "persona_review_due")
        self.assertEqual(current["tasks"][1]["result"], second["result"])
