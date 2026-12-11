---
name: "CampusHire Design System"
description: "Clean, trustworthy, and modern light-mode design system for CampusHire, an internship and entry-level job portal for students, recruiters, and university admins."
---

## Overview

CampusHire is an internship and early-career job portal built for college students, fresh graduates, campus recruiters, and placement administrators. The interface communicates clarity, reliability, and momentum through a crisp white canvas, deep-blue authority, and warm orange highlights for urgent deadlines and primary calls to action.

The visual style is **Corporate / Modern**: structured, accessible, and distraction-free, with generous whitespace, rounded card containers, and clear typographic hierarchy across both desktop web and mobile viewports.

## Colors

Deep Blue anchors trust, navigation, and primary actions. Warm Orange draws attention to closing-soon deadlines, profile completion progress, and key action accents without overwhelming the white reading surface. Semantic status tones distinguish application stages and moderation states clearly.

```yaml
colors:
  accent: "#F97316"
  on-accent: "#333333"
  accent-soft: "#FFF7ED"
  on-accent-soft: "#9A3412"
  success: "#15803D"
  on-success: "#FFFFFF"
  success-container: "#DCFCE7"
  on-success-container: "#14532D"
  warning: "#B45309"
  on-warning: "#FFFFFF"
  warning-container: "#FEF3C7"
  on-warning-container: "#78350F"
  info: "#1D4ED8"
  on-info: "#FFFFFF"
  info-container: "#DBEAFE"
  on-info-container: "#1E3A8A"
  light:
    primary: "#1E3A8A"
    on-primary: "#FFFFFF"
    primary-container: "#DBEAFE"
    on-primary-container: "#1E3A8A"
    secondary: "#C2410C"
    on-secondary: "#FFFFFF"
    secondary-container: "#FFEDD5"
    on-secondary-container: "#7C2D12"
    error: "#B91C1C"
    on-error: "#FFFFFF"
    error-container: "#FEE2E2"
    on-error-container: "#7F1D1D"
    background: "#FFFFFF"
    on-background: "#0F172A"
    surface: "#FFFFFF"
    on-surface: "#0F172A"
    surface-container-lowest: "#FFFFFF"
    surface-container-low: "#F8FAFC"
    surface-container: "#F1F5F9"
    surface-container-high: "#E2E8F0"
    on-surface-variant: "#475569"
    outline: "#64748B"
    outline-variant: "#CBD5E1"
    inverse-surface: "#0F172A"
    inverse-on-surface: "#F8FAFC"
  dark:
    primary: "#93C5FD"
    on-primary: "#0F172A"
    primary-container: "#1E3A8A"
    on-primary-container: "#DBEAFE"
    secondary: "#FDBA74"
    on-secondary: "#431407"
    secondary-container: "#7C2D12"
    on-secondary-container: "#FFEDD5"
    error: "#FCA5A5"
    on-error: "#450A0A"
    error-container: "#7F1D1D"
    on-error-container: "#FEE2E2"
    background: "#0B1120"
    on-background: "#F1F5F9"
    surface: "#0F172A"
    on-surface: "#F1F5F9"
    surface-container-lowest: "#090E1A"
    surface-container-low: "#1E293B"
    surface-container: "#334155"
    surface-container-high: "#475569"
    on-surface-variant: "#CBD5E1"
    outline: "#94A3B8"
    outline-variant: "#334155"
    inverse-surface: "#F1F5F9"
    inverse-on-surface: "#0F172A"
```

## Typography

**Archivo** brings geometric clarity and confident weight to headings, metrics, and navigation titles. **Lato** powers body copy, job descriptions, form labels, and table cells with open counters and effortless legibility on mobile and desktop. **Source Code Pro** is reserved for application IDs, stipend figures when tabular alignment is needed, and technical metadata.

```yaml
typography:
  display-lg:
    fontFamily: "Archivo"
    fontSize: 40px
    fontWeight: 700
    lineHeight: 48px
    letterSpacing: -0.5px
  display-lg-mobile:
    fontFamily: "Archivo"
    fontSize: 28px
    fontWeight: 700
    lineHeight: 34px
    letterSpacing: -0.25px
  headline-lg:
    fontFamily: "Archivo"
    fontSize: 28px
    fontWeight: 700
    lineHeight: 36px
    letterSpacing: -0.25px
  headline-md:
    fontFamily: "Archivo"
    fontSize: 22px
    fontWeight: 600
    lineHeight: 28px
    letterSpacing: -0.15px
  title-lg:
    fontFamily: "Archivo"
    fontSize: 18px
    fontWeight: 600
    lineHeight: 24px
    letterSpacing: 0px
  title-md:
    fontFamily: "Archivo"
    fontSize: 16px
    fontWeight: 600
    lineHeight: 22px
    letterSpacing: 0px
  body-lg:
    fontFamily: "Lato"
    fontSize: 16px
    fontWeight: 400
    lineHeight: 24px
    letterSpacing: 0px
  body-md:
    fontFamily: "Lato"
    fontSize: 14px
    fontWeight: 400
    lineHeight: 21px
    letterSpacing: 0px
  body-sm:
    fontFamily: "Lato"
    fontSize: 12px
    fontWeight: 400
    lineHeight: 18px
    letterSpacing: 0.1px
  label-lg:
    fontFamily: "Lato"
    fontSize: 14px
    fontWeight: 700
    lineHeight: 20px
    letterSpacing: 0.1px
  label-md:
    fontFamily: "Lato"
    fontSize: 12px
    fontWeight: 700
    lineHeight: 16px
    letterSpacing: 0.25px
  label-sm:
    fontFamily: "Lato"
    fontSize: 11px
    fontWeight: 700
    lineHeight: 14px
    letterSpacing: 0.3px
  mono-sm:
    fontFamily: "Source Code Pro"
    fontSize: 12px
    fontWeight: 500
    lineHeight: 16px
    letterSpacing: 0px
```

## Layout & Spacing

CampusHire uses a **Fixed-Max-Width Grid** (`max-w-7xl`, 1280px) on desktop with a 12-column responsive layout and collapses cleanly to a single-column **Fluid Grid** on mobile (`< 768px`). Student screens use a sticky top navigation bar on desktop (`Home`, `Jobs`, `Applications`, `Saved`, `Profile`) and a fixed bottom tab bar on mobile (`md:hidden`) with bottom safe-area padding on `<main>`. Recruiter and Admin screens use a persistent left sidebar on desktop and a collapsible top bar / drawer on mobile.

Spacing follows a strict `4px` / `8px` scale.

```yaml
spacing:
  gutter-xs: 4px
  gutter-sm: 8px
  gutter-md: 16px
  gutter-lg: 24px
  gutter-xl: 32px
  section: 48px
  page-margin: 24px
```

## Elevation & Depth

Hierarchy relies on **Low-contrast outlines** (`1px solid outline-variant`) paired with subtle tonal surface shifts (`surface-container-low` `#F8FAFC` for page backdrops or grouped panels, `surface-container-lowest` `#FFFFFF` for elevated cards). Interactive cards gain a crisp primary border tint on hover rather than heavy drop shadows. Modals and mobile filter sheets use a clean `scrim` backdrop with a crisp elevated white surface.

## Shapes

Cards, inputs, and buttons use approachable, modern rounded corners so the portal feels welcoming to students while staying structured for recruiters and admins.

```yaml
rounded:
  sm: 6px
  DEFAULT: 10px
  md: 12px
  lg: 16px
  xl: 20px
  full: 9999px
```

## Motion & Micro-interaction

Interactions feel crisp and responsive. Hover and focus transitions settle within `120ms`, while slide-up filter sheets and confirmation modals enter smoothly over `220ms` with deceleration. All motion respects `prefers-reduced-motion` and animates only `transform`, `opacity`, and color properties.

```yaml
motion:
  state-change:
    duration: 120ms
    delay: 0ms
    timingFunction: ease-out
  surface-enter:
    duration: 220ms
    delay: 0ms
    timingFunction: cubic-bezier(0.2, 0, 0, 1)
  surface-exit:
    duration: 150ms
    delay: 0ms
    timingFunction: cubic-bezier(0.3, 0, 1, 1)
```

## Voice & Content Strategy

- **Tone of voice:** Encouraging, clear, and straightforward. Avoids corporate jargon and buzzwords; speaks directly to students and hiring teams.
- **Capitalisation:** Sentence case for headings, form labels, and table headers; concise verb-first labels for buttons (`Apply now`, `Post job`, `Approve company`, `Save job`).
- **Terminology:** Always use `Internship` / `Full-time`, `Stipend` / `CTC`, `Application`, `Shortlisted`, `Interview`, `Selected`, `Rejected`.
- **Numbers & dates:** Use `tabular-nums` for stipends, counts, and deadlines (`₹25,000/mo`, `14 Dec 2026`, `82%`).

## Components

Component implementations live as individual HTML sticker sheet files in
`components/`. Each file contains the canonical, styled HTML components with
`<!-- COMPONENT: name -->` comment markers. Read each file before use.

- **Badge** → `@components/badge.html` — `badge-numeric`, `badge-dot`
- **Button** → `@components/button.html` — `button-primary`, `button-icon`, `button-with-icon`
- **Card** → `@components/card.html` — `card-elevated`, `card-action`, `card-interactive`, `card-interactive-2`
- **Input Field** → `@components/input-field.html` — `input-field-text`, `input-field-icon`
- **Table** → `@components/table.html` — `table-standard`, `table-interactive`, `table-selectable`
