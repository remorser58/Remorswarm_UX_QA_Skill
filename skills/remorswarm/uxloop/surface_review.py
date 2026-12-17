"""Select review questions from surface clues without executing or quoting source."""
from __future__ import annotations

import re

from .design_checks import DesignChecks
from .io import ContractError

# Prefer platform-specific syntax. Shared component names alone are ambiguous.
_PLATFORM = {
    "web": (r"<(?:html|body|main|div|section|a|nav|dialog|header|form|input|textarea|button|table|select|style)\b"
            r"|\bfocus(?:-visible)?:outline-|\b(?:className|aria-[\w-]+)\s*=|:focus\b|@(?:media|keyframes)\b"
            r"|<motion\.\w+|\.skeleton\s*\{|\b(?:outline|animation|transition)(?:-[a-z]+)?\s*:"),
    "ios": (r"\b(?:SwiftUI|UIKit|UIViewController|UIView|UIButton|UITextField|UIAccessibility|"
            r"NavigationStack|NavigationSplitView|VStack|HStack|ZStack|withAnimation|accessibilityReduceMotion)\b"
            r"|\bvar\s+body\s*:\s*some\s+View\b"),
    "android": (r"\b(?:androidx?\.|android:\w+\s*=|Modifier\.|LazyColumn\b|setContentView\s*\()"
                r"|@Composable\b|\b(?:AnimatedVisibility|rememberInfiniteTransition|animate\w+AsState)\s*\("),
}

# Earlier entries address a state that can block progress before the rest of the screen.
_PATTERNS = {
    "dialog": (r"<(?:dialog|Modal)\b|role\s*=\s*['\"](?:alert)?dialog|\.sheet\s*\("
               r"|\b(?:AlertDialog|ModalBottomSheet|UIAlertController)\b", "PAT-05"),
    "search": (r"\b(?:type\s*=\s*['\"]search|SearchBar|SearchView|SearchField|searchable|"
               r"searchResults|filteredItems)\b", "PAT-07"),
    "form": (r"<(?:form|input|textarea|select)\b|\b(?:TextField|SecureField|UITextField|"
             r"EditText|OutlinedTextField|TextInput)\b", "PAT-06"),
    "loading": (r"\b(?:(?:is)?(?:loading|pending|fetching)|skeleton\w*|Suspense|"
                r"ProgressView|CircularProgressIndicator)\b", "UXD-02"),
    "navigation": (r"<(?:nav|Tabs?)\b|\b(?:Navigation\w+|TabView|TabRow|TabBar|"
                   r"UITabBar|NavHost|BottomNavigationView|tablist)\b", "PAT-02"),
    "gesture": (r"\b(?:swipeActions|SwipeToDismiss\w*|onSwipe\w*|DragGesture|UISwipeGestureRecognizer)\b", "PAT-10"),
    "toggle": (r"\b(?:aria-pressed|aria-checked|Toggle|UISwitch|checkbox)\b|<Switch\b|\b(?-i:Switch)\s*\(", "PAT-04"),
    "icon button": (r"\bicon-?button\b|<button\b[^<>]{0,300}>\s*<svg\b", "PAT-03"),
    "toast": (r"\b(?:Toast|Snackbar)\b", "VID-99"),
}
_MOTION = {
    "web": (r"\b(?:animation|transition)(?:-name)?\s*:\s*(?!none\b|0(?:ms|s)?\b(?!\.))[a-z0-9_.-]"
            r"|\banimate-(?:spin|ping|pulse|bounce)\b|<motion\.\w+"),
    "ios": r"\b(?:withAnimation|UIView\.animate)\b|\.animation\s*\(",
    "android": r"\b(?:animate\w+AsState|AnimatedVisibility|AnimatedContent|rememberInfiniteTransition|ObjectAnimator)\b",
}
_PREFERENCE = {
    "web": r"\b(?:prefers-reduced-motion|useReducedMotion)\b|motion-(?:safe|reduce):|reducedMotion\s*=\s*['\"]user['\"]",
    "ios": r"\b(?:accessibilityReduceMotion|isReduceMotionEnabled)\b",
    "android": r"\b(?:areAnimatorsEnabled|ANIMATOR_DURATION_SCALE|LocalMotionDurationScale|MotionDurationScale)\b",
}

_FOCUS_RESET = (r"\boutline(?:-style|-width|-color)?\s*:\s*['\"]?(?:none|0(?:px)?|transparent)\b(?!\.\d)"
                r"|\b(?:focus(?:-visible)?:)?outline-(?:none|0|hidden)\b|\bfocus(?:-visible)?:ring-0\b")
_PENDING = (r"\b(?:\w+\.)*(?:(?:is)?(?:loading|pending|fetching)\b"
            r"|status\s*={2,3}\s*['\"](?:loading|pending)['\"])")
_BLANK = (rf"(?:\bif\s*(?:\(\s*)?{_PENDING}\s*(?:\)\s*)?(?:\{{\s*)?(?:return\b|(?=EmptyView\())"
          rf"|(?<![!.\w]){_PENDING}\s*\?|<Suspense\b[^<>]{{0,300}}?\bfallback\s*=\s*\{{)"
          r"\s*(?:\(\s*)?(?:null\b|undefined\b|EmptyView\(\)|['\"]{2}|<>\s*</>)")

_INPUT = {
    "web": ("Use Tab and Shift+Tab from the first action through completion. Record visible focus, "
            "activation and return at narrow and wide widths."),
    "ios": ("Repeat the task with VoiceOver and touch. Record names, reading order, activation and "
            "the return point after dismissal."),
    "android": ("Repeat with TalkBack and touch. Record reading order, activation and the effect "
                "of system Back on the task and entered values."),
    "unknown": ("Confirm the platform and supported inputs. Repeat one scoped task with an "
                "alternate input and compare the outcome."),
}
_TEXT = {
    "web": ("Zoom the page and narrow the viewport. Check wrapping, scrolling and reachability of "
            "the final action."),
    "ios": ("Increase Dynamic Type. Check wrapping and action reachability near safe areas with "
            "the keyboard open."),
    "android": ("Increase font and display size. Check wrapping, window insets and action "
                "reachability with the keyboard open."),
}
# Keep ErgoQA's platform guidance in the units of the actual hit region.
_TARGET = {
    "web": "Check 24 × 24 CSS px and applicable spacing or other exceptions under WCAG 2.2 SC 2.5.8.",
    "ios": "Compare the tappable area with the iOS 44 × 44 pt recommendation.",
    "android": "Compare the tappable area with the Android 48 × 48 dp recommendation.",
}


def _platform(requested: str, code: str) -> tuple[str, str]:
    if requested != "auto":
        if requested not in _PLATFORM:
            raise ContractError("Select auto, web, ios or android for surface review")
        return requested, "explicit"
    matches = [name for name, pattern in _PLATFORM.items() if re.search(pattern, code)]
    if len(matches) == 1:
        return matches[0], "inferred"
    return "unknown", "ambiguous" if matches else "unknown"


def _skeleton(code: str) -> re.Match | None:
    # Inspect only one tag or simple CSS rule at a time. An unrelated
    # element's dimensions cannot establish a placeholder's size.
    for tag in re.finditer(r"<[\w.-]+\b[^<>]{0,600}>|\.skeleton\s*\{[^{}]{0,600}\}", code, re.I):
        if not re.search(r"^<\w*Skeleton\w*\b|^\.skeleton\b|"
                         r"\bclass(?:Name)?\s*=\s*['\"][^'\"]*\bskeleton\b", tag[0], re.I):
            continue
        if not re.search(r"(?<![-\w])(?:(?:min-?)?(?:height|block-?size)|aspect-?ratio)\s*[:=]"
                         r"(?!\s*(?:['\"{]\s*)?(?:auto\b|0(?:px|rem|em)?\b(?!\.)))"
                         r"|(?<![-\w])(?:min-)?(?:h|size|aspect)-(?:[1-9]|\[|full|square|video)", tag[0], re.I):
            return tag
    return None


def _signals(code: str, platform: str, motion: re.Match | None) -> list[dict]:
    signals = []

    def note(match, name, check, observation, verify):
        if match:
            signals.append({"id": name, "line": code.count("\n", 0, match.start()) + 1,
                            "check_id": check, "observation": observation, "verify": verify})

    if platform == "web":
        note(re.search(_FOCUS_RESET, code, re.I), "focus_reset", "PAT-04",
             "An outline or focus ring reset appears in the source.",
             "Check for a replacement in computed styles. Tab forward and back and compare "
             "focused, selected and disabled states.")
    if platform in ("web", "unknown"):
        note(_skeleton(code), "skeleton_geometry", "UXD-02",
             "A skeleton tag or rule has no recognized local height or aspect ratio reserving space.",
             "Inspect parent and component sizing. Compare neighboring control positions before "
             "and after content replaces the skeleton.")
    note(re.search(_BLANK, code, re.I), "blank_pending", "UXD-02",
         "A pending branch or fallback contains an empty render expression.",
         "Delay a test response. Check surrounding progress feedback, retained input, repeat "
         "activation and recovery on error.")
    if motion and not re.search(_PREFERENCE[platform], code, re.I):
        note(motion, "reduced_motion", "VID-62",
             "Motion syntax appears without a recognized motion preference hook in this source.",
             "Check shared and platform defaults. Replay the same transition with reduced motion "
             "off and on and compare movement and state cues.")
    return sorted(signals, key=lambda row: row["line"])


def surface_review(platform: str, source: str | None = None) -> dict:
    """Return an advisory inspection order. Source matches never count as task evidence."""
    # Exclude common comments while preserving source line numbers.
    code = re.sub(r"/\*.*?(?:\*/|\Z)|<!--.*?(?:-->|\Z)|(?<!:)//[^\n]*",
                  lambda m: " " + "\n" * m[0].count("\n"), source or "", flags=re.S)
    platform, basis = _platform(platform, code)
    patterns = [name for name, (pattern, _) in _PATTERNS.items() if re.search(pattern, code, re.I)]
    motion = re.search(_MOTION[platform], code, re.I) if platform in _MOTION else None
    if motion:
        patterns.append("motion")
    signals = _signals(code, platform, motion)
    catalog = DesignChecks()
    priorities = {}

    def add(identifier, reason, review=None):
        if identifier in priorities:
            return
        card = catalog.get(identifier)
        priorities[identifier] = {
            "id": identifier, "title": card["title"], "reason": reason,
            "review": review or card.get("inspect") or card["question"],
        }

    reviews = {
        "UXD-02": ("Compare the pending, loaded and error views. Track layout shifts, status cues, "
                   "duplicate submissions and retry with preserved input."),
        "VID-62": ("Repeat the transition with reduced motion enabled. Compare duration, movement "
                   "and the final state with the intended behavior."),
    }
    if platform in _TARGET:
        reviews["PAT-03"] = (_TARGET[platform] + " Measure the active bounds, then try a harmless "
                             "action at the edge nearest its neighbor and record which action responds.")
    if platform in ("ios", "android"):
        reviews["PAT-04"] = ("Focus the control with assistive input. Activate it and move on. "
                             "Check that its selected state persists and is announced on return.")
        reviews["PAT-05"] = ("Open the modal from a known item. Check assistive focus containment, "
                             "dismiss and confirm focus returns to that item.")
    for signal in signals:
        key = signal["check_id"]
        add(key, f"Source line {signal['line']} warrants inspection.", reviews.get(key, signal["verify"]))
    for name in patterns:
        key = "VID-62" if name == "motion" else _PATTERNS[name][1]
        add(key, f"Possible {name} pattern in source.", reviews.get(key))
    if platform in ("ios", "android") and "form" in patterns:
        add("PAT-14", "Input near the on-screen keyboard")
    add("UXD-10", "Input and focus", _INPUT[platform])
    add("PAT-11", "Text growth and available space", _TEXT.get(platform))
    add("UXD-11", "Task hierarchy",
        "Compare the current screen with the approved reference at the same state and size. Check "
        "the primary decision, alignment, spacing and text against local rules.")

    limitations = ["Review prompts only. Verify applicable states on the current build before judging task impact."]
    if source is None:
        limitations.append("No source supplied. Source checks were not run.")
    else:
        limitations.append("Text matching reports the first candidate per signal. Strings, framework "
                           "defaults and other files can affect matches. Runtime behavior remains unknown.")
    if platform == "unknown":
        limitations.append("Platform unresolved. Platform-specific source checks were skipped.")
    return {"platform": platform, "platform_basis": basis, "patterns": patterns,
            "priorities": list(priorities.values()), "signals": signals,
            "limitations": limitations, "runtime_status": "NOT_RUN"}
