---
name: "StockProof"
description: "Dark-first, Revolut-inspired iOS financial & inventory proof design system with crisp tabular numbers, deep indigo-to-blue gradient headers, and zero decorative clutter."
---

## Overview

StockProof is an insurance-grade inventory verification and claim-pack mobile application for Indian retail merchants. Inspired by Revolut (iOS, 2024), the interface is dark-first, card-based, and high-density, pairing deep navy surfaces with authoritative indigo-to-blue gradient headers, large tabular numbers, and crisp 1px structural borders. Every pixel serves data clarity and auditability: zero decorative icons, zero drop shadows, zero emoji, and strict 44px minimum touch targets.

## Colors

The palette preserves the exact dark-first navy ground, elevated card surfaces, indigo-to-blue header gradient, and semantic status hues specified for StockProof.

- **Ground & Surfaces:** `#0A0E1A` near-black navy ground (`background`), `#161B2E` elevated card surface (`surface`), and `#1D233A` subtle alternating row surface (`surface-elevated`).
- **Header Gradient:** `160deg` linear gradient from `#1A237E` (`gradient-start`) to `#0D47A1` (`gradient-end`).
- **Accent & Semantic Status:** `#42A5F5` (`accent`) reserved strictly for links, active tabs, and selected states. `#66BB6A` (`success`), `#FFA726` (`warning`), and `#EF5350` (`danger`) communicate adequacy, provisional/gap states, and negative/underinsured alerts.

```yaml
colors:
  background: "#0A0E1A"
  on-background: "#FFFFFF"
  surface: "#161B2E"
  on-surface: "#FFFFFF"
  surface-elevated: "#1D233A"
  on-surface-elevated: "#FFFFFF"
  on-surface-muted: "#A7AABB"
  on-surface-subtle: "#5A5E6D"
  primary: "#FFFFFF"
  on-primary: "#0A0E1A"
  accent: "#42A5F5"
  on-accent: "#0A0E1A"
  gradient-start: "#1A237E"
  gradient-end: "#0D47A1"
  on-gradient: "#FFFFFF"
  success: "#66BB6A"
  on-success: "#0A0E1A"
  warning: "#FFA726"
  on-warning: "#0A0E1A"
  danger: "#EF5350"
  on-danger: "#0A0E1A"
  outline: "#262D42"
```

## Typography

**Inter** serves as the primary UI typeface (substituting for SF Pro Display, which is unavailable on Google Fonts) across all display numbers, headings, and body copy, paired with **JetBrains Mono** for cryptographic seal hashes. All numeric figures, currency amounts in INR (lakh/crore comma formatting), dates, and table columns enforce `tabular-nums`.

Icons: Lucide

```yaml
typography:
  display-hero:
    fontFamily: "Inter"
    fontSize: 42px
    fontWeight: 700
    lineHeight: 48px
    letterSpacing: -0.02em
  display-prefix:
    fontFamily: "Inter"
    fontSize: 24px
    fontWeight: 600
    lineHeight: 28px
  display-title:
    fontFamily: "Inter"
    fontSize: 28px
    fontWeight: 700
    lineHeight: 34px
    letterSpacing: -0.015em
  headline-md:
    fontFamily: "Inter"
    fontSize: 22px
    fontWeight: 700
    lineHeight: 28px
  headline-sm:
    fontFamily: "Inter"
    fontSize: 20px
    fontWeight: 600
    lineHeight: 26px
  title-md:
    fontFamily: "Inter"
    fontSize: 16px
    fontWeight: 600
    lineHeight: 22px
  body-lg:
    fontFamily: "Inter"
    fontSize: 15px
    fontWeight: 500
    lineHeight: 20px
  body-md:
    fontFamily: "Inter"
    fontSize: 14px
    fontWeight: 400
    lineHeight: 20px
  body-sm:
    fontFamily: "Inter"
    fontSize: 13px
    fontWeight: 400
    lineHeight: 18px
  label-md:
    fontFamily: "Inter"
    fontSize: 12px
    fontWeight: 500
    lineHeight: 16px
  label-caps:
    fontFamily: "Inter"
    fontSize: 11px
    fontWeight: 500
    lineHeight: 14px
    letterSpacing: 0.04em
  label-xs:
    fontFamily: "Inter"
    fontSize: 10px
    fontWeight: 500
    lineHeight: 12px
  mono-sm:
    fontFamily: "JetBrains Mono"
    fontSize: 11px
    fontWeight: 400
    lineHeight: 16px
```

## Layout & Spacing

Mobile-first single-column fluid layout (`390px` viewport) built on a strict **8px base grid**. Screen horizontal padding is `16px`, card internal padding is `20px`, section gaps are `24px`, and inline gaps are `12px`. All interactive targets maintain a minimum height/width of `44px`.

```yaml
spacing:
  xs: 4px
  sm: 8px
  inline: 12px
  md: 16px
  card: 20px
  section: 24px
  lg: 32px
```

## Elevation & Depth

Flat tonal elevation with zero drop shadows. Hierarchy is established exclusively through background lightness (`#0A0E1A` ground to `#161B2E` card surface to `#1D233A` elevated row) and 1px hairline borders (`rgba(255,255,255,0.06)` on cards, `rgba(255,255,255,0.04)` on list dividers). Bottom tab navigation uses frosted dark glass (`rgba(10,14,26,0.85)` with `backdrop-blur`).

## Shapes

Consistent corner radii scale down from outer containers to inner elements: `24px` for pill buttons and status chips, `16px` for cards and primary full-width buttons, `12px` for secondary buttons and week chips, and `8px` for inner list thumbnails and table elements.

```yaml
rounded:
  inner: 8px
  button: 12px
  card: 16px
  pill: 24px
  full: 9999px
```

## Motion & Micro-interaction

Crisp, mechanical transitions at `200ms ease-out` with zero bounce or spring physics. Pressable cards and action buttons compress subtly (`scale(0.98)`) on active press. Only `transform`, `opacity`, and color properties animate.

```yaml
motion:
  press:
    duration: 200ms
    delay: 0ms
    timingFunction: ease-out
  state-change:
    duration: 200ms
    delay: 0ms
    timingFunction: ease-out
```

## Voice & Content Strategy

Direct, factual, and audit-ready. Sentence case for headings and actions; uppercase only for 11pt status pills and table column headers. Never use emoji or em dashes—use hyphens for date ranges (`1-22 Nov 2026`) and middots for inline metadata separators. Format all INR currency values using the Indian lakh/crore comma system (`2,50,000`, `1,84,200`) and keep all numeric figures in `tabular-nums`.

## Components

Component implementations live as individual HTML sticker sheet files in
`components/`. Each file contains the canonical, styled HTML components with
`<!-- COMPONENT: name -->` comment markers. Read each file before use.

- **Badge** → `@components/badge.html` — `badge-numeric`, `badge-dot`
- **Button** → `@components/button.html` — `button-primary`, `button-icon`, `button-with-icon`
- **Card** → `@components/card.html` — `card-elevated`, `card-action`, `card-interactive`, `card-interactive-2`
- **Table** → `@components/table.html` — `table-standard`, `table-interactive`, `table-selectable`
- **Tabs** → `@components/tabs.html` — `tabs-horizontal`, `tabs-with-icon`
