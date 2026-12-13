# Reply to any answer Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A « Répondre » icon at the right end of every archived assistant bubble's action row sets a reply context above the composer; the server resolves the quoted message and frames it before the person's words for the model; the sent bubble shows what it answered.

**Architecture:** The browser sends `context.reply_to = {version: 1, message_id}` beside the card composition. Before the request is archived, the server resolves that row (same discussion, visible assistant answer of the account) into a `ReplyContext`; the person-message funnel writes a technical-English frame ahead of the words in the turn's HumanMessage, and the archive stamps `reply_to` (id, instant, display excerpt) on the person's row, whose content stays their words. The web composer holds one context at a time (card composition or reply), persisted with the draft.

**Tech Stack:** FastAPI, Pydantic v2, SQLAlchemy 2 async, LangGraph messages; Next.js 16, React 19, TypeScript, Tailwind v4, react-i18next, vitest, Playwright.

**Spec:** `docs/superpowers/specs/2026-12-11-reply-to-any-answer-design.md`

## Global Constraints

- No git action; work on main's working tree; other sessions' uncommitted work shares files: snapshot every file before its first edit under the plan workspace's `before/`, so the isolated diff can be produced.
- Another session runs heavy backend suites on this machine: announce any heavy run (full suites, `tsc`, Playwright) to « veille » first.
- One funnel writes the frame: `domains/agents/services/orchestration/person_message.py`. Its template lives in `prompts/v1/person_message_lines.txt` (`key|template`, read through `parse_prompt_sections`), technical English.
- The wire is strict like `CardCompositionRequest` (`extra="forbid"`, `strict=True`, `frozen=True`, `Literal[1]` version checked as an int, UUID pattern).
- The resolver is declared in `conversations/message_readers.py` (`VISIBLE_ONLY`, `TARGET`) and filters with `message_reads.visible_only`.
- Logs carry ids, flags and counts only — never the quote or the excerpt (ADR-317).
- The quote bound is a setting: default in `core/constants.py`, field in `core/config/agents.py`, `.env.example` and `.env.prod.example` entries, and the living `.env` files per `feedback_demo_env_files_always_updated` (never print a living line).
- Frontend: `ActionChipButton` for the bubble icon, `rounded-lg` controls, `focus-visible:ring-2`, unavailable = `aria-disabled` + handler guard, every string in six locales (lia-i18n skill before editing locales), metadata read through `useAnswerPart`.

## Review Focus

1. A post-turn extraction (memory, interest, journal, open loop) must not file the quoted words as the person's: the frame names LIA as its author.
2. A forged `message_id` (another discussion, another account, a person's row, a hidden row, a deleted discussion) is refused before anything is archived — Task 1 statement oracle and Task 2 ordering test.
3. A reply chosen, then the discussion reset elsewhere: the send is refused with its sentence, the words and the context stay in the composer — Task 2 error mapping, Task 4 hook test.
4. A long or card-only answer: the quote is LIA's words, whole or with its cut said — Task 1 tests.
5. Phone (390, 320): Reply stays last on its row, the band never pushes the field off screen, no horizontal overflow — Task 7 e2e.

---

### Task 1: Wire model, quote bound and server resolution

**Files:**
- Create: `apps/api/src/core/reply_context.py`
- Create: `apps/api/src/domains/agents/services/reply_context_service.py`
- Modify: `apps/api/src/domains/agents/api/schemas.py` (`BrowserContext`)
- Modify: `apps/api/src/domains/conversations/message_readers.py`
- Modify: `apps/api/src/infrastructure/llm/message_view.py` (public label)
- Modify: `apps/api/src/core/constants.py`, `apps/api/src/core/config/agents.py`, `.env.example`, `.env.prod.example`, living `.env` files
- Test: `apps/api/tests/unit/core/test_reply_context.py`, `apps/api/tests/unit/domains/agents/services/test_reply_context_service.py`

**Interfaces:**
- Produces: `ReplyToRequest` (`version: Literal[1]`, `message_id: str`); `ReplyContext` frozen dataclass (`message_id: UUID`, `written_at: datetime`, `written_label: str`, `quote: str`, `cut: bool`, `excerpt: str`); `ReplyUnavailable(ValueError)`; `REPLY_EXCERPT_MAX_CHARS = 280` (display shape, constant); `settings.chat_reply_quote_max_tokens`; `message_view.written_label(moment, zone) -> str`; `BrowserContext.reply_to: ReplyToRequest | None`; `reply_request(context) -> ReplyToRequest | None`; `async resolve_reply(db, user_id, conversation_id, request, zone) -> ReplyContext`; `async turn_reply(db, user_id, conversation_id, request, *, zone, answering_question: bool) -> ReplyContext | None`.

- [ ] **Step 1: Write the failing tests** — `test_request_is_strict` (valid; extra key, `"1"`, `2`, non-UUID each raise `ValidationError`); `test_written_label_matches_the_stamp` (`written_stamp(m, z) == f"[{written_label(m, z)}] "`); `test_resolver_reads_one_owned_visible_answer_of_the_turn_discussion` (compiled PostgreSQL statement with literal binds contains the id, the turn's `conversation_id`, `role = 'assistant'`, the hidden exclusion, `conversations.user_id`, `deleted_at IS NULL`); `test_missing_row_is_unavailable`; `test_quote_is_the_archived_model_view`; `test_quote_of_a_card_is_lia_words` (no `<` tag left, equals `words_of(LIA, content)`); `test_long_quote_is_cut_and_says_so` (bound 50 → `cut` and `count_external_tokens(quote) <= 50`); `test_written_label_is_the_persons_zone` (08:02Z in Europe/Paris → `Fri 11 Dec 2026, 09:02`); `test_excerpt_is_bounded_single_spaced_text`; `test_turn_reply_refuses_an_answer_to_a_question` (raises without reading); `test_turn_reply_without_request_is_none`.
- [ ] **Step 2: Run** `cd apps/api && .venv/Scripts/pytest tests/unit/core/test_reply_context.py tests/unit/domains/agents/services/test_reply_context_service.py -q --no-cov` — Expected: FAIL (modules missing).
- [ ] **Step 3: Measure the bound** on the dev archive (read-only, counts only): token counts of assistant answers' words (p50/p95/p99/max). Default = the smallest round value above p99; ruling in the ledger.
- [ ] **Step 4: Implement** the models, the label, the setting (`ge=200`, `le=20_000`), the resolver (model view when versioned, else `exchange_history.words_of`; cut by tokens; excerpt from the quote), `turn_reply`, the `BrowserContext` field, the reader declaration, the env entries.
- [ ] **Step 5: Run** the two test files plus `tests/unit -k "message_reader or log_content or env_template"` — Expected: PASS.

### Task 2: The frame, the archive stamp and the turn plumbing

**Files:**
- Create: `apps/api/src/domains/agents/prompts/v1/person_message_lines.txt` (`reply_frame|…`, `reply_frame_cut|…`)
- Modify: `apps/api/src/domains/agents/services/orchestration/person_message.py`, `…/orchestration/service.py` (`load_or_create_state`)
- Modify: `apps/api/src/core/field_names.py` (`FIELD_REPLY_TO = "reply_to"`), `apps/api/src/domains/agents/api/archive_metadata.py`, `…/api/archive_first.py`, `…/api/turn_preparation.py`, `…/api/service.py`, `…/api/error_messages.py`
- Test: `apps/api/tests/unit/domains/agents/services/orchestration/test_person_message.py`, `apps/api/tests/unit/domains/agents/api/test_reply_archive.py`

**Interfaces:**
- Consumes: Task 1's `ReplyContext`, `turn_reply`, `reply_request`, `ReplyUnavailable`.
- Produces: `person_message(text: str, reply: ReplyContext | None = None) -> HumanMessage`; `with_reply_stamp(message_metadata: dict[str, Any], reply: ReplyContext | None) -> dict[str, Any]`; `TurnStateRequest.reply`; `archive_user_message_first(..., reply=None)`; `load_or_create_state(..., reply=None)`; archived `metadata.reply_to = {version: 1, message_id, written_at, excerpt}`.

- [ ] **Step 1: Write the failing tests** — `test_plain_words_are_unchanged`; `test_reply_frame_precedes_the_words` (content == `"[In reply to LIA's message of {label}: «{quote}»]\n{text}"`); `test_cut_reply_says_its_cut`; `test_frame_bytes_are_stable` (two calls, equal content); `test_reply_stamp_is_a_new_dict` / `test_no_reply_returns_the_same_object`; `test_archived_words_stay_the_persons` (`archive_user_message_first` with a reply archives `content == words` and `reply_to` with the four keys); `test_prepare_turn_state_hands_the_reply_to_state_and_archive`; `test_reply_unavailable_is_said_in_six_languages` (`SSEErrorMessages` text per language, distinct from the generic error).
- [ ] **Step 2: Run** those files — Expected: FAIL.
- [ ] **Step 3: Implement**: the lines file and the funnel (loaded once, `.format(written=…, quote=…, tokens=…)`); the stamp builder; the plumbing; in `api/service.py` resolve with `turn_reply(…, answering_question=is_hitl_resumption)` inside the composition's `try`, before `prepare_turn_state`, logging `reply_context_resolved` (ids, `cut`, token count); the error sentence beside the composition's.
- [ ] **Step 4: Run** the new files, `tests/unit/domains/agents/prompts/test_prompt_placeholders_are_produced.py`, `tests/unit/domains/agents/api/test_archive_rows_are_stamped_guard.py`, `tests/unit -k "person_message or archive_first or turn_preparation or error_messages"` — Expected: PASS.

### Task 3: Web wire, send path and draft

**Files:**
- Create: `apps/web/src/types/reply.ts`, `apps/web/src/lib/reply-context.ts`
- Modify: `apps/web/src/lib/card-composition-draft.ts`, `apps/web/src/lib/waiting-message.ts`, `apps/web/src/hooks/useChat.ts`
- Test: `apps/web/src/lib/__tests__/reply-context.test.ts`, existing `waiting-message` and `useChat` composition tests extended

**Interfaces:**
- Produces: `ReplyToWire {version: 1; message_id: string}`; `ReplyContextDraft {message_id: string; excerpt: string}`; `replyExcerpt(content: string): string` (280 chars, plain, single-spaced); `withReplyContext(context, draft?)`; `withReplyUserMetadata(message, draft?)`; `archivedReplyToSchema` (non-strict zod: `version 1`, uuid `message_id`, `excerpt`, optional `written_at`); `retryReplyMetadata(userMessage?)`, `retryReply(message)`; draft codec carrying `{kind: 'reply'}` (empty text allowed); `SendExtras.reply`; `sendMessage(…, cardComposition?, reply?: ReplyContextDraft)`.

- [ ] **Step 1: Write the failing tests** — excerpt (markdown and HTML stripped, spaces collapsed, bound); `withReplyContext` adds `reply_to` only when given; optimistic `metadata.reply_to`; draft round trip with empty text; an old card draft still decodes; a malformed reply draft keeps the text only; `isQueueable({reply})` is false; the stream request body carries `context.reply_to` and the optimistic user message `metadata.reply_to`; a retry resends it.
- [ ] **Step 2: Run** `cd apps/web && pnpm exec vitest run src/lib/__tests__/reply-context.test.ts <extended files>` from PowerShell — Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the same — Expected: PASS.

### Task 4: Composer context and the band

**Files:**
- Modify: `apps/web/src/hooks/useCardComposition.ts`, `apps/web/src/components/chat/ChatWorkspace.tsx`
- Create: `apps/web/src/components/chat/ReplyContextChip.tsx`
- Modify: the six `apps/web/locales/*/translation.json` (`chat.reply.context_title`, `chat.reply.remove`)
- Test: `apps/web/src/hooks/__tests__/useCardComposition.test.tsx`, `apps/web/src/components/chat/__tests__/ReplyContextChip.test.tsx`

**Interfaces:**
- Consumes: Task 3's draft type, codec and `sendMessage` parameter.
- Produces: the hook's `reply: ReplyContextDraft | null`, `chooseReply(draft)`, `removeReply()` (`onAvailableReply` undefined when disabled); `<ReplyContextChip reply onRemove />`.

- [ ] **Step 1: Write the failing tests** — `chooseReply` sets the reply, drops a composition, keeps the typed text and bumps the prefill nonce; `onCompose` and `prefillText` drop the reply; `onTextChange('')` keeps it; `removeReply` saves the draft without it; disabled refuses it; the chip shows title and excerpt, its cross is named in fr and en and calls `onRemove`, nothing renders without a reply.
- [ ] **Step 2: Run** them — Expected: FAIL.
- [ ] **Step 3: Implement**; the workspace renders the band in `compositionContext`, passes the reply to `sendComposerMessage` and `handleRetry`, and gives the list `onReply` and its availability.
- [ ] **Step 4: Run** them plus `src/components/chat/__tests__/ChatWorkspace*.test.tsx` — Expected: PASS.

### Task 5: The bubble button, the sent quote and the discussion chip

**Files:**
- Create: `apps/web/src/components/chat/ReplyButton.tsx`, `apps/web/src/components/chat/ReplyQuote.tsx`
- Modify: `apps/web/src/components/chat/ChatMessage.tsx`, `ChatMessageList.tsx`, `DiscussionActions.tsx`
- Modify: six locales (`chat.reply.action`, `chat.reply.unavailable`, `chat.reply.quote_label`, `chat.reply.go_to_original`; remove `discussions.reply`, `discussions.reply_prefill` after checking no backend generator names them)
- Test: `ChatMessage.test.tsx`, `DiscussionActions.test.tsx`, `ChatMessageList` jump test, `ReplyButton.test.tsx`, `ReplyQuote.test.tsx`

**Interfaces:**
- Consumes: Task 4's `onReply` and availability; Task 3's `replyExcerpt`, `archivedReplyToSchema`.
- Produces: `<ReplyButton available onReply />`; `<ReplyQuote metadata onJump? />`; `ChatMessageList` props `onReply`, `replyAvailable`.

- [ ] **Step 1: Write the failing tests** — an archived answer offers Reply as the last action; none while streaming, without an archived id, on a peer's relayed message; a proactive opening has one Reply, after its reactions; unavailable Reply is `aria-disabled`, keeps the focus and does nothing; clicking calls `onReply({message_id, excerpt})`; a sent reply shows its quote; the quote is a button that scrolls to and marks the loaded original, plain text otherwise; `DiscussionActions` renders no Reply.
- [ ] **Step 2: Run** them — Expected: FAIL.
- [ ] **Step 3: Implement**; Reply sits after the trace disclosure on the icon line.
- [ ] **Step 4: Run** them plus the chat folder's suite — Expected: PASS.

### Task 6: FAQ, knowledge, ADR and technical pages

**Files:**
- Modify: six locales (`faq.sections.*` chat question), `docs/knowledge/02_chat.md`, `docs/architecture/ADR-381-A-Model-Reads-When-Each-Message-Was-Written.md` (amendment), `docs/technical/HTML_CARDS.md`, `docs/technical/WAITING_MESSAGES.md`

- [ ] **Step 1:** Write the FAQ question in six languages, the knowledge paragraph, the amendment and the two technical paragraphs.
- [ ] **Step 2: Run** `task lint:i18n` and the docs instruments touched (`doc_audit`, `doc_language`) — Expected: PASS.

### Task 7: Browser journeys, the image, and the gates

**Files:**
- Create: `apps/web/e2e/smoke/chat-reply-context.spec.ts`
- Modify: `apps/web/e2e/smoke/chat-discussion-actions.spec.ts` (Reply ends the row; the reactions end just before it)

- [ ] **Step 1: Write the journey** — fr 1280 light, en 390 dark, de 320 OLED: Reply is the row's last item on Copy's line at desktop; clicking shows the band and focuses the field; typing and sending posts `context.reply_to`; the sent bubble shows its quote; the cross removes the band; keyboard only; no overflow; axe clean.
- [ ] **Step 2: Run** both specs (announced to « veille ») — Expected: PASS.
- [ ] **Step 3: Look at the image** in dev (proof account): light, dark, OLED, 390 and 320, a proactive opening, a card answer, the sent quote and the jump.
- [ ] **Step 4: Gates** — backend touched suites and guards; `task lint:frontend`; `pnpm exec tsc --noEmit --incremental false`; vitest of touched folders; a11y, react-hooks, cc and double-cast ratchets.
- [ ] **Step 5: Exhaustive inline review** of every file of the isolated diff, ledgered.
