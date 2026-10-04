# jcode-cloud Premium Design Contract

Locked design direction for the 2026-10 premium UI upgrade. Every worker MUST
conform to this contract. Durable user preferences override anything here:
blue `#3ba9f0` family accents and deep navy surfaces stay; report times in EDT.

## Direction

"Software-craft instrument panel." Linear's quiet density + Vercel's crisp
chrome, expressed in the jcode blue/navy identity. Dark is the default identity;
light is a first-class derived theme, not an afterthought. Showcase motion is
permitted but every animation has a reduced-motion static fallback.

## Color tokens

Dark theme (`:root`, default identity — keep existing hue anchors):

```css
--ink: #060b12;            /* canvas (unchanged) */
--ink-soft: #0a1319;       /* raised region wash */
--panel: rgba(10, 19, 25, 0.8);
--panel-solid: #0d171b;
--panel-elevated: #111d24; /* NEW: highest surface, for popovers/overlays */
--line: rgba(131, 163, 184, 0.18);
--line-strong: rgba(131, 163, 184, 0.34);
--text: #e7eef2; --muted: #8a9ea7; --faint: #5b6f77;
--mint: #3ba9f0;           /* brand accent, unchanged */
--cyan: #6ec7ff;
--amber: #f7c873; --red: #ff7f72;
--success: #4ade80; --warn: #f7c873; --danger: #ff7f72;
/* elevation shadows (NEW) */
--shadow-1: 0 1px 2px rgba(2, 6, 12, .5);
--shadow-2: 0 4px 16px rgba(2, 6, 12, .45);
--shadow-3: 0 12px 40px rgba(2, 6, 12, .5);
--glow-accent: 0 0 24px rgba(59, 169, 240, .18);
```

Light theme (`[data-theme="light"]`) — derived, high contrast (WCAG AA minimum
on all text; target 4.5:1 body, 3:1 large/display):

```css
--ink: #f5f8fa; --ink-soft: #eef2f5;
--panel: rgba(255,255,255,.85); --panel-solid: #ffffff;
--panel-elevated: #ffffff;
--line: rgba(11, 37, 51, .12); --line-strong: rgba(11, 37, 51, .22);
--text: #0b2533; --muted: #4a6272; --faint: #7590a0;
--mint: #0977c8;           /* deepened for 4.5:1 on white */
--cyan: #0369a1;
--amber: #b45309; --red: #dc2626; --success: #15803d;
/* shadows soften: */
--shadow-1: 0 1px 2px rgba(11,37,51,.08);
--shadow-2: 0 4px 16px rgba(11,37,51,.10);
--shadow-3: 0 12px 40px rgba(11,37,37,.12);
--glow-accent: 0 0 24px rgba(9,119,200,.10);
```

Rules: never hardcode rgba colors in components; reference tokens. Accent is
never used decoratively at full saturation; glows only on interactive/live
elements (active nav, live dots, primary CTA). All other gradient/atmosphere
use ≤ .2 alpha accents.

## Type scale (display work gets larger + tighter)

| Role | Size/weight | Tracking | Use |
|---|---|---|
| display-xl | 56-64px / 600 | -2.5% | hero headline only |
| display-lg | 40px / 600 | -1.8% | page titles |
| headline | 28px / 600 | -0.6% | section heads |
| card-title | 18px / 500 | -0.4% | panel titles |
| body | 14px / 400 | 0 | dense UI (unchanged) |
| caption/mono | 10-12px mono | +0.05em | eyebrows, readouts (keep uppercase mono style) |

SF Pro Display/Text → Inter fallback chain unchanged. Dense data areas keep
current 14px; premium comes from hierarchy contrast, not inflating everything.

## Elevation ladder

0 canvas → 1 raised wash (`--ink-soft`) → 2 panel (`--panel`, hairline border,
`--shadow-1`) → 3 card-on-hover (`--shadow-2` + translateY(-1px)) → 4 popover/
overlay (`--panel-elevated`, `--shadow-3`). Radius scale: 9px controls, 12px
panels, 16px hero panels, 999px pills. Consistent; no mixed radii per element.

## Motion tokens

```css
--ease-out: cubic-bezier(0.2, 0, 0, 1);
--dur-fast: 150ms; --dur-med: 250ms; --dur-slow: 450ms;
```

- Micro-interactions: `--dur-fast`, fade/translate ≤ 6px, interruptible.
- Entry staggers: panels fade+rise 12px, 60ms stagger, once on mount.
- Scroll reveals: IntersectionObserver, threshold 0.15, once, translate 16px +
  fade over `--dur-slow`.
- Count-ups: 900ms ease-out, once per mount; respects reduced motion (static).
- Aurora: richer (2 layers, slow 30-45s drift, blue/cyan only, ≤ .3 opacity),
  static gradient under reduced motion.
- Spotlight cards: keep existing cursor-follow, tighten to `--glow-accent`.
- Hero accent: one animated gradient sweep (8s loop, blue→cyan), paused under
  reduced motion.

ALL new animation respects `prefers-reduced-motion: reduce` (existing pattern
in globals.css lines 384, 785). Under reduction: animations → none, entries →
opacity-only or static, count-ups → final value, Aurora → static, hero sweep →
static gradient.

## Theme system

- `data-theme` on `<html>`: `"dark" | "light"`. Default: follow
  `prefers-color-scheme`; user override persisted in `localStorage("jcode-theme")`.
- Inline script in `layout.tsx` `<head>` (before paint, no FOUC) reads the same
  storage and sets `data-theme` early.
- Toggle in ControlRoomShell header: sun/moon icon button, `aria-label`
  describing action, `aria-pressed` state.
- All tokens exist in both themes with same names — components never branch on
  theme in TSX.

## Voice guide (copy rewrite latitude)

Tone: technical-confident, understated, present tense. Lowercase kickers
(keep the mono-uppercase readout style for status labels — those are instrument
labels, not voice). Headlines short, declarative; no hype words (blazing,
supercharge, next-gen), no exclamation marks. Empty states are helpful, not
apologetic. Examples of the register:

- Hero: "the control room for every agent you run." (kicker: `jcode / cloud`)
- Usage panel: "every provider, one quota view."
- Empty sessions: "no sessions yet. start one from the composer."

Keep existing data vocabulary (provider names, window labels) verbatim.

## CodeMirror reskin (Brain editor)

Token-driven theme: editor background `--panel-solid`, active line
`--ink-soft`, selection `rgba(59,169,240,.25)` (light: `.15`), caret `--mint`,
gutter text `--faint`, gutter-active `--muted`, matching-bracket outline
`--mint`. Syntax colors derive from a 6-hue ramp (blue/cyan primary, amber
keyword, green string, red atom/error, violet number, muted punctuation) defined
once and mapped in both themes. No structural editor overrides; visual CSS only
via `Editor` component's theme extension, not DOM hacking.

## Worker ownership map

- Worker A (foundation): `globals.css`, `layout.tsx`, `ControlRoomShell.tsx`,
  `Aurora.tsx`, `SpotlightCard.tsx`, `CountUp.tsx`, `dashboard/*`.
- Worker B (chat): `chat/ChatWorkspace.tsx`, `chat/ChatMarkdown.tsx` (visual
  only; no state/logic changes), may ADD scoped classes; must NOT edit
  globals.css — new styles go in a new `chat.css` imported by ChatWorkspace.
- Worker C (brain/graphs/copy): `brain/*`, `graphs/*`, new `brain.css` /
  `graphs.css` same rule; copy rewrite across all pages AFTER A/B land their
  markup (coordinates via lead).

## Acceptance (all workers)

- tsc + eslint clean; no hardcoded theme colors outside token definitions.
- Every new/changed interactive element keyboard reachable with visible
  focus (`:focus-visible` ring using `--mint`).
- `prefers-reduced-motion` honored for every new animation.
- Contrast: body text ≥ 4.5:1, large text ≥ 3:1, in BOTH themes.
- Existing tests and API behavior untouched.
