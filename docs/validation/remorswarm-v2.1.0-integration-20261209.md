# Remorswarm v2.1.0 integration and release — 2026-12-09

Status at authoring: corrected combined candidate prepared after a failed release gate; final verification, merge and publication are gated actions. Read the current [integration PR](https://github.com/remorser58/Remorswarm_UX_QA_Skill/pull/85) and its exact-head Actions runs for their results. Prior OpenGestalt evidence is retained in [the initial record](opengestalt-integration-20261209.md); it does not certify later combined trees.

## Scope and original revisions

The initial remote inventory contained 48 branches. Forty-five, including main, were ancestors of main `16b4e8e53c5169fad1caf6d0a674b0e09ac9225d`. The three outstanding heads were:

| PR | Original head | Integration disposition |
| --- | --- | --- |
| #85 | `de349e5329cd1a7e8b6c8a4c123a93856e4f68e7` | Preserve the verified OpenGestalt adapter and existing consumer binding |
| #78 | `a0f03262fbe93687ed0c5ad5e11e27c387b353a7` | Port its three documentation/SVG changes to the renamed installed skill; preserve current commands, compact the optional workflow link and make the SVG responsive |
| #52 | `787166e1abda7a60923b6c89588a021a1df04180` | Preserve the historical upgrade guidance in the v2.1.0 notes while distinguishing features already published in v2.0.0 |

All three original heads are retained as parents of integration commit `86289f68db29dbfd03c1be5df49a598a15f86efc` in the integrated history. The prepared tree resolves the legacy directory and obsolete draft filename; old files are not restored into the distribution. Final merge must use the verified head and preserve that ancestry. The inventory covers the current GitHub repository branches; historical local working copies are preserved.

## Regression caught before merge

[Full check #230](https://github.com/remorser58/Remorswarm_UX_QA_Skill/actions/runs/48299000535) tested candidate `4fc6c22cc1670f7a788dfbcb6a95735cb0d33a5b`. All four Python matrix jobs passed with 2,041 tests and 21 conditional skips each. The actual extracted report had 27 of 28 checks passing and `ready: false`: `extracted-browser-journey` stopped with `execution_cleanup`. The source snapshots were stable; a failed gate was not treated as a release pass.

The authenticated [CI artifact](https://github.com/remorser58/Remorswarm_UX_QA_Skill/actions/runs/48299000535/artifacts/16284731989) was downloaded and read: 128,108 bytes, SHA-256 `b929f91e588103f6e588ba0d96be5463d95c017a96ec781f22bc73600eccf20b`. Its driver selftest passed 870 checks, and both raw SVG measurements passed. The failure log reported uncertain owned-browser cleanup, without a lower launch cause.

[Diagnostic #233](https://github.com/remorser58/Remorswarm_UX_QA_Skill/actions/runs/48305151615) isolated the relevant setting in the prepared Linux runtime. Keeping the Node working directory, HOME, TMPDIR and Playwright profile path deep while shortening only Chromium's child TMPDIR changed launch failure into normal launch and graceful close. The 32-byte private directory was empty with mode 0700 afterward. The diagnostic does not establish a specific failing socket syscall.

| Probe | Node TMPDIR | Chromium TMPDIR | Playwright profile | Observed launch |
| --- | --- | --- | --- | --- |
| Deep control | 174 bytes | 174 bytes | 212 bytes | Exit 1; Chromium SIGTRAP |
| Short control | 32 bytes | 32 bytes | 70 bytes | Exit 0; graceful close |
| Isolated child TMPDIR | 174 bytes | 32 bytes | 212 bytes | Exit 0; graceful close |

The corrected candidate uses a fresh short private directory on Linux, verifies its identity and ownership, and removes it only when empty after acknowledged browser close. Existing uncertain-cleanup fencing remains required. Temporary diagnostic probes are replaced by the existing real browser-journey preflight. Final corrected-tree CI and publication remain separate gates.

During verification main advanced to `06e3758c192b9031cad8e722eeb26a57565b09b6`, adding multilingual README navigation and two overview documents. Its four documentation changes were independently reviewed and preserved in the combined tree. Diagnostic #233 actually checked out `e52b5c7bdd84e8b6d18ee2f9da533887ca87fd38`, with that main commit and diagnostic head `953c9483d2da89e67028d9e515510cdf51406770` as parents; its runtime files matched the diagnostic head.

The final freshness check also found its documentation-only child `b159db5506d282fb9971e8165f13e2b4b27eed71`, which restores the established bilingual README navigation line and places Japanese/Chinese links on a separate line. Both README changes and that commit are preserved. This is a freshness update within the frozen revision-5 scope; the runtime fix and acceptance gates are unchanged.

## Release gates

Five checked-in version values move together from 2.0.3 to 2.1.0: root VERSION, both skill VERSION files and the two plugin metadata files.

The baseline Python suite took 747.524 seconds on OCI. Its old 600-second checker budget could therefore fail a successful suite before completion. Only the unit-test step budget becomes 1,800 seconds; nonzero exits, timeouts, missing prerequisites and `--skip-web` remain failures or incomplete checks. The existing Node 22 Test job and Release verify job prepare the lockfile-pinned Playwright/Chromium runtime on Ubuntu 24.04 and execute the complete existing checker. Publication depends on Release verify success.

The checker builds and extracts the actual payload, runs relocated commands and the existing synthetic journeys, tests the documented ergonomics example and opens the shipped SVG directly at 320 and 390 CSS pixels. The SVG check records its hash and actual panel/text bounds; an HTML wrapper cannot conceal its intrinsic overflow. These tests use authored fixture content and establish no real-user or screen-reader result.

The final gates are:

1. Review final changes and preserve source heads; do not reuse CI from a different tree.
2. Run affected Python, packaging, reading-budget and source-stability checks.
3. Require all final PR jobs and the extracted checker to pass, with the final source snapshot stable.
4. Merge the expected head to main and verify the resulting tree and all three PR states.
5. Require exact-commit Release verify and publish to succeed.
6. Read back the tag and four assets, compare downloaded SHA-256 values with both manifests, and verify the delivered archive contents.

The standalone OCI checker is not claimed to have run: that host lacks its prepared browser runtime. Complete extracted checks run in the existing CI runtime. No new agent harness, installed user skill, paid model runtime or background worker is introduced. Test output and publication receipts are retained by Actions and the PR; a prepared document is not a release receipt.

## Frozen execution plan

Revision 5 supersedes [revision 4](https://github.com/remorser58/Remorswarm_UX_QA_Skill/blob/4fc6c22cc1670f7a788dfbcb6a95735cb0d33a5b/docs/validation/remorswarm-v2.1.0-integration-20261209.md) after the observed browser failure and independent main update. SHA-256 of the following canonical JSON string, without the enclosing code fence or final newline: `506b6247d93121cdbe7f9774e45fc195ba8bf3b58d78a98ee51d53b678e69433`.

```json
{
  "goal": "remorswarm-opengestalt-20261209",
  "revision": 5,
  "baseline": {
    "main": "06e3758c192b9031cad8e722eeb26a57565b09b6",
    "pr85": "de349e5329cd1a7e8b6c8a4c123a93856e4f68e7",
    "pr78": "a0f03262fbe93687ed0c5ad5e11e27c387b353a7",
    "pr52": "787166e1abda7a60923b6c89588a021a1df04180",
    "release": "v2.0.3",
    "main_initial": "16b4e8e53c5169fad1caf6d0a674b0e09ac9225d",
    "integration": "86289f68db29dbfd03c1be5df49a598a15f86efc",
    "diagnostic_head": "953c9483d2da89e67028d9e515510cdf51406770"
  },
  "authority": "User explicitly requested merge, release, and solving/merging other repository PRs and commits.",
  "mode": "invariant audit",
  "inventory": {
    "remote_branches": 48,
    "already_ancestors_including_main": 45,
    "outstanding": [
      52,
      78,
      85
    ]
  },
  "chosen": "Preserve the three original PR heads in integration commit 86289f68; merge current main's multilingual documents; repair the isolated Linux Chromium child TMPDIR failure with a short owned directory and unchanged browser-close acknowledgement; replace temporary CI probes with the existing real browser-journey preflight; verify the complete final combined tree before one main merge and v2.1.0 release.",
  "alternatives": [
    {
      "route": "Merge old PR heads unchanged",
      "rejected": "PR78 conflicts/legacy package path and PR52 obsolete release framing."
    },
    {
      "route": "Independent releases while merging",
      "rejected": "Can publish an intermediate tree or skip existing version."
    },
    {
      "route": "Exact combined tree with preserved original parents",
      "selected": true
    }
  ],
  "owners": {
    "root": [
      "five version files",
      "scripts/check_release.py",
      ".github/workflows/test.yml",
      ".github/workflows/release.yml",
      "docs/release.md",
      "validation record",
      "publication",
      "docs/validation/remorswarm-v2.1.0-integration-20261209.md",
      "docs/release-notes-v2.1.0.md updates",
      "merge current main documentation without discarding its commit"
    ],
    "opengestalt_analysis": [
      "skills/remorswarm/examples/ergonomics/README.md",
      "skills/remorswarm/examples/ergonomics/toggle-storyboard.svg",
      "skills/remorswarm/references/ergonomics/workflow.md"
    ],
    "target_architecture": [
      "skills/remorswarm/drivers/web/journey_bridge.mjs",
      "skills/remorswarm/drivers/web/journey_bridge.test.mjs"
    ],
    "nonpro_verification": [
      "independent focused regression/package/source stability validation",
      "raw CI log review",
      "release asset readback",
      "Linux temporary-directory ownership/cleanup regressions",
      "actual authenticated CI artifact readback"
    ]
  },
  "gates": [
    "Preserve current main and original source heads; recheck refs before publication/merge and do not bypass unresolved reviews",
    "All legacy upstream PR changes accounted for and current paths/claims repaired",
    "Five version fields agree at 2.1.0; no existing v2.1.0 release is reused",
    "Existing checker unit budget 1,800 seconds; pass/skip semantics unchanged",
    "Extracted documented ergonomics example retains exactly two seeded defects; shipped SVG fits 320/390 CSS pixels with measured bounds",
    "Existing Node 22 CI runtime executes the real browser-journey preflight, complete extracted checker, and browser/launcher tests",
    "Linux private temporary directories are owned, short, identity checked and removed only empty after confirmed browser close; uncertain cleanup still blocks later dispatch",
    "All final candidate CI jobs pass; same artifact tree at main merge",
    "Release verify runs full extracted checker before publish; no new harness or runtime host",
    "Four published assets actual download/checksum/manifest/tag/commit check",
    "All three PRs merged and no remote unmerged heads from frozen inventory"
  ],
  "rollback": "Do not change main until final gates pass. After merge, revert the recorded integration merge if required; preserve independently published main history and never overwrite existing tags/assets.",
  "limits": [
    "No Codex tools/quota, Pro experiments, model APIs or unattended harness",
    "Current remote repository inventory; preserve old unrelated local working copies",
    "No claim of actual-user UX or model jury evaluation"
  ],
  "stop": "Merged three PRs and published v2.1.0 with final regression and asset evidence.",
  "supersedes": 4,
  "failure_and_diagnosis": {
    "failed_full_check": {
      "run": 48299000535,
      "head": "4fc6c22cc1670f7a788dfbcb6a95735cb0d33a5b",
      "checks_passed": 27,
      "checks_total": 28,
      "failed": "extracted-browser-journey",
      "reported": "execution_cleanup"
    },
    "isolated_probe": {
      "run": 48305151615,
      "head": "953c9483d2da89e67028d9e515510cdf51406770",
      "checkout": "e52b5c7bdd84e8b6d18ee2f9da533887ca87fd38",
      "node_tmpdir_bytes": 174,
      "chromium_tmpdir_bytes": 32,
      "profile_path_bytes": 212,
      "launch_exit_code": 0,
      "after_close_mode": "700",
      "after_close_entries": []
    },
    "conclusion": "Changing only Chromium child TMPDIR resolved launch failure in the prepared Linux runtime; no specific socket syscall is claimed from stderr.",
    "final_candidate_status": "Not yet verified; diagnostic results do not certify the corrected candidate."
  }
}
```
