"""Read shipped design questions and context profiles without network access."""
from __future__ import annotations

from pathlib import Path

from .io import ContractError, digest, load_json

REFERENCE_ROOT = Path(__file__).resolve().parents[1] / "references" / "loop"
CATALOGS = {"UXD": "design-principles.json", "PAT": "ui-pattern-evidence.json",
            "VID": "video-design-evidence.json", "OG": "opengestalt-design-evidence.json"}
PAGE_SIZE = 12


class DesignChecks:
    def __init__(self, root: Path = REFERENCE_ROOT):
        self.root = root
        self._documents: dict[str, dict] = {}

    def _document(self, group: str) -> dict:
        if group not in self._documents:
            self._documents[group] = load_json(self.root / CATALOGS[group])
        return self._documents[group]

    def profile(self, name: str) -> dict:
        document = self._document("OG")
        if not isinstance(name, str) or name not in document["profiles"]:
            raise ContractError("Unknown design profile; use product-ui, system-polish or editorial-showcase")
        row = document["profiles"][name]
        sources = [{"id": key, **document["sources"][key]} for key in row["sources"]]
        card = {"id": name, **row, "sources": sources, "source_commit": document["source_commit"]}
        return {**card, "sha256": digest(card)}

    def get(self, identifier: str) -> dict:
        group = identifier.partition("-")[0]
        if group not in CATALOGS:
            raise ContractError(f"Unknown design check {identifier}")
        document = self._document(group)
        rows = document["principles" if group == "UXD" else "checks"]
        if identifier not in rows:
            raise ContractError(f"Unknown design check {identifier}")
        row = rows[identifier]
        if group == "UXD":
            return {"id": identifier, **row}
        sources = [{"id": key, **document["sources"][key]} for key in row["sources"]]
        card = {"id": identifier, **row, "sources": sources}
        if group == "OG":
            card["profile_sha256"] = {name: self.profile(name)["sha256"] for name in row["profiles"]}
        return {**card, "sha256": digest(card)}

    def page(self, surface: str | None, offset: int, *, profile: str | None = None) -> dict:
        term = surface.strip().casefold() if surface is not None else None
        if term == "" or offset < 0:
            raise ContractError("Supply a nonempty surface and a nonnegative offset")
        context = self.profile(profile) if profile is not None else None
        matches = []
        for group in CATALOGS:
            if (group == "UXD" and term is not None) or (context is not None and group != "OG"):
                continue
            rows = self._document(group)["principles" if group == "UXD" else "checks"]
            for identifier, row in sorted(rows.items()):
                if context is not None and profile not in row["profiles"]:
                    continue
                surfaces = row.get("surfaces", [])
                if term is None or any(term in value.casefold() for value in surfaces):
                    matches.append({"id": identifier, "title": row["title"], "surfaces": surfaces})
        end = offset + PAGE_SIZE
        result = {"checks": matches[offset:end], "total": len(matches),
                  "next_offset": end if end < len(matches) else None}
        if context is not None:
            result["profile"] = context
        return result
