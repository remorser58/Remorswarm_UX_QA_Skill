# Horon Design System & Expo Glass Effect Architecture

## Contents

- [1. Token Authority & `@theme static` Compiler Locking](#1-token-authority--theme-static-compiler-locking)
- [2. 13-Style Typography & Platform Modes](#2-13-style-typography--platform-modes)
- [3. Base UI v1 (`useRender`, `Drawer` BottomSheet, `Tabs.Indicator`)](#3-base-ui-v1-userender-drawer-bottomsheet-tabsindicator)
- [4. LiquidGlass, Veil & `.touch-slop` Material Specification (Web)](#4-liquidglass-veil--touch-slop-material-specification-web)
- [5. Expo Glass Effect (`expo-glass-effect`) Native Parity](#5-expo-glass-effect-expo-glass-effect-native-parity)
- [6. Motion Utilities, Disclosure (`motion-reveal`/`motion-swap`) & Reduced Motion](#6-motion-utilities-disclosure-motion-revealmotion-swap--reduced-motion)
- [Sources](#sources)

## 1. Token Authority & `@theme static` Compiler Locking

Reviewed 2026-12-04 at tag v0.1.23, commit fc0d92ac20468cdc949aea7b7e568049fe2251ba. The private workspace manifest is 0.0.0. Both React and token package manifests declare 0.1.0. The documentation site consumes the web components and generated token stylesheet. Web and Expo share the token authority. The React package depends on unstyled Base UI. Storybook and isolated Motion are this companion’s implementation choices. [Repository](https://github.com/horon-ai/design/blob/fc0d92ac20468cdc949aea7b7e568049fe2251ba/README.md) · [React manifest](https://github.com/horon-ai/design/blob/fc0d92ac20468cdc949aea7b7e568049fe2251ba/packages/react/package.json) · [Tokens manifest](https://github.com/horon-ai/design/blob/fc0d92ac20468cdc949aea7b7e568049fe2251ba/packages/tokens/package.json)

The repository license is PolyForm Strict 1.0.0. It limits permitted purposes to noncommercial use and excludes distribution and derivative works from its grant. Use original observations about relationships between layers. Choose the target product’s own token values, component implementation, assets and documentation. [License](https://github.com/horon-ai/design/blob/fc0d92ac20468cdc949aea7b7e568049fe2251ba/LICENSE)

Put semantic roles in a single token source consumed by the product, the generated CSS and Storybook. Check one role across light and dark surfaces before changing a primitive. Use typography and separation between rows to express hierarchy. Keep focus indicators visible.

## 2. 13-Style Typography & Platform Modes

The project README describes 13 typography styles with platform-specific settings. For the target, measure the actual type, line height and available line length in the failing state. Check the same role at desktop and mobile widths with realistic text, including a long Korean label. Record the product-owned token selected and the before/after wrap.

## 3. Base UI v1 (`useRender`, `Drawer` BottomSheet, `Tabs.Indicator`)

Use the installed Base UI package directly. For a responsive overlay, preserve its trigger, accessible name and focus return on dismissal regardless of whether it appears centered or bottom-aligned. For tabs, the selected item must remain evident when motion is reduced. The companion’s route disclosure and keyboard story provide a small independent example. [Base UI composition](https://base-ui.com/react/utils/use-render)

## 4. LiquidGlass, Veil & `.touch-slop` Material Specification (Web)

A translucent overlay needs an opaque fallback with readable controls and a visible boundary. Keep ordinary settings rows and page sections flat. On a coarse pointer, check the actual hit area at the edges; a pseudo-element can overlap the neighboring action. Apply insets at the fixed surface itself and measure its marked control after opening it.

## 5. Expo Glass Effect (`expo-glass-effect`) Native Parity

The Horon README describes a separate Expo implementation consuming shared roles. When a native app is in scope, check render-time availability and the reduced-transparency preference before selecting the native material. Keep content and input separate from the decorative background, provide a solid fallback and verify controls on the actual native surface. Web replay covers only the web route. [Expo glass effect](https://docs.expo.dev/versions/latest/sdk/glass-effect/)

## 6. Motion Utilities, Disclosure (`motion-reveal`/`motion-swap`) & Reduced Motion

Keep animated transitions in the dedicated motion layer. A disclosure’s text must appear, remain reachable by keyboard, and leave focus on the trigger when closed even with reduced motion. A story can replay those actions against the same primitive as the route. [Companion Storybook rules](../rules/base-ui-motion-and-storybook.md)

## Sources

> Checked 2026-11-26.

| Claim | Source |
|---|---|
| Horon `@theme static` generator, `globals.css`, `tabs.tsx`, `bottom-sheet.tsx`, `use-active-indicator.ts`, and `@horon-ai/expo` `glass-surface.tsx` | <https://github.com/horon-ai/design> |
| Base UI v1 `useRender`, `mergeProps`, and `data-starting-style` / `data-ending-style` | <https://base-ui.com/react/utils/use-render> |
| `expo-glass-effect` components, runtime checks (`isGlassEffectAPIAvailable`, `isLiquidGlassAvailable`), and `opacity: 0` constraint | <https://docs.expo.dev/versions/latest/sdk/glass-effect/> |
