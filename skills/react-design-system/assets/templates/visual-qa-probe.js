// Browser-runnable Visual QA probe for Desktop, Tablet, and Mobile viewports.
// Execute via browser devtools/evaluate on each viewport + theme (light/dark).
(() => {
  const vw = window.innerWidth;
  const vh = window.innerHeight;
  const sw = document.documentElement.scrollWidth;
  const isCoarse = window.matchMedia("(pointer: coarse)").matches;
  const viewportMeta = document.querySelector('meta[name="viewport"]')?.getAttribute("content") ?? "";
  const deviceWidth = /(?:^|[,;])\s*width\s*=\s*device-width\s*(?:[,;]|$)/i.test(viewportMeta);
  const initialScaleOne = /(?:^|[,;])\s*initial-scale\s*=\s*1(?:\.0+)?\s*(?:[,;]|$)/i.test(viewportMeta);

  const isVisible = (el) => {
    const s = getComputedStyle(el);
    if (s.display === "none" || s.visibility === "hidden" || parseFloat(s.opacity) === 0) return false;
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  };

  const coarseTouchTargetFailures = [];
  let coarseTargetsOutsideViewport = 0;
  if (isCoarse) {
    for (const el of document.querySelectorAll('a,button,input,select,textarea,[role="button"],[role="tab"],[role="switch"],[role="checkbox"]')) {
      if (!isVisible(el)) continue;
      const r = el.getBoundingClientRect();
      if (r.bottom <= 0 || r.top >= vh || r.right <= 0 || r.left >= vw) {
        coarseTargetsOutsideViewport++;
        continue;
      }
      if (r.width >= 44 && r.height >= 44) continue;
      // Check wrapper dimensions as well as hits at the outer CSS-pixel centers.
      // Fractional edge coordinates can round into an adjacent, disjoint target.
      const after = getComputedStyle(el, "::after");
      const cx = r.left + r.width / 2;
      const cy = r.top + r.height / 2;
      const offsets = [-21.5, 0, 21.5];
      const expanded = el.classList.contains("touch-slop") && after.content !== "none" &&
        after.pointerEvents !== "none" && parseFloat(after.width) >= 44 && parseFloat(after.height) >= 44 &&
        offsets.every(dx => offsets.every(dy => el.contains(document.elementFromPoint(cx + dx, cy + dy))));
      if (!expanded) {
        coarseTouchTargetFailures.push({
          tag: el.tagName.toLowerCase(),
          text: "[redacted]",
          width: Math.round(r.width),
          height: Math.round(r.height),
        });
      }
    }
  }

  const coarseInputFontFailures = [];
  if (isCoarse) {
    for (const el of document.querySelectorAll("input,textarea,select")) {
      if (!isVisible(el)) continue;
      const fs = parseFloat(getComputedStyle(el).fontSize);
      if (fs < 16) {
        coarseInputFontFailures.push({ tag: el.tagName.toLowerCase(), fontSize: fs });
      }
    }
  }

  const nonOverlayShadowHits = [];
  for (const el of document.querySelectorAll("*")) {
    if (!isVisible(el)) continue;
    const s = getComputedStyle(el);
    if (s.boxShadow === "none") continue;
    const role = el.getAttribute("role") || "";
    const inOverlay = Boolean(el.closest('[role="dialog"],[role="menu"],[role="listbox"],[data-floating]')) || role === "dialog" || role === "menu";
    const isVeil = el.classList.contains("veil-field") || el.classList.contains("veil-overlay");
    if (!inOverlay && !isVeil) {
      nonOverlayShadowHits.push({
        tag: el.tagName.toLowerCase(),
        className: "[redacted]",
        boxShadow: s.boxShadow.slice(0, 60),
      });
    }
  }

  const missingAltImages = Array.from(document.querySelectorAll("img"))
    .filter((img) => isVisible(img) && !img.hasAttribute("alt"))
    .map(() => "img");

  const unnamedButtons = Array.from(document.querySelectorAll("button,[role='button']"))
    .filter((b) => isVisible(b) && !(b.textContent || "").trim() && !b.getAttribute("aria-label") && !b.getAttribute("aria-labelledby"))
    .map((b) => b.localName);

  const horizontalOverflow = sw > vw;
  const viewportFitCover = /(?:^|[,;])\s*viewport-fit\s*=\s*cover\s*(?:[,;]|$)/i.test(viewportMeta);
  const maximumScale = /(?:^|[,;])\s*maximum-scale\s*=\s*([^,;]+)/i.exec(viewportMeta);
  const zoomLockViolation = /(?:^|[,;])\s*user-scalable\s*=\s*(no|0)\s*(?:[,;]|$)/i.test(viewportMeta) ||
    (maximumScale !== null && Number(maximumScale[1]) <= 1);

  // DOMRects and physical safe-area env() values are measured in CSS pixels.
  const meter = document.createElement("div");
  meter.style.cssText = "all:initial!important;position:fixed!important;visibility:hidden!important;pointer-events:none!important";
  const sides = ["top", "right", "bottom", "left"];
  for (const side of sides) meter.style.setProperty("padding-" + side, "env(safe-area-inset-" + side + ", 0px)", "important");
  document.documentElement.append(meter);
  let insets;
  try {
    const style = getComputedStyle(meter);
    insets = Object.fromEntries(sides.map(side => [side, parseFloat(style.getPropertyValue("padding-" + side))]));
  } finally {
    meter.remove();
  }
  const targets = Array.from(document.querySelectorAll("[data-qa-safe-target]")).filter(isVisible);
  const safeAreaFailures = [];
  const visual = window.visualViewport;
  const left = visual?.offsetLeft ?? 0;
  const top = visual?.offsetTop ?? 0;
  const width = visual?.width ?? vw;
  const height = visual?.height ?? vh;
  for (const [index, el] of targets.entries()) {
    const r = el.getBoundingClientRect();
    if (r.left < left + insets.left - 0.5 || r.right > left + width - insets.right + 0.5 ||
        r.top < top + insets.top - 0.5 || r.bottom > top + height - insets.bottom + 0.5) {
      safeAreaFailures.push({ index, tag: el.localName });
    }
  }
  let safeAreaStatus = "not_verified";
  if (safeAreaFailures.length) safeAreaStatus = "failed";
  else if (targets.length && sides.some(side => insets[side] > 0)) safeAreaStatus = "checked";

  const ok =
    !horizontalOverflow &&
    viewportFitCover &&
    deviceWidth &&
    initialScaleOne &&
    safeAreaFailures.length === 0 &&
    !zoomLockViolation &&
    coarseTouchTargetFailures.length === 0 &&
    coarseInputFontFailures.length === 0 &&
    nonOverlayShadowHits.length === 0 &&
    missingAltImages.length === 0 &&
    unnamedButtons.length === 0;

  return {
    ok,
    evidenceScope: "rendered_viewport",
    deviceWidth,
    initialScaleOne,
    coarseTargetsOutsideViewport,
    visualViewport: { width, height, scale: visual?.scale ?? 1 },
    safeArea: { status: safeAreaStatus, insets, targetCount: targets.length, failures: safeAreaFailures.slice(0, 15) },
    viewport: { width: vw, height: vh, scrollWidth: sw, isCoarse },
    horizontalOverflow,
    viewportFitCover,
    zoomLockViolation,
    coarseTouchTargetFailures: coarseTouchTargetFailures.slice(0, 15),
    coarseInputFontFailures: coarseInputFontFailures.slice(0, 15),
    nonOverlayShadowHits: nonOverlayShadowHits.slice(0, 15),
    missingAltImages: missingAltImages.slice(0, 15),
    unnamedButtons: unnamedButtons.slice(0, 15),
  };
})();
