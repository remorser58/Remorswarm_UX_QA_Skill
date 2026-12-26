# Spacing rules

When a screen looks cluttered despite being complete (for example a booking
form), check these five rules before judging taste. They are a starting
scale, not a substitute for the product's own tokens: if the product defines
spacing tokens, validate against those and record any deviation.

1. **Use a fixed spacing scale.** Restrict padding and gaps to a small set
   such as 8 / 16 / 24. Without named values, spacing drifts into arbitrary
   values (13, 17, 22) that make a screen look untidy. Flag off-scale values
   that repeat across components; a single deliberate optical adjustment is
   not a defect.
2. **Group by proximity.** Keep items in the same group close (for example
   8 between a label and its input) and separate groups by more (for
   example 24). If within-group and between-group gaps are similar, the
   grouping reads as one block.
3. **Align to one start line.** Text inside and outside cards should start
   on a shared left edge (or the locale's start edge). Different start
   positions per block make the column look crooked even when each block is
   internally consistent.
4. **Check touch targets separately.** On Android, interactive targets
   should be at least 48x48dp per Material Design accessibility guidance; a
   visually small button can still pass if its hit area meets the minimum.
   48dp is the Android minimum only. Web and iOS minimums are in the
   Pointing section of `references/ergonomics/human-factors-checks.md`.
5. **Space adjacent buttons.** Leave about 8 between two neighbouring
   buttons so they are not mistaken for one control and mis-taps are less
   likely.

Prompt phrasing that encodes these rules for a coding agent: "use only
8 / 16 / 24 for spacing", "8 within a group, 24 between groups", and
"align everything to one left start line".

Source: Instagram reel by @leem0gi (이모기 | UI/UX 개발 꿀팁),
https://www.instagram.com/reel/Dg9pVx5TEpF/ ; touch-target figure from
Material Design accessibility guidance (48x48dp).
