---
paths:
  - "apps/web/src/components/chat/**"
  - "apps/web/src/reducers/chat-reducer.ts"
  - "apps/web/src/hooks/useChat*.ts"
  - "apps/web/src/styles/lia-cards*.css"
  - "apps/web/src/styles/__tests__/{card-shell,response-craft}.guard.test.ts"
  - "apps/web/src/lib/{markdown,rehype}-*.ts"
---

# The chat: its thread, its answers and their cards

`ADR-NNN` means `docs/architecture/ADR-NNN-*.md`. Each line says what to know before changing this area; read the named document before designing there. Claude Code loads this file when a session reads, writes or edits a file its paths cover.

- **Chat state**: `src/reducers/chat-reducer.ts` is a pure, immutable FSM (idle → sending → streaming → idle) with documented transitions and anti-race guards: no side effects in reducers, clear stale sub-state on transitions, add a reducer test for every new action.
- **The answer's Markdown keeps its plugin order** (the XSS boundary of `apps/web/CLAUDE.md`): `[rehypeRaw, [rehypeSanitize, sanitizeSchema], rehypeMathInText, rehypeRestoreDollars, rehypeKatex, rehypePhoneText, rehypeTableLabels, rehypeContactPhotos]` (+ `rehypeSearchHighlight` when a history search is active), with `src/lib/markdown-sanitize-schema.ts`.
- **Everything after sanitize (`src/lib/markdown-sanitize-schema.ts`) is sanitize-exempt on purpose**: the math-rendering stage, the visible phone text `rehypePhoneText` rewrites while preserving attributes and literal code or math content, the column names `rehype-table-labels` writes as attribute VALUES for the stacked-card layout of a narrow screen, the fixed image class `rehype-contact-photos` restores on saved contact cards, and the fixed-class search marks.
- **Math in the assistant's HTML**: `rehypeMathInText` (`src/lib/rehype-math-in-text.ts`) converts `$…$` and `$$…$$` found in the raw HTML the assistant emits into KaTeX markers, because `remark-math` only sees markdown, not the HTML blocks every answer is wrapped in; it reads only already-sanitized text and emits fixed-class `<span>`s, so the XSS posture is unchanged.
- **A REFERENCED dollar is never a delimiter**: `&#36;` (a card value drawn as itself) becomes a private-use marker in the string step, and `rehypeRestoreDollars` (`src/lib/markdown-dollars.ts`) writes a `$` back into text and attribute values: a character, never markup.
- **Every card of an answer wears ONE shell** (owner rule 2026-11-23, ADR-332 amendment): its edge, corners (`--lia-craft-radius`), paper, shadow and inset (`--lia-craft-pad`) are `styles/lia-cards-craft.css`'s alone. A family sheet composes INSIDE and declares none of them on a card (it may zero the padding to lay bands against the edge); a state is a chip, never a coloured side (guards `card-shell.guard.test.ts`, `e2e/smoke/chat-card-alignment.spec.ts`).
- **A card's MATERIAL goes through the shell's doors** (ADR-332 amendment 2026-12-12): a texture in the theme's ink, its pictures, its holes, through `--lia-card-art`, `--lia-card-cut`, `--lia-card-room-top`, declared in `styles/lia-cards-material.css` alone, under one `(forced-colors: none) and (prefers-contrast: no-preference)` query; a picture hangs on a free pseudo-element and never on a word (guards `card-material.guard.test.ts`, `e2e/smoke/chat-card-material.spec.ts`).
- **A card's motion is `styles/lia-cards-motion.css`'s alone**: opacity, translate and scale, once, nothing at rest (`e2e/smoke/chat-card-motion.spec.ts`). A card's title has ONE size, the shell door's `--lia-craft-title-size` (a step smaller on a phone's card), never a family's (owner rule 2026-11-24, ADR-332 amendment); a mail's lines start on the card's edge under its envelope, and on a phone no card indents its lines in a gutter beside an illustration (`e2e/smoke/chat-card-alignment.spec.ts`).
- **No card and no composed answer chooses a typeface** (owner rule 2026-11-24): they read in the font of the person's settings, shaped by size, weight, case and space; `font-family` is `inherit` or nothing (guards `styles/__tests__/card-shell.guard.test.ts`, `styles/__tests__/response-craft.guard.test.ts`).
- **The chat header's controls wear ONE shape** (owner request 2026-11-24): the discussion selector's 40 px and `rounded-lg`, read from `components/chat/header-chrome.ts` (`HEADER_CONTROL_SHAPE`; the neutral badges share `HEADER_BADGE_TONE`), each keeping its tone (oracle `chat-header-reachability.spec.ts`).
- **A chat answer's words run its bubble** (owner rules 2026-11-04 and 2026-11-24): the reading width is withdrawn for rendered answers and no `.lia-response` component bounds its words (`components/chat/ChatMessage.tsx`) (guards `chat-layout.guard.test.ts`, `response-craft.guard.test.ts`); FAQ answers and documents keep `max-w-reading`.
- **The chat's thread has no ceiling** (owner rule 2026-11-26, ADR-177 amendment): it runs its whole panel (`components/chat/ChatMessageList.tsx`), so its bubbles never stop following the window, and the chat's text has one size at every width: a wider window never narrows an answer, nor unwraps it as it narrows (`e2e/smoke/chat-answer-reflow.spec.ts`).
