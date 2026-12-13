# Interests

## How does LIA learn my interests?
LIA learns your interests **automatically** by analyzing your conversations:

**🧠 Automatic learning:**
• LLM analysis of each conversation
• Detection of topics you're passionate about
• Filtering of practical requests (weather, emails...)

**✨ What is detected — one named ground is required, quoted from your own words:**
• You say you like, follow or are into the subject
• You report practising it yourself
• You show you already know it (vocabulary, an opinion you defend)
• You dig into the same subject several times in one exchange

**🚪 What is never an interest:**
The subject of a request ("*what is photosynthesis*"), a remark about LIA itself,
someone else's taste, something tried once, a daily action (mail, calendar,
weather), or anything LIA brought up on its own initiative.

**📂 10 categories:**
Technology, Science, Culture, Sports, Finance, Travel, Nature, Health, Entertainment, Other

**🎯 Abstraction level:**
LIA extracts **categories**, not products. Example: "*iPhone 18 Pro*" → "*Apple Smartphones, iOS*"

## How do proactive notifications work?
LIA sends you relevant content on your favorite topics:

**📬 Principle:**
• Notifications sent **without you asking**
• Each one tells **one** recent article about one of your interests: the fact first, then what makes it matter, in a few sentences
• Written in the voice of LIA's active personality
• The notification's title is the interest itself
• It starts from where your conversation stands, in a few simple words, so that it never drops in out of nowhere
• When nothing new is worth telling, LIA stays silent rather than filling the space

**📚 Where the articles come from:**
1. **Brave Search** news, with your own Brave key
2. **Perplexity**, with your own Perplexity key
3. **The instance's web search**, when your administrator runs one and you have no Brave key
4. With none of these, LIA writes a short note from what it knows, never presented as news

**⏰ Triggering:**
• Only within your time window (9am-10pm by default)
• Configurable frequency (1 to 5 per day)
• Never when you're actively using chat
• 1-hour global cooldown between notifications

**📱 Delivery:**
• Push notification (even with app closed)
• Real-time display in chat
• Archived in conversation history
• **Clickable source links** at the end of the message (chat), so you can read the original articles

## How do I manage my interests?
Manage your interests in **Settings**:

**⚙️ Access:**
Settings → "*Interests*" section

**🎚️ Global settings:**
• **Enable/Disable** proactive suggestions
• **Time window**: set notification hours (default: 9 AM - 10 PM)
• **Frequency**: min notifications per day (default: 2) and max per day (default: 5)

**📋 Interest list:**
• View all your interests with their weight
• **Block**: no more notifications on this topic, and the subject can no longer be re-created under another name
• **Delete**: permanently remove
• **Add manually**: create an interest

**🏷️ Filter by category:**
Navigate by type (Technology, Science, Culture...)

## How does the weight system work?
Each interest has a **weight** that evolves:

**📊 Weight calculation:**
• **Bayesian** algorithm (Beta distribution)
• Starts with a slightly positive prior
• Increases with positive signals
• Decreases with negative signals

**📈 Positive signals (+weight):**
• Mentioning the topic in a conversation
• Clicking "*I like this topic*" 👍 — it also keeps the interest fresh, exactly as a mention does

**📉 Negative signals (-weight):**
• Clicking "*Less interested*" 👎
• Temporal decay (0.5%/day without a mention or a thumbs-up)

**🧮 A weight that follows your recent reactions:**
• An interest keeps a limited number of signals (20 by default); beyond that, older ones make room
• So a thumbs-down on a long-liked interest really lowers its weight, and a few thumbs-up bring it back

**⏳ Temporal decay:**
• If you neither talk about a topic nor like what LIA tells you about it, its weight decreases
• Dormant interests after 15 days without such a sign, once the weight is under 50%
• Automatic deletion after 30 days of dormancy

**🌙 Dormant ≠ lost:**
• Dormant interests stay visible in Settings, in a dedicated section
• You can reactivate, edit or delete them at any time

**🎯 Selection for notification (variety-first):**
• Your interests are grouped into **subjects** (e.g. several AI tools = one subject)
• Every interest takes its turn: the ones with a higher weight a little more often,
  and a subject holding many interests does not take all the room
• An interest that was just told rests before it comes back; so does its subject
• An interest with nothing new to tell rests too, and another one is tried

## How do I give feedback on a notification?
When you receive a notification, give your opinion:

**👍 "I like this topic":**
• Counts as a positive signal and refreshes the interest
• The topic will be suggested more often
• Use when the message was interesting

**👎 "Less interested":**
• Counts as a negative signal: the weight goes down
• The topic will be suggested less
• Use if it wasn't relevant this time

**🚫 "Never suggest again":**
• Permanently blocks this topic
• No more notifications on this theme
• The subject stays visible to deduplication, so it cannot come back under a
  neighbouring name, be renamed into place, or be deleted to free the slot
• Reversible in settings

**💡 Where to find the buttons:**
Feedback buttons appear **only in the chat message**, not in settings (because they only make sense in the context of a received notification).

## How is duplicate content avoided?
LIA uses several anti-duplicate mechanisms:

**🔄 Duplicate protection:**

**1. Interest deduplication:**
• Semantic similarity via Gemini gemini-embedding-001
• 89% threshold by default: two similar topics → consolidation
• "*Python*" and "*Python Programming*" = same interest

**2. No article told twice:**
• LIA remembers the articles it told you, across all your interests
• The same story published by another outlet is recognized too
• An article older than 7 days (by default) is no longer told

**3. Rests (defaults your administrator can adjust):**
• **Global**: 1h minimum between 2 notifications
• **Per interest**: at least 12h, and longer when you have many interests — about half the time it takes to go round all of them
• **Per subject**: about half the time that subject takes to come back
• **Daily quota**: max N notifications/day

**📊 Result:**
You will never receive the same content twice, nor topics too similar in a row.

## I blocked a topic and it came back — is that fixed?
Yes, and it was a real defect: blocking marked the topic as rejected, but the
learning loop only ever looked at your **active** interests. A blocked topic was
invisible to it, and the next conversation on the subject re-created it under a
slightly different name — one production case came back **twenty-five minutes**
after being blocked.

**🚫 What blocking means now:**
• The topic is compared against every new subject, blocked ones included
• It can no longer be re-created under a neighbouring name
• It can no longer be renamed back into place, nor deleted to free the slot
• The refusal is counted, so a topic LIA keeps rediscovering is visible

**↩️ Still reversible:**
Unblocking from Settings restores the topic exactly as before — blocking is
definitive, not irreversible.

## Why does LIA create fewer new interests than before?
Because a subject you merely asked about is not a taste. Asking "*what is
photosynthesis*" used to create a lasting interest, and the proactive engine then
came back to you about it for weeks.

**🎯 What it takes now:**
A creation requires one of four grounds, and LIA must quote your own words for it:
• You say you like or follow the subject
• You report practising it yourself
• You show you already know it
• You dig into the same subject several times in one exchange

**🛡️ A safety cap on removals:**
An ordinary sentence used to be enough for LIA to propose deleting nineteen
interests — your entire list. A single exchange can now remove at most a couple
of subjects; beyond that the whole batch is refused and recorded.

**📊 Measured:**
On real conversations, half of the exchanges that should have produced nothing
were creating an interest. None do now, and the genuine ones are still caught.

## Why does this topic come up more than another?
Under each interest, a block explains the weight without turning it into a
score: the **originating signal**, the **last mention**, the **last
notification**, the coefficients of the calculation and the number of days
since the last mention. A topic nobody mentions loses weight gradually, down to
a floor — it never disappears entirely. You can redo the arithmetic yourself.

There is no level, no ranking and no comparison with other accounts. Explaining
uncertainty is more useful than turning it into a competition.

You can edit or delete an interest from its settings; the conversations that
first raised the subject are kept as references, never as copies of your words.
