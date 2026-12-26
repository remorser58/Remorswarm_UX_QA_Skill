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


def _frame_time(record: dict, vid: str) -> float:
    t, digest = record.get('time_s'), record.get('sha256')
    if (type(t) not in (int, float) or not math.isfinite(t) or t < 0
            or not isinstance(digest, str) or not re.fullmatch('[0-9a-f]{64}', digest)):
        raise VideoStudyError(f'{vid}: incomplete frame record at {t}')
    return t


def _observation_time(frame: dict, vid: str) -> float:
    t = _frame_time(frame, vid)
    checks, text = frame.get('checks'), frame.get('observation')
    if (not isinstance(checks, list) or not all(isinstance(c, str) for c in checks)
            or not isinstance(text, str) or not text.strip()):
        raise VideoStudyError(f'{vid}: incomplete frame record at {t}')
    return t


def _verify_frames(index: dict, catalog: dict, players: list[dict]) -> None:
    """Check each citation against the exact still as well as its share link."""
    screen = index['screen_review']
    paused = index['frame_review_followup']
    observed = {}
    kinds = {'native': 'decoded', 'offline_original_frame': 'retained', 'paused_frame': 'paused'}
    for row in [*players, paused]:
        vid = row['id']
        for frame in row['attended_frames']:
            t, digest = frame['time_s'], frame['sha256']
            method = frame.get('review_method', 'native')
            if not isinstance(method, str) or method not in kinds:
                raise VideoStudyError(f'{vid}: unknown frame review method at {t}')
            for check in frame['checks']:
                key = check, frame_url(vid, t)
                if key in observed:
                    raise VideoStudyError(f'{vid}: duplicate frame citation for {check} at {t}')
                observed[key] = (vid, t, digest, kinds[method])

    groups = (screen.get('original_citations'), index['retained_check_followup'].get('citations'),
              screen.get('citations'))
    if not all(isinstance(group, list) for group in groups):
        raise VideoStudyError('Missing frame citation list')
    cited = []
    for ref in (ref for group in groups for ref in group):
        if (not isinstance(ref, dict) or not isinstance(ref.get('check'), str)
                or not isinstance(ref.get('video'), str)):
            raise VideoStudyError('Invalid frame citation')
        t = _frame_time(ref, ref['video'])
        cited.append((ref['check'], ref['video'], t, ref['sha256']))
    actual = {(check, vid, t, digest) for (check, _), (vid, t, digest, _) in observed.items()}
    if len(set(cited)) != len(cited) or set(cited) != actual:
        raise VideoStudyError('Duplicate or mismatched frame citation, timestamp or digest')
    # Preserve the source collection, per-video counts and playback ranges, even for uncited frames.
    bindings = {'players': players, 'paused': paused['attended_frames']}
    payload = json.dumps(bindings, sort_keys=True, separators=(',', ':')).encode('ascii')
    if hashlib.sha256(payload).hexdigest() != screen.get('frame_index_sha256'):
        raise VideoStudyError('Frame observations disagree with the recorded frame index digest')

    for check, card in catalog['checks'].items():
        for source in card['sources']:
            record = catalog['sources'][source]
            locator = record['locator']
            match = observed.get((check, record['url']))
            if match is None:
                label = re.match(r'^((?:\d+:){1,2}\d+)(?:–[\d:]+)?(?: and [\d:–]+)? '
                                 r'Korean (?:ASR|timed captions|captions)\b', locator)
                if not label:
                    raise VideoStudyError(f'{check}: expected a caption locator for {source}')
                start = sum(int(part) * 60 ** i for i, part in enumerate(reversed(label[1].split(':'))))
                if not record['url'].endswith(f'&t={start}s'):
                    raise VideoStudyError(f'{check}: displayed caption time disagrees with {source}')
                continue
            vid, t, _, kind = match
            label = re.match(r'((?:\d+:){1,2}\d+(?:\.\d+)?) (decoded|retained|paused) frame\b', locator)
            if not label or label[2] != kind:
                raise VideoStudyError(f'{check}: expected a {kind} frame locator for {source}')
            # Historical display times are rounded to hundredths of a second.
            seconds = sum(float(part) * 60 ** i for i, part in enumerate(reversed(label[1].split(':'))))
            if round(seconds * MICROSECONDS) not in (round(t * MICROSECONDS), round(t * 100) * 10_000):
                raise VideoStudyError(f'{vid}: displayed frame time disagrees with {check} at {t}')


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
            if (type(seconds) is not int or seconds < 0 or not passage['note'].strip()
                    or type(passage.get('cited')) is not bool):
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
    for key, links in urls.items():
        if len(links) != len(catalog['checks'][key]['sources']):
            raise VideoStudyError(f'{key}: duplicate catalog citation')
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
    # The unversioned study stored paused URLs without a check or digest on every still.
    native = index['native_player_reviews']
    legacy = 'schema_version' not in native and 'screen_review' not in index
    if legacy:
        if not any('checks' not in f and 'sha256' not in f for f in followup['attended_frames']):
            raise VideoStudyError('Missing screen review for the frame ledger')
    elif native.get('schema_version') != 2 or not isinstance(index.get('screen_review'), dict):
        raise VideoStudyError('Invalid player ledger version or missing screen review')
    paused_checks = set()
    for frame in followup['attended_frames']:
        t = frame['time_s'] if legacy else _observation_time(frame, followup['id'])
        url = frame_url(followup['id'], t)
        if frame['url'] != url or not frame['observation'].strip():
            raise VideoStudyError(f"{followup['id']}: recorded URL or observation disagrees with the paused frame")
        checks = ([key for key in followup['checks'] if url in urls.get(key, set())]
                  if legacy else frame['checks'])
        for check in checks:
            paused_checks.add(check)
            recorded.add((check, url))
    if (paused_checks != set(followup['checks']) or len(paused_checks) != len(followup['checks'])
            or followup['played_ranges_s'] is not None):
        raise VideoStudyError('Paused frames disagree with their check list or claim playback coverage')
    ledger = index_path.with_name(native['records'])
    seen: set[str] = set()
    continuous = 0
    sampled_frames = 0
    players = [json.loads(line) for line in ledger.read_text(encoding='utf-8').splitlines()]
    for row in players:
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
        if not legacy:
            count = row.get('sampled_frames')
            if type(count) is not int or count < len(row['attended_frames']):
                raise VideoStudyError(f'{vid}: invalid player sample count')
            sampled_frames += count
        for frame in row['attended_frames']:
            t = _observation_time(frame, vid)
            if not any(a - FRAME_EPSILON <= t <= b + FRAME_EPSILON for a, b in spans):
                raise VideoStudyError(f'{vid}: observed frame {t} outside playback ranges')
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
    if not legacy:
        _verify_frames(index, catalog, players)
        total = index['screen_review'].get('sampled_frames')
        if type(total) is not int or sampled_frames != total:
            raise VideoStudyError('Player sample count disagrees with the screen review')
    counts = Counter(outcomes.values())
    cited_videos = {re.search(r'[?&]v=([^&]+)', url)[1] for _, url in expected}
    supporting = {vid for vid, outcome in outcomes.items() if outcome in (CITED, SUPPORTS)}
    result = {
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
    if not legacy:
        result.update({
            'videos_with_player_frame_observations': sum(bool(r['attended_frames']) for r in players),
            'player_frame_samples': sampled_frames,
            'player_frame_observations': sum(len(r['attended_frames']) for r in players),
            'separate_paused_frame_observations': len(followup['attended_frames']),
            'videos_with_frame_citations': len({r['id'] for r in [*players, followup]
                                               if any(f['checks'] for f in r['attended_frames'])}),
        })
    return result


if __name__ == '__main__':
    try:
        print(json.dumps(report(), indent=2))
    except VideoStudyError as error:
        raise SystemExit(str(error)) from error
