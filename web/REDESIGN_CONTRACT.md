# jcode-cloud Redesign Contract — Framer Identity

Locked design direction for the full frontend rebuild on branch `redesign`.
Source of truth: `~/.jcode/skills/design-md-library/library/framer/DESIGN.md`.
Every worker conforms to this contract. No "v3" naming anywhere: branch is
`redesign`, commits are prefixed by slice (`chat:`, `dash:`, `brain:`, `shell:`).

## Direction

The app is a working artboard: pure black canvas, white display type with
aggressive negative tracking, one confident blue (`#0099ff`) reserved for
links/selection/live states, oversized magenta/violet/orange gradient spotlight
panels as living showcase tiles. CTAs are white pills on dark. Data density is
non-negotiable: this is still a control room, dressed in Framer's poster energy.

## Tokens (globals.css `:root` — dark is the ONLY theme)

```css
--canvas: #090909; --surface-1: #141414; --surface-2: #1c1c1c;
--hairline: #262626; --hairline-soft: #1a1a1a;
--ink: #ffffff; --ink-muted: #999999; --ink-faint: #666666;
--accent: #0099ff; --accent-hover: #33adff;
--grad-magenta: #d44df0; --grad-violet: #6a4cf5;
--grad-orange: #ff7a3d; --grad-coral: #ff5577;
--success: #22c55e; --warn: #f7c873; --danger: #ff5577;
--radius-sm: 6px; --radius-md: 10px; --radius-lg: 15px; --radius-pill: 100px;
--shadow-panel: 0 1px 2px rgba(0,0,0,.4);
--shadow-float: 0 12px 40px rgba(0,0,0,.6);
```

Rules: gradient spotlights appear ONLY as large atmosphere panels (hero side,
section showcases, chat empty state, dashboard hero rail) — never on buttons,
borders, or text. The accent blue is for: links, selection, live dots, active
nav, focus rings, progress fills. White pills for primary CTAs. No other accent
colors anywhere. Text on canvas is white/muted/faint only.

## Type

- Display (hero/page titles): 62-85px, weight 500, line-height 0.95-1.0,
  letter-spacing -3 to -4.5px. Font stack: "GT Walsheim", "Inter Tight", Inter,
  system-ui (GT Walsheim is proprietary; Inter Tight at 500 approximates it).
- Headlines: Inter 700, 22px, -0.8px.
- Body: Inter 15px/-0.15px; dense data stays 13-14px.
- Micro labels: Inter 500, 12px, uppercase + 0.08em tracking for eyebrows.
- Tabular numerals (`font-variant-numeric: tabular-nums`) on ALL metrics.

## Motion (maximum drama, reduced-motion safe)

```css
--ease-out: cubic-bezier(0.16, 1, 0.3, 1);
--dur-fast: 160ms; --dur-med: 320ms; --dur-slow: 700ms;
```

- Gradient panels: slow 20-40s drift/breathe (transform/opacity only).
- Page/section entrances: bold — 24px rise + fade, 80ms stagger, hero display
  type reveals with a slight upward clip-path sweep on first mount.
- Count-ups on metrics (900ms ease-out). Scroll reveals via IntersectionObserver,
  once. Hover: panels lift 2px + shadow-float; white pills scale 0.98 on press.
- WS live states (Working dots, streaming cursor) stay calm: 1-2s pulses only.
- EVERY animation has a `prefers-reduced-motion` static fallback (opacity only
  or none; count-ups render final values; gradient panels become static).

## Layout paradigm

Left icon rail (64px, canvas color, active indicator = accent bar) → panel
content. Chat: rail + session sidebar + transcript + right inspector. No
top navbar; page identity lives in a compact panel header with display type.
Gradient showcase tiles anchor: dashboard hero, chat empty state, graphs header.

## Component rules

- Primary CTA: white pill (`--radius-pill`), Inter 500 14px, black text;
  hover: `--accent-hover` is NOT used on pills (pills stay white).
- Secondary/quiet: transparent, 1px `--hairline` border, ink-muted text.
- Panels: `--surface-1` at `--radius-lg` with 1px `--hairline`; nested cards
  `--surface-2` at `--radius-md`.
- Inputs: `--surface-2`, `--radius-md`, focus ring 2px `--accent` (offset 2px).
- Code blocks: `--surface-2`, mono 13px, syntax ramp: blue keywords, coral
  strings, violet numbers, muted punctuation (6-hue max).
- Scrollbars: thin, `--hairline` thumb.

## Worker ownership (disjoint)

- shell worker: `src/app/layout.tsx`, `globals.css`, components/shell/*, rail,
  api.ts port, gateway WS client, `components/Reveal.tsx`.
- chat worker: `src/app/chat/page.tsx`, `src/components/chat/*` (incl.
  chat.css if needed; imports tokens from globals only).
- dash worker: `src/app/page.tsx`, `src/components/dashboard/*`.
- brain worker: `src/app/brain/page.tsx`, `src/app/graphs/page.tsx`,
  `src/components/brain/*`, `src/components/graphs/*`.
- Nobody edits another's files; shared primitives (Pill, Panel, Reveal, tokens)
  come from the shell worker and are listed in its first report.

## Acceptance (all workers)

- tsc + eslint + `next build` exit 0 (serial builds, NODE_OPTIONS=2048).
- Full chat parity checklist passes against the live backend.
- Every animation: reduced-motion fallback. Focus-visible on all interactive
  elements. Body text contrast >= 4.5:1 on `#090909` (white and #999 both pass;
  never use #666 for body-size text, faint is for decorative only).
- No hardcoded colors outside token definitions. No "v3" strings anywhere.
- Commits: `chat: ...`, `dash: ...`, `brain: ...`, `shell: ...` prefixes.
