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

Use the returned `next_offset` for another page. Select questions that apply to the task, state or component. Confirm each suspected defect against the product.

### Review local assets alongside a task

Use `visual-review` to decide what needs closer inspection. Start with the available inputs. For example, a host with two screen captures and a component can run this from the skill folder.

```sh
python3 scripts/ux_loop.py visual-review --asset-root REVIEW \
  --source Checkout.swift --reference approved.png --capture settled.png \
  --focused keyboard.png --focus-box 28 490 360 52 --pending loading.png \
  --tokens colors.json --icon App.png --peer-icon Other.png --icon-sheet \
  --packet packet.json --evidence-root EVIDENCE --scenario checkout-mobile
```

Every group is optional. Supply a platform alone (`--platform ios`, `android` or `web`) to plan a review, or just repeat `--peer-icon` to inspect the existing palette before choosing a new one. For source inference the default is `auto`. Mixed or insufficient clues leave the platform unknown. The first potential focus, loading, skeleton or motion issue of each kind includes a source line and a verification step. Shared styles and runtime behavior can change the interpretation.

* Use explicit, simple relative asset paths under `--asset-root` (default current directory). No symlinks, traversal or automatic file discovery. UI source and tokens each accept up to 256 KiB of UTF-8. Use static, non-interlaced 8-bit PNGs, up to 32 MiB and 12 million pixels each, 48 million pixels total, maximum side 16384. Export keyed grayscale or RGB transparency as RGBA. The measurements assume sRGB.
* Compare the same state and crop. `--capture` takes a reference, focused state, pending state or up to 12 `--peer-capture` images. Reference and peer comparisons sample up to 192 by 192 positions, locate the largest differences on a 4 by 4 grid and skip incompatible aspect ratios. Small details can be missed. Peer screens are ordered by mean sampled color difference, then edge difference.
* Focus and pending frames require the same pixel dimensions and scroll position as the settled frame. Use the target's X, Y, width and height in **image pixels**. Inspect changes within three pixels inside and six outside its boundary. A flat pending sample calls for a closer look. Two frames cannot measure latency, cumulative layout shift or keyboard accessibility.
* `--icon` checks a flat 1024-pixel master, opacity, corner detail, light and dark edges and small-size contrast. The corner and tint approximations need device review. `--icon-sheet` embeds a PNG in `icon.sheet_png_base64` for square assets only. Rows show 29, 40 and 60 pixels. Each pair of columns shows the original, grayscale or blue tint on white and black. Keep this image private when the asset is private.
* Up to 32 icons including the candidate can be reviewed together. Peer indices start at zero in argument order. Existing hue and brightness coverage excludes the candidate. Review similar thumbnails manually. Shared colors do not determine whether two apps are distinct.
* `--tokens` accepts standalone CSS custom properties in `:root` or JSON groups such as `{"ink":"#123","label":"{ink}","gap":"8px"}`. Use hex or numeric comma-separated RGB(A), dimensions and whole-value aliases. Inspect `tokens.swift_source` before using the generated SwiftUI declarations. One px maps to one point and one rem to 16 points. The first 64 pairs with an opaque background are contrast probes. Check actual text roles and backgrounds before drawing conclusions.

The command emits one `remorswarm-visual-review.v1` JSON report. `inputs` binds local roles to their bytes. `review_queue` points to observations and `checkpoint` lists omitted sections. An empty queue still needs human review. With `--packet` and `--evidence-root`, the optional `journey` preserves the existing design review, including missing receipts and earlier failures. Those paths resolve separately from the asset root. Local files never fill missing packet evidence. The command does not execute the supplied source, launch a browser, make a product decision or write a checkpoint.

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
