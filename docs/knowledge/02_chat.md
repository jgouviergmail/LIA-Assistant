# Conversations

## Can I have multiple conversations at the same time?

Yes. Open the discussion badge in the middle of the chat header. **Main** receives reminders, proactive messages and the results of the routines that name no other discussion. When creation is enabled, choose **New discussion** and enter a title, or leave it empty: the discussion then takes the beginning of your first message as its title. From the list you can open, rename or delete a side discussion. Each discussion, Main included, can also be exported from that list as a Markdown file. Each discussion keeps its own history and draft. The session badge shows the tokens, cost and context of the selected discussion. Calls and meetings started or imported from a side discussion, and routines run manually from its chat, return there. If that discussion was reset or deleted, the result goes to Main. When it is not on screen, the notification says so and offers to open it. A notification for Main is named the same way while a side discussion is open.

## Which item does LIA use when I refer to a sender, a title or a position?

LIA first uses the items its answers actually showed, in the order you saw them.
If your description fits one, it uses that item and names it in the actions below
the answer. If several fit, it offers numbered options with the details that tell
them apart. Reply with a number, a distinguishing word, or a click. “None” starts a
new lookup; “cancel” stops. An unclear answer is asked about once more; another
unrelated written answer becomes your new request instead of being discarded.

A Pipeline search that would act on the first of several matches also asks which
one. Choosing a result resumes that plan on the selected item; declining leaves
that action and the steps depending on it unexecuted. LIA does not treat a search
result as your choice merely because it arrived first.

## How do I reset a conversation?
To clear a discussion's history and start over:

1. Open the discussion you want to clear
2. In the chat header, use **Reset**
3. Confirm: the dialog names the discussion

**⚠️ What is actually cleared:** every message of that discussion and the working context LIA had built from it. Its title stays and your other discussions are untouched. **An attachment you uploaded yourself** is removed once its last use is released: a file another discussion still uses stays. The action is **irreversible**. What was said in it stays in your memory’s **exchange history** if you keep one.

**✅ What is NOT deleted:** **the files LIA produced** — images, documents, browser screenshots — stay in Settings › Preferences › My generated files until their own deadline, or for good if you keep them: a file LIA made for you belongs to you, not to the conversation that happened to produce it. And what LIA learned about you lives outside the conversation and stays — your long-term memory, the rhythm and recurring requests it observed, its mark of which emails it had already read, the thresholds it adjusted for you. Each stored value declares what it is, and a reset only clears what a conversation created (a value whose family is unknown is kept, never guessed). To erase the learning too, use **Forget everything** in the settings, or delete your account.

**💡 When to reset?**
• When you completely change topics
• If LIA seems confused by previous context
• When you would rather not leave that history in the chat — to remove what was said from LIA’s records too, empty the **exchange history** in **Settings › Features › Identity & Memory › Memory**

A side discussion can also be **deleted** from the discussion list: its entry and its messages go after you confirm, and what was said in it stays in the exchange history like after a reset. Main is permanent: it can be reset, never deleted.

## Are conversations saved?
Yes, your discussions are **saved to your account**:

• **Real-time sync**: each message is recorded instantly
• **Multi-device**: open the discussion badge on another signed-in device to pick up the same history
• **Persistence**: find your discussions even after logging out

**📱 Multi-device tip:**
You can start a discussion on your computer and continue on mobile (and vice-versa).

**🗑️ Clearing is a deliberate act:** resetting clears the selected discussion's history, deleting a side discussion removes its entry, and neither happens before you confirm. In both cases, what was said stays in your memory’s exchange history if you keep one.

## How do I use line breaks in my messages?
Two keyboard shortcuts to know:

• **Enter** = Send the message
• **Shift + Enter** = New line (line break)

**💡 Practical example:**
To send a structured email, type:

Send an email to John:
Subject: Project meeting
Body:
Hello John,

I confirm our meeting tomorrow.

Best regards

Use Shift+Enter between each line, then Enter to send.

## Does LIA remember the conversation context?
Yes! LIA maintains an **intelligent context** throughout the conversation:

**🔗 Contextual references:**
• "*Show my emails from John*" → finds 3 emails
• "*Reply to the second one*" → LIA knows you're talking about the 2nd email
• "*Add Sophie in CC*" → LIA remembers the draft in progress

**📋 What LIA remembers:**
• Previous search results
• Contacts, emails, events mentioned
• Drafts awaiting approval
• The conversation thread
• **The last item you manipulated, searched for, or referenced** — so demonstratives like "*this one*", "*it*", "*delete it*" always target what you most recently talked about, even across several turns.

**💡 Tip:** Use natural references like "*the first one*", "*Mary's one*", "*tomorrow's appointment*".

**🧭 How the focus follows you:**
After you search, create, update, or even just mention an item by ordinal ("*the first meeting*"), LIA updates its internal focus to that item. Subsequent references like "*this meeting*" or "*delete it*" target the correct item — no more confusion with something you created earlier in the conversation.

When LIA asks you to validate a modification (meeting, contact, task), the preview is structured in two clear blocks: **Changes** (only the fields that actually change, shown as old → new) and **Full details after update** (the complete post-update snapshot).

**✅ What you approve is what gets executed:**
When you review a draft (email, event…) and ask for changes ("*add a polite closing*", "*sign with my name*"), each revised version appears in its **own chat bubble**, and the content you finally confirm is **exactly the last version displayed** — edits are applied once and never silently re-generated at confirmation time. The same guarantee applies to bulk confirmations: the list of items you approve (optionally refined with a filter like "*keep only this week's*") is exactly the list that gets processed. If your modification request is ambiguous, LIA shows you its clarification question alongside the re-presented draft. And "sign with my name" uses the first name from your profile — no placeholder, no invented name.

**🎯 It quotes what it read, not what it remembers:**
• When a message needs no tool call, LIA re-anchors on the entities it actually retrieved in the previous turns (an appointment time, a contact, a place) instead of paraphrasing its own earlier wording
• Those entities are age-bounded and never override data fetched for the current message
• If a detail was never retrieved, LIA says so rather than producing a plausible value — an honest "I don't have that" beats a convincing mistake

## Does LIA know when I wrote each message?
Yes. Each of your messages keeps the moment you wrote it, in your time zone, and LIA reads
it with the message. If you write "*I have the dentist tomorrow at 10*" on a Tuesday and
come back on the Friday, LIA knows that this "tomorrow" was the Wednesday and that the
appointment is behind you. The same goes for the analysis of your request, for the summary
that replaces a long conversation (`/resume`), and for a phone call from LIA, which knows
when your last exchanges took place. Nothing changes on screen: it is what LIA reads.

## Why does LIA sometimes take time to respond?
Response time varies based on your request's complexity:

**⚡ Fast responses (1-3 seconds):**
• Simple conversation questions
• Weather information
• Wikipedia searches

**⏱️ Medium responses (3-10 seconds):**
• Searching your emails
• Calendar consultation
• Contact search

**🔄 Longer responses (10-30 seconds):**
• Creating complex emails
• Combined multiple searches
• Actions requiring multiple steps

**💡 Visual indicators:**
During processing, you see each step in real time as it happens. Steps accumulate vertically:
• *🔮 Consultation de la boule de cristal...* (random fun phrase during initial analysis)
• *📋 Planning actions...*
• *✅ Validating plan...*
• *📅 Retrieving events...*
• *🌤️ Fetching weather...*

The first step shows a random witty phrase for a touch of personality, while subsequent steps display descriptive progress labels. Steps accumulate as the pipeline progresses — routing, planning, validation, tool execution — then disappear when the response starts streaming. In ReAct mode, you also see which specific tool is being called.

The display itself is alive: past steps dim while the current one gently pulses, a caret blinks at the end of the text while the answer streams, and the "typing" animation changes shape from one response to the next. If you switch to another tab while LIA works, the tab title alternates with "✦ LIA is writing…" so you know when to come back. All of it respects your system's reduced-motion preference.

On an empty conversation, LIA greets you according to the time of day — ☕ in the morning, 👋 during the day, 🌛 in the evening, and 😴 at night while it consolidates its memories. And on the other dashboard pages, a small floating companion keeps LIA present: it rests as the current mood, starts "thinking" when a background run is working, and shows a badge when notifications are waiting — click it to jump back to the chat.

## What does it mean when LIA says it could not do something?
It means the system **knows** a capability was unavailable and is telling you exactly which one — never a guess.

**What LIA will say:**
• The **specific capability** that could not run (reading your calendar, sending an email…)
• **Why**, at the level that matters to you: not connected, not authorized, a limit reached, a detail missing from the request
• **What would unblock it**, once, calmly — usually a connector to reconnect in Settings

**What LIA will never say:**
• That *nothing* is configured, when only one capability was affected
• That **you** did something wrong — the fault may well be on our side, and from where the answer is written that is indistinguishable
• A made-up result presented as if the step had run

**Partial results are shown as partial.** When one capability fails while another works, LIA presents what it did obtain and names what was missing, instead of announcing a total failure.

**And a refusal is never announced when something did work.** Internally, a plan can be flagged by the validator and still run correctly — the value that bothered the validator is brought back within the allowed range before execution. A failure is reported only when a capability genuinely produced nothing, so a working request is never described as a blocked one.

## How do I get better results with LIA?
Here are the **best practices** for communicating with LIA:

**✅ Be specific:**
❌ "*Find an email*"
✅ "*Find emails from Peter about the budget*"

**✅ Give context:**
❌ "*Send an email*"
✅ "*Send an email to mary@example.com to confirm the meeting tomorrow at 2pm*"

**✅ Use specific dates:**
❌ "*The meeting the other day*"
✅ "*The meeting on January 15*"

**✅ Proceed step by step:**
For complex tasks, break down into multiple requests.

**✅ Check previews:**
Before approving an email or modification, carefully review the preview.

## How do I attach photos or documents to my messages?
Three ways to attach files:

**📎 Paperclip button:**
Click the **📎** button to the left of the input area to browse your files.

**🖱️ Drag and drop:**
Drag files directly from your file explorer into the input area. A clear landing zone appears over the composer — "Drop your images or documents here".

**📋 Paste from the clipboard:**
Press **Ctrl+V** (Cmd+V on Mac) with a screenshot, an image or a document in the clipboard: the file is attached through the exact same pipeline as the paperclip (same limits, same preview). Pasting text together with a file keeps both — the text lands in the input while the file uploads.

**📁 Accepted formats:**
• **Photos** (JPEG, PNG, GIF, WebP, HEIC) — automatically compressed
• **Documents** (PDF, Word, Excel, PowerPoint, OpenDocument, RTF, EPUB, CSV, Markdown, HTML, JSON, XML, plain text) — text is automatically extracted

Thumbnails are displayed in the conversation. Click a thumbnail to enlarge it. LIA can analyze the visual content of images and the text of documents to answer your questions.

**💡 Limits**: maximum 5 attachments per message, 10 MB per image, 20 MB per document.

**From a knowledge space:** when your knowledge spaces are on, the **+** button becomes a menu: pick **Document from a knowledge space** to attach a copy of a document already indexed — a paused space included (see the next question).

## Can I attach a document from one of my knowledge spaces to a message?

Yes. The **+** button of the composer opens a menu when your knowledge spaces are on: **Attach a file** (the classic picker) and **Document from a knowledge space**.

**What the picker shows:**
- first **your spaces**, each with the number of its indexed documents — **a paused space included**, named and badged, never hidden
- choose a space to list **its documents** and search them by name; **All spaces** goes back
- or type a name right away to search **every space at once**, the space beside each document
- a selection kept from one space to the next, bounded by the room left in the message
- a document whose **original is lost** is shown with its reason, but cannot be ticked (see « Original lost » in the knowledge spaces questions)

**What happens when you attach:**
- a **copy** of the document joins the message, exactly like an upload — the space, its index and its file are never touched
- its text is extracted through the knowledge spaces' pipeline (fifteen formats: PDF, Word, Excel, PowerPoint, EPUB…), not only PDF
- a conversation reset removes the copy, never the document of the space

**When to use it:** to ask about one precise document without activating a whole space, or to read a document of a space you keep paused.

**📁 Your files too:** where the Tools are on, the **+** also offers **File from your storage (Files)**, right after the knowledge spaces: your Google Drive or OneDrive opens at its top, a folder opens in the list (the way back names where you stand), and typing searches the whole drive. A copy of each file you pick joins the message like an upload — the drive is never touched. A picture, a document whose format the chat reads, or a Google document whose first export format it reads can be ticked; any other file is listed with its reason (not read by the chat, or not leaving the drive). With no drive connected, the picker says so and offers to open the connectors. The entry is not offered while the administrator has switched the attachments or the Tools off.

## What is the /resume command?

The **/resume** command triggers **intelligent context compaction**:

**What it does:**
• Summarizes old conversation history using AI
• Preserves critical identifiers (names, emails, IDs)
• Keeps your own messages word for word (the most recent ones, within a limit)
• Frees up context window space for longer conversations

**When to use it:**
• When your conversation has been going on for a long time
• When LIA seems to lose track of earlier context
• When you want to "reset" the context without losing important information

**How it works:**
1. Type **/resume** in the chat
2. LIA summarizes old messages into a concise recap
3. Recent messages are preserved intact
4. LIA confirms the compaction with a brief summary

**💡 While compaction runs:**
• A **toast** appears at the top of the screen reading *"Summarizing the conversation…"*
• The input area is **locked** automatically while the summary completes
• When done, the toast morphs into a confirmation *"Conversation summarized — N tokens freed"*
• If the summary cannot complete (LLM outage, timeout), an **explicit fallback** cleanly truncates the older history with a visible notice rather than a silent loss

**📊 Persistent indicator:** A discreet pill in the chat header (next to the search box) continuously shows your *tokens/threshold* usage as a coloured ring — you can see at any moment when the next compaction will fire.

**💡 Note:** Compaction also triggers automatically when the conversation becomes very long. The /resume command lets you force it at any time. If the model refuses a request because the conversation no longer fits its context window, LIA summarises the older messages and answers your request again — once, and never when an action was already carried out in that turn, so nothing is done twice. If that is still not enough, LIA tells you to type /resume or to continue in a new discussion.

## What are the Pipeline (🔀), ReAct (⚡) and automatic (🧭) modes?

LIA offers three execution modes, chosen in the menu in the chat header (its icon shows the current mode):

**🔀 Pipeline mode (default)**
LIA plans all steps upfront, validates them, then executes tools in parallel. This is the **fastest and most economical** mode: it consumes 4 to 8 times fewer tokens than ReAct mode.

**⚡ ReAct mode**
LIA reasons step by step: it calls a tool, analyzes the result, then autonomously decides what to do next. More **adaptable and autonomous**, but consumes significantly more tokens.

**🧭 Automatic mode**
LIA chooses for you, request by request. A request one plan can finish runs in Pipeline; anything that needs reasoning step by step runs in ReAct — an action to confirm, something to do for each item of a list, a skill, a reference to an earlier answer, a figure to work out from your data, results to cross-check, open-ended work, someone only one of your items names in its text (the person your ticket says to call). In doubt it picks ReAct: a complete answer comes before a fast one. For work handled by Pipeline or ReAct, a small badge next to the time names the engine, both when the reply finishes and in the history. A purely conversational answer has no badge. The chosen engine stays the same through a confirmation, even if you change modes while it waits. Without a decision model on your instance, the automatic mode always uses ReAct; with ReAct switched off, always Pipeline — the menu says so before you choose.

**💡 When to use which mode?**
• **Automatic (🧭)**: when you would rather not choose — on average it sits between the two in speed and cost.
• **Pipeline (🔀)**: for most requests — emails, calendar, weather, contacts, tasks...
• **ReAct (⚡)**: for exploratory research, complex multi-step questions, or when you need LIA to adapt in real time to results.

**⚠️ Cost warning:** ReAct mode consumes 4 to 8× more tokens. Reserve it for requests where the added value justifies the extra cost.

**🎯 Judged on its result:** in ReAct, LIA checks that each result really answers the question — the right day, the right place, a complete list —, changes source in front of an obstacle, then tells you what it could not obtain and what it tried. A fact that came from another source carries that source.

**🎫 Tickets, scheduled actions and Telegram:** a ticket and a scheduled action offer the same three modes, and a message you send on Telegram follows the mode you chose.

### ReAct details and exchange rhythm

**🎯 Precise values, clean turns** — in ReAct mode, each conversation turn starts from a clean slate (data from a previous request never reappears in the next answer), and the assistant fetches exact values from your data before acting: asking for directions to a contact looks up their precise address in your address book rather than settling for an approximation remembered from earlier conversations.

**🛡️ Sensitive actions are confirmed in both modes** — sending, replying to or forwarding an e-mail, and creating, modifying or deleting an event, a contact, a task, a reminder, a file or a label shows a confirmation card and is only carried out **after you approve it** (you can also edit or cancel). A few gestures that affect nobody else and are undone in one click run without a card: applying or removing a label, completing a task, keeping, editing or trashing a draft in your mailbox, switching a light on or off, and an e-mail to yourself. The rule is the same in Pipeline and ReAct mode.

**⏱️ Honest time budgets** — a ReAct turn counts thinking time and tool-work time separately, each with its own bound, so a single long delegation (a sub-agent, an iterative MCP task, a browser run) can never consume the whole turn. The deadline is measured on compute time: waiting for your approval never eats into it, and a timeout caused by a slow external tool is attributed to that tool, not reported as the assistant cutting you short.

**🎯 Judged on its result** — in ReAct mode, LIA checks that each result really answers your question — the right day, the right place, a complete list — and treats a result that answers another question as an obstacle, exactly like an error. In front of an obstacle it climbs a short ladder: the same call corrected (an exact date, a wider window, a relaxed search), then another source, which it names as such (« Source: web search (fallback) »). Whatever it still could not obtain is listed at the end of the answer with what it tried, never dropped in silence. When the draft declares such a gap, the loop takes one bounded recovery pass to try the rungs it has not tried yet; a turn with nothing missing takes no pass and costs nothing more. Relative dates — « tomorrow », « next Saturday » — become an exact date before any tool is queried, in every language, and a tool that cannot read a value refuses it instead of silently replacing it.

**🎚️ Your exchange rhythm** — how a ReAct turn prepares its requests is yours to choose, in **Settings › Preferences › Personalization › Usage preferences**. With **frequent exchanges**, LIA keeps every tool at hand, places the turn's context after your question and drops the history by whole blocks of turns, so the provider re-reads the previous turn from its cache at a reduced rate: the first message costs a little more, the next ones much less. With **occasional exchanges**, it picks the tools each question needs, or lets the model load them on demand when it allows it, at a cost that does not depend on the gap between two messages. Frequent exchanges need an AI model that can take all of LIA's tools: when LIA cannot give the model your administrator set for ReAct mode all its tools at once and that model cannot load them on demand, the option is greyed out and says so, and your turns run as occasional exchanges until a model that can is chosen. Within one turn, the history the model sees never shifts, however many tools the turn calls.

## How do I copy a message or code, and are math formulas rendered correctly?

The chat has several useful finishing touches:

**📋 Copy button on messages and code**
- Hover over a LIA reply, or tap it on a phone → its icons appear beneath it (Reply, copy, keep, share, download, your feedback); tap it again, tap elsewhere or press Escape to hide them. With the keyboard, they appear as soon as the Tab key reaches them. What a turn did, and the buttons a message asks you to choose from, stay in sight
- Hover over a code block → a "Copy" button appears
- Text is copied as-is to your clipboard, with visual confirmation

**📤 Share or download an answer**
- Two icons sit next to the Copy button at the bottom of every answer
- **Download** saves it in one click as a dated Markdown file (`lia-YYYY-MM-DD-HH-mm.md`), accents preserved. A formatted answer (rich HTML, cards) keeps its headings, lists, tables, links and code blocks in that file; each card becomes a heading and a few bullets, and what only makes sense on screen — icons, buttons, pictures — stays out. Sending the answer by e-mail and exporting a bookmark write the same Markdown; copying gives plain text
- **Share** hands the raw text to your device's share sheet (Messages, Mail, Notes…) where the browser provides one — dismissing the sheet is not an error. If you have connections, Share opens a menu that lists them as well: picking one fills your message box with a request to relay the answer; you send it, and LIA prepares the message for you to approve, like any message to a connection

**🎨 Syntax highlighting on code**
- Code blocks ```python, ```typescript, ```json, ```bash, ```sql... are auto-colored (25 languages)
- Light or dark theme based on your display preferences

**🧮 Math formulas (LaTeX)**
- Formulas are rendered with proper mathematical notation, whatever notation the assistant uses: inline `$E = mc^2$`, centered block `$$a^2 + b^2 = c^2$$`, LaTeX/math code fences, and `\[…\]` / `\(…\)` all render as formulas.
- Dollar amounts (`9$`, `1.50$`) are never mistaken for math and stay literal, even on a line that also contains a real formula.

**📅 Relative dates**
- Today's messages: time only (14:30)
- Yesterday's: "Yesterday 14:30"
- This week: weekday + time (Monday 14:30)
- Beyond: full date

## Can I search through my conversation history?

Yes.

**🔍 Search bar in the chat**
- A search input appears in the chat header (🔍 icon)
- Type a word or phrase → matching messages are filtered instantly
- Search ignores case and accents ("pizza" also finds "Pizza", "reunion" also finds "réunion")

**💡 Good to know**
- The instant filter covers the messages currently loaded in the chat — by default the last 50, and you can **load more by scrolling up** (see the next section)
- To search every message of all your discussions, use the button under the field (see "How do I search all my discussions?")
- Click ✕ to clear the search and see all messages again

**🎯 When to use it?**
Find an address, a name, a decision or a detail mentioned earlier in the conversation without scrolling.

## How do I access older messages in a very long conversation?

You can **scroll up in the chat** to reach the beginning of any conversation, even one that has grown to thousands of messages:

**📜 How it works**
- When you open a conversation, the **50 newest messages** are loaded instantly
- **Scroll up** in the chat — as soon as you reach the top, the previous 50 messages load automatically
- A small "*Loading older messages…*" indicator appears briefly at the top during each fetch
- Repeat as needed — you can scroll all the way back to the very first message

**✨ What stays smooth**
- Your reading position is preserved — the viewport stays exactly where you were, the new content slides in above without jumping
- Duplicates are filtered out, so no message ever appears twice

**📌 Good to know**
- Messages are **always preserved in the database** — nothing is ever lost, even after compaction (which only summarises older messages for the AI's working memory, not the displayed history)
- The in-chat search continues to filter on what's currently loaded, so loading more messages also expands the searchable scope
- Returning to the conversation later, switching tabs, or running a scheduled action all reload the newest page from scratch — so you start fresh at the bottom

## What happens if I leave the page while LIA is answering?

Nothing is lost. Generation continues **in the background** on the server:

**🔄 Continuity by default**
- Your message and the full answer are saved even if you close the tab, switch apps or lose the connection
- The finished answer is waiting in the conversation when you come back

**📡 Live resume**
- If you return while the answer is still being written, it **resumes live automatically** — the in-progress bubble rebuilds itself and keeps streaming
- This also works with several tabs open
- If your phone suspended the tab and the connection died without saying so, LIA recognises the silence and reconnects on its own: you no longer sit on "Generating the response…" in front of an answer that is already finished and saved

**⏹️ Stopping an in-progress answer**
- While LIA is writing, a **Stop** button stands beside the composer
- The partial text is kept and marked "interrupted" ⏸
- Note: actions already performed (a sent email, a created event…) are **not undone**

**📌 Good to know**
- Only one answer runs at a time on your account: a message you send meanwhile is not lost, it **waits for its turn** (see the next question)

## Can I write while LIA is answering?

Yes. Your words **wait for their turn**, kept by the server — you can even close the tab:

**✍️ While LIA answers**
- The composer stays open: type and press **Send next** (or Enter)
- Your message appears below the conversation, marked **Waiting message**
- Several messages written in a row join the same waiting message, separated by a blank line
- You can **Edit** it or **Withdraw** it until it leaves

**🚀 When it leaves**
- As soon as LIA has finished normally, it leaves by itself, as your own message
- If LIA asked you a question meanwhile, it waits for your answer first: a message written before the question is never taken as its answer
- If the answer was stopped or failed, it **does not leave by itself**: it says so, and you choose to send it, change it or withdraw it
- **Send now** stops the answer in progress in this conversation, then sends your message

**➕ Add it to the answer in progress (ReAct mode)**
- While LIA answers in this conversation in ReAct mode, the waiting message offers **Add to the answer in progress**
- LIA reads it at its next step, as your own words, and takes it into account for the rest of its answer: handy for *only the ones open on Sunday*
- Until LIA has read it, you can still edit or withdraw it; if LIA finishes first, it is sent right after, as usual
- Your note stays in the conversation, marked as added to the answer in progress

**📌 Good to know**
- Only text waits: a message with a photo or a document is sent once LIA has finished
- It also works when LIA is busy elsewhere on your account (a routine, another conversation, another tab)
- Resetting or deleting the conversation removes its waiting message

## How do I reply to a specific message from LIA?

Under each of LIA's answers, the **Reply** button (the arrow, the first icon on the left of the
row that appears when you hover over or tap the answer) puts that message above the input
field: **Replying to LIA** and its beginning. Write your reply and send it as usual.

- **What LIA receives:** your words, followed by the quoted message and the moment LIA wrote
  it. Nothing is copied into your text: your bubble keeps a small **In reply to** line, and
  clicking it takes you back to the original message while it is shown.
- **Changed your mind:** the cross on the band removes the quoted message before you send.
  Choosing an action on a card (replying to an email, for instance) replaces it: one context
  at a time.
- **Good to know:** the button waits until LIA has finished answering and no question is
  waiting for your answer, so a reply is never queued with the words written meanwhile. On a
  message a contact passed on to you, **Reply** answers that contact.

## How do I approve or cancel an action LIA proposes?
When LIA is about to do something sensitive (send an email, delete an event, validate a draft…), an **approval card** appears above the input with **Confirm** and **Cancel** buttons — and **Modify** when the draft's content can be changed (an e-mail, an event, a contact, a task, an SMS, a routine…), to describe the change to make.

**Two ways to answer, always available:**
- One click on the card, or
- A plain reply **by text or voice** as before ("yes, send it" / "no, cancel")

Both work in parallel — the conversation always wins. Once the action is handled, the card disappears and LIA's reply confirms what was done. This works the same way in both Pipeline and ReAct modes.

If one request produces several drafts, they come one at a time: LIA first lists what it prepared, then shows "Draft 1 of 2" and so on, each with its own buttons. Nothing is sent before you have answered the last one. What else the request asked for is not forgotten: a lookup is done before the cards, and an action placed after one to confirm waits for your answers before running. An action that needs the result of the one you confirm is not done in the same exchange: the reply says what remains to be done.

**Stop being asked, act by act:** on the card of an e-mail, an SMS, a call, an event, a task, a contact, a routine or a reminder, **Stop asking…** shows what LIA would no longer ask you about — the act and every recipient or number it reaches (or your own space when it reaches nobody else) — and, once you confirm, the card does not come back for that act toward those targets, in your conversations as in your routines (a routine then performs the act instead of refusing it). You can also say it in one request (« …, no need to confirm »): the act then runs without its card, provided every recipient is written in your message — an address read in an e-mail is never enough — and the actions register shows your words. Otherwise a new recipient still asks; a deletion and a form sent on a site always ask (a form may commit money); and you remain responsible for these acts. **Settings › Permissions** lists your permissions, lets you add one by typing it, and withdraws one at once.

## Can I see what LIA did to produce an answer?
Yes. Under each answer, a small **"⚙ N steps · X s"** line summarizes the backstage; on a phone it shortens to the count, **"⚙ N · X s"**, so the answer's icons fit on one line. One click expands it to show what LIA actually did:

- The **routing** (how your message was understood)
- The **tools** it called
- The **steps** it went through, grouped by category

It is the same transparency as the cost shown on every message, extended to the *flow of actions*. The display stays discreet and collapsed by default, so it never clutters the conversation.

This trace is **stored with the message**: you will find it after a reload and on your other devices.

On a very long turn the panel keeps a bounded number of steps, and it keeps **the first ones as well as the latest**. The count shown is the real total, and the panel says exactly how many intermediate steps are hidden.

Each tool line also says **what the tool did**, in figures only: how many times it was called (×2), how many results it found, how many LIA actually read when it found more than it could read, and how many calls failed. The same figures appear while LIA works and in the stored trace — never the names of the items it read.

## How do I search all my discussions?
Type in the **search field** of the chat header (or tap the 🔍 icon on mobile). The loaded messages filter instantly — ignoring case and accents — with the matches **highlighted** in the bubbles and a result counter.

When older history or another discussion exists, a **"Search all discussions"** button queries the server across everything said in every discussion of your account — Main and your side discussions — and lists dated results, newest first. A result found in another discussion names it; clicking it **opens that discussion at that moment**, the searched words highlighted, and a banner offers "Back to present" at any time. While more results exist, the list says it shows the most recent ones and offers "More results". Deleted discussions are not searched. Sending a new message automatically returns you to the present first. While LIA is answering, a result of another discussion waits for the answer to end, unless your server lets answers go on in the background.

You can also simply ask LIA, for example *what did we say about the roof estimate?*: it searches all your discussions word for word and answers from the messages it finds, with their date and discussion.

## What are the 👍/👎 under the responses for?
Two discreet thumbs appear next to the **Copy** button on ordinary responses. Your verdict is **saved with the message** (you will find it on your other devices) and feeds LIA's understanding: it strengthens or weakens the personal observations that shaped that answer. A 👎 unfolds an optional one-line **"what went wrong?"** field, recorded as a correction.

You can change your mind — the latest verdict wins. And LIA **never regenerates** an answer on its own: you stay in charge.

## Can LIA prepare me before talking to someone?
Yes — ask "prepare my call with Marie" and one pass gathers a **360° view**: her contact card, your recent email exchanges, your upcoming shared meetings, and what LIA remembers about her. If a source is unavailable (no calendar connector, for instance), the overview says so honestly instead of guessing.

It also powers the meeting-prep nudge: when a substantial meeting is close, a proactive notification may end with "want me to prepare this meeting for you?".

## What are the "/" slash commands?
Type **/** at the start of an empty message to open the command menu: **/resume** (compact the conversation), **/briefing** (open the dashboard), **/agenda**, **/search**, plus everyday shortcuts — unread emails, weather, weekend weather, tasks, reminders, news — and your dialogue-enabled skills. Filtering understands your language (typing "mété" finds the weather). A command only **pre-fills** the input: nothing is ever sent without you pressing Enter.

## Does my typed message survive a refresh? Can I recall what I sent?
Yes. Your draft is saved per account as you type and restored after a refresh or navigation (it is cleared when you send, and purged at logout). In an empty input, **↑** walks back through your last 10 sent messages and **↓** walks forward to an empty field — like a terminal. Under every answer, an action row offers **copy**, **feedback** (👍/👎) and the **execution details** ("N steps · X s").

## The thread no longer jumps while I re-read — how does it work?
When you scroll up to re-read, a streaming answer **never drags you back to the bottom**. A floating button appears with a counter of the responses that arrived off-screen; one tap brings you back. Sending a message still jumps to it, as expected. Under the latest answer, up to 3 **follow-up suggestions** may appear as chips: tapping one fills the input (never sends).

## A message failed. Do I have to retype my question?

No. A failed turn carries a **Retry** button, and it replays exactly the
request that failed — not whatever the latest message happens to be when you
press it. That distinction matters: a proactive notification from LIA can land
between your question and your click, and replaying the wrong text would send
something you never asked for.

## The chat is empty. Where do I start?

Under the greeting, LIA offers three ways in. Tapping one **fills the composer** — nothing is sent until you send it yourself, so you can adjust it first.

**☀️ From your day:**
When LIA already knows something about your day — your next event, important e-mails or a commitment it gathered on **Home**, or one of your reminders — the suggestions name it: prepare a meeting, summarise your important e-mails, close a commitment.

**✨ Try one of these:**
Otherwise, or to fill the remaining places, three requests that work on any account, with no connector set up:
• *What can you do?*
• *Remind me to call Jean on Friday at 6pm*
• *Explain quantum computing in simple terms*

Typing **/** in the empty composer opens the command menu, and the examples of the Help page are ready-made requests too.

## Can I use the examples written in the Help page directly?

Yes. In the Help page of the app, every example request written in italics after a bullet is a **button**: a tap or a click opens the chat with that sentence already in the composer, for instance:
• *Show me my reminders for tomorrow*

Nothing is sent by itself: read it, change a name or a date, then send it. The examples work from the keyboard too, and a screen reader announces each one as an example to try.

Only requests addressed to LIA become buttons — ordinary emphasis in an answer stays plain text. On the public help page, before you sign in, the examples are simply text.

## On my phone, how do I get from the chat to the settings?

Tap the **LIA** button at the top left: on a phone, a tablet or a narrow window it carries a small menu icon. The navigation bar does not fit there, so this button opens a menu with every destination — **Home**, **Chat**, **Tools**, **Relations**, then three sections that unfold in place: **Stay informed** (**Weather**, **Media**, **News**), **Document** (**Meetings**, **Workboard**, **Knowledge**, **Writing**) and **Practise** (**Focus**, **Theatre**, **Language Quarter**, **Health data**), each showing what your instance offers; then **LIA World**, **Alerts**, **Settings** and **Help**. Your SMS are in **Tools**, right after the mailbox. The page you are on is highlighted.

Below them come the header's actions that have no room on a small screen: **Record a meeting** and **Start the radio**, when available. While a recording runs, the button pulses red.

On a wider screen the navigation bar is visible and each of the three sections is one icon that opens the same pages; the LIA logo simply takes you back Home.

## What happens when LIA cannot carry out my request?

LIA drafts a plan before acting, then re-reads it before running it. When that
plan **writes** something — sending an email, creating an appointment, calling
someone — and it cannot repair the plan on its own, it **refuses to run it** and
asks you a question. Writing wrong data costs more than asking.

The question is written in your language and says exactly what is missing: which
recipient, which date, which items to act on. It never contains technical
jargon, a code path or an example address — what LIA shows you is a question,
not its internal diagnosis.

You can answer, rephrase, or drop it: nothing is sent until you decide.

**When a service fails along the way** — a calendar that is unavailable, a page that refuses access —, LIA says so: which tool, what it answered, and what succeeded anyway. It never invents a « service not configured » to fill the gap. A plan that half-succeeded gives you back what worked and names what did not. In ReAct mode LIA first tries another way (a corrected parameter, another source); what it could not obtain is listed at the end of the answer, with what it tried.

## In rich HTML, what does an answer look like?

Like a composed page, not text with tags. As soon as an answer carries data — dates, figures, people, results — LIA lays it out: a **lead sentence** with the key fact in bold, then **one section per facet**, under a title with its icon, in the component that fits it (figures as tiles, tinted when one is good or worrying, statuses as badges, a day's schedule as a timeline, a list of messages or items as rows, a procedure as steps, a comparison as columns or a table, metadata as a key-value list), and a **closing callout** when there is advice, a caveat or a next step. A greeting or a one-sentence answer stays one line.

The layout follows the answer's own data, never the shape of the conversation's earlier answers. It applies to conversational turns without tools too — unless LIA's voice reads your replies aloud: such a reply stays formatted text, or the voice would read tags; an answer built from tools keeps its layout. Pick **HTML** or **HTML + cards** under **Settings › Preferences › Personalization › Display Mode**.

## What are the little animated eyes on the chat page?

This is LIA’s visual companion. It stays with you on every page of the app, and in the chat it follows real thinking, search, speech and response states. Expressions accompany tone without proving an action completed. Choose its design under **Settings › Features › Avatar style**, with previews that animate on hover or focus. Companions that have arms, wrists, legs or feet move them too as they listen, think and speak. **Eight characters come in three dimensions**, in a feminine and a masculine version — Bip, Boulon, Oscar, Mousse, Lumo, LIA Spirit, Nimbo and Orbit —, with little screens that each have their own look: their body, their gestures and their accessories have volume. The gender is LIA’s: you choose it with the **small portrait** of the welcome card, on the Home page. Bip 3D’s mouth stays a single line of light that bends with the mood and the voice and never opens. The drawn avatars are still there.

Move the companion, change its size or hide it; controls appear on hover, focus or touch. On a phone it stays where you put it: nothing moves or folds it but you. Style, size and positions are saved in this browser. The landing presents Bip 3D, independently of your application choice. The system’s reduced-motion preference retains a quiet pose.

## Why is my avatar drinking a coffee, or dancing?

Because an avatar **in three dimensions** has a little life of its own. When all is quiet, it plays a short scene now and then: a coffee drunk through a straw, an itch at the very top of the head, a barbell far too heavy, a stolen eyebrow, a look through the glass. Puce, its tiny partner, is never far away.

**🎭 Each one has its own:** Bip runs out of battery, Boulon gets wound up again, Oscar finds another bow tie, Mousse, Lumo and LIA Spirit are thirsty, Nimbo weeps a shower, Orbit lends its ring, and the little screens start their screen saver.

**👀 It reacts to what happens:** it waves when you open the page, follows the message you send with its eyes, gets caught dancing when you come back to the tab, and celebrates an action LIA really carried out. As soon as you type or LIA works, it puts everything away and listens.

**🎚️ To choose how playful it is:** **Settings › Features › Avatar style**, under **Its life**.
- **Discreet**: it plays nothing by itself.
- **Lively**: a little scene now and then.
- **Theatrical**: much more often.

If your device asks for less motion, it keeps a quiet pose. These scenes call no AI model and cost nothing; the drawn avatars keep their usual small gestures.

## What happens when I touch my avatar?

An avatar **in three dimensions** always answers your hand, even set to Discreet.

- **Stroke it**: pass the mouse gently over its head, it purrs.
- **Tap it**: it laughs, then has enough, then sulks with its back to you… and forgives you in the end, with a flower.
- **Pick it up**: it hangs by its top and swings while you move it; shake it, and it sees stars.
- **Give it five** when it holds out its hand: a ring shows where to touch. One that has no hands offers its forehead.

**⌨️ With the keyboard:** select the avatar with the Tab key, then press Enter or Space.

**💛 It remembers you:** your kind gestures are kept in this browser, and nowhere else; over time, it holds out its hand more often. It bears no grudge: teasing erases nothing.

## Do new messages appear by themselves?
Yes. When a message lands in your conversation from elsewhere — another tab or device, Telegram, a voice session, a routine, a reminder — the chat adds it without reloading the page: what is already on screen stays as it is, your selection and open panels included. If you are reading higher up, you are not moved; the round button at the bottom counts what arrived. Nothing changes while an answer is being written: the new messages join once it is done. And if the connection dropped (network, a laptop asleep), the chat catches up when it comes back or when you return to the tab.

## What do the cards in answers show?

Cards show the data received from the source; missing values stay missing. Full detail unfolds with a click or from the keyboard, without another call or cost, except an e-mail’s content, read again from your mailbox (below). Galleries, document previews, slot-by-slot weather and interactive routes keep their own controls and announced charges.

**Reply, forward or delete an e-mail** from its card: LIA prepares a request tied to that exact message and mailbox, then follows the usual confirmation. Changing the active provider cannot target another mailbox.

**An e-mail’s content** opens in its original layout, as in the Tools: LIA reads it from your mailbox when you unfold its card, with no model call and no cost, and only from the mailbox that showed the card. Remote images wait for your click, and « Show the text and interact » gives its text version. Its attachments stand on the card, each by its name. Without the Tools, without a layout, or when it cannot be read, the card keeps the text. When LIA reads an e-mail to answer you, turn it into an event or summarise it, it reads what this layout shows, not the short stand-in text some senders attach to it.

MCP cards preserve lists and simple values, and show the tool, method and source URL when supplied. Weather icons follow the actual condition and day or night; dates and numbers follow the chosen display format. The model receives the authorised facts, not the card's markup.

Cards at the end of an answer are grouped under one disclosure in Cards and HTML + cards modes. Details remain readable, while confirmations, interactive widgets and messages without text keep their controls.

## How do I know whether an action actually happened?

A prepared request, an awaited confirmation and a recorded change are different states. LIA reports observed results and distinguishes partial results, waiting, conflicts, expiry and failure. If the resource changed after preparation, the command may be refused and need a new request. Delegation to a tool does not by itself prove all its internal effects.

## Why does LIA sometimes read information again?

In ReAct, an exact, complete and still fresh read may be reused within the same request. A change invalidates affected observations; a different request may need a new read. References retain their type and source: a city is not a contact. Dates follow the request context and time zone; weather declares its units rather than guessing a conversion for an unknown value.

Independent reads explicitly eligible for parallel execution can run in checkpointed segments with bounded concurrency. Mutations do not gain that permission merely by appearing nearby in a plan. A stop before checkpoint can still cause a source to be read again; local reuse therefore promises neither one global read nor permanently fresh state.

## Why does LIA say it is already working on this conversation?
A routine, a ticket or the relay of a voice call can make LIA work **on your conversation** while you are elsewhere. The chat shows it: LIA appears busy, and a message you send meanwhile clearly tells you it **was not sent** — nothing is lost silently.

Wait for that work to finish, then send your message again. The stop button never claims to have cancelled work it could not interrupt.

## Can I see all returned places on one map?

When a new answer contains selected Google Places, a **Position** card appears before the place cards, in Cards, HTML cards, HTML and Markdown modes. Each usable location has a marker. The card appears automatically, and its interactive map loads by itself once the card is on screen, its cost shown beside it; until you scroll to it, nothing is loaded. If the load is refused, an **Explore map** button lets you ask for it again. If the administrator has not configured Maps, or the map cannot load, the place list stays available. Old answers are not rewritten. With unchanged content, a loaded map stays loaded during automatic display updates.

Each place carries a number, the same in the list and on its pin. Selecting a place, in the list or on the map, shows the details already gathered for the answer — address, rating and number of reviews, phone, website and opening hours — with no new search. The selection also calculates one route to the place: walking for a short distance, otherwise driving. It starts from your current location when your location preference and your browser already allow it (no permission prompt appears), otherwise from your last known location, whose age is shown, otherwise from your home. Each route is a billed Google request, counted in your usage and subject to your quotas; without a starting point, the details stay available. On a phone, the details open in a panel at the bottom of the screen. On a wide enough screen, the list of places sits to the right of the map once the map is switched on.

## Can I bring a kept answer or a generated file back into a discussion?

Yes, as a copy. In the composer, the **+** menu offers **Answer from your bookmarks**
and **File LIA generated**; in **My generated files** — the Bookmarks tab included —
**Use in the discussion** opens the chat with the item already attached. A kept answer
joins as a document (your request, then the answer); a generated image joins as an
image, a document with its text. Nothing is sent until you send your message, and the
original stays where it was — a conversation reset removes the copy only.

## Why does LIA sometimes say it couldn't write its answer?

Every answer is written by an AI model. Sometimes that model declines to write it (its provider applies its own rules), returns nothing, or runs out of time. Rather than leave you an empty bubble, LIA tells you so in one sentence.

• **What to do**: try again, or rephrase your request.
• **If it keeps happening**: your instance's administrator can choose another response model in **Settings › Administration › LLM Configuration**.
• **For a routine**: the run counts as a failure, and LIA tells you as it does for any failure (see **What happens in case of error?** in Scheduled Actions); the sentence stays in your conversation.

## What does the Execution diagnostics panel show?

**Execution diagnostics**, opened from the chat's toolbar, follows how LIA handles your requests, live, while the panel is open: each step — the analysis, the routing, the plan, the tools, the model calls — with its duration, its tokens, its cost and its outcome, in five views: **Steps**, **Durations**, **Tokens**, **Euros** and **Events**. Open a step to read what it received and returned; a very long text is cut in its middle, and the cut is marked where it happened.

**📒 Recorded facts:** **Read recorded facts** reads, on demand, the billing and the registers of the selected request, each with its exact total. **Export technical snapshot** saves the technical facts loaded, without prompts, scripts or source content.

**👀 Who can open it:** an administrator, when the debug panel is enabled; any other user only if the administrator allows it **and** you turn on **Debug Panel** in your settings. A credential is always masked, and a script's code is shown to administrators only.

**🔌 Closed, it costs nothing:** nothing is captured while the panel is closed. Opened during a request, it shows what happens from that moment on, and says that the beginning is missing.

## Does LIA know who I am, and which messages I wrote?

Yes. LIA knows the name in your profile, the addresses of the accounts you connected and the phone number in your settings, and whether it was verified. Every part of LIA that reads your mail, your calendar or your conversations is told who you are: a mail you sent, even to yourself, is never presented as one someone sent you, and an appointment you organise is yours.

Whatever writes to someone else for you (a mail, a text, a document) is not given these details: it uses only what you asked it to include, and your name to sign.

## Can LIA find what we said before, even after a reset?

Yes, as long as you keep an **exchange history** (it is on at first).

**🔎 The search:** the chat’s search field, with **Search all discussions**, also finds what was said in a discussion that was reset or deleted since. Such a result is read in place — its date, who said it, in which discussion — and opens nothing: its thread no longer exists.

**💬 Ask LIA:** *“what did we say about the quote?”*, *“what did we talk about last Tuesday?”*. LIA searches by words, by a period or by who said it, and can read what was said just before and after a passage.

**↩️ Without asking:** when your message resembles a past exchange, LIA reads up to three of them again, each with its date and its author. It takes them as what was said then, never as an established fact, and gives the date when it relies on one. If you repeat a request word for word, LIA answers it afresh instead of reading its former answer again.

**🎚️ To stop it:** switch the exchange history off in **Settings › Features › Identity & Memory › Memory**: nothing comes back from it any more, in the search or in the discussion.

## Can LIA show the pictures, videos and maps its tools find?

Yes. When a tool brings back photos, videos, a chart or a map — an MCP server such as YouTube or AllTrails, a web search, a page LIA reads — LIA shows them in its answer, next to what they illustrate, whatever your display mode: never set apart, nor folded under « Show details ». The model writing the answer chooses which to show, where, and at what size: small thumbnails beside the entries of a list, a picture illustrating a passage, a large one for the picture the answer is about, or the answer's whole width. The display fits your screen, a phone included: thumbnails stay side by side, a picture alone is shown whole at its own proportions, and a video shows its thumbnail and opens on its own site in a new tab. Click a picture to enlarge it; the arrows walk the pictures shown with it. An interactive app an MCP server offers, such as AllTrails' map, receives everything its tool returned and takes the whole width of the bubble. Showing them costs no extra call.
