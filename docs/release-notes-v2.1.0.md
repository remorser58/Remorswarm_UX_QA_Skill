# v2.1.0 release notes

**Scope: v2.1.0 changes after v2.0.3.** The [GitHub release listing](https://github.com/remorser58/Remorswarm_UX_QA_Skill/releases) records published versions and downloadable assets. Exact tested commits and publication outcomes are recorded on the [integration PR](https://github.com/remorser58/Remorswarm_UX_QA_Skill/pull/85) and its Actions runs.

## Changes since v2.0.3

### Review design in the product's context

[OpenGestalt integration (#85)](https://github.com/remorser58/Remorswarm_UX_QA_Skill/pull/85) adds three review profiles and eight source-pinned OG inspection cards. Choose `product-ui` for task hierarchy and readable density, `system-polish` for refinement of an established product family, or `editorial-showcase` for a deliberately expressive page. Preserve the approved identity, component rules and working tasks.

From the installed `remorswarm` folder:

```sh
python3 scripts/ux_loop.py design-checks --profile system-polish --surface form
python3 scripts/ux_loop.py design-checks OG-02
python3 scripts/ux_loop.py design-review --profile system-polish --candidate checkout-refinement --dom reports/dom.json
```

Use an existing, authorized local report for `--dom`; optional `--score`, `--epoch` and `--taste` flags accept other supplied JSON reports. The standard-library adapter records input hashes and explicitly reported signals. It reads the supplied files without following embedded links or launching models, browsers or OpenGestalt.

Imported scores and taste rules remain review proposals. The adapter always returns `remorswarm_verdict: NOT_RUN` and `product_complete: false`. A useful OG card enters the existing `principles[]` contract through its ID, `check_sha256` and acceptance `step_id`; a fix still needs an observed product issue and same-journey replay. See the [contextual design review guide](../skills/remorswarm/references/loop/opengestalt.md).

### Explain an existing report with a storyboard

[Report-only storyboarding (#78)](https://github.com/remorser58/Remorswarm_UX_QA_Skill/pull/78) extends the existing [synthetic icon-toggle walkthrough](../skills/remorswarm/examples/ergonomics/README.md#optional-explain-the-report-with-a-storyboard) with a static three-panel illustration, a text equivalent and a narrow-width review recipe.

Each panel says **Illustration only**. The plus-to-minus change is separate from the two findings already reported on the same control: `SM-01` for the missing accessible name and `UI-01` for missing visual explanation. The illustration is outside the QA evidence bundle and makes no screen-reader or new detector claim. The walkthrough credits Benji Taylor's Stageshow guidance; it introduces no upstream runtime or new dependency.

### Check the extracted release candidate in CI

The existing Node.js 22 PR job and the release verification job run the complete `scripts/check_release.py` gate with prepared Playwright and Chromium. That gate checks the Python suite, packaging and extraction, relocated commands, synthetic workflows and browser diagnostics from the extracted installation. Its unit-test timeout is raised from 600 to 1,800 seconds.

The longer timeout does not relax acceptance: failures and timeouts still fail, unavailable browser prerequisites remain incomplete, and `--skip-web` leaves `ready: false`. This describes the candidate's gate; it does not declare that the final combined revision has passed. See the [release procedure](release.md) and [combined integration record](validation/remorswarm-v2.1.0-integration-20261209.md) for commands, exact revisions and verification gates. Synthetic regression results do not establish live product UX or user benefit.

### Run browser journeys from deep Linux workspaces

The owned browser bridge gives Linux Chromium a fresh, short, private temporary directory. This fixes the launch failure reproduced when Chromium inherited the deeply nested evidence directory as `TMPDIR`. The working directory, profile location and evidence paths retain their existing scope.

Browser-close acknowledgement remains required. The bridge removes only its own empty temporary directory after checking identity, ownership and permissions; uncertain cleanup still blocks later dispatch. The existing Node 22 job now runs the real browser-journey fixture before the longer complete check. CI retains the synthetic dispatch state alongside failure logs.

### Find the project overview in Japanese and Chinese

The [Japanese](i18n/README.ja.md) and [Simplified Chinese](i18n/README.zh-CN.md) overviews and language links from current main are preserved. These are project summaries, with links to the detailed installation and behavior documentation.

## Upgrade guidance

Use the current `remorswarm` folder and CLI paths in the [installation and update guide](../README.md#install). Preserve original run records when updating an older installation. A version label alone does not restore a recorded evaluator binding; the compatibility note below applies.

## Earlier changes: upgrading from v1.2.0 to v2.0.0

The following summary originated in [release-notes PR #52](https://github.com/remorser58/Remorswarm_UX_QA_Skill/pull/52). Its changes, #40–#51 and #53, were already published in [v2.0.0](https://github.com/remorser58/Remorswarm_UX_QA_Skill/releases/tag/v2.0.0). They are retained for users upgrading from [v1.2.0](https://github.com/remorser58/Remorswarm_UX_QA_Skill/releases/tag/v1.2.0), rather than counted as new v2.1.0 features.

- **Read QA reports with clearer evidence boundaries.** Duplicate observations count once, not as independent evidence ([#40](https://github.com/remorser58/Remorswarm_UX_QA_Skill/pull/40)). Ergonomics reports distinguish devices configured in profiles from devices actually exercised in runs ([#44](https://github.com/remorser58/Remorswarm_UX_QA_Skill/pull/44)). Older reports with the exact previous duplicate wording can reopen without rewriting results when their companion JSON still matches; this compatibility exception does not accept edits or a missing JSON companion ([#45](https://github.com/remorser58/Remorswarm_UX_QA_Skill/pull/45)).
- **Know what the checks do and don't verify.** Keyboard focus crops suppress animation, so compare the same action under both motion preferences without suppression to verify reduced motion ([#41](https://github.com/remorser58/Remorswarm_UX_QA_Skill/pull/41)). RF-01 reports a static check at 320 CSS pixels, not a live zoom test ([#42](https://github.com/remorser58/Remorswarm_UX_QA_Skill/pull/42)). CG-02 applies a 50 ms tolerance only to the duration comparison, not as a WCAG exception ([#46](https://github.com/remorser58/Remorswarm_UX_QA_Skill/pull/46)). SM-04 needs a usable captured field; without one, no finding does not mean a pass ([#50](https://github.com/remorser58/Remorswarm_UX_QA_Skill/pull/50)).
- **Get more actionable CLI and validation guidance.** An unregistered or wrong-kind Figma readback artifact reference now asks for a registered `figma_readback` artifact ID without echoing the rejected input ([#43](https://github.com/remorser58/Remorswarm_UX_QA_Skill/pull/43)). Benchmark help distinguishes confirmatory results from descriptive results and tests that did not run ([#47](https://github.com/remorser58/Remorswarm_UX_QA_Skill/pull/47)). Android snapshot examples show the required effective device density, and `ref` can open the supported surfaces table directly ([#48](https://github.com/remorser58/Remorswarm_UX_QA_Skill/pull/48), [#49](https://github.com/remorser58/Remorswarm_UX_QA_Skill/pull/49)).
- **Try ergonomics offline from the ZIP.** The bundled [synthetic icon-toggle example](../skills/remorswarm/examples/ergonomics/README.md) walks through bundled PNGs and run records, generating a report and scoring two seeded findings. No browser capture, real product or real user data is involved ([#51](https://github.com/remorser58/Remorswarm_UX_QA_Skill/pull/51)).
- **Choose one ergonomics profile before capture.** The guide shows how to save a single profile that matches the planned device and orientation ([#53](https://github.com/remorser58/Remorswarm_UX_QA_Skill/pull/53)).

### Compatibility: previously recorded ergonomics runs

[#42](https://github.com/remorser58/Remorswarm_UX_QA_Skill/pull/42) changed RF-01 wording in a file included in the evaluator's model-revision digest. That changes `model_revision_sha256` even though the thresholds and model ID did not change. The default evaluator rejects a profile-bound run with `recorded profile binding model_revision_mismatch` if its recorded model revision differs.

To reopen the original evaluation, use the exact evaluator build that matches the run's recorded model ID and `model_revision_sha256`, with the original profile and device configuration. A matching version label or model ID alone is not enough. For a new verified result on the newer evaluator, record a new run. `--analytical-rescore` is a separate analytical comparison, not a way to restore the original run's verified binding. Do not edit the recorded digest.
