"""Deterministic, advisory measurements of decoded 8-bit sRGB RGBA images.

Sampling can miss small features. Neither the mask nor the tint models a
particular OS renderer. The caller owns file, provenance and replay checks.
"""
from __future__ import annotations

import colorsys
from itertools import combinations

from ergoqa.png import Image, MAX_PIXELS, encode, relative_luminance


# Premultiplied channels in byte units. Alpha zero discards all hidden RGB.
Pixel = tuple[float, float, float, float]
_HUES = tuple(f"{start}-{start + 60}" for start in range(0, 360, 60))
_NEAR_DISTANCE = 0.04
_TINT = (128, 192, 255)


def _check(image: Image) -> None:
    count = image.width * image.height
    if (image.channels != 4 or min(image.width, image.height) <= 0
            or count > MAX_PIXELS or len(image.data) != count * 4):
        raise ValueError("expected a bounded, decoded RGBA image")


def _pixel(image: Image, x: int, y: int) -> Pixel:
    r, g, b, a = image.pixel(x, y)
    return r * a / 255, g * a / 255, b * a / 255, a


def _grid(image: Image, width: int, height: int):
    # Vary positions inside cells to reduce aliasing on periodic detail.
    # Both rasters use the same normalized locations, even across densities.
    for y in range(height):
        for x in range(width):
            u = 97 * x + (x * 31 + y * 53 + 17) % 97
            v = 97 * y + (y * 43 + x * 23 + 37) % 97
            yield _pixel(image, u * image.width // (97 * width), v * image.height // (97 * height))


def _delta(a: Pixel, b: Pixel) -> float:
    """Mean absolute sRGB difference across black and white backdrops."""
    opacity = a[3] - b[3]
    return sum(abs(d) + abs(d - opacity) for d in (a[0] - b[0], a[1] - b[1], a[2] - b[2])) / 6


def _neighbors(index: int, width: int):
    if index % width:
        yield index - 1
    if index >= width:
        yield index - width


def _bounds(points: list[tuple[int, int]], w: int, h: int) -> list[float] | None:
    if not points:
        return None
    xs, ys = zip(*points)
    return [min(xs) / w, min(ys) / h, (max(xs) + 1) / w, (max(ys) + 1) / h]


def compare(reference: Image, capture: Image) -> dict:
    """Localize sampled differences without stretching mismatched aspect ratios."""
    _check(reference)
    _check(capture)
    result = {
        "advisory": True, "flags": [], "reference_size": list(reference[:2]),
        "capture_size": list(capture[:2]), "comparable": False,
        "alignment": "aspect_mismatch", "sample_count": 0, "changed_bounds": None,
        "changed_fraction": None, "mean_rgb_delta": None, "mean_alpha_delta": None,
        "mean_edge_delta": None, "hotspots": [],
    }
    if reference.width * capture.height != reference.height * capture.width:
        result["flags"].append("aspect_mismatch")
        return result
    w = min(192, reference.width, capture.width)
    h = min(192, reference.height, capture.height)
    before = list(_grid(reference, w, h))
    after = list(_grid(capture, w, h))
    changed = []
    tiles = {}
    rgb = alpha = edge = 0.0
    edges = 0
    for i, (a, b) in enumerate(zip(before, after)):
        delta = _delta(a, b)
        rgb += delta
        alpha += abs(a[3] - b[3])
        y, x = divmod(i, w)
        tile = tiles.setdefault((x * 4 // w, y * 4 // h), [0, 0.0])
        tile[0] += 1
        tile[1] += delta
        if delta:
            changed.append((x, y))
        for j in _neighbors(i, w):
            edge += abs(_delta(a, before[j]) - _delta(b, after[j]))
            edges += 1
    hotspots = [
        {"column": x, "row": y, "mean_rgb_delta": round(total / n, 6)}
        for (x, y), (n, total) in tiles.items() if total
    ]
    count = w * h
    result.update(
        comparable=True, sample_count=count, sample_grid=[w, h],
        alignment="same_size" if reference[:2] == capture[:2] else "density_normalized",
        changed_fraction=round(len(changed) / count, 6), changed_bounds=_bounds(changed, w, h),
        mean_rgb_delta=round(rgb / count, 6), mean_alpha_delta=round(alpha / count, 6),
        mean_edge_delta=round(edge / edges, 6) if edges else None,
        hotspot_grid=[4, 4], hotspots=sorted(hotspots, key=lambda t: -t["mean_rgb_delta"])[:4],
    )
    if changed:
        result["flags"].append("sampled_visual_drift")
    return result


def focus_change(rest: Image, focused: Image, box: list[int]) -> dict:
    """Compare the target perimeter, including up to six pixels of outer space."""
    _check(rest)
    _check(focused)
    x, y, w, h = box
    if (rest[:2] != focused[:2] or min(x, y) < 0 or min(w, h) < 1
            or x + w > rest.width or y + h > rest.height):
        raise ValueError("Use equal frame dimensions and a focus box inside the capture")
    left, right = max(0, x - 6), min(rest.width, x + w + 6)
    top, bottom = max(0, y - 6), min(rest.height, y + h + 6)
    total = changed = 0
    for row in range(top, bottom):
        spans = [(left, right)]
        if y + 3 <= row < y + h - 3 and w > 6:
            spans = [(left, x + 3), (x + w - 3, right)]
        for start, end in spans:
            for col in range(start, end):
                total += 1
                changed += _delta(_pixel(rest, col, row), _pixel(focused, col, row)) >= 12
    return {"target": box, "perimeter_pixels": total, "changed_pixels": changed,
            "flags": ["inspect_focus_change" if changed else "no_clear_perimeter_change"]}


def pending_change(rest: Image, pending: Image) -> dict:
    """Compare two stills. This cannot establish event timing or layout shift scores."""
    if rest[:2] != pending[:2]:
        raise ValueError("Use equal frame dimensions for pending and settled states")
    drift = compare(pending, rest)
    samples = list(_grid(pending, min(96, pending.width), min(96, pending.height)))
    uniform = all(_delta(samples[0], pixel) < 4 for pixel in samples)
    return {"sampled_uniform": uniform, "drift": drift,
            "flags": ["inspect_blank_pending" if uniform else "inspect_loading_transition"]}


def _thumbnail(image: Image, size: int) -> list[Pixel]:
    """Approximate box filtering with 16 premultiplied samples per output cell."""
    sums = [[0.0] * 4 for _ in range(size * size)]
    for i, pixel in enumerate(_grid(image, size * 4, size * 4)):
        y, x = divmod(i, size * 4)
        cell = sums[(y // 4) * size + x // 4]
        for channel in range(4):
            cell[channel] += pixel[channel]
    return [(r / 16, g / 16, b / 16, a / 16) for r, g, b, a in sums]


def _luma(r: float, g: float, b: float) -> float:
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _detail(image: Image, size: int) -> dict:
    # A monochrome ramp from black to a fixed blue tint. Test both backdrops
    # after applying the tint, so transparency never adds hidden detail.
    pixels = _thumbnail(image, size)
    gray = [_luma(r, g, b) for r, g, b, a in pixels]
    tint = _luma(*_TINT) / 255
    color_edges = gray_edges = tint_edges = edges = 0
    for i, pixel in enumerate(pixels):
        for j in _neighbors(i, size):
            change = gray[i] - gray[j]
            opacity = pixel[3] - pixels[j][3]
            color_edges += _delta(pixel, pixels[j]) >= 20
            gray_edges += (abs(change) + abs(change - opacity)) / 2 >= 20
            tint_edges += (abs(change * tint) + abs(change * tint - opacity)) / 2 >= 20
            edges += 1
    return {
        "size_px": size, "color_edge_fraction": round(color_edges / edges, 6),
        "grayscale_edge_fraction": round(gray_edges / edges, 6),
        "tinted_edge_fraction": round(tint_edges / edges, 6),
    }


def icon_sheet(image: Image) -> bytes:
    """Encode centered 29/40/60px rows in 80px cells, without an OS mask.

    Column pairs show original, grayscale and blue tint on white then black.
    This optional preview contains visual content from the source asset.
    """
    _check(image)
    if image.width != image.height:
        raise ValueError("icon sheet requires a square image")
    row_bytes = (b"\xff" * (80 * 3) + b"\x00" * (80 * 3)) * 3
    sheet = bytearray(row_bytes * 240)
    for row, size in enumerate((29, 40, 60)):
        inset = (80 - size) // 2
        for i, (r, g, b, a) in enumerate(_thumbnail(image, size)):
            y, x = divmod(i, size)
            gray = _luma(r, g, b)
            tinted = tuple(gray * channel / 255 for channel in _TINT)
            for pair, color in enumerate(((r, g, b), (gray,) * 3, tinted)):
                for side, backdrop in enumerate((255 - a, 0)):
                    left = (pair * 2 + side) * 80 + inset + x
                    pos = ((row * 80 + inset + y) * 480 + left) * 3
                    sheet[pos:pos + 3] = bytes(round(c + backdrop) for c in color)
    return encode(Image(480, 240, 3, bytes(sheet)))


def _corners(image: Image) -> dict:
    # Probe the portion outside each quarter-circle at 22% radius. Compare
    # with a nearby inset to avoid treating a flat background as clipped art.
    risks, transparent = [], []
    for name, right, bottom in (("top_left", False, False), ("top_right", True, False),
                                ("bottom_left", False, True), ("bottom_right", True, True)):
        def at(x: int, y: int) -> Pixel:
            u, v = x * image.width // 100, y * image.height // 100
            return _pixel(image, image.width - 1 - u if right else u,
                          image.height - 1 - v if bottom else v)

        if at(0, 0)[3] < 255:
            transparent.append(name)
        if any(_delta(at(x, y), at(x + 7, y + 7)) >= 24
               for x in range(22) for y in range(22) if (22 - x)**2 + (22 - y)**2 > 22**2):
            risks.append(name)
    return {"radius_fraction": 0.22, "detail_at_risk": risks, "transparent_tips": transparent}


def _separation(image: Image) -> dict:
    """Contrast of composited outer pixels with plain light and dark grounds."""
    coordinates = set()
    for i in range(128):
        x, y = i * image.width // 128, i * image.height // 128
        coordinates.update(((x, 0), (x, image.height - 1), (0, y), (image.width - 1, y)))
    ratios = {"light": [], "dark": []}
    for x, y in sorted(coordinates):
        r, g, b, a = _pixel(image, x, y)
        light = relative_luminance([round(c + 255 - a) for c in (r, g, b)])
        dark = relative_luminance([round(c) for c in (r, g, b)])
        ratios["light"].append(1.05 / (light + 0.05))
        ratios["dark"].append((dark + 0.05) / 0.05)
    return {name: {"mean_contrast": round(sum(values) / len(values), 3),
                   "below_1_5_fraction": round(sum(v < 1.5 for v in values) / len(values), 5)}
            for name, values in ratios.items()}


def audit_icon(image: Image) -> dict:
    """Review a flat icon asset. Only the dimensions and alpha counts are exhaustive."""
    _check(image)
    square = image.width == image.height
    alpha = image.data[3::4]
    clear, opaque = alpha.count(0), alpha.count(255)
    corners = _corners(image)
    separation = _separation(image)
    sizes = [_detail(image, n) for n in (16, 29, 32, 40, 60)] if square else []
    flags = []
    if not square or image.width != 1024:
        flags.append("review_master_dimensions")
    if opaque != len(alpha):
        flags.append("review_transparency")
    if clear == len(alpha):
        flags.append("fully_transparent")
    if corners["detail_at_risk"]:
        flags.append("review_mask_clipping")
    for name, stats in separation.items():
        if stats["below_1_5_fraction"] >= 0.5:
            flags.append(f"weak_{name}_edge_separation")
    for mode in ("color", "grayscale", "tinted"):
        if any(row[f"{mode}_edge_fraction"] < 0.005 for row in sizes):
            flags.append(f"low_{mode}_detail")
    return {
        "advisory": True, "flags": flags, "size": list(image[:2]),
        "square_1024": square and image.width == 1024, "has_transparency": opaque != len(alpha),
        "alpha": {"clear": clear, "opaque": opaque, "partial": len(alpha) - clear - opaque},
        "corners": corners, "edge_separation": separation, "small_sizes": sizes,
        "preview_method": "square only, 4x4 sampled box, 20/255 adjacent edge, #80C0FF luma tint",
    }


def _shares(weights: dict) -> dict:
    total = sum(weights.values())
    return {key: round(weight / total, 6) if total else 0.0 for key, weight in weights.items()}


def portfolio(images: list[Image]) -> dict:
    """Use input indices, alpha-weighted color coverage and 16px appearance distance."""
    if not 1 <= len(images) <= 32:
        raise ValueError("expected 1 to 32 icons")
    hues = dict.fromkeys((*_HUES, "neutral"), 0)
    brightness = dict.fromkeys(("dark", "mid", "light"), 0)
    thumbnails, icons, matches = {}, [], []
    for index, image in enumerate(images):
        _check(image)
        local_hues = dict.fromkeys(hues, 0)
        local_brightness = dict.fromkeys(brightness, 0)
        for r, g, b, a in _grid(image, 64, 64):
            if not a:
                continue
            hue, saturation, value = colorsys.rgb_to_hsv(r / a, g / a, b / a)
            label = "neutral" if saturation < 0.15 or value < 0.1 else _HUES[int(hue * 6) % 6]
            light = _luma(r, g, b) / a
            band = "dark" if light < 1 / 3 else "mid" if light < 2 / 3 else "light"
            local_hues[label] += a
            local_brightness[band] += a
            hues[label] += a
            brightness[band] += a
        visible = sum(local_hues.values())
        if visible and image.width == image.height:
            thumbnails[index] = _thumbnail(image, 16)
        icons.append({
            "index": index, "compared": False,
            "mean_opacity": round(visible / (255 * 64 * 64), 6),
            "hue_occupancy": _shares(local_hues), "brightness_occupancy": _shares(local_brightness),
        })
    for i, j in combinations(thumbnails, 2):
        icons[i]["compared"] = icons[j]["compared"] = True
        distance = sum(_delta(a, b) for a, b in zip(thumbnails[i], thumbnails[j])) / (255 * 16 * 16)
        if distance <= _NEAR_DISTANCE:
            matches.append({"indices": [i, j], "distance": round(distance, 6)})
    flags = []
    if len(thumbnails) != len(images):
        flags.append("excluded_non_square_or_no_visible_samples")
    if matches:
        flags.append("review_near_matches")
    return {
        "advisory": True, "flags": flags, "icon_count": len(images), "icons": icons,
        "near_matches": sorted(matches, key=lambda m: m["distance"]),
        "near_distance_limit": _NEAR_DISTANCE, "hue_occupancy": _shares(hues),
        "brightness_occupancy": _shares(brightness),
        "unrepresented_hue_ranges": [hue for hue in _HUES if not hues[hue]],
        "coverage_method": "64x64 opacity weighted, HSV degrees [start,end), sRGB luma thirds",
    }
