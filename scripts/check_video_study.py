#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = []
# ///
# Run from the checkout: python3 scripts/check_video_study.py
"""Verify the channel study's cross-file evidence links and report measured coverage."""
from __future__ import annotations

import hashlib
import json
import math
import re
import sys
from collections import Counter
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'skills/remorswarm'))
from ergoqa.checks import CATALOG as MEASURED  # noqa: E402

INDEX = ROOT / 'docs/validation/uxuidesign-coverage.json'
CATALOG = ROOT / 'skills/remorswarm/references/loop/video-design-evidence.json'
PATTERNS = CATALOG.with_name('ui-pattern-evidence.json')
# The player serializes media ranges in microseconds. Frame presentation uses a separate clock.
MICROSECONDS = 1_000_000
FRAME_EPSILON = 0.05
# Outcomes of reading the captions of one video. Only the first two carry passages.
CITED, SUPPORTS = 'cited', 'supports_check'
CAPTION_OUTCOMES = (CITED, SUPPORTS, 'not_adopted', 'no_checkable_point', 'not_ui_design', 'no_captions')


class VideoStudyError(ValueError):
    """A study record contradicts its inventory, player timing or cited check."""


def merged_ranges(row: dict) -> list[tuple[float, float]]:
    """Union the measured media intervals without counting overlap twice."""
    duration = row['duration_s']
    if not math.isfinite(duration) or duration <= 0:
        raise VideoStudyError(f"{row['id']}: invalid duration")
    merged: list[tuple[float, float]] = []
    for start, end in sorted(row['played_ranges_s']):
        if not 0 <= start < end <= duration + 1 / MICROSECONDS:
            raise VideoStudyError(f"{row['id']}: invalid playback range {start}, {end}")
        if merged and round(start * MICROSECONDS) <= round(merged[-1][1] * MICROSECONDS):
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((start, end))
    return merged


def frame_url(vid: str, seconds: float) -> str:
    """YouTube's share links identify the whole second containing the frame."""
    return f'https://www.youtube.com/watch?v={vid}&t={int(seconds)}s'


def caption_citations(row: dict, urls: dict[str, set[str]]) -> set[tuple[str, str]]:
    """The original sample linked caption passages independently of its still frames."""
    vid = row['id']
    times = row.get('catalog_locators_s')
    if times is None:
        # Older study files identified a single original source per check and video.
        prefix = f'https://www.youtube.com/watch?v={vid}&t='
        links = set()
        for check in row['checks']:
            matches = {url for url in urls.get(check, set()) if url.startswith(prefix)}
            if len(matches) != 1:
                raise VideoStudyError(f'{vid}: ambiguous or missing historical locator for {check}')
            links.add((check, matches.pop()))
        return links
    if set(times) != set(row['checks']) or any(not anchors for anchors in times.values()):
        raise VideoStudyError(f'{vid}: historical checks disagree with their recorded locators')
    if any(type(t) is not int or t < 0 for anchors in times.values() for t in anchors):
        raise VideoStudyError(f'{vid}: historical locators must be whole nonnegative seconds')
    return {(check, frame_url(vid, t)) for check, anchors in times.items() for t in anchors}


def caption_reviews(rows: list[dict], positions: dict[tuple[str, int], str], known: set[str], reasons: set[str]
                    ) -> tuple[dict[str, str], dict[tuple[str, str], bool]]:
    """Read each video's outcome and whether the catalog cites each of its caption passages."""
    outcomes: dict[str, str] = {}
    links: dict[tuple[str, str], bool] = {}
    for row in rows:
        vid, outcome, passages = row['id'], row['outcome'], row['passages']
        if vid in outcomes or positions.get((row['kind'], row['feed_index'])) != vid:
            raise VideoStudyError(f'{vid}: duplicate caption review or incorrect feed position')
        for passage in passages:
            seconds, check = passage['time_s'], passage['check']
            if type(seconds) is not int or seconds < 0 or not passage['note'].strip():
                raise VideoStudyError(f'{vid}: incomplete caption passage at {seconds}')
            if check not in known:
                raise VideoStudyError(f'{vid}: caption passage at {seconds} names unknown check {check}')
            link = check, frame_url(vid, seconds)
            if link in links:
                raise VideoStudyError(f'{vid}: caption passage at {seconds} repeats check {check}')
            links[link] = passage['cited']
        cited = any(passage['cited'] for passage in passages)
        if outcome not in ((CITED,) if cited else (SUPPORTS,) if passages else CAPTION_OUTCOMES[2:]):
            raise VideoStudyError(f'{vid}: caption outcome {outcome} disagrees with its passages')
        given = row.get('reasons', [])
        if (outcome == 'not_adopted') != bool(given) or not reasons.issuperset(given):
            raise VideoStudyError(f'{vid}: caption reason list disagrees with outcome {outcome}')
        digest = row['captions_sha256']
        if (digest is None) != (outcome == 'no_captions') or digest is not None and not re.fullmatch('[0-9a-f]{64}', str(digest)):
            raise VideoStudyError(f'{vid}: caption digest disagrees with outcome {outcome}')
        outcomes[vid] = outcome
    return outcomes, links


def report(index_path: Path = INDEX, catalog_path: Path = CATALOG) -> dict[str, int]:
    """Resolve inventory positions and cited frames before counting unique videos."""
    index = json.loads(index_path.read_bytes())
    inventory = index['inventory']
    positions = {(kind, i): vid for feed, kind in [('videos', 'video'), ('shorts', 'short')]
                 for i, vid in enumerate(inventory['feed_ids'][feed], 1)}
    ids = set(positions.values())
    id_bytes = ''.join(f'{vid}\n' for vid in sorted(ids)).encode('ascii')
    if len(ids) != len(positions) or len(ids) != inventory['distinct_ids'] or hashlib.sha256(id_bytes).hexdigest() != inventory['id_set_sha256']:
        raise VideoStudyError('Inventory IDs disagree with the recorded count or digest')
    catalog = json.loads(catalog_path.read_bytes())
    urls = {key: {catalog['sources'][source]['url'] for source in check['sources']}
            for key, check in catalog['checks'].items()}
    if any(not links for links in urls.values()):
        raise VideoStudyError('A video catalog check has no source URL')
    expected = {(check, url) for check, links in urls.items() for url in links}
    recorded = set()
    confirmed: set[str] = set()
    followup = index['frame_review_followup']
    for row in [*index['reviewed'], followup]:
        if positions.get((row['kind'], row['feed_index'])) != row['id']:
            raise VideoStudyError(f"{row['id']}: historical feed position disagrees")
        if row['attended_frames']:
            confirmed.add(row['id'])
    for row in index['reviewed']:
        recorded.update(caption_citations(row, urls))
    followup_urls = set()
    for frame in followup['attended_frames']:
        url = frame_url(followup['id'], frame['time_s'])
        if frame['url'] != url or not frame['observation'].strip():
            raise VideoStudyError(f"{followup['id']}: recorded URL or observation disagrees with the paused frame")
        followup_urls.add(url)
    for check in followup['checks']:
        matches = followup_urls & urls.get(check, set())
        if not matches:
            raise VideoStudyError(f'{check}: no catalog source matches its recorded paused frame')
        recorded.update((check, url) for url in matches)
    ledger = index_path.with_name(index['native_player_reviews']['records'])
    seen: set[str] = set()
    continuous = 0
    for line in ledger.read_text(encoding='utf-8').splitlines():
        row = json.loads(line)
        vid = row['id']
        if vid in seen or positions.get((row['kind'], row['feed_index'])) != vid:
            raise VideoStudyError(f'{vid}: duplicate review or incorrect feed position')
        seen.add(vid)
        spans = merged_ranges(row)
        # The container duration can carry a fraction of a microsecond beyond the final player tick.
        full = (len(spans) == 1 and round(spans[0][0] * MICROSECONDS) == 0
                and round(spans[0][1] * MICROSECONDS) >= math.floor(row['duration_s'] * MICROSECONDS))
        if row['review_type'] == 'continuous_native_playback_sampled_frames' and not full:
            raise VideoStudyError(f'{vid}: continuous playback has an unplayed interval')
        continuous += full
        for frame in row['attended_frames']:
            t = frame['time_s']
            if not any(a - FRAME_EPSILON <= t <= b + FRAME_EPSILON for a, b in spans):
                raise VideoStudyError(f'{vid}: observed frame {t} outside playback ranges')
            if not re.fullmatch('[0-9a-f]{64}', frame['sha256']) or not frame['observation'].strip():
                raise VideoStudyError(f'{vid}: incomplete frame record at {t}')
            for check in frame['checks']:
                url = frame_url(vid, t)
                if url not in urls.get(check, set()):
                    raise VideoStudyError(f'{vid}: {check} does not cite the frame at {t}')
                recorded.add((check, url))
            confirmed.add(vid)
    captions = index_path.with_name(index['caption_reviews']['record'])
    outcomes, links = caption_reviews([json.loads(line) for line in captions.read_text(encoding='utf-8').splitlines()],
                                      positions, {*urls, *json.loads(PATTERNS.read_bytes())['checks'], *MEASURED},
                                      set(index['caption_reviews']['reasons']))
    sampled = {row['id'] for row in index['reviewed']}
    if outcomes.keys() & sampled or outcomes.keys() | sampled != ids:
        vid = min((outcomes.keys() & sampled) or ids - outcomes.keys() - sampled)
        raise VideoStudyError(f'{vid}: every video needs exactly one caption review')
    cited = {link for link, flag in links.items() if flag}
    if cited & recorded:
        check, url = min(cited & recorded)
        raise VideoStudyError(f'{check}: a frame or sample row already records the passage marked as cited: {url}')
    # A catalog frame can share its second with an uncited caption passage.
    unmarked = (links.keys() - cited) & (expected - recorded)
    recorded |= cited
    if unmarked:
        check, url = min(unmarked)
        raise VideoStudyError(f'{check}: catalog cites a caption passage recorded as uncited: {url}')
    if recorded - expected:
        check, url = min(recorded - expected)
        raise VideoStudyError(f'{check}: recorded locator is absent from the catalog: {url}')
    if expected - recorded:
        check, url = min(expected - recorded)
        raise VideoStudyError(f'{check}: catalog citation lacks a recorded observation: {url}')
    counts = Counter(outcomes.values())
    cited_videos = {re.search(r'[?&]v=([^&]+)', url)[1] for _, url in expected}
    supporting = {vid for vid, outcome in outcomes.items() if outcome in (CITED, SUPPORTS)}
    return {
        'indexed_videos_and_shorts': len(ids),
        'videos_with_captions_read': len(ids) - counts['no_captions'],
        'videos_cited_by_a_check': len(cited_videos),
        'videos_with_a_passage_or_frame_for_a_check': len(cited_videos | supporting),
        **{f'captions_{outcome}': counts[outcome] for outcome in CAPTION_OUTCOMES},
        'videos_with_recorded_visual_observations': len(confirmed),
        'videos_without_recorded_visual_observations': len(ids - confirmed),
        'videos_with_full_player_ranges_in_ledger': continuous,
        'video_design_checks': len(catalog['checks']),
    }


if __name__ == '__main__':
    try:
        print(json.dumps(report(), indent=2))
    except VideoStudyError as error:
        raise SystemExit(str(error)) from error
