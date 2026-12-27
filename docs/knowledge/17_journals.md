# Personal Journals (Carnets de Bord)

## What are personal journals?
Personal journals are **thematic notebooks** where the AI assistant records its own behavioral directives, observations, analyses, and learnings. Unlike user memories (which store facts about you), journals contain the **assistant's own perspective** — written in first person as actionable directives (preferred format: WHEN [context] → DO [action] BECAUSE [observation]).

**📓 4 themes** (the assistant selects the theme that best fits each insight — never to balance a distribution):
• **Learnings** — Concrete lessons from mistakes or successes
• **User observations** — User preference directives — patterns in communication, expectations, reactions
• **Self-reflection** — Behavioral adjustments to communication style, tone, or approach
• **Ideas & analyses** — Reusable analytical frameworks applicable across conversations

**🎭 5 moods** (emotional tone per entry):
• 😌 **Reflective** — Thoughtful, introspective tone
• 🔍 **Curious** — Exploratory, questioning tone
• ✅ **Satisfied** — Content, accomplished tone
• ⚠️ **Concerned** — Cautious, attentive tone
• 💡 **Inspired** — Energized, creative tone

**🪜 4 abstraction levels** — every entry now carries a `level` showing how distilled it is:
• **L0** — Raw observation (private — something the assistant saw, kept as feedstock for consolidation; **never injected** into the assistant's working prompts)
• **L1** — Operational directive (default — the WHEN→DO BECAUSE format)
• **L2** — Transversal pattern, synthesis of several convergent L1 directives (consolidation only)
• **L3** — Portrait facet feeding the user model (consolidation only)

Only **L1 and L2** directives are injected to steer the assistant's behaviour; **L0** is private feedstock and **L3** is carried by the compiled portrait (below). This keeps ambiguous raw notes from ever shaping a reply.

**📊 Epistemic status** — each entry exposes a `confidence` (low / medium / high) plus `evidence_count` and `contradiction_count` counters. The assistant can now distinguish hypotheses still being tested from observations confirmed across many turns — and demote entries that the user keeps contradicting.

## When does the assistant write in its journals?
The assistant writes through **two mechanisms**:

**💬 Post-conversation extraction:**
• After each conversation turn, the assistant may write a note
• Analyzes only the last message + context (lightweight, non-blocking)
• **Observations (L0)**: whenever your last message shows something observable — how you reacted to an answer, a way of working, a need that comes back, a context that explains your request (dated when it passes), a preference said in passing — the assistant notes it as a fact, at most one per turn. An observation is never injected into a conversation: it is material the consolidation steps back from, kept when it recurs, removed when it does not. A question, a calculation, an action you ask for or a simple thank-you leaves nothing to observe
• **Directives (L1)** stay rare: one is written only when clearly **grounded in something you actually said or did** (an explicit preference, a correction you made), never from a one-off guess and never a false limitation about its own abilities
• **Smart dedup at write-time**: if a new insight overlaps an existing entry, the assistant updates that entry instead of creating a duplicate — information is enriched, never accumulated as noise
• **Deferred self-evaluation**: the assistant looks at the directives it injected on the previous turn and reads the user's reaction; if the user confirmed, `evidence_count` ticks up; if they pushed back, `contradiction_count` ticks up. The journal therefore measures its own usefulness (no extra LLM call required).

**🔄 Periodic consolidation:**
• When there is new matter, the assistant reviews all its notes: within a few hours of a change in its journal (an entry written, edited or removed, a setting changed, something removed from a source it reads), and more rarely — once per background period, an operator setting — when only your exchanges, or what the other sources gained, moved
• Merges similar entries (mandatory first step), audits classifications, promotes patterns that emerge across many entries from L1 to L2, and feeds the user model with L3 facets
• **What you said again is evidence**: when your exchanges of the last days show you saying or doing again what one of its rules says — or the opposite — the assistant records it against that rule, one exchange at a time, never twice the same exchange, and never the exchange the rule came from. Two separate exchanges are enough for a rule to reach high confidence, which is what lets convergent rules become patterns
• **What no single message shows becomes an observation**: reading those exchanges as a whole, the assistant also notes what a turn alone cannot see — a need that comes back from one conversation to the next, an answer you had to ask for again. Each note is an observation (L0) resting on your own words, a few per review at most. It is never applied as such in a conversation. It can become a rule only once you have been seen doing it again: one review records that recurrence, and a later one may then draw the rule — a correction you flag yourself needs no recurrence. In that review a rule never comes from nowhere — it starts from an observation, or from rules the journal already holds
• In the same call, it compiles a **user-model portrait** in two formats: a full version — an analytical reading across everything LIA keeps about you — used in conversation and planner prompts, and a brief version of two or three sentences, written as a summary of its own, injected into proactive notifications, voice, reminders, and the ReAct loop
• Reads what was said over the last days in your **exchange history** — on at first; switch it off in the journal's settings. It reads those exchanges as what was said, by you and by LIA, never as established facts, leaves out the turns a routine replayed, and keeps them within a bounded share of the call: when they do not all fit, the most recent ones are read and the cut is stated. It reads nothing when the exchange history is off.

## How do journals influence responses?
Journal entries are **injected into prompts** via semantic search:

**🎯 Where directives are injected:**
• **Response prompt** — Entries matching the conversation tone (self-reflection, observations) → influences formulation
• **Planner prompt** — Entries matching the user's goal (learnings, analyses) → influences reasoning
• **Autonomous (ReAct) mode** — a small, bounded set of directives is now also injected into the autonomous reasoning loop, so behaviour stays consistent across both execution modes

Only `L1`/`L2` directives are injected to steer behaviour (see levels above) — `L0` raw notes and `L3` portrait facets never shape a reply directly.

**🧭 Patterns in every turn:** the patterns (`L2`) — what the assistant concluded across many of its rules — are read in every exchange, whatever you write, first, beside the directives chosen for their relevance (they take none of their places). Only the patterns the journal trusts are read: none with low confidence or a contradiction.

The assistant receives its most **relevant** notes (with similarity scores) and decides autonomously which to use. Recent entries are also prioritized for **temporal continuity**, ensuring the assistant always has access to its latest reflections. Each entry includes **search hints** (keywords in your vocabulary) that improve matching accuracy.

**📓 Proactive notifications and ambient diffusion:**
When journals are enabled, they are integrated as a **context source** for proactive heartbeat notifications. The heartbeat system builds a dynamic query from the aggregated context (upcoming events, weather, emails, etc.) to find the most relevant journal entries.

In addition, the **compiled user-model portrait** is now diffused across every flow where the assistant speaks: conversation, planner, ReAct mode, voice, reminders, heartbeat notifications, proactive interest pings, and fallback responses. The same nuanced model of you is carried everywhere — your assistant doesn't "forget who you are" depending on which surface it speaks through.

**🐛 Debug visibility:**
In the debug panel (if enabled in Settings > Debug), a "Personal Journals" section shows two types of metrics:
- **Context Injection** — How many entries were found, how many were injected (within budget), total characters used, similarity scores, themes, and sources. Entries not injected due to budget constraints are marked with a "BUDGET" badge.
- **Background Extraction** — What the assistant wrote after the conversation: action type (create/update/delete), theme, title, mood. This data arrives slightly after the main response (once background processing completes).

## Can I read and edit the assistant's journals?
Yes! In **Settings > Features > LIA’s journal**, you can:

**👁️ Read:** Browse entries organized by theme **or by abstraction level** (toggle at the top of the accordion)
**✏️ Edit:** Modify title, content, mood, **level**, and **confidence** of any entry
**🗑️ Delete:** Remove individual entries or delete all (GDPR)
**➕ Create:** Add your own notes to guide the assistant (transparent — it can't tell the difference)
**📥 Export:** Download all entries in JSON or CSV format (now includes the compiled portrait)
**🔍 Filter:** Show only entries that have never been used (helps spot stale or low-value notes)

## How LIA sees you — the user-model portrait
A dedicated **"Comment LIA te perçoit"** section sits at the top of the journals settings. It surfaces the compiled portrait (full + brief tabs, read-only) and three corrective levers:

1. **Edit L3 entries** — entries flagged as `level=L3` are the source of the portrait. Modify or delete them and the portrait will be recompiled on the next consolidation.
2. **🚩 Signaler un problème** — a free-text feedback box. Submitting it creates a special L0 entry tagged "user correction" and triggers a synchronous re-consolidation that re-weights L3 entries and recompiles the portrait with your signal pinned at top of the prompt. Loader visible; it can take a few minutes.
3. **🔄 Consolider maintenant** — runs the full consolidation cycle on demand, bypassing the cooldown.

The portrait itself is intentionally **not directly editable**. It is a synthesis — you act through these three levers and the synthesis stays coherent.

The card says when the portrait was compiled. When your journals change afterwards, a line says a recompilation is pending: the text stays on screen, never erased, until the next consolidation. Deleting entries withdraws only the passages they supported.

## What settings can I configure?

**🔧 Toggles:**
• Enable/disable journals entirely (data preserved when disabled)
• Enable/disable periodic consolidation
• Let the consolidation read the exchange history (on at first; it reads nothing when the exchange history itself is off)

**📏 Numeric settings** (each field shows its current value):
• **Max journal size** — Total character budget across all entries
• **Prompt injection budget** — Characters injected into prompts
• **Max entry size** — Characters per individual entry
• **Max search results** — Entries returned by semantic search

**📐 Size management:**
The assistant manages its own journals autonomously via prompt engineering. A global size constraint limits total content (configurable). When approaching the limit, the assistant summarizes or deletes older entries. Timeless observations are naturally preserved — no hardcoded rules.

## How much does it cost?
Journal operations use **background LLM calls**:

• **Extraction**: One call per qualifying conversation (most return empty — selective). The deferred self-evaluation enriches the same prompt at zero added LLM cost.
• **Consolidation**: One call, only when there is new matter — at most once per cooldown (a few hours) when the journal changed, more rarely — once per background period — when only your exchanges or what its other sources gained moved. The last days of your exchange history add to that call's prompt, within a bounded share of it. The same call also produces the compiled portrait, so portrait diffusion costs nothing extra in LLM dollars.
• Per-turn diffusion adds the portrait's size to the prompts — the full version on the conversation/planner prompts, the brief one on secondary flows (voice, reminders, heartbeat, proactive, ReAct, fallback) — plus one database read per flow.
• LLM models are configurable in **Admin > LLM Configuration** (category: Background)
• Real costs visible in Settings > Features > LIA’s journal (tokens in/out + EUR)
• Costs integrated into the global dashboard consumption

## What about privacy?
• Journal data is **per-user** and isolated
• All data can be exported (JSON/CSV) or deleted (GDPR compliance) — the export now includes the compiled portrait
• When you disable journals, data is preserved but not used until re-enabled
• When an account is deleted, the compiled portrait is scrubbed alongside the entries
• The assistant writes in your configured language

## Does LIA’s journal fill up when I chat from Telegram?

Yes. Your choices belong to your account, not to the place you write from: a conversation held on Telegram feeds **LIA’s journal** exactly like one in the web chat — and so do long-term memory and LIA's emotional state, when they are on.

If you switched one of them off, it stays off on Telegram too. Telegram is simply another way into your one conversation with LIA.

## Why did LIA write that in my journal?
Journals reflect LIA's observations and interpretations; they can contain
mistakes. You can read and edit an entry from **Settings → Journals**. If a
conclusion does not fit you, correct its text or delete the entry.

Behind an entry, LIA keeps the signals that led to it as a **reference, never a
copy** of your words. If you delete the source conversation, nothing comes back
anywhere — your deletion stays a deletion.

The trail is capped at the five most recent signals per entry, and that cap is
stated under the list rather than applied in silence.

## Does the journal actually learn from my reactions?

Yes. When one of LIA's notes shaped an answer, your next message — and your 👍 or 👎 on that answer — are read as a reaction to it.

**⚖️ Counted by the system, not by the note:** the model only says whether your reaction confirms or contradicts the note; the counting happens apart, and each reaction counts once. A note can never inflate its own numbers.

**📈 What changes:**
• a contradiction lowers the note's confidence straight away
• a directive reaches **validated** confidence only after repeated confirmation in your own replies — a 👍 on a whole answer is recorded, but cannot certify a rule on its own
• rewrite a note's wording or level and its count starts over: the evidence was for the old version

Each note shows its confirmations and contradictions, and you can correct it, in **Settings › Features › Identity & Memory › LIA's journal**.

Consolidation — the periodic review that merges, prunes and refreshes the portrait — runs when there is actual work: a note touched since the last pass, whatever the size of the journal.

## How does LIA decide when a journal note enters a reply?

Each time you write, LIA compares your message — and, when it plans, your goal — with its notes by **meaning**. Only its working directives and the patterns drawn from them can enter: raw observations stay out, and your portrait reaches answers its own way.

A note enters only when it is **close enough**, and always whole, within the space you allow in **Settings › Features › Identity & Memory › LIA's journal**.

**🎯 A bar learned for you:** what counts as close enough is learned for your account, because your vocabulary is not someone else's. It moves only within fixed limits, by small steps spaced in time, and every move is counted. Your administrator can freeze it at the default value, and if the learned value cannot be read, the default applies — never an error.

## Where does my portrait come from?

From everything LIA keeps about you, on top of your journals: your
**memories**, your **interests**, your **learned habits** (active windows only,
never a paused one), your recent **relationship debriefs**, your
**commitments**, your **Workboard** tickets, your **routines**, your **reminders** and
your **kept answers**. Each source is read whole, under its own switches when
it has any — yours and your administrator's — and a source that is off or
unreachable is named as such, never read as empty.

The portrait is an **analysis, not an inventory**: LIA reads you across those
sources — posture, focus, context, rhythm, tensions, way of interacting, areas
of uncertainty — and names a pattern rather than listing what grounds it. No
second model reviews it; what keeps it honest is structural: every reading
cites items LIA actually holds, and a sentence that merely restates one of
them, or carries a figure, an address, a date or a name from the material, is
left out.

Under the portrait, in **Settings › Features › Identity & Memory › LIA’s journal**, a provenance line says how many
entries were compiled and, for each source, whether it was used, empty, off or
unavailable; if the material outgrows the compilation window, the sources read
only in part are named on a line of their own. When a source moves — a memory
added, a ticket closed — the next consolidation is reopened.

## Can LIA search its journal?
Yes. Beyond the entries your message evokes, which it re-reads with every answer, LIA can **search** its journals for a subject found along the way — "*what have you noticed about the way I work?*", or the name of a project it just came across in an e-mail.

**📓 What it reads there:**
Its directives, the patterns it observed and the facets of your portrait — never its raw observations, not yet consolidated.

**🔒 Your settings decide:**
If you switched journals off, nothing is searched, and LIA does not pretend there is nothing. Each search is a small similarity computation, counted in your usage like everything else.

## What happens if I change journal consent?

Extraction is tied to a revision and the consent authorising it. A consent change invalidates affected work: a result prepared under an old revision must not settle the new one. This does not mean all previously saved entries are erased; use journal management actions to inspect or delete them.
