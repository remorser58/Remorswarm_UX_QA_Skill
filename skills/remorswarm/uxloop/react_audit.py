"""Import a minimized companion source audit and bind it to the reviewed files and public routes."""
from __future__ import annotations

from collections import Counter
from datetime import timedelta
import re
from urllib.parse import urlsplit

from .io import ContractError, GateStop, digest, safe_relative, scoped_revision, timestamp, within


def require_observation(observed: bool, reason: str) -> None:
    if not observed:
        raise GateStop("unknown", reason)


def web_origin(value):
    """Normalize a credential-free HTTP origin, including its effective port."""
    if not isinstance(value, str) or re.search(r"[\s\x00-\x1f\x7f\\?#@]", value):
        return None
    try:
        parts = urlsplit(value)
        port = parts.port
        if parts.scheme not in ("http", "https") or parts.path not in ("", "/") or not parts.hostname:
            return None
        host = parts.hostname.encode("idna").decode("ascii")
    except (ValueError, UnicodeError):
        return None
    if ":" in host:
        if not re.fullmatch(r"\[[0-9a-fA-F:.]+\](?::[0-9]+)?", parts.netloc):
            return None
        host = f"[{host}]"
    elif not re.fullmatch(r"[a-z0-9_.-]+", host) or parts.netloc.endswith(":"):
        return None
    default = 443 if parts.scheme == "https" else 80
    return f"{parts.scheme}://{host}" + (f":{port}" if port is not None and port != default else "")


def is_pathname(value):
    return isinstance(value, str) and value.startswith("/") and not re.search(r"[\\?#\s\x00-\x1f\x7f]", value)


def reviewed_html(value, paths):
    try:
        return safe_relative(value) in paths and value.lower().endswith((".html", ".htm"))
    except ContractError:
        return False


def collection_time(capture, expected, label):
    require_observation(isinstance(capture, dict) and set(capture) == set(expected) | {"collected_at"}
             and all(capture[k] == v for k, v in expected.items()), f"Missing or stale {label} capture binding")
    try:
        collected = timestamp(capture["collected_at"])
    except ContractError:
        raise GateStop("unknown", f"Invalid {label} collection time") from None
    require_observation(collected.utcoffset() == timedelta(0), f"{label} collection time must be UTC")
    return collected


def is_count(value):
    return type(value) is int and value >= 0


DEPENDENCIES = ("react", "vite", "baseUi", "motion", "tanstackQuery", "tanstackRouter", "tanstackTable",
                "zustand", "ky", "storybook")
SURFACE_FLAGS = {"dvhUsed": "DVH_MISSING", "coarse16pxFloor": "COARSE_16PX_FLOOR_MISSING",
                 "reducedMotionCss": "REDUCED_MOTION_MISSING"}
SURFACE_COUNTS = {"shadowViolations": "SURFACE_SHADOW_UTILITY", "inlineBoxShadowViolations": "SURFACE_INLINE_BOX_SHADOW",
                  "cardSoupViolations": "SURFACE_CARD_SOUP", "glassOpacityZero": "GLASS_OPACITY_ZERO",
                  "raw100vhViolations": "RAW_100VH_WITHOUT_DVH", "effectWaterfallHits": "PERF_EFFECT_FETCH_WATERFALL"}
HEAD_FLAGS = {"viewportFitCover": "HEAD_VIEWPORT_FIT_MISSING", "deviceWidth": "HEAD_DEVICE_WIDTH_MISSING",
              "initialScaleOne": "HEAD_INITIAL_SCALE", "noZoomLock": "HEAD_ZOOM_LOCK", "ogTitle": "HEAD_OG_MISSING",
              "ogDescription": "HEAD_OG_MISSING", "ogImage": "HEAD_OG_MISSING", "canonicalMatchesOgUrl": "HEAD_CANONICAL_MISMATCH",
              "twitterCard": "HEAD_TWITTER_MISSING", "themeColor": "HEAD_THEME_COLOR_MISSING"}


def _checked_fields(row, flags, counts=()):
    return (isinstance(row, dict) and set(row) == set(flags) | set(counts)
            and all(type(row[k]) is bool for k in flags) and all(is_count(row[k]) for k in counts))


def _source_codes(audit, reported):
    stack, surface = audit.get("stack"), audit.get("surfaceAndResponsive")
    require_observation(_checked_fields(stack, (*DEPENDENCIES, "motionDirPresent", "skeletonPresent", "forbiddenFramework",
                             "forbiddenUiKit"), ("storiesCount", "motionImportViolations"))
             and _checked_fields(surface, (*SURFACE_FLAGS, "safeAreaCss"), SURFACE_COUNTS),
             "React source audit lacks its strict stack and responsive checks")
    expected = Counter({code: surface[key] for key, code in SURFACE_COUNTS.items()})
    expected.update(code for key, code in SURFACE_FLAGS.items() if not surface[key])
    expected.update({"STACK_MISSING_DEP": sum(not stack[k] for k in DEPENDENCIES),
                     "MOTION_LAYER_MISSING": int(not stack["motionDirPresent"]),
                     "SKELETON_MISSING": int(not stack["skeletonPresent"]),
                     "STORIES_MISSING": int(stack["storiesCount"] == 0),
                     "MOTION_IMPORT_OUTSIDE_LAYER": stack["motionImportViolations"],
                     "STACK_FORBIDDEN_FRAMEWORK": int(stack["forbiddenFramework"])})
    # The producer retains a boolean for these checks, but emits one error per edge or import.
    edges = reported["SAFE_AREA_CSS_MISSING"]
    kit_hits = reported["STACK_FORBIDDEN_UI_KIT"]
    require_observation(edges <= 4 and surface["safeAreaCss"] == (edges == 0) and stack["forbiddenUiKit"] == (kit_hits > 0),
             "React source violations contradict the safe-area or UI kit flags")
    expected.update({"SAFE_AREA_CSS_MISSING": edges, "STACK_FORBIDDEN_UI_KIT": kit_hits})
    return expected


def _head_codes(audit, paths, reported):
    routes = audit.get("routes")
    require_observation(isinstance(routes, dict) and set(routes) == {"landing", "intro"}, "Missing React source route inspections")
    by_role = {}
    for role in ("landing", "intro"):
        head = routes[role]
        if head == {"status": "not_verified"}:
            by_role[role] = {"HEAD_MISSING"} if role == "landing" else set()
            continue
        require_observation(isinstance(head, dict) and reviewed_html(head.get("file"), paths),
                 f"No reviewed file for inspected {role} HTML head")
        canonical = "canonicalPath" in head or "canonicalOrigin" in head
        keys = {"file", "status", "htmlPresent", *HEAD_FLAGS}
        if canonical:
            keys.update(("canonicalPath", "canonicalOrigin"))
            origin = head.get("canonicalOrigin")
            require_observation(isinstance(origin, str) and web_origin(origin) == origin and is_pathname(head.get("canonicalPath")),
                     f"Invalid {role} canonical observation")
        require_observation(set(head) == keys and head["htmlPresent"] is True and all(type(head[k]) is bool for k in HEAD_FLAGS)
                 and (canonical or not head["canonicalMatchesOgUrl"]), f"Incomplete {role} head inspection")
        failures = {code for k, code in HEAD_FLAGS.items() if not head[k]}
        if role == "intro":
            duplicate = "HEAD_INTRO_DUPLICATES_LANDING"
            landing = routes["landing"]
            # The raw titles are deliberately omitted. The producer can also observe a duplicate pathname.
            same_path = head.get("canonicalPath") == landing.get("canonicalPath")
            if same_path or reported[duplicate] and head["ogTitle"] == bool(landing.get("ogTitle")):
                failures.add(duplicate)
        status = "failed" if failures else "checked"
        require_observation(head["status"] == status, f"{role} head verdict contradicts its metadata")
        by_role[role] = failures
    if "head" in audit:
        # The companion's legacy flat landing projection fills in these defaults on a missing file.
        flat = dict(htmlPresent=False, viewportFitCover=False, noZoomLock=True, ogTitle=False,
                    ogDescription=False, ogImage=False, twitterCard=False, themeColor=False)
        flat.update((k, v) for k, v in routes["landing"].items() if k not in ("status", "file"))
        alias = audit["head"]
        require_observation(alias == flat and all(type(alias[k]) is type(v) for k, v in flat.items()),
                 "React source audit has inconsistent landing metadata")
    return by_role


def _audit_capture(evidence, replay, capture, paths, workspace):
    regression = replay["regression"]
    expected = {"replay_id": replay["id"], "code_revision": regression["code_revision"]}
    if evidence.packet["goal"].get("react_audit_read_paths"):
        revision = capture.get("audit_revision") if isinstance(capture, dict) else None
        require_observation(isinstance(revision, str) and re.fullmatch(r"[0-9a-f]{64}", revision),
                 "Missing or invalid React audit_revision for the additional read scope")
        if workspace is not None:
            try:
                revision = scoped_revision(workspace, paths)
            except (OSError, UnicodeError, ContractError):
                raise GateStop("unknown", "Cannot read the reviewed React audit scope") from None
        expected.update(audit_scope_sha256=digest(paths), audit_revision=revision)
    return collection_time(capture, expected, "React source audit")


def source_failures(evidence, replay, audit, earliest, workspace):
    required = {"ok", "strict", "summary", "violations", "evidenceScope", "routes", "stack", "surfaceAndResponsive", "capture"}
    require_observation(isinstance(audit, dict) and required <= set(audit) <= required | {"sourceSignals", "head"}
             and audit["evidenceScope"] == "static_source" and audit["strict"] is True,
             "Missing or unminimized strict React source audit")
    if "sourceSignals" in audit:
        require_observation(_checked_fields(audit["sourceSignals"], ("tokenDeclarations", "baseUiImport", "storyPlay")),
                 "Invalid React source signals")
    goal = evidence.packet["goal"]
    paths = sorted(set(goal["code_paths"]) | set(goal.get("react_audit_read_paths", ())))
    collected = _audit_capture(evidence, replay, audit["capture"], paths, workspace)
    receipt = timestamp(evidence.artifacts[replay["regression"]["artifact_id"]]["created_at"])
    require_observation(earliest < collected <= receipt,
             "React source audit was not collected after the baseline and latest write and by the regression receipt")
    rows, summary = audit["violations"], audit["summary"]
    require_observation(isinstance(rows, list) and all(isinstance(v, dict) and set(v) == {"code", "severity"}
             and isinstance(v["code"], str) and v["severity"] == "error" for v in rows)
             and _checked_fields(summary, (), ("errors", "warnings", "totalViolations")) and summary["warnings"] == 0
             and summary["errors"] == summary["totalViolations"] == len(rows) and audit["ok"] is (not rows),
             "React source audit verdict or counts contradict its strict violations")
    reported = Counter(row["code"] for row in rows)
    expected = _source_codes(audit, reported)
    heads = _head_codes(audit, paths, reported)
    if workspace is not None:
        for head in audit["routes"].values():
            if "file" in head:
                try:
                    present = within(workspace, head["file"]).is_file()
                except (OSError, ContractError):
                    present = False
                require_observation(present, "Inspected React HTML file is missing from the current workspace")
    for codes in heads.values():
        expected.update(codes)
    require_observation(expected == reported, "React source violation codes contradict measured stack, surface or head fields")
    failures = [f"{role} {code}" for role, codes in heads.items() for code in codes]
    failures.extend(code for code in reported if not code.startswith("HEAD_") and code != "STACK_MISSING_DEP")
    failures.extend(f"STACK_MISSING_DEP {key}" for key in DEPENDENCIES if not audit["stack"][key])
    for journey in goal["react_ui_journeys"]:
        if "head" not in journey:
            continue
        role = journey["head"]
        head = audit["routes"][role]
        require_observation(head.get("status") != "not_verified" and head["file"] == journey.get("head_file"),
                 f"No inspection of the selected {role} head file")
        public = web_origin(journey.get("public_origin"))
        require_observation(public is not None, f"Missing or invalid public_origin for {role} head")
        if "canonicalOrigin" in head:
            route = urlsplit(evidence.scenarios[journey["mobile"]]["route"]).path
            if public != web_origin(head["canonicalOrigin"]):
                failures.append(f"{role} canonicalOrigin")
            if route != head["canonicalPath"]:
                failures.append(f"{role} canonicalPath")
    return sorted(set(failures))
