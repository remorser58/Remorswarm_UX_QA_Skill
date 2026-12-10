# Design review from product evidence

Use this reference by section to review an existing product's task, components or rendered layout. Start with the improvement packet the host prepared from the product and goal. The user does not need to choose a review mode or author another report.

## 1. Select the journey and questions

Read the product context and identify the task, build, viewport, input and decisions to preserve. From the installed skill folder:

```sh
python3 scripts/ux_loop.py design-review packet.json --evidence-root EVIDENCE --scenario checkout-mobile --check PAT-02 --check VID-61
```

Use an actual scenario ID from the packet. Omitting `--scenario` includes the goal's scenarios. Review includes their recorded baseline and replay runs, so a later successful run does not conceal an earlier failure.

Repeat `--check` to include selected UXD, PAT or VID questions. With no selections, the review includes no cards; it does not choose principles or acceptance steps automatically. Find an applicable question with a bounded catalog page or an exact ID:

```sh
python3 scripts/ux_loop.py design-checks --surface navigation
python3 scripts/ux_loop.py design-checks PAT-02
```

Use the returned `next_offset` for another page. Select a question because its task, state or component applies to the product. The catalog's 121 questions support inspection; a matching label does not establish a defect.

## 2. Interpret the evidence review

The result uses `remorswarm-design-review.v2`, with `status: advisory`, `remorswarm_verdict: NOT_RUN` and `product_complete: false`. It records the packet digest and the IDs and digests of the artifact bytes actually read and verified.

Product context and the selected scenarios define the review scope. Each run keeps its reported outcome and concerns separate from receipt validation. Validation can be `PASS`, `FAIL` or `NOT_RUN`: a passing receipt confirms checked bytes and internal relationships, not a new execution, independent authenticity or product acceptance. Read the concerns even when a run's aggregate reports success.

The command checks the product context and the selected runs' step, runtime, accessibility, visual, reference and Figma readback receipts that it consumes. Missing or invalid run receipts remain explicit gaps. An invalid packet or product context stops the review. Fix, research and unrelated artifacts, and the current product workspace, are outside this receipt check.

The command reads registered artifacts within the supplied evidence root. Receipt validation may recheck a recorded pixel comparison; it does not perform a new human visual assessment. The command does not follow URLs or document paths named inside source text, launch browsers or models, apply a patch or create a permission grant. Hashes identify the inputs; they do not make a stale capture describe today's build.

## 3. Confirm the problem and design the correction

Inspect the actual product on the selected build and task conditions. Follow the [UI quality procedure](../persona-qa/ui-quality.md) to view original and reference pixels, locate the relevant region, check component states and explain the task consequence or confirmed rule conflict. Keep unavailable states and unresolved judgments visible.

Use the packet's preserved product decisions to constrain the correction. Compare the task's required behavior with the observed result, identify the cause, and choose the change that addresses that cause. Follow the project's Figma and component rules. A review question supplies a way to inspect the problem; the current product supplies the finding and acceptance evidence.

For a PAT or VID question, include its returned ID and digest with an existing acceptance step and a concrete application in the redefinition item's `principles[]`:

```json
{
  "id": "PAT-02",
  "check_sha256": "<sha256 returned for PAT-02>",
  "step_id": "<existing acceptance step ID>",
  "application": "Keep the selected checkout destination identifiable when its navigation changes at the mobile width."
}
```

Use the [provider contract](provider-contract.md) sections 6–8 for product context, UX redefinition, visual baselines, permitted paths and responsive checks. The normal loop validates the selected question and step binding. The review result itself is not an improvement packet or permission to write.

## 4. Replay the changed behavior

After the scoped correction, collect new evidence on the changed build for the same scenario and adjacent flows. Recheck the preserved decisions, required component states and approved visual baseline. Responsive React tasks retain their declared widths, Storybook checks and rendered evidence.

Keep the original observations and failed attempts. A complete correction needs the existing task, visual, intent and replay gates to pass within scope. Missing required evidence or an exhausted goal budget remains a partial result; neither a review receipt nor a task pass certifies the whole product.
