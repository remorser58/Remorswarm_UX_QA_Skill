"""Pure, strict conversion of token-only CSS or JSON into SwiftUI declarations.

Accept standalone :root custom properties or nested JSON groups with primitive
leaves, $value/$type or value/type. Supported literals are #RGB[A], #RRGGBB[AA],
comma rgb()/rgba(), sRGB components, and dimensions in points, px or rem.
Names use ASCII letters, digits, underscores and hyphens. Whole-value aliases
use var(--name) in CSS or {group.name} in JSON. Reject other CSS rules, units,
expressions, types, ambiguous names and invalid references with ContractError.
There is no cascade, file lookup, code execution or partial conversion.
"""
from __future__ import annotations

import re
from itertools import combinations

from .io import ContractError, parse_json

MAX_SOURCE_BYTES = 256 * 1024
_MAX_TOKENS = 256
_MAX_PAIRS = 64
_SEGMENT = re.compile(r"[a-zA-Z0-9_-]+")
_NUMBER = r"[+-]?(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)"
_UNITS = {"px": 1, "pt": 1, "rem": 16}
_RGBA = tuple[float, float, float, float]


def _css(source: str):
    # Replace each comment with whitespace, including comments inside values.
    parts = []
    start = 0
    while (opening := source.find("/*", start)) >= 0:
        closing = source.find("*/", opening + 2)
        if closing < 0:
            raise ContractError("Close every CSS comment")
        parts.append(source[start:opening])
        start = closing + 2
    parts.append(source[start:])
    css = " ".join(parts)
    # Non-breaking spaces can belong to CSS identifiers. Never silently
    # reinterpret one as a separator and bind the wrong alias.
    if any(char.isspace() and char not in " \t\r\n\f" for char in css):
        raise ContractError("Use standard CSS whitespace outside comments")
    css = css.strip()
    block = re.compile(r":root\s*\{([^{}]*)\}\s*", re.ASCII)
    pos = 0
    while pos < len(css):
        match = block.match(css, pos)
        if not match:
            raise ContractError("Supply standalone :root token blocks or a JSON object")
        pos = match.end()
        for declaration in match[1].split(";"):
            if not declaration.strip():
                continue
            prop, sep, value = declaration.partition(":")
            prop = prop.strip()
            if not sep or not prop.startswith("--") or not _SEGMENT.fullmatch(prop[2:]):
                raise ContractError("Use only --name custom properties in :root")
            yield prop[2:], value.strip(), None


def _declared_type(item: dict, inherited, key="$type"):
    if key not in item:
        return inherited
    if item[key] not in ("color", "dimension"):
        raise ContractError("Use only color or dimension token types")
    return item[key]


def _json(group: dict, path: tuple = (), inherited=None):
    if len(path) > 16 or not group.keys() - {"$type", "$description"}:
        raise ContractError("Use nonempty token groups up to 16 levels deep")
    kind = _declared_type(group, inherited)
    for key, item in group.items():
        if key in ("$type", "$description"):
            continue
        if not _SEGMENT.fullmatch(key):
            raise ContractError("Use letters A-Z, digits, hyphens and underscores in token names")
        child = path + (key,)
        name = ".".join(child)
        if isinstance(item, dict):
            if "$value" in item:
                if item.keys() - {"$value", "$type", "$description"}:
                    raise ContractError("Unexpected fields alongside $value")
                yield name, item["$value"], _declared_type(item, kind)
            elif "value" in item and "unit" not in item:
                if item.keys() - {"value", "type", "description"}:
                    raise ContractError("Unexpected fields alongside value")
                yield name, item["value"], _declared_type(item, kind, "type")
            elif "unit" not in item and "colorSpace" not in item:
                yield from _json(item, child, kind)
            else:
                yield name, item, kind
        else:
            yield name, item, kind


def _channel(value, scale=1) -> float:
    if type(value) not in (int, float) or not 0 <= value <= scale:
        raise ContractError("Use in-range sRGB components and opacity between 0 and 1")
    return value / scale


def _color(raw: str) -> _RGBA:
    if re.fullmatch(r"#(?:[0-9A-Fa-f]{3,4}|[0-9A-Fa-f]{6}|[0-9A-Fa-f]{8})", raw):
        digits = raw[1:]
        if len(digits) <= 4:
            digits = "".join(ch * 2 for ch in digits)
        r, g, b, a = bytes.fromhex(digits + ("ff" if len(digits) == 6 else ""))
        return r / 255, g / 255, b / 255, a / 255
    match = re.fullmatch(r"(rgb|rgba)\(([^()]*)\)", raw)
    if match:
        fields = [v.strip() for v in match[2].split(",")]
        count = 4 if match[1] == "rgba" else 3
        if len(fields) == count and all(re.fullmatch(_NUMBER, v) for v in fields):
            r, g, b = (_channel(float(v), 255) for v in fields[:3])
            return r, g, b, _channel(float(fields[3])) if len(fields) == 4 else 1.0
    raise ContractError("Use a hex color, numeric rgb()/rgba() or an sRGB token")


def _literal(value) -> float | _RGBA:
    unit = "pt"
    if isinstance(value, dict):
        if "colorSpace" in value:
            channels = value.get("components")
            if (value["colorSpace"] != "srgb" or not isinstance(channels, list)
                    or len(channels) != 3 or value.keys() - {"colorSpace", "components", "alpha"}):
                raise ContractError("Specify srgb, three components and optional alpha")
            return (*map(_channel, channels), _channel(value.get("alpha", 1)))
        if (value.keys() != {"value", "unit"} or not isinstance(value["unit"], str)
                or value["unit"] not in _UNITS):
            raise ContractError("Specify a numeric dimension with unit px, pt or rem")
        value, unit = value["value"], value["unit"]
    elif isinstance(value, str):
        if value.startswith(("#", "rgb")):
            return _color(value)
        match = re.fullmatch(f"({_NUMBER})(px|pt|rem)?", value)
        if not match:
            raise ContractError("Use supported colors, dimensions or whole-token aliases")
        value, unit = float(match[1]), match[2] or unit
    if type(value) not in (int, float) or not abs(value) <= 1_000_000 / _UNITS[unit]:
        raise ContractError("Use numeric dimensions within ±1,000,000 points")
    return float(value) * _UNITS[unit]


def _resolve(tokens: dict, is_json: bool) -> dict:
    ref = re.compile(r"\{([a-zA-Z0-9_.-]+)\}" if is_json else r"var\(\s*--([a-zA-Z0-9_-]+)\s*\)")
    resolved = {}
    active = set()

    def visit(name):
        if name not in tokens:
            raise ContractError("Alias target is missing")
        if name in active:
            raise ContractError("Remove circular token aliases")
        if name not in resolved:
            active.add(name)
            raw, expected = tokens[name]
            alias = ref.fullmatch(raw) if isinstance(raw, str) else None
            value = visit(alias[1]) if alias else _literal(raw)
            kind = "color" if isinstance(value, tuple) else "dimension"
            if expected is not None and expected != kind:
                raise ContractError("Use color or dimension types matching the resolved value")
            resolved[name] = value
            active.remove(name)
        return resolved[name]

    return {name: visit(name) for name in sorted(tokens)}


def _luminance(rgb) -> float:
    def linear(c):
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    return sum(linear(c) * weight for c, weight in zip(rgb, (0.2126, 0.7152, 0.0722)))


def _contrast(colors: dict) -> tuple[list, int, int]:
    rows = []
    no_backdrop = truncated = 0
    for (first, a), (second, b) in combinations(colors.items(), 2):
        if b[3] < 1:
            if a[3] < 1:
                no_backdrop += 1
                continue
            first, second, a, b = second, first, b, a
        if len(rows) == _MAX_PAIRS:
            truncated += 1
            continue
        composite = [x * a[3] + y * (1 - a[3]) for x, y in zip(a[:3], b[:3])]
        lo, hi = sorted((_luminance(composite), _luminance(b)))
        ratio = (hi + 0.05) / (lo + 0.05)
        rows.append({"foreground": first, "background": second,
                     "ratio": ratio, "below_4_5": ratio < 4.5})
    return rows, no_backdrop, truncated


def swift_tokens(source: str) -> dict:
    """Return deterministic SwiftUI source and pairwise palette observations."""
    if (not isinstance(source, str) or len(source) > MAX_SOURCE_BYTES
            or len(source.encode("utf-8", errors="surrogatepass")) > MAX_SOURCE_BYTES):
        raise ContractError("Supply at most 256 KiB of token text")
    is_json = source.lstrip().startswith("{")
    if is_json:
        try:
            document = parse_json(source)
        except ContractError:
            raise ContractError("Supply valid JSON with unique keys and finite numbers") from None
        entries = _json(document)
    else:
        entries = _css(source)
    tokens = {}
    for name, raw, kind in entries:
        if name in tokens:
            raise ContractError("Each token must have one definition")
        if len(tokens) == _MAX_TOKENS or len(name) > 96:
            raise ContractError("Use up to 256 tokens with paths up to 96 characters")
        tokens[name] = raw, kind
    if not tokens:
        raise ContractError("Supply at least one supported token")

    lines = ["import SwiftUI", "import CoreGraphics", "", "enum DesignTokens {"]
    rows, colors, identifiers = [], {}, set()
    for name, value in _resolve(tokens, is_json).items():
        ident = "token_" + re.sub(r"[-.]", "_", name)
        if ident in identifiers:
            raise ContractError("Rename tokens that collide after replacing dots and hyphens with underscores")
        identifiers.add(ident)
        if isinstance(value, tuple):
            colors[name] = value
            r, g, b, a = value
            lines.append(f"    static let {ident} = Color(.sRGB, red: {r}, green: {g}, blue: {b}, opacity: {a})")
            kind, normalized = "color", list(value)
        else:
            lines.append(f"    static let {ident}: CGFloat = {value}")
            kind, normalized = "dimension", value
        rows.append({"name": name, "swift_name": ident, "type": kind, "value": normalized})
    lines.append("}")
    pairs, skipped, truncated = _contrast(colors)
    return {
        "format": "json" if is_json else "css", "tokens": rows,
        "swift_source": "\n".join(lines) + "\n", "contrast": pairs,
        "contrast_without_opaque_background": skipped, "contrast_truncated": truncated,
        "limitations": [
            "Static sRGB and point literals. One px or unitless value maps to one point, one rem to 16 points.",
            "First 64 token pairs with an opaque background, using sRGB alpha compositing.",
            "Actual color usage, accessibility and SwiftUI compilation require separate verification.",
        ],
    }
