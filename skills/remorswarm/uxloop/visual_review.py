"""Read explicitly selected assets without turning measurements into task receipts."""
from __future__ import annotations

import base64
from pathlib import Path

from ergoqa import png

from .design_review import design_review
from .io import ContractError, sha, within
from .native_pixels import audit_icon, compare, focus_change, pending_change, portfolio
from .native_tokens import MAX_SOURCE_BYTES, swift_tokens
from .png_capture import MAX_FILE_BYTES, PNGValidationError, validate_png
from .surface_review import surface_review


class _Assets:
    """Keep byte fingerprints, with a single decoded-pixel budget for the review."""

    def __init__(self, root: Path):
        if any(part.is_symlink() for part in (root, *root.parents)):
            raise ContractError("Choose an asset root without symlinks in its path")
        self.root = root
        self.remaining = 48_000_000
        self.receipts = {}

    def read(self, role: str, name: str, limit: int) -> bytes:
        path = within(self.root, name)
        if not path.is_file() or path.stat().st_size > limit:
            raise ContractError(f"{role} requires a regular file of at most {limit} bytes")
        with path.open("rb") as stream:
            raw = stream.read(limit + 1)
        if not 0 < len(raw) <= limit:
            raise ContractError(f"Empty or oversized {role}")
        self.receipts[role] = {"sha256": sha(raw), "bytes": len(raw)}
        return raw

    def text(self, role: str, name: str) -> str:
        value = self.read(role, name, MAX_SOURCE_BYTES).decode("utf-8-sig")
        if not value.strip() or "\x00" in value:
            raise ContractError(f"Provide nonempty UTF-8 text for {role}")
        return value

    def image(self, role: str, name: str) -> png.Image:
        raw = self.read(role, name, MAX_FILE_BYTES)
        try:
            header = png.read_header(raw)
            count = header.width * header.height
            if count > min(self.remaining, 12_000_000) or max(header.width, header.height) > 16384:
                raise ContractError(f"{role} exceeds the review pixel budget")
            validate_png(raw, (header.width, header.height))
            # The decoder applies indexed transparency only. Never score hidden RGB
            # in a keyed grayscale or truecolor image as if it were fully visible.
            if header.color_type in (0, 2):
                offset = len(png.SIGNATURE)
                while offset < len(raw):
                    if raw[offset + 4:offset + 8] == b"tRNS":
                        raise ContractError(f"Convert {role} to explicit RGBA first")
                    offset += 12 + int.from_bytes(raw[offset:offset + 4], "big")
            image = png.to_rgba(png.decode(raw, max_pixels=count))
        except (PNGValidationError, png.PNGError) as exc:
            raise ContractError(f"Invalid or unsupported {role} PNG: {exc}") from exc
        self.remaining -= count
        self.receipts[role]["size"] = [image.width, image.height]
        return image


def _validate(args) -> None:
    if bool(args.packet) != bool(args.evidence_root) or ((args.check or args.scenario) and not args.packet):
        raise ContractError("Use --packet and --evidence-root together for journey checks")
    if bool(args.focused) != bool(args.focus_box):
        raise ContractError("Use --focused with --focus-box X Y W H")
    if bool(args.capture) != bool(args.reference or args.peer_capture or args.focused or args.pending):
        raise ContractError("Pair --capture with a reference, peer, focused or pending frame")
    if args.icon_sheet and not args.icon:
        raise ContractError("Use --icon-sheet with --icon")
    if len(args.peer_icon) + int(bool(args.icon)) > 32 or len(args.peer_capture) > 12:
        raise ContractError("Review up to 32 icons and 12 peer captures at once")
    if not (args.platform != "auto" or args.source or args.tokens or args.capture
            or args.icon or args.peer_icon or args.packet):
        raise ContractError("Select a platform, UI file, token set, image or packet")


def _screens(args, assets: _Assets, result: dict) -> None:
    capture = assets.image("capture", args.capture)
    if args.reference:
        result["comparison"] = compare(assets.image("reference", args.reference), capture)
    try:
        if args.focused:
            result["focus"] = focus_change(capture, assets.image("focused", args.focused), args.focus_box)
        if args.pending:
            result["pending"] = pending_change(capture, assets.image("pending", args.pending))
    except ValueError as exc:
        raise ContractError(str(exc)) from exc
    if args.peer_capture:
        rows = []
        for i, filename in enumerate(args.peer_capture):
            role = f"peer_capture_{i}"
            peer = assets.image(role, filename)
            rows.append({"role": role, **compare(peer, capture)})
        result["peer_screens"] = sorted(rows, key=lambda row: (
            not row["comparable"], row["mean_rgb_delta"] or 0, row["mean_edge_delta"] or 0))


def _icons(args, assets: _Assets, result: dict) -> None:
    peers = [assets.image(f"peer_icon_{i}", name) for i, name in enumerate(args.peer_icon)]
    if peers:
        # Keep the candidate out of baseline coverage even when it fills a gap.
        result["existing_icons"] = portfolio(peers)
    if args.icon:
        icon = assets.image("icon", args.icon)
        result["icon"] = audit_icon(icon)
        if args.icon_sheet:
            from .native_pixels import icon_sheet
            if icon.width != icon.height:
                raise ContractError("The icon preview needs a square asset")
            result["icon"]["sheet_png_base64"] = base64.b64encode(icon_sheet(icon)).decode("ascii")
        if peers:
            combined = portfolio([icon, *peers])
            result["icon"]["compared"] = combined["icons"][0]["compared"]
            result["icon"]["similar_peers"] = [
                {"role": f"peer_icon_{match['indices'][1] - 1}", "distance": match["distance"]}
                for match in combined["near_matches"] if match["indices"][0] == 0
            ]


def _review_queue(result: dict) -> list[dict]:
    """Point to concrete observations. Do not add synthetic findings to the packet."""
    queue = []
    journey = result.get("journey", {})
    for n, gap in enumerate(journey.get("missing_evidence", [])):
        queue.append({"item": f"journey.missing_evidence[{n}]", "reason": gap["status"]})
    for n, run in enumerate(journey.get("runs", [])):
        if run["concerns"] or run["reported_outcome"] != "passed":
            queue.append({"item": f"journey.runs[{n}]", "reason": "inspect_recorded_outcome"})
    for n, signal in enumerate(result["surface"]["signals"]):
        queue.append({"item": f"surface.signals[{n}]", "reason": signal["id"]})
    for n, row in enumerate(result.get("tokens", {}).get("contrast", [])):
        if row["below_4_5"]:
            queue.append({"item": f"tokens.contrast[{n}]", "reason": "verify_actual_text_pair"})
    for key in ("comparison", "focus", "pending", "icon", "existing_icons"):
        for flag in result.get(key, {}).get("flags", []):
            queue.append({"item": key, "reason": flag})
    if result.get("icon", {}).get("similar_peers"):
        queue.append({"item": "icon.similar_peers", "reason": "inspect_at_small_sizes"})
    for n, peer in enumerate(result.get("peer_screens", [])):
        queue.append({"item": f"peer_screens[{n}]", "reason": (
            "compare_product_identity" if peer["comparable"] else "match_aspect_before_comparing")})
    return queue


def visual_review(args) -> dict:
    """Combine independent measurements with an optional recorded task review."""
    _validate(args)
    assets = _Assets(args.asset_root)
    source = assets.text("source", args.source) if args.source else None
    result = {
        "schema": "remorswarm-visual-review.v1", "status": "advisory",
        "inputs": assets.receipts, "surface": surface_review(args.platform, source),
        "current_product_verification": "NOT_RUN", "replay_validation": "NOT_RUN",
        "remorswarm_verdict": "NOT_RUN", "product_complete": False,
    }
    if args.packet:
        result["journey"] = design_review(args.packet, evidence_root=args.evidence_root,
                                          scenario=args.scenario, checks=args.check)
    if args.tokens:
        result["tokens"] = swift_tokens(assets.text("tokens", args.tokens))
    if args.capture:
        _screens(args, assets, result)
    if args.icon or args.peer_icon:
        _icons(args, assets, result)
    result["review_queue"] = _review_queue(result)
    result["checkpoint"] = {
        "requires_human_review": True,
        "next_step": "Inspect the indicated states on the intended build and bind confirmed issues to task steps.",
        "unrequested_sections": [key for key in (
            "journey", "tokens", "comparison", "focus", "pending", "peer_screens", "icon", "existing_icons"
        ) if key not in result],
    }
    return result
