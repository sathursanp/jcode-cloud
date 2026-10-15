# Jcode Cloud iOS — Web Identity Contract

Locked direction for the 2026-10 restyle: the iOS app adopts the **visual identity**
of the live jcode-cloud web (the Framer redesign deployed today). It stays a
**native iOS app**: this contract ports *style*, not layout. Nothing about
navigation structure, behavior, or the wire protocol changes.

Source of truth for the web side: `web/REDESIGN_CONTRACT.md` and the deployed CSS
(`--canvas:#090909; --accent:#0099ff; --surface-1:#141414; --surface-2:#1c1c1c;
--hairline:#262626; --grad-magenta:#d44df0; --grad-violet:#6a4cf5;
--grad-orange:#ff7a3d; --grad-coral:#ff5577`). Verified against
`http://127.0.0.1:8080/_next/static/css/*.css` on 2026-10-09.

Anything not defined here is a worker decision. Anything marked MUST is
non-negotiable and will be re-checked by the lead.

---

## 1. Tokens (iOS `Theme` names, exact values)

These are the dark values. Since the light-mode addition, the neutral and accent
tokens are dynamic (`Color(light:dark:)`); their light values match the web's
light theme (`background 0xFAFAFA`, `surface 0xFFFFFF`, `surfaceElevated 0xF2F2F2`,
`border 0xE3E3E3`, `textPrimary 0x0D0D0D`, `textSecondary 0x5C5C5C`,
`textTertiary 0x737373`, `accent 0x0077CC`). `GradientTile` always renders dark.

| Web token | iOS `Theme` name | Value | Was |
|---|---|---|---|
| `--canvas` | `background` | `0x090909` | `0x060B12` |
| `--surface-1` | `surface` | `0x141414` | `0x0D171B` |
| `--surface-2` | `surfaceElevated` | `0x1C1C1C` | `0x13222B` |
| `--hairline` | `border` (opaque) | `0x262626` | white 8% |
| `--hairline-soft` | `borderSoft` (new) | `0x1A1A1A` | — |
| `--ink` | `textPrimary` | `0xFFFFFF` | white 94% |
| `--ink-muted` | `textSecondary` | `0x999999` | white 62% |
| `--ink-faint` | `textTertiary` | `0x666666` | white 38% |
| `--accent` | `accent` | `0x0099FF` | `mint 0x3BA9F0` |
| `--accent-hover` | `accentHover` (new) | `0x33ADFF` | — |
| `--grad-magenta` | `gradMagenta` (new) | `0xD44DF0` | — |
| `--grad-violet` | `gradViolet` (new) | `0x6A4CF5` | — |
| `--grad-orange` | `gradOrange` (new) | `0xFF7A3D` | — |
| `--grad-coral` | `gradCoral` (new) | `0xFF5577` | — |
| `--success` | `success` (new) | `0x22C55E` | — |
| `--warn` | `warning` | `0xF7C873` | unchanged |
| `--danger` | `error` | `0xFF5577` | `0xFF7F72` |
| selection wash | `accentTint` | `accent.opacity(0.15)` | `mintTint` |

MUST:
- `mint`/`mintTint` MUST remain as aliases of `accent`/`accentTint` so untouched
  call sites still compile. New and rewritten code uses `accent`/`accentTint`.
  Compatibility aliases may remain for unchanged call sites. New code uses accent names.
- No hardcoded `Color(hex:)` outside `Theme.swift`. `ui_lint.py` enforces this.
- Accent blue is reserved for: links, selection, live dots, active navigation,
  progress fills, focus rings. Never decorative, never wallpaper.
- `cyan` maps to `accentHover` (`0x33ADFF`). Graph hues map to the web's four
  gradient hues: `graphViolet 0x6A4CF5`, `graphMagenta 0xD44DF0`,
  `graphOrange 0xFF7A3D`, `graphCoral 0xFF5577`.

Radii (MUST match the web scale): `Radius.small = 6`, `Radius.medium = 10`,
`Radius.large = 15`, `Radius.bubble = 14`, `Radius.pill = 999`.
`Theme.Card` and every panel use `Radius.large`. Nested cards use `Radius.medium`.

Shadows (new `Theme.Shadow`): `panel = color .black.opacity(0.4), radius 1, y 1`;
`float = .black.opacity(0.6), radius 20, y 12`.

## 2. Type

`Theme.sans` MUST stop using `design: .rounded` — use SF Pro (`.default`). The web
loads no webfont; its stack resolves to the system sans, so SF Pro *is* the
faithful mapping.

| Role | iOS spec | Web source |
|---|---|---|
| hero display | 40pt, `.medium`, tracking `-1.6` | 62–85px / 500 / -3.5px |
| page title | 32pt, `.medium`, tracking `-1.0` | 32px panel title |
| tile title | 26pt, `.medium`, tracking `-0.9` | 30–46px / 500 / -1.7px |
| section heading | 20pt, `.bold`, tracking `-0.6` | 22px / 700 / -0.8px |
| card title | 17pt, `.semibold`, tracking `-0.3` | 18px / 500 |
| body | `.subheadline` (15pt), default | 15px / -0.15px |
| dense data | 13pt | 13–14px |
| eyebrow / micro label | 11pt, `.medium`, tracking `0.9`, UPPERCASE, `textSecondary` | 10–12px / 500 / +0.08em |
| code / mono readout | `Theme.mono(12)` code, `Theme.mono(10–11)` readouts | ui-monospace 12 |

MUST: all metrics use `.monospacedDigit()` (tabular numerals). Mono is for code
and numeric readouts **only** — labels/eyebrows are sans, uppercase, tracked.
Body and captions keep semantic fonts so Dynamic Type still scales.

## 3. Components

- **PanelCard** (was `Card`): `surface`, 1px `border`, `Radius.large`, padding 20,
  `Shadow.panel`. Nested cards: `surfaceElevated`, `Radius.medium`, padding 12.
- **GradientTile**: `Radius.large` (web uses 20px; 15 keeps the iOS scale),
  content padding 24, two-ellipse radial composition from the tone's two hues,
  slow drift transform/opacity only (~32s, alternate), `prefers-reduced-motion`
  → fully static, white text. Tones: magenta (`gradMagenta`→`gradCoral`),
  violet (`gradViolet`→`gradMagenta`), orange (`gradOrange`→`gradCoral`).
  At most **one tile per screen** on phone.
- **PillButton** (primary CTA): white capsule, `#090909` text, 15pt `.medium`,
  min-height 40, press scale 0.98. Used for: send / "Interrupt + send",
  "Create a session", "New".
- **QuietButton** (secondary): transparent, 1px `border`, `textSecondary` text,
  capsule, min-height 40. Used for: refresh, Stop, Copy.
- **Activity pill** (tool calls, plan items): `surfaceElevated`, 1px `borderSoft`,
  `Radius.medium`, 11pt, min-height 31, content padding 5/9. Expanded state:
  border `borderSoft`, text `textPrimary`.
- **Turn activity toggle** ("Working · 0:33" / "Worked for 26s"): transparent
  capsule, `textSecondary` 11pt; expanded → `surfaceElevated` + `borderSoft` +
  `textPrimary`. Working state shows three 4pt accent dots pulsing (1.6s,
  staggered), reduced-motion → static dots.
- **Session row**: transparent, `Radius.medium`; selected → `surfaceElevated` +
  `border`. Live dot 8pt accent; title 15pt; path `Theme.mono(10)` `textTertiary`.
- **User bubble**: `surfaceElevated`, 1px `border`, radius 14/14/4/14 (tail
  bottom-right), 15pt `textPrimary`. The old blue gradient bubble is removed.
- **Code block**: `surfaceElevated`, 1px `border`, `Radius.medium`; head row 34pt
  min-height, border-bottom `border`, 10pt lowercase `textSecondary`; body
  `Theme.mono(12)`, padding 12/13. Syntax ramp: keyword `accent`, string
  `gradCoral`, number `gradViolet`, type `gradMagenta`, comment/punctuation
  `textSecondary`. Inline code: `surfaceElevated`, radius 4, mono 0.9em.
- **Live dot**: 8pt `accent` circle; active pulse ring 1.6s (reduced-motion →
  static).
- **Tab bar**: opaque `background` (no material/blur, no floating capsule),
  top hairline `borderSoft`, 4 items (20pt SF Symbol + 11pt label). Active =
  `textPrimary` + a 2pt `accent` indicator bar above the item; inactive =
  `textSecondary`. Still hidden on Chat (composer owns the bottom edge).
- **Inputs**: `surfaceElevated`, `Radius.medium`, `textPrimary` text; focus ring
  2pt `accent` (offset 2). Placeholder/`tint` use `accent`.
- **Empty states**: eyebrow (uppercase, `textPrimary` on tiles) + hero/tile title
  + one line of muted body + a white pill CTA. Helpful, never apologetic.

## 4. iOS-native rules (do **not** copy the web layout)

- Keep: bottom tab bar (restyled per §3), full-screen Chat, sheets with detents,
  segmented/picker controls, `List` for Settings, pull-to-refresh, swipe actions,
  context menus, haptics, Dynamic Type, VoiceOver labels/hints.
- Do **not** port: the left icon rail, the 3-column chat workspace
  (sidebar + transcript + inspector), hover states, scroll reveals, count-up
  animations, the web's hero/grid two-column composition.
- Motion budget: entry fade + 12pt rise once on mount (respect reduced motion);
  press scale; live pulses. Nothing else.
- Spacing: 16pt horizontal page margin, 16–20pt gaps between stacked panels,
  values on the 4pt grid (8/10/12/14/16/20/24). Screenshot rhythm scoring
  expects 8pt-grid vertical gaps.
- Every interactive element: ≥44pt touch target (`contentShape` where visuals
  are smaller), visible focus/selected state, accessibility label + hint.

## 5. Per-screen style checklist

- **Dashboard**: eyebrow `JCODE / OPERATIONS` + description, quiet "refresh all";
  hero panel (eyebrow + hero display + description); one magenta GradientTile
  carrying live Gateway/API status (dot + label + tabular value, `API` ring mark);
  then Usage, Token flow, Recent sessions panels (section heading + eyebrow
  detail, nested cards, accent progress bars, white "New" pill).
- **Chat**: header eyebrow `WORKSPACE / LIVE SESSIONS` + page title + connection
  pill with live dot; transcript turns with the activity toggle, activity pills,
  surface-2 user bubbles, code blocks per §3; empty state = magenta GradientTile
  (eyebrow + "Start a new thread." + white pill, suggestion chips stay as quiet
  chips); composer = surface-2 field, quiet chips row, white pill send /
  "Interrupt + send ↗", quiet "Stop".
- **Brain**: header eyebrow `KNOWLEDGE` + page title + description; search panel;
  index rows with `borderSoft` separators, folder chips (selected = accent text +
  `accentTint` wash + accent border); reader = page title + `mono` path +
  markdown; Edit/Save stays.
- **Graphs**: violet/magenta GradientTile header (eyebrow `WORKSPACE TOPOLOGY` +
  tile title + one-line description); controls panel (picker, community menu,
  search field with node count) on `surface`; canvas on `surfaceElevated` with
  4-hue node palette; selected-node card uses accent border + `Radius.medium`.
- **Settings** (new page): native grouped `List` restyled to tokens
  (`background` canvas, rows `surface`, separators `border`, section headers
  uppercase eyebrows). Entries: gear in the Dashboard header and the existing
  chat overflow menu. Sections: Connection/Servers (active dot, host:port mono,
  swipe-to-remove, "Pair new server"), Model + reasoning effort, Session
  (switch, rename, compact, new), About/Info (version, provider, tokens).
- **Pairing**: eyebrow + hero display + description, panels at `Radius.large`,
  white pill "Connect to Jcode Cloud", quiet buttons for Pair/Scan QR.

## 6. Do not change

- `ios/Sources/JCodeKit/**` — zero diffs (protocol, transport, reducers).
- `web/**` — the web is the reference.
- Behavior: keyboard-lift math in `ChatView`, streaming, reconnect, model/effort,
  swarm, session actions, search debounce, rename-while-busy gating.
- Accessibility identifiers and strings asserted by UI tests: `tab_<Title>`,
  `connection_status` (value `live`), `REMAINING QUOTA`, `PROMPT INPUT`,
  `Recent sessions`, `Search sessions`, `recent_session_*`, `token_day_*`,
  `daily_token_detail_card`, `brain_folder_*`, `composer_field`,
  `transcript_scroll`. If a redesign truly requires a change, update the UI test
  in the same commit and call it out in the report.
- Dark-only. No light theme, no theme toggle.

## 7. Verification commands

Run everything below from the box; `mac` is the SSH host with Xcode.

```sh
# 1. source discipline (box)
python3 ios/TestHarness/ui_lint.py --min 95

# 2/3. sync + build on the Mac through the shared lock helper
#      (the Mac has no flock(1); mac-run.sh rsyncs ios/ and runs the command
#      under an exclusive fcntl lock with PATH + DEVELOPER_DIR set)
/home/ubuntu/.jcode/scratch/ios-framer-identity/mac-run.sh '~/jcode-cloud/ios' '
  cd ~/jcode-cloud/ios
  xcodegen generate >/dev/null
  xcodebuild -quiet -project JCodeMobile.xcodeproj -scheme JCodeMobile \
    -configuration Debug -destination "platform=iOS Simulator,id=CEDB3579-3CBD-426E-9F60-D1CE4C640DC2" \
    -derivedDataPath .build-ios CODE_SIGNING_ALLOWED=NO build'
```

Simulators (iOS 26.1 runtime): primary `iPhone 17` =
`CEDB3579-3CBD-426E-9F60-D1CE4C640DC2`, small end `iPhone 16e` =
`1E1FCFCB-9CDA-4463-B188-645FFC413108` (no SE device exists on this Mac).
The Mac reaches the live cloud over tailnet (`100.69.126.47:8080` / `:7643`).
Deterministic scenarios use the stdlib `TestHarness/mock_gateway.py` on the Mac.
`ui_matrix.py` / `ui_metrics.py` need numpy + Pillow; the box has them, the Mac
does not — screenshot on the Mac, copy PNGs back, score on the box.

## 8. Workstream ownership

| Slice | Files | Owner |
|---|---|---|
| foundation | `Theme.swift`, new primitives, `RootView`, `AppTabBar`, `ConnectionChrome`, asset colors, AppIcon | W1 |
| chat | `ChatView`, `TranscriptView`, `EntryView`, `Composer`, `ToolCallCard`, `MarkdownText`, `SwarmInspectorSheet`, `ModelEffortPickerSheet` | W2 |
| dashboard | `DashboardView`, `DashboardPanels`, `UsagePanel`, `TokenPanel`, `TokenDetailCard`, `SessionsPanel` | W3 |
| brain/graphs | `BrainView`, `BrainDetailView`, `BrainPageRow`, `GraphsView`, `GraphCanvasView` | W4 |
| settings/pairing | `SettingsView`, `SettingsSections`, `SettingsSessionsSection`, new settings entry, `PairingView`, `ConnectionBanner`, `CloudTextFieldStyle`, `QRScannerView` | W5 |
| harness | `TestHarness/**` (scorers' palette constants, `ui_lint` radius scale, `palette_probe.py`) | W6 |

Workers MUST NOT edit files outside their slice. Anything discovered outside the
slice is reported to the lead instead.

## 9. Feature-parity audit (web vs iOS, audited 2026-10-09)

| Capability | Web | iOS today | Action |
|---|---|---|---|
| Dashboard: provider usage windows | yes | `UsagePanel` | restyle (W3) |
| Dashboard: token flow + daily series | yes | `TokenPanel` + `TokenDetailCard` | restyle (W3) |
| Dashboard: sessions list, search, create | yes | `SessionsPanel` | restyle (W3) |
| Dashboard: live gateway/server presence | live gauge + health | `StatusPill` + banners | restyle (W1/W3) |
| Chat: transcript turns + activity drawers | yes | `TranscriptView` | restyle (W2) |
| Chat: tool calls, code blocks, markdown | yes | `ToolCallCard` + `MarkdownText` | restyle (W2) |
| Chat: slash commands | yes | yes | restyle (W2) |
| Chat: model + reasoning effort picker | yes | `ModelEffortPickerSheet` | restyle (W2) |
| Chat: interrupt / stop / queued interrupts | yes | yes | restyle (W2) |
| Chat: swarm workers + plan/todos | right inspector | `SwarmInspectorSheet` | restyle (W2) |
| Chat: worker transcript inspection | worker link | "Viewing worker / back to lead" | restyle (W2) |
| Chat: attachments (images / text files) | `＋ Attach` | **missing** — `CloudSessionActionRequest` has no `images` field | **follow-up** (needs a JCodeKit change; out of this pass) |
| Chat: inline session browser | sidebar | partial: Dashboard list + Settings sessions | follow-up candidate (sessions sheet in Chat) |
| Brain: index, search, folders | yes | `BrainView` | restyle (W4) |
| Brain: reader + backlinks | yes | `BrainDetailView` | restyle (W4) |
| Brain: editor with stale-revision guard | CodeMirror + tokens | `TextEditor` + `saveBrainPage` (`staleRevision`) | restyle (W4) |
| Graphs: picker, community filter, node search | yes | `GraphsView` | restyle (W4) |
| Graphs: canvas pan / zoom / select | drag, zoom, focus | drag, pinch, tap + node card | restyle (W4) |
| Settings page | none (web has a theme toggle only) | sheet from the chat header | **build first-class page** (W5) |
| Light/dark theme toggle | yes | n/a — dark-only by contract | none |

Verdict: iOS already covers the web's feature set except chat attachments (blocked
by the client model) and an inline chat session browser. Neither blocks the style
pass; both are recorded as follow-ups for the user.

