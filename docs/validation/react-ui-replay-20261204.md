# React UI replay, 2026-12-04

A local two-route diagnostic exercised the shipped React disclosure, Storybook stories and viewport probe. The task was to open the introduction, expand the disclosure with Enter and return to the overview. The design-system comparison used base commit `4abc52e903b7cc84c7919dc03592e540ba2d7bd7`. The component and stories were copied byte for byte from the companion skill.

| Check | Observed result |
| --- | --- |
| Before correction | At 320 and 375 CSS px the fixed footer pushed the introduction link outside the visible viewport. Document overflow was false. The marked-target probe found the unreachable action. |
| After removing the footer minimum width | Both routes passed all 24 checks across six viewport sizes and two themes. The landing and intro served separate initial HTML heads and decodable 1200 × 630 share images. |
| Keyboard interaction | In Storybook 9.1.21, `patterns-route-disclosure--keyboard-recovery` passed eight recorded interaction steps. Enter opened and closed the panel, closed content unmounted and the trigger regained focus. The accessibility add-on recorded 10 passes and zero violations. |
| Korean label | In `patterns-route-disclosure--narrow-label`, the label wrapped in a 288 × 64 button at 320 × 568, with 320 px of document scroll width. The accessibility add-on recorded 10 passes and zero violations. That story defines no play function. |

The fixture used React 19.2.5, Base UI 1.9.0, Tailwind 4.3.3 and the Aside browser. The first Storybook render exposed classic JSX in the diagnostic configuration. The successful build used `jsx: "react-jsx"` and ran `CI=1 STORYBOOK_DISABLE_TELEMETRY=1 ./node_modules/.bin/storybook build --quiet --disable-telemetry --output-dir storybook-dist-jsx`, exit 0. The browser reported a fine pointer and zero physical cutout insets. Coarse touch, physical notch clearance and participant outcomes remain unmeasured.

A later browser diagnostic selected the coarse-pointer probe branch and measured hit-test geometry. The 43 × 43 CSS-pixel control without hit expansion failed. A genuine 44 × 44 expansion beside a neighboring control passed, and overlap with the neighbor failed. The rendered fixture's bound source audit found six dependency and skeleton violations while its two inspected HTML heads passed. A separate strict-source control passed in the companion tests. The producer's local receipt had SHA-256 `594baecb64afce0fe32f6e8ef3d8ece382c6a269b020f60429e414ac22619703`. No physical touch activation or cutout clearance was measured.

The complete local route receipt had SHA-256 `f8134377c213ff6f7e72e8f54358186f18e0b76fde6023d77affb3cb193a1255`. The Storybook receipt had SHA-256 `77942fdce5a38756a5cc1284ede048b2c45a35d6ea2f4e18a1b0def705637d6e`. These digests identify the diagnostic captures. The distributable checks and reproducible offline contract tests are in [the React design system](../../skills/react-design-system/), [the loop provider contract](../../skills/remorswarm/references/loop/provider-contract.md) and [the responsive replay tests](../../tests/test_loop_responsive_ui.py).
