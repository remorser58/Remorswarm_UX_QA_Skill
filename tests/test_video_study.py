"""Cross-check the shipped video catalog against the public visual study receipts."""
from collections import Counter
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from check_video_study import CATALOG, INDEX, VideoStudyError, frame_url, report


class VideoStudyTests(unittest.TestCase):
    def test_committed_frame_references_resolve_and_only_observed_ids_are_counted(self):
        index = json.loads(INDEX.read_bytes())
        ledger = INDEX.with_name(index['native_player_reviews']['records'])
        historical = [*index['reviewed'], index['frame_review_followup']]
        native = [json.loads(line) for line in ledger.read_text().splitlines()]
        observed = {row['id'] for row in historical + native if row['attended_frames']}
        result = report()
        captions = self.read_captions()
        self.assertEqual(result['videos_with_captions_read'], len(index['reviewed']) + sum(row['captions_sha256'] is not None for row in captions))
        self.assertEqual({key.removeprefix('captions_'): count for key, count in result.items() if key.startswith('captions_') and count},
                         dict(Counter(row['outcome'] for row in captions)))
        self.assertEqual(result['videos_with_recorded_visual_observations'], len(observed))
        self.assertEqual(result['videos_without_recorded_visual_observations'], index['inventory']['distinct_ids'] - len(observed))

    def report_for(self, index, rows, captions=None):
        """Exercise the real report using just the modified copies of the study records."""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / INDEX.name
            path.write_text(json.dumps(index))
            for record, lines in ((index['native_player_reviews']['records'], rows),
                                  (index['caption_reviews']['record'], self.read_captions() if captions is None else captions)):
                path.with_name(record).write_text(''.join(json.dumps(line) + '\n' for line in lines))
            return report(path, CATALOG)

    def read_study(self):
        index = json.loads(INDEX.read_bytes())
        ledger = INDEX.with_name(index['native_player_reviews']['records'])
        return index, [json.loads(line) for line in ledger.read_text().splitlines()]

    def read_captions(self):
        record = INDEX.with_name(json.loads(INDEX.read_bytes())['caption_reviews']['record'])
        return [json.loads(line) for line in record.read_text(encoding='utf-8').splitlines()]

    def test_every_video_outside_the_sample_has_one_caption_review(self):
        index, rows = self.read_study()
        captions = self.read_captions()
        dropped = next(row for row in captions if row['outcome'] == 'not_ui_design')
        sampled = {**dropped, **{key: index['reviewed'][0][key] for key in ('id', 'kind', 'feed_index')}}
        for changed, message in (([row for row in captions if row is not dropped], f"{dropped['id']}: every video needs"),
                                 ([*captions, dropped], f"{dropped['id']}: duplicate caption review"),
                                 ([*captions, sampled], f"{sampled['id']}: every video needs")):
            with self.subTest(message=message), self.assertRaisesRegex(VideoStudyError, message):
                self.report_for(index, rows, changed)

    def test_caption_citations_match_the_catalog_in_both_directions(self):
        index, rows = self.read_study()

        def altered(change):
            captions = self.read_captions()
            row = next(row for row in captions if sum(p['cited'] for p in row['passages']) > 1)
            passage = next(p for p in row['passages'] if p['cited'])
            change(row, passage)
            return passage['check'], captions

        for change, message in ((lambda row, passage: row['passages'].remove(passage), 'catalog citation lacks a recorded observation'),
                                (lambda row, passage: passage.update(cited=False), 'catalog cites a caption passage recorded as uncited'),
                                (lambda row, passage: passage.update(time_s=passage['time_s'] + 1), 'recorded locator is absent from the catalog')):
            check, captions = altered(change)
            with self.subTest(message=message), self.assertRaisesRegex(VideoStudyError, f'{check}: {message}'):
                self.report_for(index, rows, captions)

    def test_caption_outcomes_follow_from_their_passages(self):
        index, rows = self.read_study()
        for outcome, change in (('cited', {'outcome': 'supports_check'}), ('supports_check', {'outcome': 'cited'}),
                                ('supports_check', {'passages': []}), ('supports_check', {'outcome': 'not_adopted'}),
                                ('not_adopted', {'outcome': 'reviewed'}), ('no_captions', {'outcome': 'not_ui_design'}),
                                ('not_ui_design', {'captions_sha256': None}), ('not_ui_design', {'captions_sha256': ''}),
                                ('not_adopted', {'reasons': []}), ('not_adopted', {'reasons': ['whim']}),
                                ('not_ui_design', {'reasons': ['appearance']})):
            captions = self.read_captions()
            next(row for row in captions if row['outcome'] == outcome).update(change)
            with self.subTest(outcome=outcome, change=change), self.assertRaisesRegex(VideoStudyError, 'disagrees with'):
                self.report_for(index, rows, captions)

    def test_caption_rows_and_passages_are_complete(self):
        index, rows = self.read_study()
        for change, message in ((lambda row: row.update(feed_index=row['feed_index'] + 1), 'incorrect feed position'),
                                (lambda row: row.update(captions_sha256='0' * 63), 'caption digest disagrees'),
                                (lambda row: row['passages'][0].update(time_s=1.5), 'incomplete caption passage'),
                                (lambda row: row['passages'][0].update(note=' '), 'incomplete caption passage'),
                                (lambda row: row['passages'][0].update(check='VID-999'), 'unknown check VID-999'),
                                (lambda row: row['passages'].append(row['passages'][0]), 'repeats check')):
            captions = self.read_captions()
            change(next(row for row in captions if row['passages']))
            with self.subTest(message=message), self.assertRaisesRegex(VideoStudyError, message):
                self.report_for(index, rows, captions)

    def test_a_frame_and_a_caption_passage_may_share_a_second(self):
        index, rows = self.read_study()
        frame, video = next((frame, row['id']) for row in rows for frame in row['attended_frames'] if 'VID-131' in frame['checks'])
        for cited in (False, True):
            captions = self.read_captions()
            row = next(row for row in captions if row['id'] == video)
            row['passages'].append({'time_s': int(frame['time_s']), 'check': 'VID-131', 'cited': cited, 'note': 'Invented.'})
            with self.subTest(cited=cited):
                if cited:
                    with self.assertRaisesRegex(VideoStudyError, 'VID-131: a frame or sample row already records'):
                        self.report_for(index, rows, [{**r, 'outcome': 'cited'} if r is row else r for r in captions])
                else:
                    self.assertEqual(self.report_for(index, rows, captions), report())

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

    def test_retained_candidate_citations_resolve_to_the_same_frame_and_check(self) -> None:
        index, rows = self.read_study()
        review = json.loads(INDEX.with_name(index['retained_frame_review']['record']).read_bytes())
        catalog = json.loads(CATALOG.read_bytes())
        expected = {(check, row['id'], frame['time_s'], frame['sha256'])
                    for row in [*rows, index['frame_review_followup']] for frame in row['attended_frames']
                    for check in frame['checks']}
        cited = set()
        for candidate in review['candidates']:
            for frame in candidate['frames']:
                for check in frame.get('cited_by', []):
                    self.assertIn(check, candidate['checks'])
                    self.assertEqual(candidate['outcome'], 'incorporated')
                    url = frame_url(frame['video'], frame['time_s'])
                    sources = catalog['checks'][check]['sources']
                    self.assertIn(url, {catalog['sources'][source]['url'] for source in sources})
                    cited.add((check, frame['video'], frame['time_s'], frame['sha256']))
        followup = index['retained_check_followup']['citations']
        new_checks = {f'VID-{number}' for number in range(84, 137)}
        # A check may cite several frames; the exact frame set is compared with the ledger below.
        self.assertEqual({ref['check'] for ref in followup}, new_checks)
        screen = index['screen_review']
        # The original inventory also includes the native and paused citations before VID-44.
        originals = screen['original_citations']
        self.assertEqual(cited, {(r['check'], r['video'], r['time_s'], r['sha256']) for r in originals
                                 if int(r['check'].removeprefix('VID-')) >= 44})
        for ref in [*originals, *followup, *screen['citations']]:
            check = ref['check']
            url = frame_url(ref['video'], ref['time_s'])
            self.assertIn(url, {catalog['sources'][s]['url'] for s in catalog['checks'][check]['sources']})
            cited.add((check, ref['video'], ref['time_s'], ref['sha256']))
        self.assertEqual(cited, expected)

    def test_retained_screening_totals_keep_unreadable_frames_separate(self) -> None:
        index, _ = self.read_study()
        review = json.loads(INDEX.with_name(index['retained_frame_review']['record']).read_bytes())
        totals = review['screening']
        rows = review['screening_by_video']
        self.assertEqual(len({row['video'] for row in rows}), len(rows))
        for row in rows:
            with self.subTest(video=row['video']):
                self.assertEqual(index['inventory']['feed_ids']['videos'][row['feed_index'] - 1], row['video'])
                self.assertEqual(row['frames'], row['saved_reply_matches'] + row['runtime_only_matches'] + row['unreadable'])
        for key in ('saved_reply_matches', 'runtime_only_matches'):
            self.assertEqual(sum(row[key] for row in rows), totals[key])
        self.assertEqual(totals['matched_quadrants'], totals['saved_reply_matches'] + totals['runtime_only_matches'])
        self.assertEqual(sum(row['unreadable'] for row in rows), totals['unreadable_product_frames'])
        self.assertEqual(totals['eligible_frame_times'], totals['matched_quadrants'] + totals['unreadable_product_frames'])
