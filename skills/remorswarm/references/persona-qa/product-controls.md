# Product choices and selective rollback

These controls extend the existing persona Library, scale queue and UX loop.
They start no model, browser, process, worker, timer or external service.
Use the target project's current PRD and preserve its UI identity before selecting tasks.

## 1. Prepare the explicit choice

Use `uxpersonas.product_controls.propose(spec)` or:

```sh
python3 scripts/ux_personas.py configure --input reviewed-controls.json
python3 scripts/ux_personas.py select --input reviewed-controls.json --choice explicit-answer.json
```

The existing host may call `request_selection(spec, ask)`. Its `ask(proposal)`
callback must render the host's existing selection interface and return an explicit
answer, or `None` for cancellation. This library does not render a dialog.
A returned proposal has `ui_rendered: false`, makes no cost grant, and starts nothing.
The host must independently verify rendered labels, focus/keyboard behavior and cancellation.

### Suggest a roster within the reviewed budget

Add the existing private Library and any exact research folders the host has
reviewed to the usual configure command. The same optional inputs are available
to `propose` and `request_selection` as `library_path` and `reviewed_research_runs`.

~~~sh
python3 scripts/ux_personas.py configure --input reviewed-controls.json \
  --library LIBRARY --reviewed-research-run CURRENT_RESEARCH
~~~

The returned `recommendation` names exact revisions, their behavioral context,
research claim IDs or exploratory PRD basis, and which requirements each adds.
It favors additional PRD coverage, then current research support, then stable ID.
Two personas with the same normalized behavior and context can both earn a slot
when each covers a different requirement. The later row names the earlier one
in `shares_behavior_with`, and both count as one distinct behavioral profile.
Duplicates adding no requirement are omitted. The host reviews paraphrases and
other semantic overlaps. Check uncovered IDs and omission reasons. A research persona
whose folder has not been reviewed is omitted.

For a route recommendation, the host can add a `pricing` object to a reviewed
model row. Supply the exact `input_token_cap` and `output_token_cap`,
`input_price_per_million` and `output_price_per_million` in micro-USD,
`source`, `checked_at` and `no_unpriced_features: true`. A free route needs both
prices set to zero, `free_tier: true`, `billing_source: "free"` and the exact
`requested_model`. The existing live preparation checks still apply.
Among permitted `none` and `low` reasoning routes with reviewed prices, the
recommendation minimizes the full per-call reservation. Ties prefer `none` and
then route key. The calculation reserves all allowed turns and one review per
persona for one build. When prices are unknown the roster remains provisional,
its cost is null and it has no suggested assignments. Price, model and requested
reasoning must match the selected adapter at binding. Continue with the host's
explicit selection, current price preview and separate cost consent.

The strict `ux-product-controls.v1` input contains:

| Field | Required content |
| --- | --- |
| product_id | Existing product identifier |
| context | Current PRD path/hash and exact requirement excerpts, using the Library contract |
| personas | Distinct saved persona IDs and current revisions, 1..1000 |
| models | Existing host route key, display label, exact model identity and reasoning effort |
| tasks | IDs, requirement IDs, goals, actions, success and conditional recovery criteria |
| style | Platform, hashed reviewed UI baseline, preserved invariants, per-component paths/properties/requirements |
| limits | Maximum unique personas, parallelism, turns, calls, budget in micro-USD, iterations and model allowlist |
| excluded_requirements | Optional explicit requirement/reason records; exclusions never imply whole-product completion |

Web component paths must end in `.module.css` or `.module.scss`. This is a declared
change boundary, not proof of computed CSS isolation. Use the target's existing compiler
to inspect `:global`, `composes`, shared tokens and transitive imports. The existing
Figma, readback, accessibility, browser and preserved-intent gates remain necessary.

The explicit answer contains the current `proposal_sha256`, `confirmed: true`,
ordered unique `persona_ids`, one `assignments` entry per selected ID, `parallel`,
`turns`, `max_model_calls`, `budget_microusd` and `max_iterations`.
The number of selected IDs is the count; multiple tasks or duplicated profiles do not
increase population coverage. No response, a stale digest or an unavailable route stops preparation.
The iteration value records the user's ceiling; the existing UX-loop packet must also
set `goal.max_iterations` within that ceiling. It is not a new auto-running optimizer.

## 2. Bind to actual execution

Pass the returned selection as `selection=` to the existing
`scale_entry.prepare_scale_goal(...)`, with the same selected IDs, assignments and
ScaleLimits. New live plans require this selection. Existing historical queue files
are not rewritten or replayed to add it.

Preparation checks current saved persona versions, PRD bytes, UI baseline, route identity
and limits, and preserves native requirement-specific checklists. The immutable queue plan
stores `product_selection`. ScaleExecution checks that binding on open and rechecks mutable
PRD/UI/model information before dispatch. It retains existing approval, price/destination,
budget, fencing, unknown-send and evidence checks.

A reasoning effort other than `none` requires the existing host provider to attest the
same `reasoning_effort` in addition to its exact model identity and adapter hash.
A label alone cannot turn another provider into Astra ultra. This extension does not add
an Astra adapter or bypass billing review. If the session permits only Dots Astra ultra,
offer only that verified host route and stop if it is unavailable. Never substitute Codex,
a new worker, another provider, or an inferred zero-cost route.

## 3. Attributed Korean synthetic seed input

```sh
python3 scripts/ux_personas.py seed-catalog
python3 scripts/ux_personas.py seed-input --input reviewed-seed-tasks.json
```

The catalog contains 32 minimized rows actually read from NVIDIA's documented dataset-viewer
API. Dataset revision, response hash, sampling limitations and CC BY 4.0 attribution are in
`uxpersonas/data/korea-seeds.v1.json` and `THIRD_PARTY_NOTICES.md`.
They are synthetic adult backgrounds, not Korean population estimates or actual user research.

A seed-task input has `product_id`, the current PRD `context`, and 1..32 `personas`.
Each persona has a unique `seed_id`, a product persona ID and the normal profile fields:
label, goals, behaviors, contexts, assumptions, unknowns and requirement IDs.
The output's `input` object goes through the existing Library import, which owns versioning.
Keep the surrounding provenance receipt with the project record. `seed-input` itself writes
no library and performs no generation.

Project behaviors are explicitly authored PRD hypotheses. Research enrichment still uses
the existing `import-research` route and its current gated sources. Never infer hand size,
grip, vision, motor ability or preference from age, province, occupation or nationality.
Observe/calibrate those separately, or leave them unknown.

For a provenance-only link to existing ergonomic profiles, run
`python3 scripts/ergo_qa.py bind-seeds --profiles profiles.json --bindings reviewed.json --out receipt.json`.
The `ergo-seed-bindings.v1` document declares `dataset` (`nvidia/Nemotron-Personas-Korea`),
`dataset_revision`, `seed_pack_sha256`, and 1..32 explicit `bindings` objects with
`seed_id` and `profile_id`. Use the installed pack's revision
`ada0f5b53a38bb5a30cce09358adde883c1ab63a` and canonical JSON digest
`677aba0ac8324b2006aad33a079b37c054a1fbabe905b83305917e6d00df31c1` (also returned
by `seed-input`), not the raw file or original API response hash. Each ID may appear
once; a conflicting existing `persona_ref` is rejected. The new receipt sorts
by seed ID and records a canonical digest of each profile; it does not change profiles,
bind historical sessions, or feed the reach model.

Reach evidence for this link remains unknown, even if the input profile already has a
number. Any future physical input must cite a compatible functional thumb tip-to-base
landmark and unit, resolve conflicts in the evidence, and keep measured/provided
values separate from any explicitly sourced synthetic reference. Without that evidence
there is no nearest match; do not fill by demographics or an average.

## 4. Improvement report and rollback selection

`uxloop.engine.report` includes per-improvement finding IDs, reason, expected effect,
changed paths, Figma reference, replay IDs, verification state and rollback availability.
Expected effect is not a measured user benefit. Public reports omit the stored file contents.

```sh
python3 scripts/ux_loop.py rollback --checkpoint CURRENT.json --fix fix-id
python3 scripts/ux_loop.py rollback --checkpoint CURRENT.json --fix fix-id \
  --confirm REVIEWED_CONFIRMATION_SHA --actor reviewed-user --reason explicit-selection
```

Without `--confirm`, the command returns a read-only preview. The host displays the exact
selection, dependent items, changed paths and revalidation requirement before taking an answer.
Repeat `--fix` for explicitly chosen dependent improvements. Do not silently add them.
The existing `code_write` grant is required and does not replace selection confirmation.

The preview binds current checkpoint/content hashes. Conflicting or unrecorded changes,
stale confirmation, missing original snapshots, a pending forward patch and held workspace
locks stop reversal. Unknown delivery is never retried automatically.
The supported atomic content scope is **one file**; multi-file changes stop before writing.
Recreating deleted originals also stops when their original permissions/metadata were not recorded.
The existing write-ahead record supports crash recovery, but is not multi-file atomicity.
Advisory locks coordinate cooperating writers; no filesystem compare-and-swap against
arbitrary noncooperating writers is claimed.

A successful reversal invalidates earlier acceptance. The same forward run cannot simply
reapply the reverted fix. Review the restored baseline, then use the existing replay and
adjacent-regression flow with fresh evidence. Until those gates pass the product remains incomplete.

## 5. Measured feedback and evidence limits

Reuse existing research acquisition/ledger, `ergo_experiments.py`, persona comparison and
bounded `uxloop` execution. Record a source and reading scope, a hypothesis, preregistered
acceptance limits, versions/conditions, baseline and candidate observations, an adopt/reject/hold
decision and regression evidence. Retain rejected outcomes and stop at the declared limits.

A human-use image may support visible contact, landmarks and grip under stated uncertainty.
A model estimate, a calibrated measurement and an unknown field must remain distinct.
Still images do not establish maximum motion range, discomfort, visual acuity or actual gaze.
No image analysis SDK or model is included by this change.

This release's tests use owned synthetic fixtures. They establish contracts and failure
handling; actual host dialogs, actual model execution, camera analysis, browser UX and human
benefit each need their own current observations.

## 6. Fresh persona attempts on the same candidate build

Prepare the first candidate with `ux_personas.py replay`, execute each assigned task,
and export its comparison for that round's UI replay. If the loop needs another
round on the same bytes, append the new round and its baseline to the checkpoint.
Keep its replay record for submission after evidence collection. Use
`ux_loop.py resume --checkpoint CURRENT.json --input NEXT-ROUND.json --pause-after fix`
to reach the replay phase. Include `--retry` when explicitly advancing from an
unknown outcome or a manually controlled failure.

```sh
python3 scripts/ux_personas.py replay --library LIBRARY --baseline BASELINE \
  --run NEW-ROUND-RUN --build-id CANDIDATE --artifact CANDIDATE-ARTIFACT \
  --loop-checkpoint CURRENT.json --isolation-id REVIEWED-FIXTURE \
  --confirm-starting-state --confirm-isolation
```

The checkpoint supplies the goal, round and scoped revision. The prior comparison
must identify the original failed baseline and the completed reserved candidate
attempts. Each round has one destination and retains the source task limits.
Verify the new fixture assignments, claim and record fresh observations, then
use `compare --loop-receipt` with the new UI replay ID. Append that receipt and
the completed replay to the same checkpoint. The original run and its receipts
remain available through their existing report and comparison commands.
