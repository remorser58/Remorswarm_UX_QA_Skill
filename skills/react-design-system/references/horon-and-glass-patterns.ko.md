# Horon 디자인 시스템 및 Expo Glass Effect 아키텍처

## 목차

- [1. 토큰 정본 및 `@theme static` 컴파일러 잠금](#1-토큰-정본-및-theme-static-컴파일러-잠금)
- [2. 13단계 타이포그래피 및 플랫폼 모드](#2-13단계-타이포그래피-및-플랫폼-모드)
- [3. Base UI v1 (`useRender`, `Drawer` 바텀 시트, `Tabs.Indicator`)](#3-base-ui-v1-userender-drawer-바텀-시트-tabsindicator)
- [4. 웹 LiquidGlass, Veil 및 `.touch-slop` 재질 명세](#4-웹-liquidglass-veil-및-touch-slop-재질-명세)
- [5. Expo Glass Effect (`expo-glass-effect`) 네이티브 패리티](#5-expo-glass-effect-expo-glass-effect-네이티브-패리티)
- [6. 모션 유틸리티, 디스클로저(`motion-reveal`/`motion-swap`) 및 동작 줄이기](#6-모션-유틸리티-디스클로저motion-revealmotion-swap-및-동작-줄이기)
- [Sources](#sources)

## 1. 토큰 정본 및 `@theme static` 컴파일러 잠금

2026-12-04 확인한 태그는 v0.1.23, 커밋은 fc0d92ac20468cdc949aea7b7e568049fe2251ba입니다. 비공개 워크스페이스 매니페스트 버전은 0.0.0이고 React·토큰 패키지는 각각 0.1.0입니다. 문서 사이트는 웹 컴포넌트와 생성된 토큰 CSS를 쓰고 웹·Expo는 토큰 정본을 공유합니다. React 패키지는 비스타일 Base UI에 의존합니다. Storybook과 독립 Motion은 이 스킬이 선택한 구현 방식입니다. [저장소](https://github.com/horon-ai/design/blob/fc0d92ac20468cdc949aea7b7e568049fe2251ba/README.md) · [React 매니페스트](https://github.com/horon-ai/design/blob/fc0d92ac20468cdc949aea7b7e568049fe2251ba/packages/react/package.json) · [토큰 매니페스트](https://github.com/horon-ai/design/blob/fc0d92ac20468cdc949aea7b7e568049fe2251ba/packages/tokens/package.json)

PolyForm Strict 1.0.0은 비상업적 목적의 제한적 사용을 허용하고 배포·변경·파생 작업 권리는 부여하지 않습니다. 레이어 관계만 독자적으로 관찰하고 토큰 값·컴포넌트·자산·문구는 대상 제품에 맞게 별도로 설계합니다. [라이선스](https://github.com/horon-ai/design/blob/fc0d92ac20468cdc949aea7b7e568049fe2251ba/LICENSE)

라이트·다크에서 한 시맨틱 역할을 먼저 확인한 뒤 제품·생성 CSS·Storybook이 같은 토큰 정본을 읽도록 합니다. 일반 목록은 글자 위계와 행 간격·구분선으로 정리하고 포커스 표시를 보존합니다.

## 2. 13단계 타이포그래피 및 플랫폼 모드

저장소 README는 플랫폼별로 조정하는 타이포 스타일 13개를 설명합니다. 대상 제품에서는 실패 당시 글자 크기·행간·실제 본문 폭을 측정합니다. 긴 한국어 레이블을 포함해 작은 화면과 데스크톱에서 같은 역할을 비교하고 제품 토큰과 줄바꿈 전후를 기록합니다.

## 3. Base UI v1 (`useRender`, `Drawer` 바텀 시트, `Tabs.Indicator`)

설치된 Base UI 프리미티브를 직접 사용합니다. 중앙 오버레이가 모바일 바텀 시트로 바뀌어도 트리거·접근 가능한 이름·닫은 뒤 포커스 복귀를 유지합니다. 탭은 동작 줄이기에서도 선택 항목이 분명해야 합니다. 이 스킬의 독자적인 디스클로저와 키보드 스토리로 같은 원칙을 확인할 수 있습니다. [Base UI 합성](https://base-ui.com/react/utils/use-render)

## 4. 웹 LiquidGlass, Veil 및 `.touch-slop` 재질 명세

반투명 오버레이에는 읽기 쉬운 컨트롤과 식별 가능한 경계를 가진 불투명 대체 표면을 제공합니다. 일반 설정 행과 본문 섹션은 평평하게 유지합니다. 터치 환경에서는 가상 요소와 이웃 버튼이 겹치는지 경계에서 확인합니다. 고정 표면에 인셋을 적용하고 열린 상태에서 표시한 컨트롤의 좌표를 측정합니다.

## 5. Expo Glass Effect (`expo-glass-effect`) 네이티브 패리티

Horon README는 공용 역할을 읽는 별도 Expo 구현을 설명합니다. 네이티브 앱이 범위에 있으면 실행 중 API 사용 가능 여부와 투명도 줄이기 설정을 확인합니다. 조작부·텍스트와 장식 배경을 분리하고 단색 대안을 제공한 뒤 실제 기기 화면에서 확인합니다. 웹 경로 결과는 웹에만 적용합니다. [Expo glass effect](https://docs.expo.dev/versions/latest/sdk/glass-effect/)

## 6. 모션 유틸리티, 디스클로저(`motion-reveal`/`motion-swap`) 및 동작 줄이기

전환 효과는 전용 모션 레이어에 둡니다. 동작 줄이기에서도 내용이 보이고 키보드로 조작할 수 있어야 하며, 닫으면 트리거에 포커스가 남아야 합니다. 스토리와 제품 경로가 같은 프리미티브로 이 순서를 재현하게 합니다. [Storybook 규칙](../rules/base-ui-motion-and-storybook.ko.md)

## Sources

> 확인 2026-11-26.

| 근거 항목 | 출처 |
|---|---|
| Horon `@theme static` 생성기, `globals.css`, `tabs.tsx`, `bottom-sheet.tsx`, `use-active-indicator.ts`, `@horon-ai/expo` `glass-surface.tsx` | <https://github.com/horon-ai/design> |
| Base UI v1 `useRender`, `mergeProps`, `data-starting-style` / `data-ending-style` | <https://base-ui.com/react/utils/use-render> |
| `expo-glass-effect` 컴포넌트, 런타임 체크(`isGlassEffectAPIAvailable`, `isLiquidGlassAvailable`), `opacity: 0` 제약 | <https://docs.expo.dev/versions/latest/sdk/glass-effect/> |
