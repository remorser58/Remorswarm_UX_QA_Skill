"""Verify an opt-in React UI journey across three declared viewport sizes and its story."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import re
from urllib.parse import urlsplit

from .io import ContractError, safe_relative, timestamp
from .react_audit import (collection_time, is_count, is_pathname, require_observation, reviewed_html,
                          source_failures, web_origin)

SIZES = ("mobile", "tablet", "desktop")
FAILURE_LISTS = ("coarseTouchTargetFailures", "coarseInputFontFailures", "nonOverlayShadowHits",
                 "missingAltImages", "unnamedButtons")


def matrix_errors(packet: dict, scenarios: dict, records: dict) -> list[str]:
    goal = packet["goal"]
    journeys = goal.get("react_ui_journeys", [])
    read_paths = goal.get("react_audit_read_paths", [])
    if not journeys:
        return ["React audit read paths require a declared responsive journey"] if read_paths else []
    errors = []
    paths = set(goal["code_paths"])
    for path in read_paths:
        try:
            safe_relative(path)
        except ContractError:
            errors.append("React audit read paths must be safe project-relative paths")
            continue
        if path in paths:
            errors.append("React audit read paths must be distinct and disjoint from code_paths")
        paths.add(path)
    grouped = set()
    for journey in journeys:
        if "head" in journey:
            if not reviewed_html(journey.get("head_file"), paths):
                errors.append("React UI head_file must identify reviewed project-relative HTML")
            if not web_origin(journey.get("public_origin")):
                errors.append("React UI head requires an explicit HTTP(S) public_origin")
        elif "head_file" in journey or "public_origin" in journey:
            errors.append("React UI head_file and public_origin require a selected HTML head")
        ids = [journey[size] for size in SIZES]
        if len(set(ids)) != len(ids) or grouped.intersection(ids):
            errors.append("React UI journeys need distinct mobile, tablet and desktop scenarios")
        grouped.update(ids)
        if not all(sid in scenarios and sid in records["scenarios"] for sid in ids):
            errors.append("React UI journey refers to an unknown scenario")
            continue
        widths = [scenarios[sid]["viewport"]["width"] for sid in ids]
        if not (320 <= widths[0] < 768 <= widths[1] <= 1024 <= widths[2] and widths[1] < widths[2]):
            errors.append("React UI journey needs a representative mobile, tablet and desktop CSS width")
        identities = []
        for sid in ids:
            s = scenarios[sid]
            if not s["origin"].startswith(("http://", "https://")):
                errors.append("React UI journeys require a web surface")
            steps = [(step["id"], step["expected"], step["requires"]) for step in s["steps"]]
            actor = records["scenarios"][sid].get("persona_id")
            if not actor:
                errors.append("React UI journeys need a bound persona")
            identities.append((s["origin"], s["route"], s["fixture"], actor, steps))
        if any(identity != identities[0] for identity in identities[1:]):
            errors.append("Responsive variants must share the route, fixture, persona and ordered step expectations")
    for fix in packet["fixes"]:
        for fid in fix["finding_ids"]:
            sid = records["findings"].get(fid, {}).get("scenario_id")
            if sid in scenarios and scenarios[sid]["origin"].startswith(("http://", "https://")) and sid not in grouped:
                errors.append(f"React UI fix {fix['id']} is outside the declared responsive journeys")
    return errors


def variants(goal: dict, scenario_id: str) -> tuple[str, ...]:
    for journey in goal.get("react_ui_journeys", []):
        group = tuple(journey[size] for size in SIZES)
        if scenario_id in group:
            return group
    return (scenario_id,)


def _pixels(value):
    # parse_json already rejects non-finite JSON numbers.
    return type(value) in (int, float) and value >= 0


def _tag(value):
    return isinstance(value, str) and bool(re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_.:-]*", value))


def _observed_entry(check, row):
    if check == "unnamedButtons":
        return _tag(row)
    if check == "missingAltImages":
        return row == "img"
    if not isinstance(row, dict) or not _tag(row.get("tag")):
        return False
    if check == "coarseTouchTargetFailures":
        # Positive subpixel DOMRect dimensions can round to zero, and 43.9 rounds to 44.
        return (set(row) == {"tag", "text", "width", "height"} and row["tag"].islower() and row["text"] == "[redacted]"
                and all(is_count(row[k]) for k in ("width", "height")) and min(row["width"], row["height"]) <= 44)
    if check == "coarseInputFontFailures":
        return (set(row) == {"tag", "fontSize"} and row["tag"] in ("input", "select", "textarea")
                and _pixels(row["fontSize"]) and row["fontSize"] < 16)
    shadow = row.get("boxShadow")
    # CSSOM serializes a computed shadow; the producer retains at most 60 characters of it.
    return (set(row) == {"tag", "className", "boxShadow"} and row["tag"].islower() and row["className"] == "[redacted]"
            and isinstance(shadow, str) and len(shadow) <= 60 and re.fullmatch(r"[\w(),.% /+\-]+", shadow)
            and re.search(r"(?:\d(?:px|em)|(?:rgb|hsl|lab|lch|oklab|oklch|color)a?\()", shadow) is not None)


def _safe_area(safe, required, label):
    require_observation(isinstance(safe, dict) and isinstance(safe.get("insets"), dict) and is_count(safe.get("targetCount")),
             f"{label} lacks safe-area measurements")
    insets = safe["insets"]
    require_observation(set(insets) == {"top", "right", "bottom", "left"} and all(_pixels(v) for v in insets.values()),
             f"{label} has invalid safe-area insets")
    failures = safe.get("failures")
    require_observation(isinstance(failures, list) and len(failures) <= 15 and all(
        isinstance(row, dict) and set(row) == {"index", "tag"} and _tag(row["tag"]) and is_count(row["index"])
        and row["index"] < safe["targetCount"] for row in failures), f"{label} has invalid safe-area targets")
    indices = [row["index"] for row in failures]
    require_observation(indices == sorted(set(indices)), f"{label} has inconsistent safe-area indices")
    measured = safe["targetCount"] > 0 and any(insets.values())
    status = "failed" if failures else "checked" if measured else "not_verified"
    require_observation(safe.get("status") == status, f"{label} overstates safe-area coverage")
    require_observation(not required or measured, f"{label} needs a marked target and a measured nonzero inset")
    return bool(failures)


def _viewport(evidence, run: dict, require_inset: bool) -> None:
    aid = run["evidence"]["runtime"]
    runtime = evidence.payload(aid)
    evidence.identity(runtime, run, "runtime")
    evidence.capture_time(aid, run)
    p = runtime.get("design_probe")
    label = f"React viewport probe for {run['id']}"
    require_observation(isinstance(p, dict) and p.get("evidenceScope") == "rendered_viewport", f"{label} is missing")
    scenario = evidence.scenarios[run["scenario_id"]]
    origin, pathname = web_origin(scenario["origin"]), urlsplit(scenario["route"]).path
    require_observation(origin is not None and is_pathname(pathname), f"{label} lacks a valid scenario document")
    collected = collection_time(p.get("capture"), {"run_id": run["id"], "scenario_digest": run["scenario_digest"],
                              "code_revision": run["code_revision"], "origin": origin, "pathname": pathname}, label)
    require_observation(timestamp(run["started_at"]) <= collected <= timestamp(evidence.artifacts[aid]["created_at"]),
             f"{label} was not collected during this run before its runtime receipt")
    viewport, expected = p.get("viewport"), run["environment"]["viewport"]
    require_observation(isinstance(viewport, dict) and all(type(viewport.get(k)) is int and viewport[k] == expected[k]
             for k in ("width", "height")) and type(viewport.get("scrollWidth")) is int and viewport["scrollWidth"] > 0
             and type(viewport.get("isCoarse")) is bool, f"{label} records a different or incomplete viewport")
    if "visualViewport" in p:
        visual = p["visualViewport"]
        require_observation(isinstance(visual, dict) and set(visual) == {"width", "height", "scale"}
                 and all(_pixels(v) and v > 0 for v in visual.values()), f"{label} has invalid visual viewport geometry")
    coarse = viewport["isCoarse"]
    method = re.sub(r"[ _-]+", " ", scenario["input_method"].strip().lower())
    require_observation(coarse or method not in ("touch", "touchscreen", "touch screen", "coarse", "coarse pointer", "pointer: coarse"),
             f"{label} did not observe the declared coarse pointer")
    outside = p.get("coarseTargetsOutsideViewport")
    require_observation(is_count(outside) and (coarse or outside == 0), f"{label} has invalid offscreen target measurements")
    required = ("deviceWidth", "initialScaleOne", "viewportFitCover")
    prohibited = ("horizontalOverflow", "zoomLockViolation")
    require_observation(all(type(p.get(k)) is bool for k in (*required, *prohibited, "ok"))
             and p["horizontalOverflow"] == (viewport["scrollWidth"] > viewport["width"]), f"{label} is inconsistent")
    causes = [k for k in required if not p[k]] + [k for k in prohibited if p[k]]
    for check in FAILURE_LISTS:
        rows = p.get(check)
        require_observation(isinstance(rows, list) and len(rows) <= 15 and all(_observed_entry(check, row) for row in rows)
                 and (coarse or not rows or not check.startswith("coarse")), f"{label} has invalid {check} observations")
        if rows:
            causes.append(check)
    if _safe_area(p.get("safeArea"), require_inset, label):
        causes.append("safeArea")
    require_observation(p["ok"] == (not causes), f"{label} verdict contradicts its observations")
    if causes:
        evidence.outcome("failed", f"{label} failed {', '.join(causes)}")


def _stories(evidence, replay: dict, report: dict, earliest: datetime) -> dict:
    aid = report.get("storybook_artifact_id")
    require_observation(isinstance(aid, str) and evidence.artifacts.get(aid, {}).get("kind") == "storybook_report",
             "Missing registered Storybook test report")
    raw = evidence.payload(aid)
    at = timestamp(evidence.artifacts[aid]["created_at"])
    end = timestamp(evidence.artifacts[replay["regression"]["artifact_id"]]["created_at"])
    require_observation(earliest <= at <= end and raw.get("kind") == "storybook_report" and raw.get("replay_id") == replay["id"]
             and raw.get("code_revision") == replay["regression"]["code_revision"]
             and isinstance(raw.get("runner"), str) and raw["runner"].strip() and isinstance(raw.get("stories"), dict),
             "Stale or incomplete Storybook test report")
    return raw["stories"]


def verify_replay(evidence, replay: dict, baseline_end: datetime, last_write: str | None, *, workspace: Path | None = None) -> None:
    journeys = evidence.packet["goal"].get("react_ui_journeys", [])
    if not journeys:
        return
    report = evidence.payload(replay["regression"]["artifact_id"])
    earliest = baseline_end
    if last_write and evidence.packet["mode"] == "live":
        earliest = max(earliest, timestamp(last_write))
    failures = source_failures(evidence, replay, report.get("react_audit"), earliest, workspace)
    if failures:
        evidence.outcome("failed", "React source audit failed " + ", ".join(failures))
    runs = {evidence.runs[rid]["scenario_id"]: evidence.runs[rid] for rid in replay["run_ids"]}
    stories = _stories(evidence, replay, report, earliest)
    for journey in journeys:
        for size in SIZES:
            _viewport(evidence, runs[journey[size]], require_inset=size == "mobile" and journey.get("require_safe_area", False))
        story_id = journey["story_id"]
        story = stories.get(story_id)
        require_observation(isinstance(story, dict), f"Missing tested Storybook story {story_id}")
        for check in ("play", "a11y"):
            status = story.get(check)
            require_observation(status in ("passed", "failed"), f"Storybook {story_id} lacks an observed {check} result")
            if status == "failed":
                evidence.outcome("failed", f"Storybook {story_id} {check} failed")
