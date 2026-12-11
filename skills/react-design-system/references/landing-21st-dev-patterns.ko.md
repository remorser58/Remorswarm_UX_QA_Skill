# 랜딩 및 소개 페이지 패턴 (`21st.dev`) 및 4단계 시각 레퍼런스 분해 가이드

## 목차

- [1. 크로스 플랫폼 레퍼런스 분해 매트릭스](#1-크로스-플랫폼-레퍼런스-분해-매트릭스)
- [2. 정량 레퍼런스 추출 시트 (2단계)](#2-정량-레퍼런스-추출-시트-2단계)
- [3. `21st.dev` 랜딩·소개 아키텍처 및 셰이더 가드레일](#3-21stdev-랜딩소개-아키텍처-및-셰이더-가드레일)
- [4. 구체적 Before -> After 무카드·무그림자 변환 레시피](#4-구체적-before---after-무카드무그림자-변환-레시피)
- [5. 랜딩 페이지 전용 Motion 안무(Choreography)](#5-랜딩-페이지-전용-motion-안무choreography)
- [Sources](#sources)

## 1. 크로스 플랫폼 레퍼런스 분해 매트릭스

2026-12-04에 확인한 공개 경로입니다. 각 관찰에는 URL·확인일·접근 한계를 남깁니다. 적용할 패턴은 대상 제품의 과업과 수정 전 관찰로 정합니다.

| 출처 | 관찰한 구조 또는 접근 한계 | 대상 제품에 적용할 때 |
|---|---|---|
| [Mobbin](https://mobbin.com/) | 개별 화면과 계정 설정 같은 순차 플로우를 구분하며 전체 플로우는 요금제에 따라 접근을 제한합니다. | 실패 직전 단계와 복구 단계를 따로 기록합니다. 썸네일만 보고 단계를 추정하지 않습니다. |
| [UIBowl](https://uibowl.io/) | UI 패턴·카테고리·MAU 필터, MAU 설명과 선택 개수가 보입니다. | 화면 폭을 바꾼 뒤에도 필터 선택과 해제 경로를 유지합니다. 인기 순위로 과업 성공을 추정하지 않습니다. |
| [Figma Design](https://www.figma.com/design/) | 변수·모드·컴포넌트·오토 레이아웃을 소개합니다. 공개 페이지에서는 대상 제품 파일을 확인할 수 없습니다. | 승인된 제품 파일의 버전·노드·크기 변경 동작·토큰 역할을 기록합니다. |
| [Dribbble](https://dribbble.com/) | 탐색 메뉴는 제품·모바일·타이포그래피 작품으로 나뉘며 채용 흐름과 구분됩니다. | 정지 화면에서 글자 위계 가설을 얻고 키보드 포커스·읽기 순서·복구는 제품에서 검증합니다. |
| Behance | 제작자는 모듈 순서와 간격을 바꿀 수 있고 사진 그리드의 처음 순서는 파일 선택 순서를 따릅니다. 공개 갤러리는 HTTP 400을 반환해 개별 작품의 전개는 확인하지 못했습니다. [레이아웃 안내](https://help.behance.net/hc/en-us/articles/360034537613-Guide-Editing-Styles-Layout) · [사진 그리드 안내](https://help.behance.net/hc/en-us/articles/360034537973-Guide-Photo-Grids) | 제품 소개에 맞는 읽기 순서를 정하고 여러 열이 한 열로 줄었을 때도 순서가 유지되는지 확인합니다. |
| [Pinterest](https://www.pinterest.com/) | 주제 검색·이미지 안에서 좁혀 찾기·공동 보드 예시 뒤에 가입 양식이 나옵니다. | 제품 자체의 주제·필터 구조만 설계합니다. 핀·보드·회원 정보는 전달하지 않습니다. |
| [21st 랜딩 카탈로그](https://21st.dev/community/templates) | 사이트 단위 템플릿에서 상세 설명과 미리보기로 이동합니다. [음성 에이전트 랜딩](https://21st.dev/@kedhareswer/templates/ai-voice-agent-landing-page)은 기능·대기시간 지표·행동 유도를 소개합니다. | 근거가 있는 제품 지표만 의사결정 지점에 배치합니다. |
| [21st Agent Elements 소개](https://agent-elements.21st.dev/docs) | 대상을 설명하고 구성 요소를 역할별로 나눈 뒤 빠른 시작과 조합 예시를 제공합니다. | 소개 화면에 사용자가 처음 완수할 행동과 랜딩으로 돌아갈 길을 두고 자체 컴포넌트로 구현합니다. |

## 2. 정량 레퍼런스 추출 시트 (2단계)

토큰이나 JSX 작성 전 아래 정량 시트를 먼저 채웁니다:

| 측정 항목 | 추출 수치 (예시) | 대상 토큰 / CSS 매핑 |
|---|---|---|
| 타입 스케일 비율 (`display-lg / body-md`) | `56 / 16 = 3.5x` (모바일 `36 / 16 = 2.25x`) | `--text-display-lg`, `--text-body-md` |
| 본문 줄 길이(Measure) | 최대 `62ch` | `max-w-[62ch]` |
| 간격 리듬 | `4px` 기본; 섹션 간격 `48px~96px` | `gap-6`, `py-16 md:py-24` |
| 표면 분리 방식 | `1px` 헤어라인 + `bg-bg-subtle` (`#f3f4f5` vs `#ffffff`) | `border-border-default`, `divide-y` |
| 모션 시간대 | 프레스 `150ms`, 팝업 `200ms`, 히어로 스태거 `<= 450ms` | `motion-press`, `HeroHeadlineReveal` |
| Coarse 터치 타깃 높이 | `>= 44px` | `pointer-coarse:h-11` / `.touch-slop` |

## 3. `21st.dev` 랜딩·소개 아키텍처 및 셰이더 가드레일

아래 수치와 섹션 순서는 설계 예시입니다. 실제 과업에서 근거가 확인된 부분만 적용합니다.

1. **텍스트 중심 에디토리얼 히어로**: 컴팩트 공지 필(글래스 또는 1px 헤어라인) -> 고대비 `display-lg`(`-0.03em`) -> 1~2줄 `body-lg` 리드 -> 주 CTA + `glass`/`link` 보조 CTA -> 로고 스트립.
2. **좌우 분할 카피 + 라이브 인터랙티브 데모**: 좌측(`lg:col-span-5`) 아이브로우, 핵심 가치, CTA 2개, `tabular-nums` 지표 3개; 우측(`lg:col-span-7`) 1px 헤어라인 또는 `LiquidGlass` 프레임 안에 배치한 라이브 React 인터랙티브 프리뷰.
3. **풀블리드 앰비언트 / 셰이더 히어로 가드레일**:
   - WebGL/Canvas 해상도 배율 상한을 `Math.min(window.devicePixelRatio, 1.5)`로 제한합니다.
   - `IntersectionObserver`로 화면 이탈 시 애니메이션 루프를 정지합니다.
   - `prefers-reduced-motion: reduce`에서는 정적 고대비 프레임을 렌더하고, 배경 위 텍스트 명도비 `>= 4.5:1`을 보장합니다.
4. **표준 섹션 리듬**: 스티키 `LiquidGlass` 탑바(`pt-safe`) -> 히어로 -> 로고 스트립 -> 탭형 인터랙티브 기능 소개(`@base-ui/react/tabs`) -> 헤어라인 지표/비교 표(`@tanstack/react-table` 또는 CSS Grid) -> 월간/연간 토글 요금제(`@base-ui/react/switch`) -> 후기 스트립 -> FAQ(`@base-ui/react/accordion`) -> 최종 CTA -> 정적 푸터(`pb-safe`).

## 4. 구체적 Before -> After 무카드·무그림자 변환 레시피

### A. 기능 그리드 (박스형 카드 -> 1px 헤어라인 매트릭스)
```tsx
{/* BEFORE (금지): <div className="grid gap-6 md:grid-cols-3">{items.map(i => <Card className="p-6 shadow-md">...</Card>)}</div> */}
{/* AFTER: 카드 0개, 그림자 0개, 1px 헤어라인 격자 */}
<div className="grid grid-cols-1 border-t border-l border-border-default md:grid-cols-3">
  {items.map((item) => (
    <div key={item.id} className="border-r border-b border-border-default p-6 md:p-8">
      <h3 className="text-title-sm text-text-primary">{item.title}</h3>
      <p className="mt-2 text-body-sm text-text-secondary">{item.description}</p>
    </div>
  ))}
</div>
```

### B. 요금제 열 (띄운 그림자 카드 -> 수직 헤어라인 열 + 톤 배경)
```tsx
{/* BEFORE (금지): <Card className="shadow-xl scale-105 border-2">...</Card> */}
{/* AFTER: 수직 1px 헤어라인 구분 + 추천 플랜에만 미세 톤 대비 */}
<div className="grid grid-cols-1 divide-y divide-border-default border-y border-border-default md:grid-cols-3 md:divide-x md:divide-y-0">
  {plans.map((plan) => (
    <div
      key={plan.id}
      className={cn(
        "flex flex-col justify-between p-6 md:p-8",
        plan.featured ? "border-t-2 border-t-text-brand bg-bg-subtle" : "bg-bg-default",
      )}
    >
      <div>
        <span className="text-label-sm text-text-secondary">{plan.name}</span>
        <div className="mt-3 text-display-md tabular-nums text-text-primary">{plan.price}</div>
      </div>
      <Button variant={plan.featured ? "primary" : "solid"} className="mt-8 w-full">
        {plan.cta}
      </Button>
    </div>
  ))}
</div>
```

### C. Vite 정제 체크리스트
`"use client"`, `@radix-ui/*`, `next/image`, `next/link`, `next-themes`를 제거하고 표준 `<img>`(`loading="lazy"`, `width`/`height`, `alt`), `@tanstack/react-router` `<Link>`, 토큰 테마 훅으로 교체합니다.

## 5. 랜딩 페이지 전용 Motion 안무(Choreography)

모든 랜딩 애니메이션은 `src/design-system/motion/primitives.tsx`에 격리합니다(`<MotionConfig reducedMotion="user">` 필수):
- `HeroHeadlineReveal`: `--ease-out-quint`(`[0.22, 1, 0.36, 1]`) 기반 마스크 `y: 16 -> 0`, `opacity: 0 -> 1`, `once: true`.
- `StaggerGroup`: 50~70ms 스태거(총 지연 `<= 450ms`).
- `SharedTabIndicator`: Base UI `Tabs.Indicator` + CSS `motion-indicator`(280ms `--ease-emphasized`).
- `ScrollReveal`: `viewport={{ once: true, amount: 0.2 }}`에서 `opacity`와 `transform`만 사용.

## Sources

> 확인 2026-11-26.

| 근거 항목 | 출처 |
|---|---|
| `21st.dev` 히어로, 애니메이션 히어로, 기능, 요금제, 셰이더, 템플릿 패턴 | <https://21st.dev/> |
| 무카드·무그림자 Base UI 변환, `LiquidGlass`, `@theme static` 통합 | `../references/horon-and-glass-patterns.ko.md`, <https://github.com/horon-ai/design> |
