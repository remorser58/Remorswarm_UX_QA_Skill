# Contextual design review with OpenGestalt

Use this reference by section when an existing product needs contextual design refinement or the host has supplied OpenGestalt reports. Keep the product's PRD, design source and observed tasks authoritative.

## 1. Choose the review context

Inspect the current task, approved tokens and actual baseline before selecting a profile. The host chooses the applicable context from the request and product; the user need not write a report or choose a model. Use `system-polish` for a bounded refinement of an established UI; choose `editorial-showcase` only when the inspected page has that expressive purpose.

| Profile | Focus | Preserve |
| --- | --- | --- |
| `product-ui` | Task hierarchy, readable density and responsive use | Functional tasks, truthful content and local component roles |
| `system-polish` | Refinement of an established product family | Approved identity, tokens, states and working regions |
| `editorial-showcase` | Deliberately expressive composition | Readable content, accessible decisions and approved identity |

From the installed skill folder, browse a bounded page or inspect one card:

```sh
python3 scripts/ux_loop.py design-checks --profile system-polish --surface form
python3 scripts/ux_loop.py design-checks OG-02
```

Use the returned `next_offset` for another page. Choose an exact ID or profile/index filters, not both. The OG cards are original Remorswarm inspection questions adapted from OpenGestalt's contexts, production scope and critique methods. They carry `inspect`, `acceptable`, `counterexample`, sources and a card digest. The profile focuses questions; it supplies no aesthetic target, permission or product verdict.

## 2. Read supplied reports

When authorized local reports already exist, the host can normalize them without launching OpenGestalt:

```sh
python3 scripts/ux_loop.py design-review --profile system-polish --candidate checkout-refinement --dom reports/dom.json --score reports/score.json --epoch reports/epoch.json --taste reports/taste.json
```

Each report flag is optional. With no reports, the command supplies the selected review context and cards while keeping observations unverified. Read only the files explicitly supplied. The adapter does not follow embedded paths or URLs, run commands, open browsers, install skills or call models.

The output records input hashes and explicitly reported source signals, profile-applicable OG card IDs/digests, and allowlisted taste tokens or numeric rules. These are review candidates. Confirm the actual product, build, viewport, task and Figma/token scope before applying any recommendation. A candidate name labels the import; it does not bind a tested build. File hashes establish which bytes were read, not the truth of the report.

Inspect reported DOM floor issues even when the upstream report claims a pass. Missing DOM evidence stays `NOT_RUN`. Scores, critic mode, reward changes and convergence are advisory; no imported score demonstrates local task success. Generated or fixed critique rectangles are not carried forward as observed regions. Locate each claim in the current viewed capture.

Taste tokens and numeric rules can suggest a local change only after checking the approved design and existing component roles. Do not replay imported prompt blocks, write global taste memory, transplant reference assets or replace the product's theme to satisfy a score. Keep source measurements, model judgments and your actual observations distinct. The adapter always returns `remorswarm_verdict: NOT_RUN` and `product_complete: false`.

## 3. Bind a useful check to the existing loop

Use an imported signal to choose a question, then reproduce the issue on the actual product through the normal persona/UI workflow. A design preference becomes a finding only with a task consequence, confirmed intent/spec conflict or verified component rule. Keep ungrounded taste suggestions in the annex.

For a supported fix, fetch the exact OG card and add its ID, returned digest and an existing acceptance step to the redefinition item's `principles[]`:

```json
{
  "id": "OG-02",
  "check_sha256": "<sha256 returned for OG-02>",
  "step_id": "<existing acceptance step ID>",
  "application": "Keep the checkout submit and error states on the reviewed local control and spacing tokens."
}
```

The existing loop checks the card digest and step binding and retains its sources in the report. Follow the [provider contract](provider-contract.md) sections 7–8 for the PRD, reproduced finding, preserved visual baseline, permitted paths and same-journey replay. Keep Figma-first edits where required. React fixes retain the declared mobile/tablet/desktop, Storybook and rendered checks.

Repair the smallest supported cause, then replay the same task and adjacent states on the changed build. A higher imported score cannot erase a failed or missing replay, authorize a broader change or pass an entire product. Stop at the existing goal budget and preserve unresolved evidence.

## 4. Source and adaptation

The attributed upstream is [minpeter/opengestalt](https://github.com/minpeter/opengestalt), MIT, Copyright (c) 2026 minpeter. [Public npm metadata for 0.0.2](https://registry.npmjs.org/opengestalt/0.0.2) records gitHead `8f0e8586c012c53650de57a41b1bc1d02363532e`. The inspected import revision was `3d1d21046545a91260e6b77ffcfb992a0042799b`; the profile JSON and engine bytes match the registry tarball, whose SHA-512 matches the registry integrity value. The upstream GitHub file URLs were unavailable during this inspection; the npm snapshot supplies the compared bytes.

The [catalog](opengestalt-design-evidence.json) identifies the exact source files and revision for each question. Adapted material includes context focus, category-matched references, scoped production requirements, critique and minimal refinement. Existing Remorswarm state/recovery and evidence requirements remain explicitly attributed to this project.

The integration excludes upstream score targets, claimed human calibration, universal monochrome/card/shadow or zero-motion rules, automatic model/browser execution and global taste storage. The upstream license is retained in [Third-party notices](../../THIRD_PARTY_NOTICES.md).
