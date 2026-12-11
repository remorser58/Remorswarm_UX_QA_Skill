"""Read native task records and their receipts without operating the product."""
from __future__ import annotations

from pathlib import Path

from .contracts import require_packet
from .design_checks import DesignChecks
from .evidence import Evidence
from .io import ContractError, GateStop, parse_json, sha
from .product_context import load_context

MAX_PACKET_BYTES = 8 * 1024 * 1024
NEGATIVE = {"failed", "blocked", "unknown"}


def _printable(value) -> None:
    """Reject text that cannot be safely reported as UTF-8, including object keys."""
    pending = [value]
    while pending:
        item = pending.pop()
        if isinstance(item, str):
            try:
                item.encode("utf-8")
            except UnicodeError as exc:
                raise ContractError("Design review input contains invalid Unicode text") from exc
            if any(ord(char) < 32 and char not in "\n\r\t" for char in item):
                raise ContractError("Design review input contains unsupported control characters")
        elif isinstance(item, dict):
            pending.extend(item)
            pending.extend(item.values())
        elif isinstance(item, list):
            pending.extend(item)


def _packet(path: Path) -> tuple[dict, str]:
    if not path.is_file() or path.stat().st_size > MAX_PACKET_BYTES:
        raise ContractError("Design review requires a regular packet file of at most 8 MiB")
    raw = path.read_bytes()
    if len(raw) > MAX_PACKET_BYTES:
        raise ContractError("Design review packet exceeds 8 MiB")
    try:
        packet = parse_json(raw)
    except ContractError as exc:
        raise ContractError("Design review packet must contain valid strict JSON") from exc
    _printable(packet)
    require_packet(packet)
    return packet, sha(raw)


class _ReviewEvidence(Evidence):
    """Keep hashes of bytes actually read; a receipt hash alone proves no outcome."""

    def __init__(self, packet: dict, root: Path):
        super().__init__(packet, root)
        self.read_artifacts: dict[str, dict] = {}

    def artifact(self, artifact_id: str | None) -> bytes:
        raw = super().artifact(artifact_id)
        record = self.artifacts[artifact_id]
        self.read_artifacts[artifact_id] = {"id": artifact_id, "kind": record["kind"], "sha256": sha(raw)}
        return raw

    def payload(self, artifact_id: str | None) -> dict:
        payload = super().payload(artifact_id)
        _printable(payload)
        return payload


def _reason(exc: Exception) -> str:
    # Parser errors may contain text from a malformed external receipt.
    return str(exc).encode("utf-8", errors="backslashreplace").decode("utf-8")[:4096]


def _run_view(evidence: _ReviewEvidence, run: dict) -> tuple[dict, list[dict]]:
    concerns, gaps = [], []

    def concern(source: str, identifier: str, status, detail) -> None:
        if isinstance(status, str) and status in NEGATIVE:
            concerns.append({"source": source, "id": identifier, "reported_status": status,
                             "detail": detail if isinstance(detail, str) else "See the recorded receipt."})

    def gap(exc: Exception, artifact_id: str | None = None) -> None:
        status = "NOT_RUN" if isinstance(exc, GateStop) and exc.status == "blocked" else "FAIL"
        gaps.append({"run_id": run["id"], "artifact_id": artifact_id,
                     "status": status, "reason": _reason(exc)})

    concern("run", run["id"], run["outcome"], run["reason"])
    for step in run["steps"]:
        concern("step", step["step_id"], step["outcome"], step["actual"])
    for check in run["accessibility"]:
        concern("accessibility", check["name"], check["status"], check["detail"])
    visuals = [row for row in evidence.packet["visual_checks"] if row["run_id"] == run["id"]]
    artifact_ids = {value for value in run["evidence"].values() if value is not None}
    artifact_ids.update(value for step in run["steps"] for value in step["artifact_ids"])
    artifact_ids.update(check["artifact_id"] for check in run["accessibility"] if check["artifact_id"] is not None)
    for check in visuals:
        concern("visual", check["id"], check["status"], check["reason"])
        for aspect, status in check["checks"].items():
            concern("visual_aspect", check["id"] + "/" + aspect, status, check["reason"])
        artifact_ids.update(check[key] for key in ("actual_artifact_id", "reference_artifact_id", "comparison_artifact_id")
                            if check[key] is not None)
        if check["figma_id"] is not None:
            artifact_ids.add(evidence.records["figma"][check["figma_id"]]["readback_artifact_ref"])

    # Inspect each supplied receipt independently so one missing file cannot hide
    # a different recorded failure. The existing gate then checks cross-links.
    payloads = {}
    for identifier in sorted(artifact_ids):
        try:
            if evidence.artifacts[identifier]["kind"] == "screenshot":
                evidence.artifact(identifier)
            else:
                payloads[identifier] = evidence.payload(identifier)
        except (GateStop, ContractError, OSError, UnicodeError, RecursionError) as exc:
            gap(exc, identifier)
    for kind, identifier in run["evidence"].items():
        errors = payloads.get(identifier, {}).get("unexpected_errors", [])
        if isinstance(errors, list):
            for number, error in enumerate(errors):
                concern(kind, str(identifier) + "/" + str(number), "failed", error)
    for identifier, payload in payloads.items():
        kind = evidence.artifacts[identifier]["kind"]
        results = payload.get("results", [])
        if kind in {"steps", "accessibility"} and isinstance(results, list):
            for number, row in enumerate(results):
                if isinstance(row, dict):
                    status = row.get("outcome" if kind == "steps" else "status")
                    detail = row.get("actual" if kind == "steps" else "detail")
                    concern(kind + "_receipt", identifier + "/" + str(number), status, detail)
    for check in visuals:
        inspection = payloads.get(check["comparison_artifact_id"], {}).get("inspection", {})
        observations = inspection.get("observations", []) if isinstance(inspection, dict) else []
        if isinstance(observations, list):
            for number, row in enumerate(observations):
                if isinstance(row, dict):
                    concern("visual_observation", check["id"] + "/" + str(number),
                            row.get("status"), row.get("observed"))
    try:
        if run["outcome"] in {"blocked", "unknown"}:
            raise GateStop("blocked", "No completed browser run: " + run["id"])
        evidence.browser_receipts(run["id"], run["code_revision"], must_pass=False)
    except (GateStop, ContractError, OSError, UnicodeError, RecursionError) as exc:
        gap(exc)
    status = "FAIL" if any(item["status"] == "FAIL" for item in gaps) else "NOT_RUN" if gaps else "PASS"
    if run["outcome"] in {"blocked", "unknown"}:
        status = "NOT_RUN" if status != "FAIL" else status
    return {"run_id": run["id"], "scenario_id": run["scenario_id"], "phase": run["phase"],
            "code_revision": run["code_revision"], "environment": run["environment"],
            "reported_outcome": run["outcome"], "concerns": concerns,
            "receipt_validation": {"status": status,
                                   "reason": "Receipt bytes and internal consistency only; no product execution."}}, gaps


def design_review(packet_path: Path, *, evidence_root: Path, scenario: str | None = None,
                  checks: list[str] | tuple[str, ...] = ()) -> dict:
    """Project a validated native packet; never create grants, fixes or run receipts."""
    packet, packet_sha256 = _packet(packet_path)
    selected = packet["goal"]["scenario_ids"] if scenario is None else [scenario]
    if scenario is not None and scenario not in packet["goal"]["scenario_ids"]:
        raise ContractError("Design review scenario is outside the goal")
    if len(checks) != len(set(checks)):
        raise ContractError("Design review check IDs must be unique")
    catalog = DesignChecks()
    cards = [catalog.get(identifier) for identifier in checks]
    evidence = _ReviewEvidence(packet, evidence_root)
    context = load_context(evidence)
    context_id = packet["goal"]["product_context_artifact_id"]
    runs, missing = [], []
    for run in packet["browser_runs"]:
        if run["scenario_id"] in selected:
            reviewed, gaps = _run_view(evidence, run)
            runs.append(reviewed)
            missing.extend(gaps)
    for identifier in selected:
        if not any(run["scenario_id"] == identifier for run in runs):
            missing.append({"scenario_id": identifier, "status": "NOT_RUN", "reason": "No recorded browser run."})
    return {
        "schema": "remorswarm-design-review.v2", "status": "advisory",
        "inputs": {"packet_sha256": packet_sha256,
                   "artifacts": [evidence.read_artifacts[key] for key in sorted(evidence.read_artifacts)]},
        "goal_id": packet["goal"]["id"], "scenario_ids": selected,
        "unreviewed_scenario_ids": [value for value in packet["goal"]["scenario_ids"] if value not in selected],
        "scenarios": [row for row in packet["scenarios"] if row["id"] in selected],
        "product_context": {"artifact_id": context_id, "sha256": evidence.read_artifacts[context_id]["sha256"],
                            "sources": context["sources"], "constraints": context["constraints"], "conflicts": context["conflicts"]},
        "reported_findings": [row for row in packet["bundle"]["records"]["findings"] if row["scenario_id"] in selected],
        "checks": cards, "runs": runs, "missing_evidence": missing,
        "source_authenticity": "unverified", "current_product_verification": "NOT_RUN",
        "replay_validation": "NOT_RUN", "remorswarm_verdict": "NOT_RUN", "product_complete": False,
        "next_steps": [
            "Inspect the recorded task and current product against its preserved requirements and design source.",
            "Bind useful native checks to explicit acceptance steps in the existing UX redefinition.",
            "Use the existing improve flow for scoped changes, same-task and adjacent replay, and intent review.",
        ],
    }
