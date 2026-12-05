"""Command line entry for the ergonomic persona-swarm QA (scripts/ergo_qa.py)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from . import analyze, audience, bench, bundle, checks, report, swarm
from .devices import get_device, list_devices
from .profiles import profile_index, resolve_thumb_input, sample_profiles
from .snapshot import SnapshotError, load_json

EXIT_OK, EXIT_FINDINGS, EXIT_USAGE, EXIT_DEGRADED = 0, 1, 2, 3


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def _load_profiles(path: str) -> list[dict[str, Any]]:
    data = load_json(path)
    profiles = data.get("profiles") if isinstance(data, dict) else data
    if not isinstance(profiles, list):
        raise ValueError("profiles file must be a list or {\"profiles\": [...]}")
    profile_index(profiles)
    return profiles


def _load_scenarios(paths: list[str]) -> dict[str, dict[str, Any]]:
    scenarios: dict[str, dict[str, Any]] = {}
    for raw in paths:
        path = Path(raw)
        files = sorted(path.glob("*.json")) if path.is_dir() else [path]
        for file in files:
            doc = load_json(file)
            if isinstance(doc, dict) and doc.get("schema_version") == "ergo-scenario.v1":
                scenario_id = doc["scenario_id"]
                if scenario_id in scenarios and scenarios[scenario_id] != doc:
                    raise ValueError(f"conflicting duplicate scenario id {scenario_id!r} in {file}")
                scenarios[scenario_id] = doc
    if paths and not scenarios:
        # Explicit --scenario paths that yield nothing valid must not silently
        # degrade into the omitted---scenario mode.
        raise ValueError(f"--scenario produced no valid ergo-scenario.v1 documents from {paths}; "
                         "pass matching scenario files (or a directory containing them) or omit --scenario")
    return scenarios


def _bound_scenario(scenarios: dict[str, dict[str, Any]], run_doc: dict[str, Any], run_dir: Path) -> dict[str, Any] | None:
    """Explicitly supplied scenarios must bind every run's declared scenario id.

    Omitting --scenario stays a valid mode (runs are analyzed without scenario
    context); a silent None from a missing or mismatched binding is not.
    """
    if not scenarios:
        return None
    scenario_id = run_doc.get("scenario_id")
    scenario = scenarios.get(scenario_id)
    if scenario is None:
        run_id = run_doc.get("run_id") or run_dir.name
        raise ValueError(f"run {run_id}: scenario {scenario_id!r} is not among the provided --scenario files; "
                         "pass the matching scenario file or omit --scenario")
    return scenario


def cmd_devices(args: argparse.Namespace) -> int:
    devices = list_devices()
    if args.json:
        print(json.dumps([d.to_dict() if hasattr(d, "to_dict") else d.__dict__ for d in devices], ensure_ascii=False, indent=2, default=list))
        return EXIT_OK
    for d in devices:
        print(f"{d.id:22s} {d.form_factor:16s} {d.viewport_css[0]:>5}x{d.viewport_css[1]:<5} dpr {d.dpr:<5} body {d.physical_mm[0]}x{d.physical_mm[1]}mm  {d.input}")
    return EXIT_OK


def cmd_profiles(args: argparse.Namespace) -> int:
    device_ids = [d.strip() for d in args.devices.split(",") if d.strip()]
    for device_id in device_ids:
        get_device(device_id)
    personas = load_json(args.personas) if args.personas else None
    if isinstance(personas, dict):
        personas = personas.get("records")
    profiles = sample_profiles(args.count, args.seed, device_ids, args.strategy, personas, args.orientation)
    _write_json(Path(args.out), {"strategy": args.strategy, "seed": args.seed, "profiles": profiles})
    for p in profiles:
        print(f"{p['profile_id']}  {p['label_ko']}  [{p['attributes']['device_id']}]")
    return EXIT_OK


def cmd_bind_seeds(args: argparse.Namespace) -> int:
    from .seed_bindings import bind

    receipt = bind(load_json(args.bindings), _load_profiles(args.profiles))
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("x", encoding="utf-8") as stream:
        stream.write(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n")
    print(f"{len(receipt['bindings'])} authored binding(s); reach inputs not evaluated -> {out}")
    return EXIT_OK


def cmd_audience_check(args: argparse.Namespace) -> int:
    doc = load_json(args.audience)
    if args.draft or args.gate or args.bundle or args.run:
        from uxresearch.canonical import EngineError
        from uxresearch.storage import Store
        from uxresearch.ledger import Run
        from uxresearch.engine import fresh
        from uxresearch.audiences import check_audience
        try:
            if not all((args.gate, args.bundle, args.run)):
                raise EngineError("arguments", "--gate, --bundle and --run are required together.")
            run = Run(args.run)
            with Store(run.path) as store:
                bundle, gate = fresh(run, store, args.bundle, args.gate)
                brief = load_json(str(run.path / "brief.json"))
                result = check_audience(doc, bundle, gate, brief, draft=args.draft)
                print(json.dumps(result, ensure_ascii=False, allow_nan=False))
                return result["exit_code"]
        except EngineError as exc:
            print(json.dumps(dict(schema_version="ux-audience-check.v1", mode="draft" if args.draft else "completed", result="fail", exit_code=exc.exit_code, audience_id=doc.get("audience_id"), bundle_id=None, checked_values=0, warnings=[], errors=[dict(join=None, **exc.issue)])))
            return exc.exit_code
    if doc.get("schema_version") == "ux-audience-draft.v1":
        print("ERROR: incomplete draft requires --draft --gate --bundle --run", file=sys.stderr)
        return 1
    errors = audience.validate_audience(doc)
    for error in errors:
        print(f"ERROR: {error}", file=sys.stderr)
    if errors:
        return EXIT_USAGE
    segs = doc["segments"]
    print(f"ok: {doc['audience_id']} — {len(segs)} segments, {len(doc['sources'])} sources, "
          f"{sum(len(s.get('tasks') or []) for s in segs)} tasks")
    return EXIT_OK


def cmd_personas(args: argparse.Namespace) -> int:
    doc = load_json(args.audience)
    if any((args.run, args.bundle, args.gate)) and not all((args.run, args.bundle, args.gate)):
        print("ERROR: --run, --bundle and --gate are required together.", file=sys.stderr)
        return EXIT_USAGE
    floors = None if args.floors is None else [f for f in args.floors.split(",") if f]
    plan = audience.compose(doc, args.budget, floors, research_run=args.run, bundle_path=args.bundle, gate_path=args.gate)
    _write_json(Path(args.out), {"strategy": "audience_composed", "audience_id": doc["audience_id"], "plan": {k: v for k, v in plan.items() if k != "profiles"}, "profiles": plan["profiles"]})
    if args.plan:
        Path(args.plan).parent.mkdir(parents=True, exist_ok=True)
        Path(args.plan).write_text(audience.plan_markdown(plan, doc), encoding="utf-8")
    for p in plan["profiles"]:
        print(f"{p['profile_id']}  {p['label_ko']}  [{p['attributes']['device_id']}]  ({p['audience_ref']['facet']})")
    if plan["untested"]:
        print(f"untested within budget: {len(plan['untested'])} (see plan)")
    return EXIT_OK


def cmd_scenario_stubs(args: argparse.Namespace) -> int:
    doc = load_json(args.audience)
    out = Path(args.out)
    for stub in audience.scenario_stubs(doc):
        _write_json(out / f"{stub['scenario_id']}.json", stub)
        print(f"{stub['scenario_id']}: {stub['task_goal_ko']}  devices={','.join(stub['device_ids'])}")
    return EXIT_OK


def _note_unmeasured_reflow(run: dict[str, Any], analysis: dict[str, Any]) -> None:
    """Explain missing CLI coverage without adding observations or changing binding."""
    records = run.get("reflow")
    if not isinstance(records, list):
        return
    errors = lost_styles = 0
    for record in records:
        if not isinstance(record, dict):
            continue
        error = record.get("error")
        if isinstance(error, str) and error.strip():
            errors += 1
            continue
        styles = record.get("styles_lost")
        if isinstance(styles, dict) and styles.keys() == {"live_rules", "copy_rules"}:
            live, copied = styles["live_rules"], styles["copy_rules"]
            if type(live) is int and type(copied) is int and live >= 20 and 0 <= 10 * copied < 9 * live:
                lost_styles += 1
    reasons = []
    if errors:
        reasons.append(f"재현 오류 {errors}건")
    if lost_styles:
        reasons.append(f"CSS 규칙 손실 {lost_styles}건")
    # Empty legacy web dossiers can record the interruption only in warnings.
    driver = run.get("driver")
    warnings = run.get("warnings")
    if (not records and isinstance(driver, dict) and driver.get("name") == "playwright-web"
            and isinstance(warnings, list)):
        prefix = "reflow pass failed: "
        for warning in warnings:
            if isinstance(warning, str) and warning.startswith(prefix):
                detail = warning[len(prefix):]
                if detail.strip() and detail.splitlines() == [detail]:
                    reasons.append("복제 검사 중단")
                    break
        else:
            skipped = "reflow pass skipped: finish browser budget exhausted" in warnings
            if "reflow pass stopped at its 40000 ms budget" in warnings:
                reasons.append("복제 검사 중단" if skipped else "시간 한도로 복제 검사 중단")
            elif skipped:
                reasons.append("종료 시간 한도로 복제 검사 시작 전 생략")
    if reasons:
        if analysis["health"] == "ok":
            analysis["health"] = "degraded"
        analysis["limitations"].append(f"RF-01 복제 검사 미측정: {', '.join(reasons)}. 해당 화면을 다시 기록하세요.")


def _analyses(args: argparse.Namespace, profiles: list[dict[str, Any]], scenarios: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    runs_root = Path(args.runs)
    run_dirs = [runs_root] if (runs_root / "run.json").is_file() else sorted(p for p in runs_root.iterdir() if (p / "run.json").is_file())
    if not run_dirs:
        raise ValueError(f"no run directories under {runs_root}")
    out = []
    for run_dir in run_dirs:
        run_doc = load_json(run_dir / "run.json")
        analysis = analyze.analyze_run(run_dir, profiles, _bound_scenario(scenarios, run_doc, run_dir),
                                       cross_profile=args.cross_profile, gaze_enabled=not args.no_gaze,
                                       analytical_rescore=args.analytical_rescore)
        _note_unmeasured_reflow(run_doc, analysis)
        out.append(analysis)
    return out


def cmd_analyze(args: argparse.Namespace) -> int:
    profiles = _load_profiles(args.profiles)
    scenarios = _load_scenarios(args.scenario or [])
    analyses = _analyses(args, profiles, scenarios)
    _write_json(Path(args.out), {"analyses": analyses})
    failed = sum(1 for a in analyses for o in a["observations"] if not o["passed"] and o.get("severity"))
    print(f"{len(analyses)} run(s), {failed} failing observation(s) -> {args.out}")
    return EXIT_OK


def cmd_profile_binding(_args: argparse.Namespace) -> int:
    """The recorder controls stdin; no user-asserted digest or external path is accepted."""
    from .profile_binding import prepare
    from .snapshot import MAX_JSON_BYTES

    raw = sys.stdin.buffer.read(MAX_JSON_BYTES + 1)
    if len(raw) > MAX_JSON_BYTES:
        raise ValueError("recording profile exceeds the JSON input limit")
    print(json.dumps(prepare(raw), ensure_ascii=False))
    return EXIT_OK


def cmd_swarm(args: argparse.Namespace) -> int:
    profiles = _load_profiles(args.profiles)
    scenarios = _load_scenarios(args.scenario or [])
    analyses = _analyses(args, profiles, scenarios)
    findings = swarm.aggregate(analyses, profiles)
    audience_doc = load_json(args.audience) if getattr(args, "audience", None) else None
    listed, summaries = swarm.present([f for f in findings if f.get("tier") != "hypothesis"], args.list_threshold)
    problem_units = swarm.units(listed)
    plan = None
    raw = load_json(args.profiles)
    if isinstance(raw, dict) and isinstance(raw.get("plan"), dict):
        plan = raw["plan"]
    # A render-time audience error must not replace only the structured outputs.
    report_text = report.render(findings, profiles, analyses, title=args.title, audience=audience_doc, plan=plan,
                                list_threshold=args.list_threshold)
    out = Path(args.out)
    _write_json(out / "analyses.json", {"analyses": analyses})
    _write_json(out / "findings.json", {"findings": findings, "units": problem_units, "severity_counts": swarm.severity_counts(findings),
                                        "unit_severity_counts": swarm.severity_counts(problem_units),
                                        "list_threshold": args.list_threshold, "listed_finding_ids": [f["id"] for f in listed],
                                        "summaries": summaries})
    (out / "report.md").write_text(report_text, encoding="utf-8")
    if args.bundle:
        bundle_doc = bundle.to_evidence_bundle(args.bundle_id or f"ergo-{out.name}", analyses, findings, profiles)
        _write_json(out / "bundle.json", bundle_doc)
    counts = swarm.severity_counts(findings)
    ucounts = swarm.severity_counts(problem_units)
    print(f"problem units: {len(problem_units)} (P0 {ucounts['P0']}, P1 {ucounts['P1']}, P2 {ucounts['P2']}, P3 {ucounts['P3']}); "
          f"element findings: {len(findings)} (P0 {counts['P0']}, P1 {counts['P1']}, P2 {counts['P2']}, P3 {counts['P3']}); "
          f"listed {len(listed)}, advisory summaries {len(summaries)} (below {args.list_threshold}) -> {out}")
    unhealthy = [a for a in analyses if a.get("health") in ("failed", "degraded")]
    if unhealthy:
        print(f"run health: {len(unhealthy)} run(s) failed or degraded — see report section 1", file=sys.stderr)
    if args.fail_on:
        limit = checks.SEVERITY_ORDER[args.fail_on]
        gate = [f for f in findings if checks.SEVERITY_ORDER.get(f["severity"], 3) <= limit and f.get("tier") != "hypothesis"
                and (not args.fail_on_basis or f["basis"] in args.fail_on_basis.split(","))]
        if gate:
            return EXIT_FINDINGS
    if unhealthy and not args.allow_degraded:
        return EXIT_DEGRADED
    return EXIT_OK


def _reach_overlay_image(snapshot: dict[str, Any], root: Path):
    """Read only the referenced viewport-only raster, not an arbitrary panel crop."""
    import hashlib
    from . import png
    from .snapshot import resolve_within, valid_raster_reference

    shot = snapshot["screenshot"]
    if not valid_raster_reference(shot.get("viewport_raster_reference")):
        raise ValueError("reach heatmap needs viewport_raster_reference for the full CSS viewport PNG")
    with resolve_within(root, shot["path"]).open("rb") as stream:
        raw = stream.read(png.MAX_FILE_BYTES + 1)
    if len(raw) > png.MAX_FILE_BYTES or hashlib.sha256(raw).hexdigest() != shot.get("sha256"):
        raise ValueError("reach heatmap PNG exceeds the size limit or does not match its recorded SHA-256")
    header = png.read_header(raw)
    dims = header.width, header.height
    device = snapshot["device"]
    if dims != (shot.get("width_px"), shot.get("height_px")) or not any(
        all(abs(px - css * scale) <= 1 for px, css in zip(dims, device["viewport_css"]))
        for scale in (1, device["dpr"])
    ):
        raise ValueError("reach heatmap PNG does not match the declared full viewport at CSS or device scale")
    return png.decode(raw)


def cmd_heatmap(args: argparse.Namespace) -> int:
    from . import png
    from .devices import css_to_display_mm_point, device_for_snapshot, display_mapping
    from .hf import gaze, reach

    snapshot = load_json(args.snapshot)
    profiles = {p["profile_id"]: p for p in _load_profiles(args.profiles)}
    profile = profiles[args.profile]
    shot = Path(args.snapshot).parent / snapshot["screenshot"]["path"]
    device = device_for_snapshot(snapshot["device"])
    vw, vh = snapshot["device"]["viewport_css"]
    cols, rows = max(1, int(vw // 8)), max(1, int(vh // 8))
    values: list[list[float | None]] = []
    if args.kind == "reach":
        grip = profile["attributes"]["grip"]
        scope = reach.applicability(profile["attributes"], device, snapshot["device"])
        if scope.kind == "unsupported":
            raise ValueError(f"reach heatmap unavailable: {scope.reason}")
        mapped, alignment = display_mapping(snapshot, device)
        if mapped is None:
            raise ValueError(f"reach heatmap needs verified display alignment: {alignment['reason']}")
        image = _reach_overlay_image(snapshot, Path(args.snapshot).parent)
        if scope.kind == "neutral":
            png.write_png(args.out, image)
            print(f"{scope.reason}; unchanged image -> {args.out}")
            return EXIT_OK
        geom = reach.geometry_for_device(device)
        thumb_input = resolve_thumb_input(profile)
        thumb = thumb_input["mm"]
        for r in range(rows):
            row = []
            for c in range(cols):
                x_mm, y_mm = css_to_display_mm_point(mapped, (c + 0.5) * vw / cols, (r + 0.5) * vh / rows)
                row.append(reach.reach_score(x_mm, y_mm, geom, grip, thumb)["difficulty"])
            values.append(row)
    else:
        image = png.to_rgb(png.read_png(shot))
        snapshot["screenshot"]["resolved_path"] = str(shot)
        def warn_css_fallback():
            print("WARNING: CSS-scale screenshot could not be verified or decoded; using the original screenshot for gaze contrast.",
                  file=sys.stderr)

        grid = analyze.conspicuity_for_snapshot(snapshot, on_css_fallback=warn_css_fallback) or []
        form = getattr(device, "form_factor", "phone")
        gh = len(grid)
        gw = len(grid[0]) if gh else 0
        for r in range(rows):
            row = []
            for c in range(cols):
                xf, yf = (c + 0.5) / cols, (r + 0.5) / rows
                bottom_up = grid[min(gh - 1, int(yf * gh))][min(gw - 1, int(xf * gw))] if gh else 0.0
                row.append(0.5 * bottom_up + 0.5 * gaze.position_prior(xf, yf, gaze.prior_kind(form, snapshot.get("surface", {}).get("kind", "web"))))
            values.append(row)
    overlay = png.heat_overlay(png.to_rgb(image), values, alpha=0.45)
    png.write_png(args.out, overlay)
    print(f"{args.kind} heatmap -> {args.out}")
    if args.kind == "reach" and "reference_percentile" in thumb_input:
        print(f"functional thumb input: {thumb:.1f} mm, synthetic P{thumb_input['reference_percentile']} ({thumb_input['basis']})")
    return EXIT_OK


def cmd_view(args: argparse.Namespace) -> int:
    from . import png
    from .snapshot import resolve_within, sha256_file
    from .view import profile_view

    snapshot = load_json(args.snapshot)
    profiles = {p["profile_id"]: p for p in _load_profiles(args.profiles)}
    profile = profiles[args.profile]
    device = snapshot["device"]
    for field, attr in (("id", "device_id"), ("orientation", "orientation")):
        if field in device and device[field] != profile["attributes"][attr]:
            raise ValueError(f"profile view: capture {field} differs from the requested profile")
    shot = resolve_within(Path(args.snapshot).parent, snapshot["screenshot"]["path"])
    expected = snapshot["screenshot"].get("sha256")
    if expected is not None and sha256_file(shot) != expected:
        raise ValueError("profile view: screenshot SHA-256 mismatch")
    image, applied = profile_view(png.read_png(shot), profile, float(device.get("dpr") or 1.0))
    png.write_png(args.out, image)
    print(f"profile view -> {args.out} ({'; '.join(applied) or 'no transform'}) [illustrative, not a measurement]")
    return EXIT_OK


def cmd_bench(args: argparse.Namespace) -> int:
    key = load_json(args.key)
    findings_doc = load_json(args.findings)
    profiles = _load_profiles(args.profiles)
    result = bench.score(key, findings_doc["findings"], profiles, exact_viewport=True)
    if args.out:
        _write_json(Path(args.out), result)
    print(json.dumps({k: v for k, v in result.items() if not isinstance(v, list)}, ensure_ascii=False, indent=2))
    return EXIT_OK


def cmd_scan(args: argparse.Namespace) -> int:
    from . import scan

    out = Path(args.out)
    if out.exists() and any(out.iterdir()):
        print(f"--out must be a new or empty directory: {out}", file=sys.stderr)
        return EXIT_USAGE
    devices = tuple(args.device or scan.DEFAULT_DEVICES)
    for device_id in devices:
        get_device(device_id)
    result = scan.run_scan(args.url, out, devices=devices, tiles=args.tiles, node=args.node,
                           allow_origins=tuple(args.allow_origin or ()))
    print((out / "scan.md").read_text(encoding="utf-8"))
    print(f"scan: {len(result['candidates'])} candidates -> {out / 'scan.json'}")
    if not all(c.get("recorded") for c in result["coverage"]):
        return EXIT_DEGRADED
    return EXIT_FINDINGS if result["candidates"] else EXIT_OK


def cmd_catalog(args: argparse.Namespace) -> int:
    print(report.catalog_markdown())
    return EXIT_OK


def cmd_android_snapshot(args: argparse.Namespace) -> int:
    from .drivers import android

    xml = Path(args.xml).read_text(encoding="utf-8")
    snap = android.build_snapshot(xml, screenshot_path=args.png, device_id=args.device, density_dpi=args.density,
                                  run_id=args.run_id, step_index=args.step)
    _write_json(Path(args.out), snap)
    print(f"android snapshot ({len(snap['elements'])} elements) -> {args.out}")
    return EXIT_OK


def cmd_ios_import(args: argparse.Namespace) -> int:
    from .drivers import ios

    result = ios.import_ios_export(args.evidence, args.out, device_id=args.device, capture_id=args.capture_id,
                                   scenario_id=args.scenario_id, profile_id=args.profile_id, route=args.route,
                                   fixture_id=args.fixture_id, fixture_kind=args.fixture_kind)
    print(f"ios import ({result['xcuitest_result']}, {len(result['captures'])} capture(s)) -> {args.out}")
    return EXIT_OK


def cmd_attach(args: argparse.Namespace) -> int:
    from .qa_attach import attach_run

    bundle_doc = load_json(args.bundle)
    if not isinstance(bundle_doc, dict):
        raise ValueError(f"{args.bundle}: not a JSON object")
    binding: dict[str, str] = {}
    for entry in args.bind:
        scenario_id, sep, profile_id = entry.partition("=")
        if not sep or not scenario_id.strip() or not profile_id.strip():
            raise ValueError(f"--bind expects BUNDLE_SCENARIO_ID=ERGO_PROFILE_ID (got {entry!r})")
        scenario_id, profile_id = scenario_id.strip(), profile_id.strip()
        if scenario_id in binding:
            raise ValueError(f"duplicate scenario binding {scenario_id!r}; supply each --bind once")
        binding[scenario_id] = profile_id
    profiles = _load_profiles(args.profiles)
    scenarios = _load_scenarios(args.scenario or [])
    second_pass = load_json(args.second_pass) if args.second_pass else None
    runs_root = Path(args.runs)
    run_dirs = [runs_root] if (runs_root / "run.json").is_file() else sorted(p for p in runs_root.iterdir() if (p / "run.json").is_file())
    if not run_dirs:
        raise ValueError(f"no run directories under {runs_root}")
    receipts = Path(args.receipts_dir)
    out_path = Path(args.out)
    if out_path.is_symlink():
        raise ValueError("--out must be a new regular file, not a symlink")
    out_path = out_path.resolve()
    inputs = [args.bundle, args.profiles, *(args.scenario or [])]
    if args.second_pass:
        inputs.append(args.second_pass)
    if any(out_path == Path(p).resolve() for p in inputs):
        raise ValueError("--out must differ from every input file")
    source_roots = [p.resolve() for p in run_dirs]
    if any(out_path.is_relative_to(p) for p in source_roots):
        raise ValueError("--out must live outside every source run directory")
    if out_path.exists():
        raise ValueError(f"--out {out_path} already exists; choose a new file")
    if receipts.is_symlink():
        raise ValueError("--receipts-dir must not be a symlink")
    receipt_root = receipts.resolve()
    for run_dir in run_dirs:
        target_root = receipt_root / load_json(run_dir / "run.json")["run_id"]
        if any(receipt_root.is_relative_to(p) or target_root.resolve().is_relative_to(p) for p in source_roots):
            raise ValueError("--receipts-dir and receipt artifacts must live outside every source run directory")
    attached = 0
    for run_dir in run_dirs:
        run_doc = load_json(run_dir / "run.json")
        bundle_doc = attach_run(bundle_doc, run_dir, profiles, binding, receipts_root=receipts,
                                scenario=_bound_scenario(scenarios, run_doc, run_dir),
                                cross_profile=args.cross_profile, gaze_enabled=not args.no_gaze, second_pass=second_pass)
        attached += 1
    # Exclusive creation also protects against an output appearing after preflight.
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("x", encoding="utf-8") as output:
        output.write(json.dumps(bundle_doc, ensure_ascii=False, indent=2) + "\n")
    runs = bundle_doc["records"]["runs"]
    matched = [r for r in runs if isinstance(r, dict) and r.get("profile_binding_status") == "matched"
               and not r.get("cross_profile_evaluation")]
    analytical = [r for r in runs if isinstance(r, dict) and r.get("cross_profile_evaluation")]
    print(f"attached {attached} run(s): {len(matched)} matched profile/reach configuration(s), "
          f"{len(analytical)} analytical evaluation(s) -> {args.out}")
    print(f"receipts: {args.receipts_dir} (validate with --artifacts-root {args.receipts_dir})")
    if (bundle_doc.get("notes", {}).get("ergo_attach", {}).get("build_identity_status") == "unknown"):
        print("빌드 ID가 기록되지 않은 결과는 미검증 상태입니다. 같은 빌드의 재현 증거로 사용할 수 없습니다.", file=sys.stderr)
    return EXIT_OK


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ergo_qa.py", description="Ergonomic persona-swarm UX QA (evidence-first, stdlib only).")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("devices", help="list the device catalog")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_devices)

    p = sub.add_parser("profiles", help="sample ergonomic persona profiles")
    p.add_argument("--count", type=int, required=True)
    p.add_argument("--seed", type=int, default=7)
    p.add_argument("--devices", required=True, help="comma-separated device ids")
    p.add_argument("--strategy", default="stratified_coverage", choices=("stratified_coverage", "base_rate_sample"))
    p.add_argument("--orientation", choices=("portrait", "landscape"), help="default: each device's natural orientation")
    p.add_argument("--personas", help="optional JSON list of persona records (dataset, revision, record_id, age_band)")
    p.add_argument("--out", required=True)
    p.set_defaults(func=cmd_profiles)

    p = sub.add_parser("bind-seeds", help="validate authored NVIDIA seed IDs against existing profiles (provenance only)")
    p.add_argument("--profiles", required=True, help="existing ergo-profile.v1 list or profiles document")
    p.add_argument("--bindings", required=True, help="ergo-seed-bindings.v1 manifest")
    p.add_argument("--out", required=True, help="new receipt file, not an input profile set")
    p.set_defaults(func=cmd_bind_seeds)

    p = sub.add_parser("profile-binding", help="derive recording binding from a single profile JSON on stdin")
    p.set_defaults(func=cmd_profile_binding)

    p = sub.add_parser("audience-check", help="validate an ergo-audience.v1 file (Stage 0 target-user research)")
    p.add_argument("audience")
    p.add_argument("--draft", action="store_true")
    p.add_argument("--gate")
    p.add_argument("--bundle")
    p.add_argument("--run")
    p.set_defaults(func=cmd_audience_check)

    p = sub.add_parser("personas", help="compose ergonomic profiles from an ergo-audience.v1 file")
    p.add_argument("--audience", required=True)
    p.add_argument("--budget", type=int, required=True, help="number of profiles to compose")
    p.add_argument("--floors", help=f"comma-separated inclusive floors (default: {','.join(audience.FLOOR_DEFAULTS)}; empty string for none)")
    p.add_argument("--plan", help="write a Korean Markdown table explaining why each persona exists")
    p.add_argument("--run", help="research run directory; with --bundle and --gate, required together for research-origin audiences")
    p.add_argument("--bundle", help="the run's bundle.json (same refs audience-check uses)")
    p.add_argument("--gate", help="the run's committed gate.json (must be RUN/gate.json)")
    p.add_argument("--out", required=True)
    p.set_defaults(func=cmd_personas)

    p = sub.add_parser("scenario-stubs", help="write ergo-scenario.v1 skeletons for the audience's key tasks")
    p.add_argument("--audience", required=True)
    p.add_argument("--out", required=True, help="directory")
    p.set_defaults(func=cmd_scenario_stubs)

    for name, func, helptext in (("analyze", cmd_analyze, "analyze recorded runs"), ("swarm", cmd_swarm, "analyze runs and aggregate a swarm report")):
        p = sub.add_parser(name, help=helptext)
        p.add_argument("--runs", required=True, help="a run directory or a directory of run directories")
        p.add_argument("--profiles", required=True)
        p.add_argument("--scenario", action="append", help="scenario JSON file or directory (repeatable)")
        p.add_argument("--cross-profile", action="store_true", help="evaluate each run under every profile with the same device and orientation; required for runs recorded without a profile")
        p.add_argument("--analytical-rescore", action="store_true",
                       help="allow changed bound profile/model as analytical only, never as the recorded condition")
        p.add_argument("--no-gaze", action="store_true", help="skip screenshot conspicuity (faster)")
        p.add_argument("--out", required=True)
        if name == "swarm":
            p.add_argument("--bundle", action="store_true", help="also write a ux-evidence-bundle.v1")
            p.add_argument("--bundle-id")
            p.add_argument("--title", default="인간공학 페르소나 스웜 QA 보고서")
            p.add_argument("--fail-on", choices=("P0", "P1", "P2", "P3"))
            p.add_argument("--fail-on-basis", help="comma-separated bases the --fail-on gate counts (e.g. measured)")
            p.add_argument("--allow-degraded", action="store_true", help="exit 0 even when a run failed or was degraded")
            p.add_argument("--list-threshold", choices=("P0", "P1", "P2", "P3"), default="P2",
                           help="list automated warnings down to this severity; lower ones become rule x screen summaries (P3 lists all)")
            p.add_argument("--audience", help="ergo-audience.v1 file the profiles were composed from (segment names in the report)")
        p.set_defaults(func=func)

    p = sub.add_parser("attach", help="attach completed ergo runs to an existing ux-evidence-bundle.v1 (persona QA bridge)")
    p.add_argument("--bundle", required=True, help="existing QA evidence bundle (left unmodified)")
    p.add_argument("--runs", required=True, help="a run directory or a directory of run directories")
    p.add_argument("--profiles", required=True)
    p.add_argument("--scenario", action="append", help="ergo scenario JSON file or directory (repeatable)")
    p.add_argument("--bind", action="append", required=True, metavar="SCENARIO=PROFILE",
                   help="bind a bundle scenario to the ergo profile that stands for its persona (repeatable)")
    p.add_argument("--receipts-dir", required=True,
                   help="directory outside the run roots receiving capture receipt copies; pass it as --artifacts-root to validate_bundle")
    p.add_argument("--cross-profile", action="store_true",
                   help="also attach analytical evaluations for every other bound profile with the same device and orientation")
    p.add_argument("--second-pass", help="JSON array of P0/P1 reviews, each with the exact attached finding_id")
    p.add_argument("--no-gaze", action="store_true")
    p.add_argument("--out", required=True, help="output bundle path (a new file)")
    p.set_defaults(func=cmd_attach)

    p = sub.add_parser("heatmap", help="render a reach or gaze-priority heatmap over a snapshot")
    p.add_argument("--snapshot", required=True)
    p.add_argument("--profiles", required=True)
    p.add_argument("--profile", required=True, help="required for both kinds; affects reach only (gaze is not personalized)")
    p.add_argument("--kind", choices=("reach", "gaze"), default="reach")
    p.add_argument("--out", required=True)
    p.set_defaults(func=cmd_heatmap)

    p = sub.add_parser("view", help="render an illustrative profile view (CVD, glare, blur) of a snapshot for persona agents")
    p.add_argument("--snapshot", required=True)
    p.add_argument("--profiles", required=True)
    p.add_argument("--profile", required=True)
    p.add_argument("--out", required=True)
    p.set_defaults(func=cmd_view)

    p = sub.add_parser("bench", help="score findings against a blind answer key")
    p.add_argument("--key", required=True)
    p.add_argument("--findings", required=True)
    p.add_argument("--profiles", required=True)
    p.add_argument("--out")
    p.set_defaults(func=cmd_bench)

    p = sub.add_parser("catalog", help="print the check catalog")
    p.set_defaults(func=cmd_catalog)

    p = sub.add_parser("scan", help="rendered layout scan of one URL: phone and laptop, top to end, measured candidates with outlined crops")
    p.add_argument("--url", required=True, help="http(s) URL of the page as users see it")
    p.add_argument("--device", action="append", help="device id (repeatable; default galaxy-s24 and laptop-1440)")
    p.add_argument("--tiles", type=int, default=8, help="scroll screens after the top one, before jumping to the end (default 8)")
    p.add_argument("--node", default="node", help="Node.js 22 executable for the web driver")
    p.add_argument("--allow-origin", action="append", help="another origin the page loads assets from, such as a font or image CDN (repeatable)")
    p.add_argument("--out", required=True, help="new or empty directory")
    p.set_defaults(func=cmd_scan)

    p = sub.add_parser("android-snapshot", help="build a snapshot from a uiautomator dump and screenshot")
    p.add_argument("--xml", required=True)
    p.add_argument("--png", required=True)
    p.add_argument("--device", required=True)
    p.add_argument("--density", type=int, required=True)
    p.add_argument("--run-id", default="R-android")
    p.add_argument("--step", type=int, default=0)
    p.add_argument("--out", required=True)
    p.set_defaults(func=cmd_android_snapshot)

    p = sub.add_parser("ios-import", help="import an existing XCUITest evidence export as ergo runs")
    p.add_argument("--evidence", required=True, help="native evidence directory with xcresult exports and summaries")
    p.add_argument("--out", required=True, help="new output directory")
    p.add_argument("--device", required=True, help="exact device catalog id (for example iphone-15)")
    p.add_argument("--capture-id", required=True, help="exact producer capture UUID to import")
    p.add_argument("--scenario-id", required=True)
    p.add_argument("--profile-id", required=True)
    p.add_argument("--route", required=True, help="explicit ios-app:// route path")
    p.add_argument("--fixture-id", required=True, help="caller-bound fixture identity")
    p.add_argument("--fixture-kind", choices=("synthetic_app_data", "runtime_app_data"), required=True)
    p.set_defaults(func=cmd_ios_import)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except (ValueError, KeyError, OSError, SnapshotError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return EXIT_USAGE
    except Exception as error:  # noqa: BLE001 - exit 1 is reserved for "findings at or above --fail-on"
        print(f"ERROR: unexpected {type(error).__name__}: {error}", file=sys.stderr)
        return EXIT_USAGE


if __name__ == "__main__":
    raise SystemExit(main())
