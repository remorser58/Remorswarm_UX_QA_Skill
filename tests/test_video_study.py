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

    def report_for(self, index, rows):
        """Exercise the real report using just the modified copies of the study records."""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / INDEX.name
            path.write_text(json.dumps(index))
            ledger = path.with_name(index['native_player_reviews']['records'])
            ledger.write_text(''.join(json.dumps(row) + '\n' for row in rows))
            return report(path, CATALOG)

    def read_study(self):
        index = json.loads(INDEX.read_bytes())
        ledger = INDEX.with_name(index['native_player_reviews']['records'])
        return index, [json.loads(line) for line in ledger.read_text().splitlines()]

    def test_unplayed_ranges_cannot_be_promoted_to_continuous_coverage(self):
        index, rows = self.read_study()
        row = rows[0]
        row['review_type'] = 'continuous_native_playback_sampled_frames'
        duration = row['duration_s']
        for spans in ([[0, 1], [1.000815, duration]], [[0, 1], [1.000001, duration]],
                      [[0.000001, duration]], [[0, duration - 0.000815]]):
            with self.subTest(spans=spans):
                row['played_ranges_s'] = spans
                with self.assertRaisesRegex(VideoStudyError, 'unplayed interval'):
                    self.report_for(index, rows)

    def test_missing_cited_frame_is_detected_even_if_the_video_has_other_observations(self):
        index, rows = self.read_study()
        row, frame = next((r, f) for r in rows if len(r['attended_frames']) > 1
                          for f in r['attended_frames'] if f['checks'])
        check = frame['checks'][0]
        row['attended_frames'].remove(frame)
        with self.assertRaisesRegex(VideoStudyError, f'{check}: catalog citation lacks a recorded observation'):
            self.report_for(index, rows)

    def test_followup_link_must_identify_its_recorded_frame(self):
        index, rows = self.read_study()
        followup = index['frame_review_followup']
        frame = followup['attended_frames'][0]
        frame['url'] = f"https://www.youtube.com/watch?v={followup['id']}&t={int(frame['time_s']) + 1}s"
        with self.assertRaisesRegex(VideoStudyError, 'recorded URL'):
            self.report_for(index, rows)

    def test_historical_locator_round_trip_for_older_study_files(self):
        index, rows = self.read_study()
        for reviewed in index['reviewed']:
            reviewed.pop('catalog_locators_s')
        self.assertEqual(self.report_for(index, rows), report())
