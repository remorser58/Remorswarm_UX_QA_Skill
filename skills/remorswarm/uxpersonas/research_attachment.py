"""Bind host QA additions to current, read-only research before loop attachment."""
from pathlib import Path
import re

from uxresearch.canonical import EngineError, canonical, quote_text
from uxresearch.commands import _persona_files
from uxresearch.engine import fresh
from uxresearch.merge import privacy_scan
from uxresearch.minimize import ALLOW, LOCATORS, RAW, minimize
from uxresearch.privacy import mask_url, profile_href
from uxresearch.storage import Store, safe_path
from .research_access import ResearchView


LOCAL_PATH = re.compile(r"file://|(?<!\w)(?:~|\.\.|/Users|/home|/private|/tmp|/var|/Volumes|/mnt|/etc)/|(?<!\w)[A-Za-z]:[\\/]", re.I)
QA_FIELDS = {
    "runs": set(ALLOW["runs"].split()) | {"product_id", "build_id", "build_sha256", "code_revision"},
    "observations": set(ALLOW["observations"].split()) | {"receipt", "step_id"},
    "findings": set(ALLOW["findings"].split()) | {"requirement_ids", "second_pass"},
    "proposals": set(ALLOW["proposals"].split()),
    "figma": set(ALLOW["figma"].split()),
}
QA_LISTS = {"artifact_refs", "artifact_sha256s", "observation_ids", "claim_ids", "requirement_ids",
            "segments_affected", "finding_ids", "node_ids"}
SCOPE_FIELDS = {"product_relation", "population", "period_start", "period_end", "version", "segment_id", "context_id"}


def refuse(reason):
    raise EngineError("persona_loop_binding", reason)


def inspect_reference(record):
    """Use inspection locks during Library revalidation, including unselected swarm tasks."""
    if record["provenance"]["mode"] == "gated_research":
        binding = record["provenance"]["research"]
        root = safe_path(binding["run"])
        if (not root.is_dir() or root.stat().st_mode & 0o077
                or any(binding[k] != str(root / (k + ".json")) for k in ("bundle", "gate"))):
            refuse("Research requires its private bound run and fixed bundle and gate paths.")


def check_quotation(text, quotations):
    if quotations:
        normalized = quote_text(text)
        if any(q in normalized for q in quotations):
            refuse("A QA record contains a retained research quotation. Supply an authored product observation.")


def _safe_addition(value, quotations):
    if isinstance(value, dict):
        for key, child in value.items():
            if key.casefold() in RAW | LOCATORS:
                refuse("QA additions cannot carry raw research or private locator fields.")
            _safe_addition(key, quotations)
            _safe_addition(child, quotations)
    elif isinstance(value, list):
        for child in value:
            _safe_addition(child, quotations)
    elif isinstance(value, str):
        if (privacy_scan(value) or profile_href(value) or LOCAL_PATH.search(value)
                or ("://" in value and mask_url(value) != value)):
            refuse("QA additions require privacy-safe text without personal locators, credentials or local paths.")
        check_quotation(value, quotations)


def _product_record(group, row):
    """The generic bundle schema permits extension fields. Only carry typed loop metadata."""
    for key, value in row.items():
        if key in {"receipt", "second_pass"}:
            # validate_bundle checks these against its closed object schemas.
            continue
        if key in QA_LISTS:
            valid = isinstance(value, list) and all(isinstance(v, str) for v in value)
        elif key == "scope":
            valid = isinstance(value, dict) and value.keys() <= SCOPE_FIELDS and all(
                v is None or isinstance(v, str) for v in value.values())
        else:
            valid = value is None or isinstance(value, str)
        if not valid:
            refuse(f"Invalid {group} field shape in an appended product QA record.")


def _augment(supplied, authority, minimized, exported, direct_ids, quotations):
    """Rebuild from the minimized graph. The host may append product QA records."""
    if (canonical({k: v for k, v in supplied.items() if k not in {"records", "product_id"}})
            != canonical({k: v for k, v in authority.items() if k != "records"})
            or supplied["records"].keys() != authority["records"].keys()):
        refuse("The supplied bundle headers or permissions differ from current committed research.")
    # Keep other exported hypotheses only if an attached UI run still refers to them.
    scenario_ids = {r["scenario_id"] for r in supplied["records"]["runs"]}
    scenario_personas = {s["persona_id"] for s in supplied["records"]["scenarios"] if s["id"] in scenario_ids}
    for group, supplied_rows in supplied["records"].items():
        original = {r["id"]: r for r in authority["records"][group]}
        retained = {r["id"] for r in minimized["records"][group]}
        authored = {r["id"]: r for r in exported["records"][group]} if exported and group in {"personas", "scenarios"} else {}
        for row in supplied_rows:
            rid = row["id"]
            expected = original.pop(rid, None)
            if expected is not None and canonical(row) != canonical(expected):
                refuse(f"A {group} record differs from the current committed research projection.")
            if rid in retained:
                continue
            if rid in authored:
                safe = {k: v for k, v in authored[rid].items() if k in ALLOW[group].split()}
                if canonical(row) not in (canonical(authored[rid]), canonical(safe)):
                    refuse("The supplied persona or scenario differs from its current research export.")
                if rid not in (scenario_personas if group == "personas" else scenario_ids):
                    continue
            elif group in direct_ids and rid in direct_ids[group] and row.keys() <= set(ALLOW[group].split()):
                # A directly authored Library profile has no research-export scenario.
                # _project checks the selected task, persona and goal against the Library.
                safe = row
            elif group in QA_FIELDS and expected is None and row.keys() <= QA_FIELDS[group]:
                safe = row
            else:
                refuse("Only bound hypotheses and supported product QA fields may be added to the research bundle.")
            _safe_addition(safe, quotations)
            if group in QA_FIELDS:
                _product_record(group, safe)
            minimized["records"][group].append(safe)
        if original:
            refuse(f"The supplied bundle omits committed {group} records.")
    minimized["bundle_id"] = supplied["bundle_id"]
    if "product_id" in supplied:
        minimized["product_id"] = supplied["product_id"]
    return minimized


def prepare(supplied, profiles, selections, locks):
    """Read only roots from validated Library records and hold their locks through publication."""
    provenances = [p["provenance"] for p in profiles if p["provenance"]["mode"] == "gated_research"]
    if not provenances:
        if "persona_export" in supplied or "research" in supplied:
            refuse("A raw research export requires a current research persona binding before loop attachment.")
        return supplied, set(), set()
    if "minimized_from" not in supplied and "persona_export" not in supplied:
        refuse("Attach research personas to their current minimized research bundle or original QA export.")
    roots = {Path(p["research"]["run"]) for p in provenances}
    direct = [(p, s) for p, s in zip(profiles, selections) if "research_export" not in p["provenance"]]
    direct_ids = {"personas": {p["persona_id"] for p, _ in direct},
                  "scenarios": {s["scenario_id"] for _, s in direct}}
    output = None
    excerpts = set()
    for root in sorted(roots):
        store = locks.enter_context(Store(root, read_only=True))
        view = ResearchView(root)
        source, gate = fresh(view, store, root / "bundle.json", root / "gate.json")
        bindings = [p for p in provenances if Path(p["research"]["run"]) == root]
        if any(p["research"]["bundle_input_sha256"] != gate["bundle_input_sha256"]
               or p["research"]["process_input_sha256"] != gate["process_input_sha256"]
               or p["research"]["valid_until"] != gate["valid_until"] for p in bindings):
            refuse("The current research gate differs from the selected Library binding.")
        minimized, result = minimize(source, gate)
        if result["exit_code"]:
            refuse("Research minimization failed. Review the source summaries and their attestations.")
        if LOCAL_PATH.search(canonical(minimized).decode()):
            refuse("A minimized research record contains a private path. Review its authored content.")
        origins = [p["research_export"] for p in bindings if "research_export" in p]
        exported = None
        if origins or "persona_export" in supplied:
            _persona_files(view, store, source, gate)
            exported = store.committed("qa-personas.json")
            fingerprint = store.state()["outputs"]["qa-personas.json"]["sha256"]
            if any(o["packet_sha256"] != fingerprint or o["qa_bundle_id"] != exported["bundle_id"] for o in origins):
                refuse("The current persona export differs from the selected Library revision.")
        authority = exported if "persona_export" in supplied else minimized
        excerpts.update(quote_text(e["excerpt"]) for e in source["records"]["evidence"] if e.get("excerpt"))
        excerpts.discard("")
        projected = _augment(supplied, authority, minimized, exported, direct_ids, excerpts)
        if output is not None and canonical(output) != canonical(projected):
            refuse("Selected research personas must share the same committed evidence for this bundle.")
        output = projected
    return output, roots, excerpts
