"""Read explicit OpenGestalt exports as design leads, never as UX acceptance."""
from __future__ import annotations

import math
import re
from pathlib import Path

from .design_checks import DesignChecks
from .io import ContractError, parse_json, sha

SCHEMAS = {
    "dom": "gestalt-dom-audit-v4.2",
    "score": "gestalt-score-v4.5",
    "epoch": "gestalt-epoch-v4.5",
    "taste": "gestalt-taste-canvas-inject-v1",
}
SCORE_FIELDS = ("rPixel", "rDomCraft", "rMotionCraft", "rCraftComposite",
                "rCritic", "reward", "slopReading")
DOM_METRICS = ("desktopOverflowX", "mobileOverflowX", "lowContrastCount",
               "collisionCount", "smallTargetCount")
MAX_ITEMS = 1000
MAX_JSON_BYTES = 8 * 1024 * 1024


def _need(condition: bool, message: str) -> None:
    if not condition:
        raise ContractError("OpenGestalt intake: " + message)


def _text(value, field: str, limit: int = 2048) -> str:
    _need(isinstance(value, str) and 0 < len(value) <= limit and bool(value.strip()),
          field + " must be nonempty text within its size limit")
    _need(not any(ord(c) < 32 and c not in "\n\t" for c in value),
          field + " contains control characters")
    _need(not any(0xD800 <= ord(c) <= 0xDFFF for c in value),
          field + " contains an unpaired Unicode surrogate")
    return value


def _object(value, field: str) -> dict:
    _need(isinstance(value, dict), field + " must be an object")
    return value


def _number(value, field: str, *, maximum: float | None = None) -> int | float:
    _need(type(value) in (int, float) and (type(value) is int or math.isfinite(value)) and value >= 0,
          field + " must be a finite nonnegative number")
    _need(maximum is None or value <= maximum, field + " is out of range")
    return value


def _boolean(value, field: str) -> bool:
    _need(type(value) is bool, field + " must be a boolean")
    return value


def _read(path: Path, kind: str) -> tuple[dict, dict]:
    _need(path.is_file(), kind + " input must be a regular JSON file")
    _need(path.stat().st_size <= MAX_JSON_BYTES, kind + " input exceeds 8 MiB")
    raw = path.read_bytes()
    _need(len(raw) <= MAX_JSON_BYTES, kind + " input exceeds 8 MiB")
    try:
        parsed = parse_json(raw)
    except ContractError as exc:
        # Duplicate keys may contain unpaired surrogates or arbitrarily long
        # external text. Keep parser diagnostics bounded and UTF-8 printable.
        raise ContractError("OpenGestalt intake: " + kind + " input must be valid strict JSON") from exc
    doc = _object(parsed, kind)
    _need(doc.get("schemaVersion") == SCHEMAS[kind], kind + " schemaVersion is unsupported")
    return doc, {"schema": SCHEMAS[kind], "sha256": sha(raw)}


def _rows(doc: dict, kind: str, candidate: str) -> tuple[list[dict], dict]:
    rows = doc.get("ranked" if kind == "epoch" else "items")
    _need(isinstance(rows, list) and 0 < len(rows) <= MAX_ITEMS,
          kind + " requires 1..1000 candidate records")
    ids = set()
    selected = None
    for row in rows:
        _object(row, kind + " candidate")
        identifier = _text(row.get("id"), kind + " candidate id", 256)
        _need(identifier not in ids, kind + " has duplicate candidate ids")
        ids.add(identifier)
        if identifier == candidate:
            selected = row
    if kind != "epoch" or "count" in doc:
        _need(type(doc.get("count")) is int and doc["count"] == len(rows),
              kind + " count does not match candidate records")
    _need(selected is not None, kind + " does not contain the requested candidate")
    return rows, selected


def _viewport(value, field: str) -> dict:
    obj = _object(value, field)
    _need(all(type(obj.get(k)) is int and obj[k] > 0 for k in ("width", "height")),
          field + " requires positive integer width and height")
    return {k: obj[k] for k in ("width", "height")}


def _issues(value, field: str, *, message_key: str = "msg") -> list[dict]:
    _need(isinstance(value, list) and len(value) <= 512, field + " must be a bounded list")
    result = []
    for issue in value:
        _object(issue, field + " item")
        _need(issue.get("severity") in ("floor", "warn", "info"),
              field + " severity is unsupported")
        result.append({"severity": issue["severity"],
                       "code": _text(issue.get("code"), field + " code", 128),
                       "message": _text(issue.get(message_key), field + " message", 4096)})
    return result


def _dom_item(row: dict) -> dict:
    declared = _boolean(row.get("domFloorPass"), "domFloorPass")
    craft = _number(row.get("rDomCraft"), "rDomCraft", maximum=100)
    issues = _issues(row.get("domIssues"), "domIssues")
    metrics = _object(row.get("metrics"), "DOM metrics")
    observed = {key: _number(metrics.get(key), key) for key in DOM_METRICS}
    for key in DOM_METRICS[2:]:
        _need(type(observed[key]) is int, key + " must be an integer count")
    # The pinned upstream can overwrite a previous hardFail during overflow scoring.
    # Negative source evidence must survive that inconsistency and high rewards.
    floor_codes = [issue["code"] for issue in issues if issue["severity"] == "floor"]
    reported_pass = declared and not floor_codes and craft >= 55
    return {"reported_status": "PASS" if reported_pass else "FAIL",
            "declared_floor_pass": declared, "floor_flag_conflict": declared != reported_pass,
            "rDomCraft": craft, "metrics": observed, "issues": issues}


def _dom(doc: dict, candidate: str) -> dict:
    rows, _ = _rows(doc, "dom", candidate)
    declared_all = _boolean(doc.get("allFloorPass"), "allFloorPass")
    normalized = {row["id"]: _dom_item(row) for row in rows}
    computed_all = all(row["reported_status"] == "PASS" for row in normalized.values())
    return {**normalized[candidate],
            "source_summary_consistent": declared_all == computed_all,
            "desktop_viewport": _viewport(doc.get("desktopViewport"), "desktopViewport"),
            "mobile_viewport": _viewport(doc.get("mobileViewport"), "mobileViewport"),
            "verification": "NOT_RUN"}


def _profile_match(doc: dict, profile: str, *, required: bool) -> None:
    if required or "evalProfile" in doc:
        _need(doc.get("evalProfile") == profile, "report evalProfile differs from the requested profile")


def _scores(row: dict) -> dict:
    result = {}
    for key in SCORE_FIELDS:
        if key in row:
            result[key] = None if row[key] is None else _number(row[key], key, maximum=100)
    for key in ("floorPass", "domFloorPass"):
        if key in row:
            _boolean(row[key], key)
    return result


def _score(doc: dict, candidate: str, profile: str) -> dict:
    rows, selected = _rows(doc, "score", candidate)
    for row in rows:
        _profile_match(row, profile, required=False)
        _number(row.get("rPixel"), "score rPixel", maximum=100)
        _number(row.get("rCraftComposite"), "score rCraftComposite", maximum=100)
        _boolean(row.get("domFloorPass"), "score domFloorPass")
        _scores(row)
    return {"reported_status": "IMPORTED", "scores": _scores(selected),
            "declared_dom_floor_pass": selected.get("domFloorPass"),
            "verification": "NOT_RUN"}


def _epoch(doc: dict, candidate: str, profile: str) -> dict:
    rows, selected = _rows(doc, "epoch", candidate)
    mode = _text(doc.get("judgeMode"), "judgeMode", 128)
    _need(mode in ("deterministic-human-prep", "human-judge", "calibrated-ai-critic")
          or re.fullmatch(r"ensemble-jury-[1-9][0-9]*x", mode) is not None,
          "judgeMode is unsupported")
    converged = _boolean(doc.get("converged"), "converged")
    for row in rows:
        _profile_match(row, profile, required=False)
        _scores(row)
        _number(row.get("reward"), "epoch reward", maximum=100)
        _boolean(row.get("floorPass"), "epoch floorPass")
        _boolean(row.get("domFloorPass"), "epoch domFloorPass")
        for key in ("domIssues", "motionIssues"):
            if key in row:
                _issues(row[key], key, message_key="detail" if key == "motionIssues" else "msg")
    issues = [issue for key in ("domIssues", "motionIssues")
              for issue in _issues(selected.get(key, []), key,
                                   message_key="detail" if key == "motionIssues" else "msg")]
    has_floor_issue = any(issue["severity"] == "floor" for issue in issues)
    return {"reported_status": "IMPORTED", "judge_mode": mode,
            "critic_status": "NOT_RUN" if mode == "deterministic-human-prep" else "REPORTED",
            "declared_converged": converged,
            "declared_floor_pass": selected["floorPass"],
            "declared_dom_floor_pass": selected["domFloorPass"],
            "scores": _scores(selected), "issues": issues,
            "floor_flag_conflict": selected["floorPass"] and has_floor_issue,
            "reported_floor_failure": (not selected["floorPass"] or
                                       not selected["domFloorPass"] or has_floor_issue),
            "verification": "NOT_RUN"}


def _taste(doc: dict) -> dict:
    tokens = _object(doc.get("rootTokens"), "rootTokens")
    _need(0 < len(tokens) <= 256, "rootTokens requires 1..256 tokens")
    _need(type(doc.get("rootTokenCount")) is int and doc["rootTokenCount"] == len(tokens),
          "rootTokenCount does not match rootTokens")
    for key, value in tokens.items():
        _need(re.fullmatch(r"--[A-Za-z0-9_-]+", key) is not None,
              "rootTokens contains an unsupported CSS property name")
        _text(value, "token value", 2048)
    rules = doc.get("numericRules")
    _need(isinstance(rules, list) and 0 < len(rules) <= 64, "numericRules requires 1..64 rules")
    for rule in rules:
        _text(rule, "numeric rule", 2048)
    # Keep these inert. Do not emit builderPromptBlock, CSS blocks, templates,
    # source paths, or estimated positiveOrgans/slopMasks from other reports.
    return {"reported_status": "IMPORTED", "authority": "unreviewed_proposal",
            "root_tokens": dict(tokens), "numeric_rules": list(rules)}


def design_review(*, profile: str, candidate: str, dom: Path | None = None,
                  score: Path | None = None, epoch: Path | None = None,
                  taste: Path | None = None) -> dict:
    """Return an advisory brief without following a report's paths or producing receipts."""
    catalog = DesignChecks()
    context = catalog.profile(profile)
    _text(candidate, "requested candidate", 256)
    inputs = {}
    documents = {}
    for kind, path in (("dom", dom), ("score", score), ("epoch", epoch), ("taste", taste)):
        if path is not None:
            documents[kind], inputs[kind] = _read(path, kind)
            if kind != "taste":
                _profile_match(documents[kind], profile, required=kind in ("score", "epoch"))
    imported = {
        "dom": _dom(documents["dom"], candidate) if dom is not None else {"reported_status": "NOT_RUN"},
        "score": _score(documents["score"], candidate, profile) if score is not None else {"reported_status": "NOT_RUN"},
        "epoch": _epoch(documents["epoch"], candidate, profile) if epoch is not None else {"reported_status": "NOT_RUN"},
        "taste": _taste(documents["taste"]) if taste is not None else {"reported_status": "NOT_RUN"},
    }
    checks = []
    offset = 0
    while offset is not None:
        page = catalog.page(None, offset, profile=profile)
        checks.extend(catalog.get(item["id"]) for item in page["checks"])
        offset = page["next_offset"]
    concerns = []
    if imported["dom"]["reported_status"] == "FAIL":
        concerns.append("The supplied DOM audit reports a floor failure; reproduce it in the current product.")
    if imported["dom"].get("floor_flag_conflict") or imported["dom"].get("source_summary_consistent") is False:
        concerns.append("DOM declarations conflict with the supplied per-candidate failure evidence.")
    if any(imported[kind].get("declared_dom_floor_pass") is False for kind in ("score", "epoch")):
        concerns.append("A supplied score or epoch report declares a DOM failure.")
    if imported["epoch"].get("reported_floor_failure"):
        concerns.append("The supplied epoch report declares a floor failure.")
    return {
        "schema": "remorswarm-design-review.v1", "status": "advisory",
        "candidate": candidate, "profile": context, "inputs": inputs,
        "imported": imported, "concerns": concerns, "checks": checks,
        "source_authenticity": "unverified", "current_product_binding": "unverified",
        "remorswarm_verdict": "NOT_RUN", "product_complete": False,
        "next_steps": [
            "Confirm the current PRD, build, route, viewport and permitted design source.",
            "Inspect original captures and reproduce relevant task or component failures.",
            "Review proposed tokens and rules against the product's existing intent.",
            "Bind selected OG check ids, check_sha256 and step_id to the existing UX redefinition.",
            "Replay the same task and adjacent regressions on the candidate build.",
        ],
    }
