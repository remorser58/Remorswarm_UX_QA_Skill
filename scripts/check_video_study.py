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
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
INDEX = ROOT / 'docs/validation/uxuidesign-coverage.json'
CATALOG = ROOT / 'skills/remorswarm/references/loop/video-design-evidence.json'
# Media clocks are serialized to microseconds; the presentation clock is frame-based.
CLOCK_EPSILON = 0.001
FRAME_EPSILON = 0.05


class VideoStudyError(ValueError):
    """A study record contradicts its inventory, player timing or cited check."""


def merged_ranges(row: dict) -> list[tuple[float, float]]:
    """Union the measured media intervals without counting overlap twice."""
    duration = row['duration_s']
    if not math.isfinite(duration) or duration <= 0:
        raise VideoStudyError(f"{row['id']}: invalid duration")
    merged: list[tuple[float, float]] = []
    for start, end in sorted(row['played_ranges_s']):
        if not 0 <= start < end <= duration + CLOCK_EPSILON:
            raise VideoStudyError(f"{row['id']}: invalid playback range {start}, {end}")
        if merged and start <= merged[-1][1] + CLOCK_EPSILON:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((start, end))
    return merged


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
    confirmed: set[str] = set()
    legacy = index['reviewed'] + [index['frame_review_followup']]
    for row in legacy:
        if positions.get((row['kind'], row['feed_index'])) != row['id']:
            raise VideoStudyError(f"{row['id']}: historical feed position disagrees")
        if row['attended_frames']:
            confirmed.add(row['id'])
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
        full = (len(spans) == 1 and spans[0][0] <= CLOCK_EPSILON
                and spans[0][1] >= row['duration_s'] - CLOCK_EPSILON)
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
                if f'https://www.youtube.com/watch?v={vid}&t={int(t)}s' not in urls.get(check, set()):
                    raise VideoStudyError(f'{vid}: {check} does not cite the frame at {t}')
            confirmed.add(vid)
    return {
        'indexed_videos_and_shorts': len(ids),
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
