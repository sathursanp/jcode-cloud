---
name: design-md-library
description: 'Library of 74 real-world DESIGN.md design systems (Spotify, Linear, Vercel, Framer, Notion, Stripe, Tesla, Nike...). Use when the user wants UI built to look like a known brand ("make it look like Linear"), wants a reference design language for a new page, or asks for a DESIGN.md. Each file is a complete design contract extracted from the live site - palette, typography, spacing, components, motion.'
---

# DESIGN.md Library

74 complete design-system documents extracted from real brand websites, from
VoltAgent/awesome-design-md. Each `DESIGN.md` is a plain-text design contract
(color tokens, typography scale, spacing, component rules, motion) that an agent
can read directly to produce UI consistent with that brand's design language.

## How to use

1. Ask the user which brand language they want (or infer it from their request,
   e.g. "build a docs site like Mintlify" -> `library/mintlify/DESIGN.md`).
2. Read the brand's file at `library/<brand>/DESIGN.md` (full index below).
3. Either copy the file into the target project root as `DESIGN.md` (it then
   acts as standing context for any agent working there), or use it directly
   as the design spec for the task at hand.
4. Follow the file faithfully: these are extracted contracts, not vibes. Where
   the target project conflicts (existing brand, accessibility), reconcile
   explicitly and say what you changed.

All 74 brands are listed in `library/INDEX.md`. Browse it whenever the user
asks "what design systems are available".

## Source

https://github.com/voltagent/awesome-design-md (re-creations inspired by the
brands' public sites; some use lightly fictionalized names, e.g. "Slacc",
"Stripi", "Shopifi"). Local copy installed 2026-10-03.
