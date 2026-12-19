---
paths:
  - "apps/api/src/domains/{conversations,chat}/**"
  - "apps/api/src/infrastructure/streaming/**"
  - "apps/api/src/infrastructure/cache/user_channel.py"
  - "apps/api/src/domains/agents/api/**"
  - "apps/api/src/domains/agents/services/past_exchanges.py"
  - "apps/api/src/domains/agents/services/orchestration/person_message.py"
  - "apps/api/src/infrastructure/llm/message_view.py"
  - "apps/web/src/lib/chat-{merge,sync}.ts"
---

# Conversations, turns and what was said

`ADR-NNN` means `docs/architecture/ADR-NNN-*.md`. Each line says what to know before changing this area; read the named document before designing there. Claude Code loads this file when a session reads, writes or edits a file its paths cover.

- **A model reads when each message was written** (ADR-381): the person's message carries its instant (`message_view.WRITTEN_AT_KEY`, set by `orchestration/person_message`), ONE door renders it (`with_written_at`, `written_prefix`), and a new reader of the conversation stamps it and says what a stamp is; the four extractions read their present (`present_label`) and their stamps in the person's zone, an offset-less deadline being the person's wall time.
- **What was said is kept beyond its discussion** (ADR-416, `docs/technical/EXCHANGE_HISTORY.md`): a COPY with no key to the discussion, written by the archive's ONE door (`conversations/exchange_history.record_exchange`), in its transaction, behind a savepoint. Whoever archives an administration notice says so; age alone erases it (the person's own count), or the person, or the account — never a reset. Its owner reads it through ONE door (`conversations/exchange_listing`), whatever its switch says, the journal a period through `conversations/exchange_period`; no act stands on one exchange.
- **What was said is found and recalled, never as a fact** (ADR-417): ONE search statement over what the chat shows and what the history alone holds (`conversations/discussion_search`), each message once; a turn recalls earlier exchanges with the vector it already has (`conversations/exchange_recall`, `agents/services/past_exchanges`), dated and attributed, the answer of a turn that CONSULTED a capability left out. A history switched off is read by no search and no turn: the statement joins the switch.
- **A permanent Main and isolated annexes** (ADR-378, `docs/technical/SECONDARY_CONVERSATIONS.md`): every act names ONE immutable target (`ConversationRef`); a turn holds its execution through `owned_execution` (`infrastructure/streaming/run_admission.py`) and a writer asks `current_run_authority()`, never a discussion id of its own. A reset or a delete is one SQL transition with a receipt (`conversations/lifecycle.py`).
- **Words written while LIA works wait their turn** (ADR-384, `docs/technical/WAITING_MESSAGES.md`): the server keeps them, one per discussion; every run's driver declares its end (`RunAuthority.end`), the close writes it and settles what waited under the owner lock; only a normal end sends them (`agents/api/waiting_departure`), never as a question's answer. One the person JOINS to a ReAct answer is read at the loop's next model call, shown after where it arrived, never written to `messages`, folded into the question at the exit (ADR-385).
- **The chat follows the server without a reload** (ADR-320): `archive_message`, the ONE door, arms a signal that leaves on the session's `after_commit` (`conversations/sync_signal.py`); the person's channel has one name (`infrastructure/cache/user_channel.py`); the thread is MERGED, never replaced (`lib/chat-merge.ts`, `lib/chat-sync.ts`); a notification never builds its own bubble.
