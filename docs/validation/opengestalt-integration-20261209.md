# OpenGestalt integration — 2026-12-09

Status: local integration verification PASS. Full candidate CI is reported on the pull request for the exact commit containing this record. This record distinguishes source inspection, synthetic contract checks and live product evidence.

## Frozen plan, revision 1

Plan-body SHA-256: `f721901986c26938dab2e495ac64b5f4c2c025825bb191062ddd1dd12b4af42b`.

<!-- plan-r1:start -->
Goal: integrate the inspected OpenGestalt design capabilities with Remorswarm's existing UX improvement consumer.

Baseline: 16b4e8e53c5169fad1caf6d0a674b0e09ac9225d.
Source mirror: 3d1d21046545a91260e6b77ffcfb992a0042799b.
Source package: opengestalt@0.0.2, npm gitHead 8f0e8586c012c53650de57a41b1bc1d02363532e.
Workflow: SUPER goal -> Superstack architecture/implementation -> Moonshot invariant audit.
Coordinator: current integration task; no unattended goal or new runtime.
Authority: scoped repository changes and reviewable feature PR; preserve unrelated work.

Chosen route: three contextual profiles and eight source-pinned OG questions in the current DesignChecks catalog, plus an explicit-file, standard-library-only advisory export reader. The existing redefinition and replay engine remains the acceptance authority.

Alternatives:
- Whole OpenGestalt executor: rejected; duplicates browser/model/installation/global-state behavior.
- Documentation-only guidance: rejected; does not connect sourced checks to the existing implementation consumer.
- Catalog and export adapter: selected; reuses current check digests, acceptance steps, PRD, visual evidence and replay.

Mandatory invariants:
- An external score, convergence flag or declared pass cannot create a Remorswarm task/product pass.
- Missing DOM/critic execution remains distinct from reported success.
- Negative floor evidence survives inconsistent positive flags and high scores.
- Imported tokens/rules are inert proposals until reviewed against current product intent.
- No embedded path, URL, prompt, coordinate or template starts an action.
- Selected OG rules enter the existing digest and acceptance-step checks; failures still block replay.
- Legacy UXD/PAT/VID content and existing workflows remain compatible.

Outputs: native catalog/profile lookup; advisory JSON reader; progressive host documentation and MIT attribution; regression tests; exact validation receipts.
Owners: root for Python/tests/record; separate catalog/docs author; independent non-Pro runtime verifier and separate static source reviewer.
Gates: baseline -> focused and adverse tests -> existing improve consumer -> package/relocation -> exact-head CI.
Rollback: revert the isolated integration commits; no saved-run or installed-skill migration.
Stop: verified PR and precise remaining limits; no measured visual-quality, speed or user-benefit claim.
<!-- plan-r1:end -->

## Source provenance

The user-owned import was inspected at `3d1d21046545a91260e6b77ffcfb992a0042799b`.
[Public npm metadata](https://registry.npmjs.org/opengestalt/0.0.2) declares
`8f0e8586c012c53650de57a41b1bc1d02363532e` as the package gitHead.
The tarball was read into memory, without extraction, installation or execution.

- Package SHA-512: `zRz3HRwljH4+UM2EV/nQow5O1vHk80m9SX1Gf0cl2sRjtN2vT2YriFKlfjaaUV2iaesSUVu9pf3yQbTypcHiUg==`; matched the registry integrity record.
- Profile JSON SHA-256: `2553ab01663ad72fcce9134b61b7cff8b96c2d5c4ca406f5dccf3c1ada653829`.
- Engine SHA-256: `98b44e58afe768ce1d5b9feeadd1c5153e2d5a0224ad49e29cd8f560c39025d9`.
- Both files' Git blob hashes matched the inspected import. The upstream GitHub URLs were inaccessible; the npm archive supplied the compared bytes.
- MIT copyright and license are retained in the shipped third-party notices.

## Baseline evidence

At clean `16b4e8e53c5169fad1caf6d0a674b0e09ac9225d`, the independent non-Pro verifier used the existing OCI Python 3.12.3 runtime.

| Check | Result | Evidence |
| --- | --- | --- |
| Python suite | PASS | `PYTHONDONTWRITEBYTECODE=1 REMORSWARM_NO_UPDATE_CHECK=1 python3 -m unittest discover -s tests -p 'test_*.py'`: exit 0; 2,026 tests, 21 skipped; unittest elapsed 747.524 s |
| Loop smoke | PASS | `python3 skills/remorswarm/scripts/smoke_loop.py`: exit 0; synthetic/offline |
| Research smoke | PASS | `python3 skills/remorswarm/examples/research/run_fixture.py`: exit 0; zero requests, invented fixture content |
| Local Node 22 / prepared Playwright gate | NOT_RUN | Available Node was v24.20.0; the candidate worktree had no prepared pinned Playwright module. No dependencies were installed. |

The standalone baseline suite already exceeded the release checker's 600-second unit-step timeout. That timeout is unchanged. Complete local release-checker readiness is not inferred from separate component checks.

## Implementation and review

- Context profiles: `product-ui`, `system-polish`, `editorial-showcase`.
- `OG-01`–`OG-08` are original, attributed inspection questions. Existing product intent and task criteria govern their application.
- `design-review` consumes supported DOM, score, epoch and taste JSON exports. It returns raw-input digests and reported signals, with `remorswarm_verdict: NOT_RUN` and `product_complete: false`.
- The adapter does not emit upstream prompt blocks, CSS blocks, templates or estimated critique rectangles.
- A separate static reviewer identified the upstream motion issue field `detail`, which differs from DOM `msg`. The adapter now reads each native field explicitly, with a regression fixture.
- Independent input validation reproduced a lone-surrogate duplicate JSON key that broke error serialization. The adapter now emits a bounded parse diagnostic and rejects unpaired surrogates in output text; the shared legacy emitter is unchanged. The identical input and a surrogate token value were rechecked successfully, while Korean and valid non-BMP text remained supported.
- Original missing-DOM fallback and hard-failure overwrite paths are covered by synthetic regression cases; the upstream runtime itself is not imported or changed.

## Candidate verification

The independent non-Pro verifier ran the following on the candidate worktree above the stated baseline. The coordinator read the retained raw receipts and compared the artifact hashes before committing. The initial focused run covered 89 tests in six modules; after the Unicode fix, the affected OpenGestalt and reading-budget modules were rerun (14 and 13 tests respectively). The remaining module inputs were unchanged by that fix.

| Check | Result | Observed outcome |
| --- | --- | --- |
| Focused regression modules | PASS | `test_opengestalt_design`, `test_loop_responsive_ui`, `test_loop_redefinition`, `test_reading_budget`, `test_skill_packaging`, `test_repo_hygiene`; all executed commands exited 0 |
| Independent export/CLI cases | PASS | 19/19: missing reports, all-clear reports, contradictory floors, wrong shapes/schemas/profiles/counts/IDs, duplicate keys, non-finite and out-of-range scores, malformed motion details, non-files, oversize input and Unicode cases |
| Input preservation | PASS | Original bytes, mode and modification time unchanged; output receipts matched the input bytes; excluded prompt/template/coordinate markers did not leak |
| Legacy lookup compatibility | PASS | Exact stdout bytes preserved for UXD-01, PAT-01 and VID-01; all 121 legacy index rows retained their order; eight OG entries appended |
| Profile routing | PASS | `system-polish` 8 cards; `product-ui` 8; `editorial-showcase` 7 |
| Existing improvement consumer | PASS | A correctly bound OG-01 reached the ordinary synthetic `improve` acceptance path; wrong digest, unrelated step and missing step all blocked; all four kept `product_complete: false` |
| Source and distribution hygiene | PASS | Reading budgets, release-file selection and `git diff --check` passed; no budget or dependency change |
| Build and relocation | PASS | Stock builder and integrity verification; 332 payload files, exactly one discoverable SKILL.md; extracted launcher resolved both new commands from an unrelated working directory |
| Extracted smoke and integrity | PASS | Launcher smoke (including loop/research fixtures), standalone research smoke with zero requests, and post-smoke integrity all exited 0 |
| Complete local release checker / browser | NOT_RUN | Required Node 22/pinned browser dependencies absent; baseline suite exceeded the unchanged 600-second checker unit-step limit |
| Candidate matrix and browser CI | External gate | Use the PR checks at its exact head for Python 3.10/3.12 on Ubuntu/macOS and the existing Node 22 web-driver job; these asynchronous results are not claimed by this local receipt |

The final adapter source and extracted adapter both hashed to
`d581d18913d9dd4e778960dab19c6bce7fd6ee36456ec0a1dd27d700cf779988`.
The catalog hash was `8c0ce1791922d5622100ba7d957a0333ae1523c36a2a0d6268ba70fb329d038c`.
The checked ZIP SHA-256 was
`72d0a0a912334e182d143d6b1a7ceb60aa6a3b6006cc8e46136369dec8319ceb`.

Raw local receipts are retained under `dist/opengestalt-baseline-20261209/`,
`dist/opengestalt-candidate-receipts-20261209/` and
`dist/opengestalt-verify-20261209/`. They are ignored development evidence, not
part of the installable package. `tested-files.sha256` pins the adapter, catalog,
CLI, catalog loader and both changed test files; all six entries were checked.

Reproduce the focused checks with standard-library Python, for example
`PYTHONDONTWRITEBYTECODE=1 REMORSWARM_NO_UPDATE_CHECK=1 python3 -m unittest discover -s tests -p 'test_opengestalt_design.py'`.
Use the unchanged commands in `docs/release.md` for the complete suite and a
fully prepared release check. The new code adds no model, network or browser dependency.

## Interpretation limits

The regression inputs are authored, synthetic contracts. They establish import and loop behavior, not genuine source observations, human design preference, UX improvement, performance gains, accessibility certification or whole-product readiness. Actual product capture, Figma, model jury and human evaluation are outside this integration run.
