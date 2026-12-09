# Remorswarm v2.1.0 integration and release — 2026-12-09

Status at authoring: combined candidate prepared; final verification, merge and publication are gated actions. Read the current [integration PR](https://github.com/remorser58/Remorswarm_UX_QA_Skill/pull/85) and its exact-head Actions runs for their results. Prior OpenGestalt evidence is retained in [the initial record](opengestalt-integration-20261209.md); it does not certify later combined trees.

## Scope and original revisions

The remote inventory contained 48 branches. Forty-five, including main, were ancestors of main `16b4e8e53c5169fad1caf6d0a674b0e09ac9225d`. The three outstanding heads were:

| PR | Original head | Integration disposition |
| --- | --- | --- |
| #85 | `de349e5329cd1a7e8b6c8a4c123a93856e4f68e7` | Preserve the verified OpenGestalt adapter and existing consumer binding |
| #78 | `a0f03262fbe93687ed0c5ad5e11e27c387b353a7` | Port its three documentation/SVG changes to the renamed installed skill; preserve current commands, compact the optional workflow link and make the SVG responsive |
| #52 | `787166e1abda7a60923b6c89588a021a1df04180` | Preserve the historical upgrade guidance in the v2.1.0 notes while distinguishing features already published in v2.0.0 |

All three original heads are retained as parents in the integrated history. The prepared tree resolves the legacy directory and obsolete draft filename; old files are not restored into the distribution. Final merge must use the verified head and preserve that ancestry. The inventory covers the current GitHub repository branches; historical local working copies are preserved.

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

Revision 4 supersedes revision 3's draft filename and specifies the extracted example/layout acceptance checks. SHA-256 of the following canonical JSON string, without the enclosing code fence or final newline: `dc1e45d5dc85c938616b08b2b39421a21b42df7aef26a3f54014570f874b48b7`.

```json
{
  "goal": "remorswarm-opengestalt-20261209",
  "revision": 4,
  "baseline": {
    "main": "16b4e8e53c5169fad1caf6d0a674b0e09ac9225d",
    "pr85": "de349e5329cd1a7e8b6c8a4c123a93856e4f68e7",
    "pr78": "a0f03262fbe93687ed0c5ad5e11e27c387b353a7",
    "pr52": "787166e1abda7a60923b6c89588a021a1df04180",
    "release": "v2.0.3"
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
  "chosen": "Repair #78 rename/reading budget/responsive SVG and #52 historical/version notes in the existing isolated PR85 worktree; preserve all three original PR heads as merge parents; publish a single reviewed candidate to PR85; verify combined tree before one main merge and v2.1.0 release.",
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
      "docs/validation/remorswarm-v2.1.0-integration-20261209.md"
    ],
    "opengestalt_analysis": [
      "skills/remorswarm/examples/ergonomics/README.md",
      "skills/remorswarm/examples/ergonomics/toggle-storyboard.svg",
      "skills/remorswarm/references/ergonomics/workflow.md"
    ],
    "target_architecture": [
      "docs/release-notes-v2.1.0.md"
    ],
    "nonpro_verification": [
      "independent focused regression/package/source stability validation",
      "raw CI log review",
      "release asset readback"
    ]
  },
  "gates": [
    "Source heads/main unchanged before publish/merge; no unresolved reviews bypassed",
    "All legacy upstream PR changes accounted for and current paths/claims repaired",
    "Five version fields agree at2.1.0; no existing v2.1.0 reused",
    "Existing checker unit budget1800s; pass/skip semantics unchanged",
    "Extracted documented ergonomics example retains two seeded defects; standalone shipped SVG fits320/390px with measured text/panel bounds",
    "Existing Node22 CI job executes full checker on extracted payload, plus browser guardrail/launcher tests",
    "All final candidate CI jobs pass; same artifact tree at main merge",
    "Release verify runs full extracted checker before publish; no new harness or runtime host",
    "Four published assets actual download/checksum/manifest/tag/commit check",
    "All three PRs merged and no remote unmerged heads from frozen inventory"
  ],
  "rollback": "Before publication leave main unchanged; after merge revert recorded merge if a regression is found. Never overwrite existing tags/assets.",
  "limits": [
    "No Codex tools/quota, Pro experiments, model APIs or unattended harness",
    "Current remote repository inventory; preserve old unrelated local working copies",
    "No claim of actual-user UX or model jury evaluation"
  ],
  "stop": "Merged three PRs and published v2.1.0 with final regression and asset evidence.",
  "supersedes": 3
}
```
