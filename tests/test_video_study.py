"""Cross-check the shipped video catalog against the public visual study receipts."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from check_video_study import CATALOG, INDEX, VideoStudyError, report


class VideoStudyTests(unittest.TestCase):
    def test_committed_frame_references_resolve_and_only_observed_ids_are_counted(self):
        index = json.loads(INDEX.read_bytes())
        ledger = INDEX.with_name(index['native_player_reviews']['records'])
        historical = [*index['reviewed'], index['frame_review_followup']]
        native = [json.loads(line) for line in ledger.read_text().splitlines()]
        observed = {row['id'] for row in historical + native if row['attended_frames']}
        result = report()
        self.assertEqual(result['videos_with_recorded_visual_observations'], len(observed))
        self.assertEqual(result['videos_without_recorded_visual_observations'], index['inventory']['distinct_ids'] - len(observed))

    def test_unplayed_middle_cannot_be_promoted_to_continuous_coverage(self):
        index = json.loads(INDEX.read_bytes())
        filename = index['native_player_reviews']['records']
        rows = [json.loads(line) for line in INDEX.with_name(filename).read_text().splitlines()]
        row = next(r for r in rows if r['review_type'] == 'sampled_native_playback')
        row['review_type'] = 'continuous_native_playback_sampled_frames'
        duration = row['duration_s']
        row['played_ranges_s'] = [[0, duration / 3], [duration / 2, duration]]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / INDEX.name
            path.write_bytes(INDEX.read_bytes())
            path.with_name(filename).write_text(json.dumps(row) + '\n')
            with self.assertRaisesRegex(VideoStudyError, 'unplayed interval'):
                report(path, CATALOG)
