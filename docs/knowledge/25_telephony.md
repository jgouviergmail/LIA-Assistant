# Phone Calls

## What can LIA do on the phone?
LIA can place a **real outbound phone call** for you, pursue the goal you set, and report back in the chat.

**Examples:**
• "Call the bakery and ask if they have a cake for Saturday"
• "Call the garage to check if the car is ready"
• "Call Marie and ask if she's free Tuesday evening"

During the call, LIA introduces itself as an assistant calling on your behalf, holds a natural conversation toward your objective, then hangs up and writes you a summary — with a one-tap follow-up action when relevant (for example, creating the event that was just agreed).

The debrief that follows a call also lists the **concrete findings** the call produced — opening hours, availability, the answer you were waiting for — even when there is nothing to act on afterwards: what the call learned, not just what it did.

**💡 Good to know:** LIA only places **outgoing** calls — it never answers your incoming calls.

## How does a call work, step by step?

**1. You ask in the chat**
• *Call Dr. Martin's office and ask for an appointment this week*

**2. LIA asks for your confirmation**
Before dialing anything, LIA shows you a confirmation card: **who** it will call, **which number**, and **why**. Nothing happens without your explicit approval.

**3. The call takes place**
LIA's voice agent makes the call from your number and works toward the objective. You can keep chatting with LIA — or close the app — in the meantime.

**4. The summary arrives in the chat**
A written summary is delivered asynchronously, with a suggested follow-up action when there is something to do next. Your recent calls are also listed under **Settings › Preferences › Recent calls**, with their status, outcome, summary and cost.

The summary comes back to the discussion you asked for the call in. If the call reaches a voicemail, LIA tells you whether its message was left; if nobody answers or the line fails, it tells you that too, and invents nothing. If the provider never reports on the call, or does not answer the request to call, LIA says it does not know how the call ended rather than staying silent; a refusal that will not pass on its own is never presented as a passing problem.

## What do I need before starting?
Phone calls use **your own accounts** with two external services — LIA adds no charge of its own:

**1. 📞 A Twilio account** — provides the **phone number** LIA calls from (number rental + per-minute pricing).

**2. 🎙️ An ElevenLabs account** — provides the **voice agent** that speaks during the call (requires access to the Agents platform; call minutes consume your plan's credits).

**3. ✅ The feature enabled by your administrator** — if you don't see a **Telephony** block in **Settings > Connectors**, ask your administrator to enable it.

The full setup takes about **15 minutes** (plus possible validation delays for a French number) and follows 4 steps:
1. Get a phone number (Twilio)
2. Prepare ElevenLabs (API key + number import)
3. Configure the return webhook
4. Activate the connector in LIA

## Step 1 — How do I get a phone number (Twilio)?
Twilio is the operator that provides the number LIA calls from.

**1. Create the account**
Sign up at **twilio.com** and upgrade to a paid account (the free trial only calls verified numbers).

**2. 🇫🇷 For a French number: submit a Regulatory Bundle**
French regulation requires an identity document and a proof of address: **Phone Numbers > Regulatory Compliance > Bundles**. Human validation takes up to ~3 business days.
• Easiest: a **local number (01–05)** or **national number (09)**
• Avoid mobile numbers (06/07): extra requirements and 1–2 weeks of provisioning

**3. Buy the number**
**Phone Numbers > Buy a Number** — make sure the **Voice** capability is checked.

**4. Note your credentials**
On the Twilio Console dashboard, copy the **Account SID** and the **Auth Token** — you will need them in the next step.

**💡 Just testing?** A US number can be bought instantly, with no regulatory bundle.

## Step 2 — How do I prepare ElevenLabs (API key + number)?
ElevenLabs provides the voice agent that speaks during the call.

**1. Check your plan**
You need a plan with access to the **Agents platform**. Call minutes consume your ElevenLabs credits (on top of Twilio's per-minute cost).

**2. Create an API key**
Profile (bottom left) > **API Keys** > create a key. If you restrict its permissions, it needs at least **read/write access to the Agents platform** (LIA creates its agent, lists your numbers, and triggers outbound calls). A full-access key works fine to start — you can restrict it after your first successful call.

**3. Import your Twilio number**
**Agents Platform > Phone Numbers > Import from Twilio**: enter the number in international format (e.g. +33612345678), the **Account SID**, the **Auth Token**, and a label.

**⚠️ Two important points:**
• Use the **native Twilio import**, not a SIP trunk — LIA triggers calls through ElevenLabs' Twilio integration.
• **Do not create an agent yourself**: LIA automatically provisions its own secured agent when you activate the connector (it will appear in your workspace as "LIA telephony — your name").

## Step 3 — How do I configure the return webhook?
The webhook is the channel through which the call report comes back into your chat. Without it, calls go out but no summary ever returns.

**1. Open the webhooks settings**
In the ElevenLabs **Agents workspace settings**, open the **Webhooks** section (only a workspace admin can do this).

**2. Create a post-call webhook**
• Event type: **post_call_transcription** (transcription only)
• URL: the address LIA shows you at step 3 of its wizard, with a copy button — it looks like `https://your-lia-domain/api/v1/telephony/webhook`
• Authentication: **HMAC**

**3. Copy the signing secret**
ElevenLabs generates a **signing secret** when the webhook is created — copy it immediately, you will paste it into LIA in the next step.

**🔒 Leave "Send audio data" disabled**: LIA never receives nor stores any audio — that is a design guarantee.

## Step 4 — How do I activate the connector in LIA?
Everything now comes together in LIA, in a 3-step wizard.

Go to **Settings > Connectors > Telephony** and click **Connect**. A notice reminds you that calls are billed on your own ElevenLabs/Twilio accounts.

**Step 1 — API key**
Paste your ElevenLabs API key and click **Validate**. LIA checks the key and lists the phone numbers of your workspace. ("No numbers" means the Twilio import from Step 2 is missing.)

**Step 2 — Number**
Pick the number LIA will call from.

**Step 3 — Webhook**
Copy the displayed webhook URL (if you haven't configured it in ElevenLabs yet, do it now), paste the **signing secret**, and click **Activate**.

LIA then creates its secured agent in your ElevenLabs workspace and the connector goes **active**. You're ready to call! 🎉

## How do I place my first call?
**💡 Recommended first test:** have LIA call **your own mobile** — you'll experience a call from the other side.

**1.** In the chat: "Call +336XXXXXXXX and ask whether the package has arrived"

**2.** LIA shows the confirmation card (callee, number, objective) — **confirm**.

**3.** Your phone rings: the agent introduces itself as an assistant calling on your behalf, asks its question, and hangs up.

**4.** The summary appears in the chat a few moments later — asynchronously, so you can chat in the meantime.

You can also target a **contact by name** ("call Marie…"): LIA looks up the number in your contacts and asks you to disambiguate if several match. Your recent calls are listed under **Settings › Preferences › Recent calls**.

## Is telephony private? Can LIA reveal my calendar or record the call?
Privacy is enforced **by design**, not by instructions:

• **🔒 Read-only, free/busy only** — during a call LIA can check whether you're free or busy at a given time, but **never** reveals your event titles, participants, locations or any content. The call agent simply has no access to that data.
• **🚫 No recording** — the call is not recorded.
• **🗑️ No stored transcript** — the full conversation is never saved; only a short summary is kept, and it expires automatically (30 days by default).
• **📢 Transparent disclosure** — the agent always introduces itself as an assistant calling on your behalf; it never pretends to be you.
• **✅ You stay in control** — every call is confirmed by you before it is placed.

## Can the assistant accept an extra or commit to an expense for me?
No, never. The assistant operates under a **strict mandate**: it can only act within the exact scope of your request. If the person offers an extra, an option, a price change or any unplanned commitment (even a small one, like a 3€ cheese topping on a pizza), it neither accepts nor declines on your behalf: it **notes the exact offer and its price**, explains that it cannot confirm by itself, and announces a call-back to confirm. You then find everything in the call summary — every cost with its amount, every open point — and LIA asks you how to proceed. If you wish, just request a new call with your instructions ("call back and accept the cheese topping").

## How much do phone calls cost?
LIA adds **no charge of its own** — costs go to your two external accounts:

**📞 Twilio**
• Number rental: ~1–15 €/month depending on the type
• Outbound minutes: per-minute rate based on the destination

**🎙️ ElevenLabs**
• Agent call minutes, taken from your plan's credits

**🤖 LIA**
• No surcharge, no markup — only the small LLM synthesis of your summary is counted: it is shown on the summary in the chat and in your LIA usage statistics.

**🛡️ Built-in guardrails against surprises:**
• One active call at a time
• Hourly call cap per user (10/hour by default)
• Hard cap on call duration (10 minutes by default)

## Telephony doesn't work — what should I check?
**"Invalid key" at step 1**
→ The key is mistyped or lacks permissions (Agents platform access required).

**"No numbers" after validating the key**
→ Your number isn't imported into the ElevenLabs **Agents** workspace, or was imported as a SIP trunk instead of the native Twilio integration.

**The call goes out but no summary comes back**
→ The webhook is the issue: URL not publicly reachable, wrong signing secret, or wrong event type (it must be **post_call_transcription**).

**"A call is already in progress"**
→ Only one active call at a time, by design. A stuck call is automatically cleaned up after ~15 minutes.

**Calls refused after several in a row**
→ You've hit the hourly cap (10 calls/hour by default).

**Still stuck?** Ask your administrator: the server logs state precisely which webhook events were received and why any were ignored.

## Can I see a call while it is happening?

Yes. From the moment LIA starts dialling, a banner appears above the conversation
saying who is being called and where the call stands, and it disappears the moment
the call ends. Before this, the product went completely silent between your
confirmation and the written recap.

## Where do I find my past calls?

In **Settings > Preferences > Recent calls**. Each entry shows the person's name,
the objective, the status, the outcome and the recap — never the phone number,
which the API deliberately does not expose. The section is not shown at all if
you have never placed a call.

## LIA says the call was refused. What does that mean?

It means the telephony provider declined to dial, and that retrying will not help
until something is fixed on its side. The usual causes are a **source number not
verified** on your Twilio account, or **exhausted credit**.

This case is worth distinguishing from a temporary failure, because the provider
answers with an HTTP success even when it refuses: the refusal is inside the
response body. Until that was read, the call was recorded as ringing, and the
"one call at a time" rule then blocked every further attempt for a quarter of an
hour. The message you get now says which of the two situations you are in.

## Can LIA accept a date or an extra charge proposed during the call?
No, never automatically. The call summary first shows **what the other party
actually proposed** — date, place, extra cost, pending decision — and then,
separately, the possible follow-ups: create a reminder, make a commitment, plan
a meeting.

Each follow-up **prepares** the message in the composer instead of sending it,
and every action that writes to an external service keeps its own confirmation
prompt. No path turns "the other party proposed X" into "you accepted X".

## Can LIA call me?
Yes. Under **Settings → My phone**, type your own number
(international format preferred) and ask for a verification call: LIA calls
you, reads a four-digit code aloud, and you type it in. From then on, "call
me", "call me at eight to go over my day" or a routine that says it places a
real call to you — **without a confirmation card**, because the person who
would confirm is the one who picks up, and the number is proven yours.

**🔒 The identity is the number, never a name:** LIA never calls a contact
named "me", and the third-party call tool refuses your verified number. If
someone else answers, the assistant apologises, shares nothing and hangs up.
Changing the number cancels the verification.

## What does LIA know during a call with me?
It depends on the mode you chose in **Settings → My phone**
(see « Live or Live direct » below).

**🎧 In Live (the default):** the voice knows nothing and reads nothing by
itself: each thing you ask is handed to LIA, which runs it as a chat turn
while you speak, with everything the chat knows — memories, agenda,
reminders, open threads, your last exchanges — and answers through the voice.

**🎯 In Live direct:** with **Rich context on the phone** on, the call carries
what the chat would know; off, LIA knows only your availability. And if your
administrator enabled live lookups, the voice reads your data itself during
the call — the latest e-mails, a day of agenda, a contact, a file, a place
nearby, the weather, what it retains about a topic, what was said in a past
exchange and, where your instance offers Media and News, what is on TV
tonight, a film, a series or an article of your News — and reads the result
to you in words. It reads the titles and previews of articles aloud, never a
whole article. It reads and never acts: no message sent, no event created,
nothing deleted. In **My phone**, each domain has its switch — the same
switches govern a direct live session in the browser. The assistant speaks
with the personality you configured for LIA.

## What happens after a call with me?
**🎧 In Live:** nothing is left to relay — each thing you asked already ran
as a chat turn of yours while you spoke, and the thread shows them, with a
phone badge. Something that needed your confirmation is a draft waiting in
the chat.

**🎯 In Live direct:** what you said comes back **as your own message**: LIA
writes it up, replays it in the chat as your turn — with a phone badge — and
answers as it would have if you had typed it. Something you asked it to do
becomes a draft waiting for your confirmation in the chat; the assistant never
promises to have done anything during the call.

**📣 And if it could not:** whatever the mode, the notification says exactly
why — nobody answered, the line failed, someone else picked up, a question
was already waiting for you, the conversation was busy, a ceiling was reached
— and the call list shows the same verdict, next to the mode the call ran in.

## How much does a call with me cost?
Two bills, one of them yours alone.

**💶 What LIA counts:** the live lookups made during the call, the synthesis
after it and the relayed turn are counted under one bill, shown on the relayed
answer in the chat — or, when nothing could be relayed, on the call's report —
and on the calls list, like any other request.

**📞 What ElevenLabs bills:** the voice agent's own model, the speech, the
line — everything that runs on your ElevenLabs key — is billed by ElevenLabs
on your account and is never counted nor shown in LIA. Same rule for every
service you use with your own keys.

## Live or Live direct: how does LIA conduct my calls?
A choice of yours, in **Settings → My phone**, and the same two
modes as the browser's live sessions.

**🎧 Live (the default):** what you ask on the phone is handled by LIA **while
you speak**, as a chat turn of yours — the voice announces it, keeps talking,
and reads the answer when it lands. A confirmation LIA needs is asked on the
line and settled by your next words; a question it asks is the answer.
Everything is in the thread with a phone badge, counted under your limits.

**🎯 Live direct:** the voice reads your data itself (the domains you allow)
and acts on nothing; what you said is relayed to the conversation at the end
as a message from you.

**🛰️ When Live is not available:** Live needs the phone provider to reach
your instance back; where it cannot (a private address), the setting says so
and every call runs direct. Should the provider refuse the delegation on a
given call, that call runs direct and the notification says so.

## Does LIA's personality apply on the phone?

On a call with you, yes: after the opening sentence that checks it is really you, the voice speaks with the personality chosen in **LIA Style** — its words, its manner, its humour — as in a Live session, facts unchanged. On a call to someone else (a restaurant, a garage, an office), never: LIA calls on your behalf and speaks with a cordial, plain and efficient manner, the same for every account.

When your ElevenLabs agent's voice performs expression tags, LIA writes on the agent, before each call, the tags that fit that call: the whole palette for a call with you, the cordial ones only for a third party.

## Can LIA place its calls through Fish Audio instead of ElevenLabs?

Yes: the telephony connector lets you choose between **ElevenLabs** and **Fish Audio**. One service at a time: activating one switches the other off. Everything LIA does around a call stays the same — the confirmation before calling someone, the report in the chat, calls with you in Live or Live direct.

**🔧 Setting it up**
In **Settings > Connectors > Telephony**, choose Fish Audio, paste your Fish Audio API key, pick the number LIA calls from, and activate. There is no webhook step: LIA creates the voice agent in your Fish Audio account and writes on it, itself, the address each call reports its end to. For that, your LIA server must be reachable from the internet.

**📌 What differs**
• **Publishing** — at Fish Audio an agent runs the last version you published. After changing its voice, language or model on the Fish Audio site, publish it. LIA never publishes your changes for you: when a call needs it to and changes of yours are waiting, the call is not placed and LIA tells you what to do.
• **Answering machines** — Fish Audio does not detect them: when the agent recognises a voicemail, it hangs up and leaves no message.
• **Numbers** — the numbers Fish Audio sells are American and Canadian; for another country you bring your own line into your Fish Audio account.

**⚠️ Good to know**
This path was checked against the real Fish Audio service for everything except an actual phone call: no real call has been placed through it yet. Have LIA call you once as a test before relying on it.
