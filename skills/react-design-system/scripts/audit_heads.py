"""Inspect saved landing/intro HTML without executing scripts or fetching assets."""
from __future__ import annotations

import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit


class DocumentHead(HTMLParser):
    def __init__(self):
        super().__init__()
        self.in_head = True  # HTML permits omission of the opening head tag.
        self.text_element = None
        self.inert_depth = 0
        self.metadata = {}
        self.canonical = ""

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in {"template", "noscript"}:
            self.inert_depth += 1
        if self.inert_depth:
            return
        if tag in {"title", "style", "script"} and self.text_element is None:
            self.text_element = tag
        if self.text_element:
            return
        if tag not in {"html", "head", "base", "link", "meta", "basefont", "bgsound", "noframes"}:
            self.in_head = False
        if not self.in_head:
            return
        if tag == "meta":
            key = (attrs.get("property") or attrs.get("name") or "").lower()
            self.metadata.setdefault(key, (attrs.get("content") or "").strip())
        elif tag == "link" and "canonical" in (attrs.get("rel") or "").lower().split():
            self.canonical = (attrs.get("href") or "").strip()

    def handle_endtag(self, tag):
        if self.text_element:
            if tag == self.text_element:
                self.text_element = None
            return
        if tag in {"template", "noscript"} and self.inert_depth:
            self.inert_depth -= 1
        elif tag in {"head", "body", "html"} and not self.inert_depth:
            self.in_head = False

    def handle_data(self, data):
        if data.strip() and not self.text_element and not self.inert_depth:
            self.in_head = False


def web_location(value):
    """Return a credential-free HTTP(S) origin and pathname, dropping query and fragment."""
    if not value or re.search(r"[\s\\\x00-\x1f\x7f]", value):
        return None
    try:
        parts = urlsplit(value)
        if parts.scheme not in {"http", "https"} or not parts.hostname or parts.username is not None:
            return None
        host = parts.hostname.encode("idna").decode("ascii")
        if ":" in host:
            host = f"[{host}]"
        elif not re.fullmatch(r"[a-zA-Z0-9_.-]+", host):
            return None
        port = parts.port
        if port is not None and port != {"https": 443, "http": 80}[parts.scheme]:
            host = f"{host}:{port}"
        return f"{parts.scheme}://{host}", parts.path or "/"
    except (ValueError, UnicodeError):
        return None


def inspect(root, relative):
    if Path(relative).is_absolute():
        raise ValueError("expected a root-relative HTML path")
    path = (root / relative).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError("expected a regular HTML file inside the audit root")
    parser = DocumentHead()
    parser.feed(path.read_text(encoding="utf-8-sig"))
    parser.close()
    meta = parser.metadata
    canonical = web_location(parser.canonical)
    directives = {}
    for part in re.split(r"[,;]", meta.get("viewport", "").lower()):
        key, _, value = part.partition("=")
        directives[key.strip()] = value.strip()
    try:
        maximum = float(directives.get("maximum-scale", "inf"))
    except ValueError:
        maximum = float("inf")
    fields = {
        "htmlPresent": True,
        "viewportFitCover": directives.get("viewport-fit") == "cover",
        "deviceWidth": directives.get("width") == "device-width",
        "initialScaleOne": bool(re.fullmatch(r"1(?:[.]0+)?", directives.get("initial-scale", ""))),
        "noZoomLock": directives.get("user-scalable") not in {"no", "0"} and maximum > 1,
        "ogTitle": bool(meta.get("og:title")), "ogDescription": bool(meta.get("og:description")),
        "ogImage": web_location(meta.get("og:image", "")) is not None,
        "canonicalMatchesOgUrl": canonical is not None and parser.canonical == meta.get("og:url"),
        "twitterCard": bool(meta.get("twitter:card")), "themeColor": bool(meta.get("theme-color")),
    }
    if canonical:
        fields["canonicalOrigin"], fields["canonicalPath"] = canonical
    return {"file": path.relative_to(root).as_posix(), **fields}, meta.get("og:title")


def main(root, landing, intro):
    routes = {}
    violations = []
    landing_title = None
    for role, relative in (("landing", landing), ("intro", intro)):
        if not relative:
            routes[role] = {"status": "not_verified"}
            if role == "landing":
                violations.append(("HEAD_MISSING", "index.html", "Missing landing HTML"))
            continue
        head, title = inspect(root, relative)
        if role == "landing":
            landing_title = title
        errors = {
            "HEAD_VIEWPORT_FIT_MISSING": not head["viewportFitCover"],
            "HEAD_DEVICE_WIDTH_MISSING": not head["deviceWidth"],
            "HEAD_INITIAL_SCALE": not head["initialScaleOne"],
            "HEAD_ZOOM_LOCK": not head["noZoomLock"],
            "HEAD_OG_MISSING": not all(head[key] for key in ("ogTitle", "ogDescription", "ogImage")),
            "HEAD_CANONICAL_MISMATCH": not head["canonicalMatchesOgUrl"],
            "HEAD_TWITTER_MISSING": not head["twitterCard"],
            "HEAD_THEME_COLOR_MISSING": not head["themeColor"],
            "HEAD_INTRO_DUPLICATES_LANDING": role == "intro" and (
                head.get("canonicalPath") == routes["landing"].get("canonicalPath") or title == landing_title
            ),
        }
        for code, failed in errors.items():
            if failed:
                violations.append((code, relative, f"{role} HTML failed {code.lower()}"))
        routes[role] = {**head, "status": "failed" if any(errors.values()) else "checked"}
    return {"routes": routes, "violations": [dict(code=c, file=f, message=m, severity="error", line=0) for c, f, m in violations]}


if __name__ == "__main__":
    try:
        print(json.dumps(main(Path(sys.argv[1]).resolve(), *sys.argv[2:])))
    except (ValueError, OSError, RuntimeError) as exc:
        print(f"Cannot audit route HTML: {exc}", file=sys.stderr)
        sys.exit(2)
