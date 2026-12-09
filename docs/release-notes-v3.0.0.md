# v3.0.0 release notes

## Review design within the existing improvement flow

Design review now reads the same goal, product context, scenarios and evidence
used by Remorswarm's improvement loop. It connects the selected design checks to
the product's recorded constraints and observations. The host prepares this
packet from the user's product and request; users do not need to author a second
report format.

From the installed `remorswarm` folder, with an existing packet and its evidence:

```sh
python3 scripts/ux_loop.py design-review /work/packet.json \
  --evidence-root /work/evidence --scenario checkout-mobile \
  --check PAT-02 --check VID-61
```

The result is a read-only advisory view. Receipt validation checks artifact
integrity and internal consistency; it does not establish that an observation
is independently true or that the current product has passed QA. Reported
failures and missing evidence remain visible. The command grants no writes,
performs no browser or model execution, and always reports
`remorswarm_verdict: NOT_RUN` and `product_complete: false`.

The existing 121 UXD, PAT and VID checks remain the inspection vocabulary.
Selected cards use the existing `principles[]` binding when the host prepares a
scoped improvement: the card ID, its existing digest where required, and an
explicit acceptance step. Product intent, Figma, permission and same-journey
replay gates continue to apply.

See the [native design review guide](../skills/remorswarm/references/loop/design-review.md)
for the host workflow and evidence boundaries.

## Upgrade from v2.1.0

This is a major version because the design-review command has a different input
contract. Replace the former profile/candidate/export invocation with the
native packet command above. The old `--profile`, `--candidate`, `--dom`,
`--score`, `--epoch` and `--taste` options are no longer accepted. The separate
profile catalog is removed; browse existing checks with `design-checks`,
`design-checks --surface navigation`, or an exact UXD, PAT or VID ID.

Existing native card IDs, outputs and digests are preserved. A historical
record using a removed card is not silently mapped to a different check.
Retain the original record and the exact version that produced it. To review
the product with this version, prepare a fresh packet using applicable native
checks and actual current evidence. Do not edit old digests or turn historical
observations into new runs.

The original v2.1.0 notes, validation records and downloadable assets remain
available in the [v2.1.0 release](https://github.com/remorser58/Remorswarm_UX_QA_Skill/releases/tag/v2.1.0).
The current tree carries a short pointer to that release's original notes.

## Installation and validation

Use the [installation and update guide](../README.md#install). Remorswarm remains
the single supported research and UX QA product; no separate research package
is needed. The current multilingual overview, synthetic storyboard and Linux
browser cleanup behavior are retained.

The [frozen plan](validation/native-design-review-plan-20261210-r7.json) defines
this change's boundaries. Final publication requires the full Python suite,
smoke diagnostics and the complete extracted release checker with prepared
Node.js 22 and Chromium. Published results are attached to this version's PR
and Actions runs. Synthetic regression checks establish software behavior and
package integrity, not real-user UX improvement.
