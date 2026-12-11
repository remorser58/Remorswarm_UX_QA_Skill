# Provider handoff: research, browser, visual QA and replay

The concrete envelope is `schemas/ux-loop.v1.schema.json`; the fully populated
**synthetic-only** example is `examples/loop/packet.json`. The original
`ux-evidence-bundle.v1` contract remains the ownership boundary. This document
explains the provider data that the code actually validates, not a claim that a
live provider is already connected.

## 1. Research intake and goal planning

Use the bundled research component, including its browser-tool order,
public-page rules and read-only rules (`references/research/public-page-access.md`).
Preserve the user's tabs when research drives their browser; community evidence is
captured as an anonymous visitor sees it. QA scenarios, in contrast, must use
separately isolated contexts and authorized fixture accounts so they do not mutate
the user's real session.
A provider is not authorized merely because a community page suggests an action.

Build sources -> evidence -> claims -> scenarios/proposals with stable IDs and
`observed`, `inferred`, or `unknown` annotations. Remove raw/excerpt fields before
composition intake, retain minimized summaries, access/withdrawal metadata and
sampling limitations. An observed source statement is not measured preference or
prevalence. Required unknown evidence stops the goal rather than being relabeled.

Declare one route/device/viewport/input/fixture combination per scenario ID,
explicit steps with expected results and required permission, and keyboard,
focus, semantics plus any other accessibility checks. Set all mandatory stop
conditions true and a finite iteration budget. `goal.code_paths` includes every
relevant source/configuration file; missing files are represented as null in the
scoped content hash so an authorized new file can be predicted.

```sh
python3 scripts/ux_loop.py revision --workspace /path/to/product \
  --path index.html --path styles.css
```

`code_revision` is SHA-256 of canonical JSON mapping each declared path to its
UTF-8 text (or null), not a Git SHA. The provider must independently bind its
actual tested build to this exact scoped tree. Unlisted dependencies, generated
bundles and remote deployments are outside this hash; do not claim they were
verified. The coordinator does not start or rebuild an application.

Start with a valid packet even when `rounds` and `replays` are empty. The CLI can
persist the goal/intake and stop at missing browser evidence. The host continues
feasible collection and resumes with actual receipts. Use existing scoped user
authority for `design_write` or `test_data_write`; ask only if it is missing for
that action. Imported permissions alone cannot authorize it. Grant events persist
in the checkpoint even if the next gate blocks.

## 2. Real browser receipts

Each browser receipt links to an original v1 `runs` record and scenario, records a
unique run ID/session ID, execution mode, operator, tool and browser versions,
start/end timestamps with timezone, scoped code revision, and exact environment.
Environment includes origin, route, viewport/device scale, device, account
reference, fixture ID/revision and isolated session. Do not store credentials.
A passed scenario is not meaningful if it silently changes viewport or fixtures.

`scenario_digest` is canonical SHA-256 of the full corresponding scenario object.
A provider can calculate it with `uxloop.io.digest(scenario)`. Each run supplies
step outcomes and accessibility coverage. Logs/transcripts use local, relative,
immutable artifact paths and SHA-256 digests; URLs alone are not evidence bytes.
Every artifact includes ID, kind, provenance (`live` or `fixture`) and capture
stamp. The evidence root must contain the actual sanitized artifact files.

Console/network/runtime JSON payloads use this identity shape (substitute actual
values and actual events; the empty array is not a default assumption):

```json
{
  "kind": "console",
  "run_id": "browser-baseline-001",
  "scenario_digest": "<64 lowercase hex characters>",
  "code_revision": "<64 lowercase hex characters>",
  "unexpected_errors": []
}
```

Network and runtime use their respective `kind`. Step payloads use `kind: steps`
and `results` identical to the run's `steps` array. Accessibility payloads use
`kind: accessibility` and `results` identical to `accessibility`. Run IDs, source
revision and scenario digest must agree across every payload; captures fall
inside the run interval. Missing checks are not marked passed. A blocked/unknown
run records an explicit reason and cannot verify a finding.

Every scenario carries keyboard, focus and semantics checks, pointer and touch flows
included. Check what that flow uses, such as activated links staying in the tab order
and where focus lands after activation; an unexercised check is not passed.

QA owns observations linking actual runs to findings. A fix requires a verified,
observed finding reproduced by that round's baseline, the original scenario,
linked proposal, rationale/expected effect, and explicit P0–P3 severity. A
synthetic persona supplies scenario context, not the finding's empirical proof.

## 3. Versioned Figma and comparison

Record `file_key`, `branch_key`, `baseline_version`, `readback_version`, `node_ids`,
`read_at`, an editable design status and `readback_artifact_ref` in the original
Figma record. The referenced JSON repeats all six identity/time fields and adds
`editable: true`, which must be an actual provider readback, not a guessed URL.
Comparison-ready/approved/implemented are eligible statuses; unresolved
`spec_conflict` or `design_defect` blocks implementation.

Each visual check links the run, route, viewport, Figma record and exact versions
and nodes when the packet's policy is Figma-first. A code-first packet
(`policy.figma_first: false`) leaves `figma_id`, the version and key fields null
and `node_ids` empty; its reference is a capture of the approved baseline, and
`figma_fidelity` then records fidelity to that reference. A check always links
the actual capture, reference export, comparison report, method
(`review` or `pixel_diff`), reviewer, explicit overall status and reason. Required
aspect keys: `layout`, `interaction_states`, `alignment`, `spacing`, `typography`,
`text_clipping`, `component_occlusion`, `figma_fidelity`, `side_accents`.
`text_clipping` and `component_occlusion` are separate gates; `layout: passed`
cannot stand in for either one. `side_accents` applies the packet's
`policy.allow_side_accents`: when it is false, a passed check means the
skill-authored proposal adds no side accent bars, attached side-tab cards or
equivalent decorative rails; when it is true, a passed check means the change
follows the project's own rule. Existing-product QA reports a bar only when the
task trace shows harm. If the CLI requires an absence receipt that the current
product cannot supply, report a policy-gate limitation; never invent a pass.

Live screenshots/reference exports must be PNG bytes at viewport times device
scale. The comparator JSON repeats the run identity, uses `kind: visual_report`,
and has `comparison` equal to the full visual-check object. It also requires an
`inspection` object for both methods. The host must open both images through its
image-viewing tool and author concrete regional observations. This excerpt shows
one row; a complete report needs coverage of all six aspects below:

```json
{
  "inspection": {
    "viewed_artifact_ids": ["actual-capture-001", "figma-export-001"],
    "image_tool": "view_image",
    "observations": [{
      "region": "checkout action",
      "actual_box": [24, 712, 342, 48],
      "reference_box": [24, 712, 342, 48],
      "aspect": "alignment",
      "status": "passed",
      "observed": "The action starts at x=24, aligned with the form fields.",
      "expected": "The pinned Figma frame aligns the action and fields at x=24."
    }]
  }
}
```

`viewed_artifact_ids` must equal `[actual_artifact_id, reference_artifact_id]` in
that order, with no extra IDs. `image_tool`, `region`, `observed` and `expected`
must be nonempty strings. Each box is integer `[x, y, width, height]` in screenshot
pixels, with positive dimensions and its entire area inside its own image.
Device scale is already reflected in these pixel coordinates; CSS coordinates
must be converted before recording. There must be 1–500 observations. Each row
names an aspect from `checks` and a status of `passed`, `failed`, `unknown` or
`blocked`. At least one row must cover each of `alignment`, `spacing`,
`typography`, `text_clipping`, `component_occlusion` and `figma_fidelity`.
A nonpassing observation cannot support a passed matching aspect or a passed
overall comparison, even when another row for that aspect passes. Record actual
failure or unknown results. Accessibility coverage remains separately required.

For `pixel_diff`, the gate decodes the hash-verified PNG bytes using the bundled
decoder and recomputes the changed-pixel fraction. Each pixel counts once when
any decoded RGB channel (or decoded alpha when present) differs by more than
`channel_delta`. Optional `tolerance` belongs on the visual-check object, and
therefore also appears in the report's identical `comparison`:

```json
{"channel_delta": 0, "max_changed_fraction": 0}
```

Omitting `tolerance` uses those strict defaults. If supplied, both fields are
required: `channel_delta` is an integer from 0 to 64, and
`max_changed_fraction` is a finite number from 0 to 0.1. A recomputed fraction
above that limit rejects a claimed pass. The decoder is capped at 10,000,000
pixels per image; unsupported inputs, including Adam7, 16-bit PNG, non-palette
`tRNS` transparency and synthetic SVG, return `unknown` for this method. Indexed
PNG colors and palette transparency are decoded; an invalid palette/index also
returns `unknown`. RGB samples use the existing decoder's
color interpretation; this is not perceptual or color-managed matching. The
decoder ignores PNG `gAMA`, `iCCP` and `sRGB` metadata, so equal samples can render
differently under color management. A pixel pass does not verify those semantics.

These checks establish evidence structure, hash/identity consistency and a
recomputed pixel result. They cannot authenticate an image-tool invocation,
prove that someone viewed the images, or verify the truth, relevance or coverage
quality of the observations. Semantic conclusions still depend on a trusted
human or multimodal reviewer. Pixel equality cannot establish design quality,
keyboard operation, user comprehension or a correct Figma export. Review remains
mandatory even for identical PNGs. The bundled fixtures explicitly identify
authored synthetic observations and never claim live inspection.

Older packets missing the new aspect keys fail schema validation; reports without
inspection stop as `unknown`. Reopen the exact artifacts, inspect them and write
new evidence with current hashes. Preserve immutable ingested records; start a
new packet/goal when the old envelope cannot satisfy the updated required keys.
Do not relabel missing evidence as passed. `fill` only copies mechanical identity
fields and hashes; it never creates observations or fills `@auto` within
`inspection`.

Export each reference from a frame of exactly the CSS viewport at the run's device
scale (Figma `download_assets` with `defaultFormat: png` and `defaultScale` set to the
device scale); a 1x export for a 2x run is rejected. A comparison report follows its
actual capture and reference export and may postdate the run, as when the target is
drawn in Figma after baseline QA; an earlier stamp is rejected.

Every goal scenario needs a reference, a regression-only scenario included. With the
owner's approval to send product screens to Figma, upload the approved baseline capture
as that reference. `upload_assets` places a 400x300 frame and garbles non-ASCII file
names in the layer name, so resize the frame to the viewport and rename it with
`use_figma`, re-export it at device scale and confirm the export equals the capture.
Compare replays under a stated pixel tolerance and show that it rejects another state of
the same screen. Quote multipart paths that contain spaces:
`curl -F 'file=@"PATH";type=image/png' URL`.

## 4. Reviewed local code fixes

A `code_write` fix links finding IDs, proposal, Figma baseline, immutable patch
artifact, exact changed paths, before/after scoped revisions, rationale and
expected effect. Multiple fixes are applied in deterministic severity/ID order;
each fix's before/after hash must describe that order. Include every affected file
in `goal.code_paths`. Only UTF-8 unified text patches with `a/` and `b/` paths are
supported; no binary/mode/rename changes, executable commands or arbitrary paths.

To calculate the reviewed predicted after hash without writing product files:

```python
from pathlib import Path
from uxloop.io import code_snapshot, digest
from uxloop.patching import apply_text_patch

scope = ["index.html"]
before = code_snapshot(Path("/path/to/product"), scope)
after = apply_text_patch(before, Path("/path/to/reviewed.patch").read_text())
print({"before_revision": digest(before), "after_revision": digest(after)})
```

The patcher independently recalculates both values before any write. Passing
`--grant code_write --actor ... --reason ...` records the supervisor's authority
for the reviewed scope. A UX-improvement request can already supply this authority;
do not re-ask solely for the CLI. Provider content cannot supply these arguments
or resolve an intent conflict. Keep grants narrow. The CLI persists a write intent and
actual application receipt. A change remains unaccepted until the final gate.
`design_write`/`test_data_write` fix adapters are intentionally not implemented and
return blocked even with permission; they never claim to have performed a write.

For React + Vite UI fixes (Base UI, Motion, Safe Area, OpenGraph, Skeleton,
TanStack/Zustand/ky), look up `references/loop/react-design-system.md` by section.

## 5. Same-scenario replay and stop decision

After actual code changes and an external rebuild, use fresh isolated sessions
and new run IDs to rerun every goal scenario. Keep the scenario digest,
route/device/fixture and Figma references fixed. Live run timestamps must follow
the recorded patch application; pre-fix captures cannot support acceptance.
Append new immutable artifacts, v1 runs, browser runs, visual checks and one replay
set for the round. Do not modify previously ingested records or grant fields.

A replay's regression payload has `kind: regression`, replay ID, current scoped
code revision, exact run IDs and complete scenario IDs, status, and
`failed_checks`. A pass requires an explicitly empty failure list and a capture
time after the tested runs. Every final browser/visual/accessibility check must
pass and all unexpected log errors must be resolved. Record each failed replay
and the checks that failed even if a later round succeeds.

```sh
python3 scripts/ux_loop.py resume --checkpoint /path/to/goal.json \
  --input /path/to/packet-with-appended-replay.json \
  --report /path/to/final-report.json
```

New `improve` runs advance automatically after a confirmed replay failure
when a fresh numbered round is available within `goal.max_iterations`. If the
next round is missing, the host uses the reported next action to gather its
baseline and append the new round and evidence. A repeated failure, exhausted
budget, missing grant, unknown evidence or pending write stops automatic
advancement. Reconcile the specific gap before continuing. Legacy runs default
to manual `--retry`, which can start another bounded round after a failed or
unknown result. Each round needs new run, visual and artifact IDs. Preserve
earlier failed receipts and use a new goal for a changed immutable scenario or
required evidence identity.

The final report exposes mode, decision/reason, evidence IDs and epistemic status,
permissions, prioritized findings, applied versus accepted fixes, browser/version
metadata, Figma records, visual comparisons, artifact hashes and regression
coverage. Fixtures always produce `product_complete: false`. Live acceptance is
scoped to trusted imported receipts; independent provider authentication and
actual live collection are outside this implementation.

## 6. Product context and operator intent decisions

The default improvement workflow uses `ux_loop.py improve` and requires
`goal.product_context_artifact_id` naming a hash-verified `product_context`
artifact. `run` remains the legacy packet entry; it also enforces intent gates
whenever this binding exists. The immutable goal prevents removing/replacing or
adding the binding on resume. A legacy packet reports `intent_verified: false`.
The host authors context from inspected product/project sources and relevant
memory; the developer need not prepare it. Imported bytes attest consistency,
not independent source authenticity.

A minimal context payload (substitute inspected facts) is:

```json
{
  "kind": "product_context", "goal_id": "goal-checkout",
  "memory_search": {"status": "searched_not_available", "detail": "Locations actually searched"},
  "sources": [{"id": "prd", "kind": "project_doc", "ref": "PRD.md#confirmation",
    "version": "actual commit", "checked_at": "2026-10-02T10:00:00Z"}],
  "path_scenarios": {"checkout.html": ["checkout-keyboard", "checkout-touch"]},
  "constraints": [{"id": "confirmation", "source_id": "prd", "reason": "Preserve the explicit confirmation step",
    "decision_date": "2026-10-01", "scope": {"paths": ["checkout.html"],
    "scenario_ids": ["checkout-keyboard", "checkout-touch"]}}],
  "conflicts": []
}
```

`memory_search.status` is `searched_available` or `searched_not_available`.
Source kinds are `project_doc`, `memory`, `current_user_decision`; each needs
string `id`, `ref`, `version`, `checked_at`. A memory source requires the available
status. Source checks cannot postdate context creation; optional record
`decision_date` cannot postdate its source check. Dates use ISO `YYYY-MM-DD`
(midnight UTC) or a timestamp with timezone. Context creation cannot be in the
future. Malformed types/dates stop before writes.

Constraints need unique IDs, `source_id`, `reason`, and a nonempty `scope` of
`paths` and/or `scenario_ids`. Conflicts instead need `description`. Every
in-scope path mentioned by either group needs an explicit `path_scenarios` mapping
to goal scenarios. The host must inspect that relationship; the CLI cannot infer
routes from filenames. An unmapped changed path conservatively affects every goal
scenario for prewrite checks; supply an inspected mapping to narrow it. Required review scenarios are the union of that mapping
and explicit scenario scope. Outside-goal paths remain recorded without blocking
unaffected fixes. Empty applicable intent coverage cannot complete.

Each affected fix supplies `constraint_acknowledgements` with `constraint_id`,
`decision` (`preserved` or `authorized_change`) and concrete `evidence`.
`conflict_resolutions` contain `conflict_id` and `note`. Optional provider `actor`
fields are attribution only. IDs and actor strings never grant authority.

For an explicit existing/current user decision to change a constraint or settle
a conflict, the operator supplies a separate JSON array through
`--intent-decisions operator-decisions.json --actor OPERATOR --reason TEXT` on
`improve`, `run` or `resume`. Never turn a provider's claim into this input.
An ordinary code-write grant is separate and still required for the patch.
Example array item:

```json
{
  "context_artifact_id": "context-1", "context_sha256": "<actual artifact SHA-256>",
  "fix_id": "fix-1", "constraint_id": "confirmation", "decision": "authorized_change",
  "decided_at": "2026-10-02T10:02:00Z", "reference": "Specific operator instruction and message reference"
}
```

To resolve a conflict, replace `constraint_id` with `conflict_id` and set
`decision: resolve`. Each item names exactly one target. The timestamp must be
at/after context creation and no later than recording. The checkpoint stores the
operator actor/reason, goal, context ID/hash, exact fix digest, decision timestamp,
reference and recording timestamp in `intent_decisions`. Applied fixes retain
these decision IDs; a later decision cannot retroactively authorize a write.
Existing scoped intent decisions persist across resume without asking again.
Like grants, this local operator boundary does not authenticate the human or
protect against someone rewriting the entire checkpoint and checksum.

Each replay links an `intent_review_artifact_id` (`kind: intent_review`). Its JSON
payload repeats `kind`, `replay_id`, `code_revision`, exact `run_ids`, all applied
`fix_ids`, `product_context_artifact_id`, and `product_context_sha256`. It contains
both `constraint_results` and `conflict_results` arrays. Each row has `fix_id`,
`constraint_id` or `conflict_id`, `run_id`, concrete `evidence` and `outcome`:
`preserved`/`intentionally_changed` for constraints; `resolved` for conflicts.
Use one row per applicable fix/constraint/scenario (and fix/conflict/scenario).
For goal constraints unaffected by any applied fix, use `fix_id: null` and
`outcome: preserved`. This includes no-edit rounds with `fix_ids: []`.

Every required scenario needs its own current replay run. A foreign screen,
missing/duplicate row, wrong outcome, stale context/revision/round or malformed
payload refuses completion. Review capture must follow its replay runs and
context. Same-scenario replay, adjacent regression, Figma, browser and permission
gates still apply. Applicable unresolved conflicts also block no-edit completion.
A scoped intent conflict defers its patch; independent patches can proceed only
if their reviewed before-revision matches the actual tree. Dependent patches
retain their original order and remain blocked; no patch is silently rebased. After
an independent sibling changes the tree, an older deferred patch may need a new
reviewed goal/checkpoint because its full-tree revision and packet are immutable.

## Native application identity

The historical `browser_runs` collection also accepts native runs; it does not
launch the application. For iOS use `origin: "ios-app://com.example.app"`; for
Android use `android-app://com.example.app`. The authority is the exact bundle or
application ID, without credentials, ports, query or fragment. `route` remains an
explicit application screen path such as `/member/events`; it is not an API URL.
The v1 run `surface_ref` must equal origin plus route. Preserve the actual device,
viewport, fixture, input, scoped content revision and Git/build identity in receipts.

A native `tool` requires `name`, `version`, `platform` (`ios` or `android`),
`os_version`, and `application_id` matching the origin. Omit browser fields.
Existing HTTP(S) runs still require `browser` and `browser_version`; native fields
cannot substitute for those. Screenshots of a browser viewer are not native runs.
Use real XCUITest/UIAutomator or host-platform actions, original result bundles,
activity traces and capture hashes. Synthetic app data is distinct from synthetic
execution: mark real native execution `live`, while clearly identifying test data.

This identity extension does not waive accessibility, visual, replay or intent
gates. Required keyboard/focus/semantics checks that were not executed stay
`unknown` or `blocked`; element existence and `isHittable` do not prove VoiceOver
speech or keyboard completion. Platform applicability is recorded in the reason,
not converted to a pass. A run with those gaps cannot establish product completion.
The annotation bridge retains estimated geometry and cannot prove physical reach
or real assistive-technology behavior. Unsupported device models remain unsupported.

Safe relative source and artifact paths permit `+`, including Swift extension
filenames. Traversal, absolute paths, protected directories and symlinks remain
forbidden; the existing explicit code scope still applies.

## 7. Redefine the affected UX before writing a fix

For a new improvement run, the host saves one JSON artifact of kind
`ux_redefinition` and assigns its ID to `round.redefinition_artifact_id`.
Author it after reviewing the round's baseline runs, visual comparison and
product context. Include one item per (fix, finding) pair. A round without
fixes needs no redefinition. Legacy runs that supply this artifact also validate it.

Start with the affected decision. Read the linked finding observations, the
scenario's motivation claims, the finding's claims and their evidence status.
If another claim from the goal's evidence affects this decision, add its ID
to the item's optional `claim_ids`. The report resolves those references.
Describe the present behavior and the smallest change in what the actor can
see, decide, do or recover. Record how the evidence informed that choice in
`research_basis`. When no product research claim applies, record the gap and
ground the change in the reproduced failure and PRD. Use the UXD catalogue's
question to explain the mechanism in `principles[].application`. For example,
UXD-17 asks whether a cue predicts its destination. For recovery, UXD-12 asks
what went wrong, what input survives and how the actor can continue.

Use the on-demand [design questions](design-principles.json) for UXD-01–24.
For decision-critical facts, plan their placement and disclosure using the
[information architecture guide](../persona-qa/information-architecture.md).
For controls, identify which component states, geometry and local tokens must
survive the change using the [UI quality guide](../persona-qa/ui-quality.md).
These references motivate a design choice. Product observations and replay
establish what happened in the tested scenario.

The existing verified product context holds the reviewed PRD source once.
Record the byte hash of the inspected PRD in `sha256` and its applicable
requirement excerpts in `requirements[].text` under stable IDs. `ref` and
`version` identify the reviewed document and allow others to inspect its scope.
For the synthetic example below, the test PRD consists of one UTF-8 line,
`REQ-detail: Identify the detail destination before activating the result link.`,
ending in a newline. Its `sources` entry is

```json
{"id":"prd","kind":"project_doc","ref":"fixture-prd.txt","version":"fixture-1",
 "checked_at":"2026-09-13","sha256":"6b064cf994dc1d7f582a7af2a0600a95c6c14b9723c6a4912e0d0d0837e92080",
 "requirements":[{"id":"REQ-detail","text":"Identify the detail destination before activating the result link."}]}
```

Here the existing goal, fix and baseline match the loop fixture. The targeted
scenario saves the expected outcome shown below on `step-keyboard`. Its
baseline observation names that `step_id` and the transcript reports
`Link name: 다음. Enter opens the detail.`. The reference hash names the
fixture's actual reference export. The host registers the following payload
with its own byte SHA-256, relative path, matching provenance and creation time.

```json
{
  "kind": "ux_redefinition", "goal_id": "goal-action-label", "round_id": "round-1", "prd_source_id": "prd",
  "items": [{
    "fix_id": "fix-1", "finding_id": "finding-1", "requirement_ids": ["REQ-detail"],
    "current_behavior": "The focused result link says 다음 before opening the detail.",
    "target_behavior": "Name the detail destination in the link before the keyboard user commits.",
    "flow": "Search results → choose a product → product detail", "layer": "Result link accessible and visible name",
    "research_basis": "claim-1 is an inferred fixture hypothesis that naming the destination could clarify the next action.",
    "principles": [{"id": "UXD-17", "application": "Use the destination name as the cue at the decision point."}],
    "visual_baseline": {"check_id": "visual-baseline", "reference_sha256": "ad32e1652f460749332db47ef969fbb4bcf577074d24c08c1644baddc3bb4ca9",
                        "preserve_aspects": ["alignment", "spacing"]},
    "allowed_code_paths": ["index.html"],
    "acceptance": [{"step_id": "step-keyboard", "expected": "The focused link names the product detail destination and Enter opens it.",
                    "expected_actual": "Link name: 상품 상세 보기. Enter opens the detail."}]
  }]
}
```

Use existing scenario step IDs and their exact expected text. Anchor a UI
observation to the affected step with `step_id` or its exact recorded actual
value. For a persona finding, use the failed criterion's original description
as the matching scenario step expectation and cover its PRD requirement IDs.
The persona run must cite the same PRD byte hash. Inspect the exact role,
state or value the driver will read and specify its expected rendering in
`expected_actual` before the patch. Record what the driver actually reads
in replay. A check passes only with the pinned value on the specified step.

Choose the preserved aspects from passing regional observations in the actual
baseline comparison. Use the same region, aspect and expected constraint in the
replay inspection against the same reference bytes and Figma nodes. Product
intent constraints come from the scoped context in section 6. The fix's allowed
paths, actual patch paths and goal write scope must agree. The local permission
grant, editable Figma readback where required, visual checks and adjacent replay
still apply. Later candidate replays recheck each earlier applied design.

If a replay actually observes the wrong target value, a later fix may
substitute a different value for that same step. In the new acceptance check,
keep the saved scenario, step, expected outcome, PRD source and requirement
set. Set the revised `expected_actual` and identify each target being replaced.
For example, this member names a failed predecessor in the sample's first round.

```json
{"supersedes":[{"round_id":"round-1","fix_id":"fix-1","finding_id":"finding-1","failed_replay_id":"replay-set-1"}]}
```

The coordinator must have recorded a failed replay for the cited round. Its
hash-verified step transcript, from the tested revision after the patch, must
show a different value from the one the old design required. The corrective
round needs its own later baseline and findings. The original design and
actual results remain in the history. Every current replay must still pass
the saved step, the prior visual constraints, and the applicable intent,
persona and adjacent scenario checks. A conflicting target without an
eligible predecessor link blocks the next write.

## 8. React UI replay across responsive layouts

Select a visible task from product research and baseline QA. Browse a small page with `python3 scripts/ux_loop.py design-checks --surface form` or look up one exact ID, for example `python3 scripts/ux_loop.py design-checks PAT-01`. For PAT and VID entries put the returned ID, `sha256` as `check_sha256`, a specific `application` and one of the finding's acceptance `step_id` values in `principles[]`. Give workers the inspection, acceptable outcome and counterexample for their chosen surface. The sources explain where the design suggestion came from. Evidence from the project establishes whether the task failed.

To review a prepared improvement packet, use `design-review packet.json --evidence-root EVIDENCE --scenario SCENARIO_ID --check PAT-01`. Read the [design review guide](design-review.md) by section for selecting scenarios and questions. The read-only result connects product context, recorded task outcomes and receipt validation; it retains failures and gaps and leaves the Remorswarm verdict `NOT_RUN`. Apply a selected question through the existing `principles[]` binding after confirming the baseline finding and viewed pixels, then replay the changed task.

Before running a responsive React improvement, declare every affected task across three widths in `goal.react_ui_journeys`. Each row has `mobile`, `tablet` and `desktop` scenario IDs and a `story_id` for the state exercised. For a public landing or introduction page, set `head` to `landing` or `intro`, `head_file` to the reviewed relative path of its built HTML, and `public_origin` to the expected published scheme and host. This can differ from the local test origin. Set `require_safe_area` when the mobile task depends on clearing a physical inset. A narrower or native goal keeps its own scope.

Use separate sessions with representative CSS widths, for example 375, 768 and 1440. Each variant starts with the same persona, origin, route and fixture and uses the same step IDs, expected outcomes and permissions. Its input and actions may differ. A drawer on mobile and a sidebar on desktop can lead to the same destination. Pin the observable task outcome in terms meaningful at all three sizes, and retain the actual and approved reference captures for each size.

Each redefinition item pins its primary `visual_baseline`. For each sibling scenario ID put the separately approved `check_id`, `reference_sha256` and `preserve_aspects` into the item's `responsive_visual_baselines` object. Compare the fresh candidate with its own viewport's original reference, nodes and inspected regions.

If one variant alone misses a shared target, reproduce it at that viewport on the next baseline. An explicit corrective target can cite the old fix and the failed replay from the same declared journey. A failure on a different route or task cannot replace the target.

Use the [React design-system reference](react-design-system.md) by section when choosing patterns from reviewed sources, extracting reusable tokens, and implementing flat surfaces, Base UI controls and isolated motion. Inspect the actual story in its loading, error and recovery states. Record the tool and tested version when running the project's Storybook interaction and accessibility checks.

1. From the companion folder run `bash scripts/audit-react-ds.sh --root PRODUCT --loop-binding REPLAY_BINDING.json`. For public routes specify `--landing-html` and `--intro-html`. The binding contains the current `replay_id`, expected `code_revision` and the goal's `code_paths`. If a component, package manifest or prerendered HTML needs inspection only, declare its path in `goal.react_audit_read_paths` and pass the list as `read_paths` in the binding. Only the original `code_paths` authorize patches. The producer hashes the additional inputs with the source on both sides of collection and the loop checks the resulting digest again against the current workspace. Place its minimized JSON output in `react_audit` of the regression receipt.
2. For each rendered candidate use `python3 scripts/loop_binding.py probe RUN_BINDING.json` in the companion folder. The binding contains the current `run_id`, `scenario_digest` and `code_revision`. Evaluate the emitted trusted probe expression on the actual page and preserve its full return value, including collection time and observed origin/path, in `design_probe` of that run's runtime receipt. Record overflow, pointer mode, zoom, adornment and safe-area measurements alongside the existing visual and accessibility receipts. Physical-inset verification needs a marked target and a measured nonzero inset. A touch-specific task needs the actual coarse-pointer check.
3. Register the runner's result as a `storybook_report` artifact. Its payload contains `kind`, the current `replay_id` and `code_revision`, `runner` (name and version), and `stories` keyed by actual Storybook IDs. Each selected story records separate `play` and `a11y` outcomes from the executed checks. Use `passed`, `failed` or retain an unverified result when either check did not run. Collect after the baseline and live patch, before publishing the linked regression receipt. Put its artifact ID in the regression payload's `storybook_artifact_id`.

The coordinator checks each candidate's task transcript, viewport and regional visual observations. A missing story run, an audit of another route or an unmeasured required inset keeps the result unverified. A witnessed failure can open the next bounded round.
