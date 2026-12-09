"""One foreground entry point. No live tool installation, auto-deploy, or background loop."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .contracts import merge_packet, require_packet, validate_packet
from .design_checks import DesignChecks
from .engine import report, run
from .evidence import Evidence
from .fill import fill
from .io import ContractError, GateStop, atomic_bytes, atomic_json, load_json, scoped_revision, within
from .storage import PHASES, load as load_checkpoint

ROOT = Path(__file__).resolve().parents[1]
EXIT = {"complete": 0, "blocked": 3, "unknown": 4, "failed": 5, "interrupted": 6, "iteration_limit": 7}


def emit(value: dict, *, exchange: bool = False) -> None:
    record = {"type": "result", "report": value} if exchange else value
    print(json.dumps(record, indent=None if exchange else 2, ensure_ascii=False, allow_nan=False), flush=True)


def output_path(path: Path) -> None:
    if ".git" in path.parts:
        raise ContractError("Output paths cannot traverse symlinks or .git")
    if any(p.is_symlink() for p in (path, *path.parents)):
        raise ContractError(
            "Output paths cannot traverse symlinks or .git. Choose the canonical "
            "directory inside the authorized workspace; on macOS use /private/tmp "
            "instead of the /tmp symlink."
        )


def execution_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--grant", action="append", default=[], choices=["code_write", "design_write", "test_data_write"])
    parser.add_argument("--revoke", action="append", default=[], choices=["code_write", "design_write", "test_data_write"])
    parser.add_argument("--intent-decisions", type=Path, help="Operator-authored context-bound intent decisions; never provider input")
    parser.add_argument("--actor", default="")
    parser.add_argument("--reason", default="")
    parser.add_argument("--pause-after", choices=PHASES[:-1])
    parser.add_argument("--max-steps", type=int, default=12)
    parser.add_argument("--retry", action="store_true")
    parser.add_argument("--auto-iterate", action=argparse.BooleanOptionalAction, default=None,
                        help="Automatically advance confirmed replay failures within the same goal budget (default for new improve goals)")
    parser.add_argument("--exchange", action="store_true", help="Exchange fresh round/replay packets as JSON lines with a foreground host")
    parser.add_argument("--report", type=Path)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    design = commands.add_parser("design-checks", help="Look up a design check or browse checks for a surface")
    design.add_argument("id", nargs="?", help="One UXD, PAT, VID or OG check ID")
    design.add_argument("--surface", help="Filter the index by a surface tag, such as form or navigation")
    design.add_argument("--offset", type=int, default=0, help="Continue an index page at its next_offset")
    design.add_argument("--profile", help="OpenGestalt context: product-ui, system-polish or editorial-showcase")
    review = commands.add_parser("design-review", help="Read OpenGestalt JSON as design leads without granting a UX verdict")
    review.add_argument("--profile", required=True, help="Product-bound OpenGestalt context profile")
    review.add_argument("--candidate", required=True, help="Exact candidate id shared by the supplied reports")
    for kind in ("dom", "score", "epoch", "taste"):
        review.add_argument("--" + kind, type=Path, help="Explicit local OpenGestalt " + kind + " JSON export")
    validator = commands.add_parser("validate", help="Validate packet graph; optional local artifact hash checks")
    validator.add_argument("packet", type=Path)
    validator.add_argument("--evidence-root", type=Path)
    filler = commands.add_parser("fill", help="Fill explicit bookkeeping sentinels without inferring evidence or permission")
    filler.add_argument("draft", type=Path)
    filler.add_argument("--evidence-root", type=Path, required=True)
    filler.add_argument("--workspace", type=Path)
    filler.add_argument("--checkpoint", type=Path, help="Derive new fixes against the already-patched, checkpoint-bound workspace")
    filler.add_argument("--out", type=Path, required=True)
    fresh = commands.add_parser("run", aliases=["improve"], help="Research intake, baseline QA, UX redefinition, scoped fixes and replay")
    fresh.add_argument("packet", type=Path)
    fresh.add_argument("--checkpoint", type=Path, required=True)
    fresh.add_argument("--workspace", type=Path, required=True)
    fresh.add_argument("--evidence-root", type=Path, required=True)
    execution_options(fresh)
    resume = commands.add_parser("resume", help="Resume exactly the persisted goal and explicit grants")
    resume.add_argument("--checkpoint", type=Path, required=True)
    resume.add_argument("--input", type=Path, help="Append-only extension of the original packet")
    resume.add_argument("--workspace", type=Path)
    resume.add_argument("--evidence-root", type=Path)
    execution_options(resume)
    following = commands.add_parser("next", help="Read the next host action from a persisted checkpoint")
    following.add_argument("--checkpoint", type=Path, required=True)
    demo = commands.add_parser("demo", help="Fixture-only pipeline with an actual patch to a disposable local site")
    demo.add_argument("--output", type=Path, required=True)
    execution_options(demo)
    rev = commands.add_parser("revision", help="Compute the content hash of the explicitly declared code scope")
    rev.add_argument("--workspace", type=Path, required=True)
    rev.add_argument("--path", action="append", required=True)
    undo = commands.add_parser("rollback", help="Preview selected improvements; confirm the exact preview to reverse them")
    undo.add_argument("--checkpoint", type=Path, required=True)
    undo.add_argument("--fix", action="append", required=True)
    undo.add_argument("--confirm", help="Explicitly selected confirmation_sha256 from the current preview")
    undo.add_argument("--actor", default="")
    undo.add_argument("--reason", default="")
    args = parser.parse_args(argv)
    try:
        if args.command == "design-checks":
            catalog = DesignChecks()
            if args.id and (args.surface is not None or args.offset or args.profile is not None):
                raise ContractError("Choose one check ID or use index filters")
            emit(catalog.get(args.id) if args.id else catalog.page(args.surface, args.offset, profile=args.profile))
            return 0
        if args.command == "design-review":
            from .opengestalt import design_review
            emit(design_review(profile=args.profile, candidate=args.candidate,
                               dom=args.dom, score=args.score, epoch=args.epoch, taste=args.taste))
            return 0
        if args.command == "next":
            from .iteration import next_action
            output_path(args.checkpoint)
            emit(next_action(load_checkpoint(args.checkpoint)))
            return 0
        if args.command == "rollback":
            from . import rollback
            output_path(args.checkpoint)
            result = (rollback.apply(args.checkpoint, args.fix, args.confirm,
                                     actor=args.actor, reason=args.reason)
                      if args.confirm else rollback.preview(args.checkpoint, args.fix))
            emit(result)
            return 0
        if args.command == "fill":
            result = fill(args.draft, args.evidence_root, args.out, workspace=args.workspace, checkpoint=args.checkpoint)
            emit(result)
            return 0 if result["valid"] else 1
        if args.command == "revision":
            emit({"code_revision": scoped_revision(args.workspace, args.path), "code_scope": args.path})
            return 0
        if args.command == "validate":
            packet = load_json(args.packet)
            errors = validate_packet(packet)
            if not errors and args.evidence_root:
                evidence = Evidence(packet, args.evidence_root)
                for item in packet["artifacts"]:
                    try:
                        evidence.artifact(item["id"])
                    except (GateStop, ContractError, OSError) as exc:
                        errors.append(str(exc))
            emit({"valid": not errors, "errors": errors, "completion_assessed": False})
            return 1 if errors else 0
        if args.command == "demo":
            output_path(args.output)
            args.checkpoint = args.output / "checkpoint.json"
            args.workspace = args.output / "site"
            args.evidence_root = ROOT / "examples" / "loop"
            packet = load_json(ROOT / "examples" / "loop" / "packet.json")
            args.workspace.mkdir(parents=True, exist_ok=True)
            for name in packet["goal"]["code_paths"]:
                target = within(args.workspace, name)
                if not target.exists() and not args.checkpoint.exists():
                    atomic_bytes(target, within(ROOT / "examples" / "loop" / "site", name).read_bytes(), 0o644)
        else:
            source = args.packet if args.command in {"run", "improve"} else args.input
            packet = load_json(source) if source else None
            if source and args.checkpoint.resolve() == source.resolve():
                raise ContractError("Checkpoint cannot overwrite the input packet")
        output_path(args.checkpoint)
        if args.checkpoint.suffix == ".lock":
            raise ContractError("Checkpoint cannot use a lock filename")
        existing = load_checkpoint(args.checkpoint) if args.checkpoint.exists() else None
        effective = packet or (existing["packet"] if existing else None)
        if packet is not None:
            require_packet(packet)
            if existing and packet != existing["packet"]:
                effective = merge_packet(existing["packet"], packet)
        effective_workspace = args.workspace or (Path(existing["workspace"]) if existing else None)
        effective_root = args.evidence_root or (Path(existing["evidence_root"]) if existing else None)
        protected = set()
        product_inputs = []
        if effective_workspace and effective:
            goal = effective["goal"]
            product_inputs = [*goal["code_paths"], *goal.get("react_audit_read_paths", [])]
            protected.update(within(effective_workspace, name).resolve() for name in product_inputs)
        if effective_root and effective:
            protected.update(within(effective_root, item["path"]).resolve() for item in effective["artifacts"])
        source = getattr(args, "packet", None) or getattr(args, "input", None)
        if source:
            protected.add(source.resolve())
        if args.intent_decisions:
            protected.add(args.intent_decisions.resolve())
        if {args.checkpoint.resolve(), args.checkpoint.with_suffix(".lock").resolve()} & protected:
            raise ContractError("Checkpoint cannot overwrite input, code or evidence")
        if args.report:
            output_path(args.report)
            protected.update({args.checkpoint.resolve(), args.checkpoint.with_suffix(".lock").resolve()})
            if effective_workspace:
                protected.add((effective_workspace / ".ux-loop" / "workspace.lock").resolve())
            if args.report.resolve() in protected:
                raise ContractError("Report cannot overwrite input, code, evidence, checkpoint or its locks")
        state = run(packet, args.checkpoint, args.workspace, args.evidence_root,
                    grants=args.grant, revokes=args.revoke, actor=args.actor, reason=args.reason,
                    intent_decisions=load_json(args.intent_decisions) if args.intent_decisions else None,
                    require_product_context=args.command == "improve",
                    pause_after=args.pause_after, retry=args.retry, max_steps=args.max_steps, auto_iterate=args.auto_iterate)
        if args.exchange:
            from .exchange import continue_with_host
            reserved = {args.checkpoint.resolve(), args.checkpoint.with_suffix(".lock").resolve(),
                        Path(state["workspace"]) / ".ux-loop" / "workspace.lock"}
            reserved.update(path.resolve() for path in (source, args.report, args.intent_decisions) if path)
            state = continue_with_host(state, args.checkpoint, reserved, pause_after=args.pause_after, max_steps=args.max_steps)
        result = report(state)
        if args.report:
            output_path(args.report)
            if args.report.resolve() in {within(Path(state["workspace"]), name).resolve() for name in product_inputs}:
                raise ContractError("Report cannot overwrite product inputs")
            atomic_json(args.report, result)
        emit(result, exchange=args.exchange)
        return EXIT[state["status"]]
    except GateStop as exc:
        emit({"status": exc.status, "reason": exc.reason, "product_complete": False}, exchange=getattr(args, "exchange", False))
        return EXIT.get(exc.status, 2)
    except (ContractError, OSError, UnicodeError, RecursionError) as exc:
        emit({"status": "invalid", "reason": str(exc), "product_complete": False}, exchange=getattr(args, "exchange", False))
        return 2


if __name__ == "__main__":
    sys.exit(main())
