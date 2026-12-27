# News

## Where do I set up my news feed?

Open **Settings › News**, add a public website or feed, and review the detected source
before adding it. RSS, Atom, JSON Feed and supported HTML listings are accepted.
A source brings what it published within your retention, not its whole archive.
Collection requires News to be enabled on your instance. A site requiring sign-in
or a subscription cannot be bypassed.

The settings also expose your topic maximum, refresh frequency, feed retention,
expired identity retention, background work pace and daily News allowance.
These are account choices; the deployment supplies initial defaults. Lowering the
topic maximum preserves existing rules. A zero allowance prevents new paid work.

## How do I find the articles I want?

Use **Latest**, **My categories** (where your instance files articles under
categories), **My topics** or **Saved**. Search prepared titles and previews, then open **Filters**: read
state, publication period, sources, topics, original language and hidden articles. Topics
use the inclusion and exclusion words you choose. Filters with no matches stay visible so
you can change them. Dates are displayed in your account's timezone.

Choose list or tiles presentation; on a wide screen, the magazine composes the page as a
front page, its stories set in columns parted by rules. The choice is kept on the device,
and a window too narrow for the magazine shows tiles. Under the list, **Articles per page**
sets how long a page is (up to 100 articles), also kept on the device. A topic's word
matches where a word starts, never inside one: "vote" finds "voters", not "devote". Each card can save its immutable
copy and open its source when a usable original URL is available, from two icons beside
its categories and its source. In the list, the picture is as tall as the article beside
it; on a phone the list keeps the words alone, and keeping an article or opening its source
is done from the article. An article's categories stand above its source. **Mark all as
read**, the icon before the settings, marks every article of your feed read at once; those
arriving afterwards stay unread. Missing illustrations
have a neutral placeholder; in the magazine, an article without one shows its title on a
tinted plate. Temporary loading failures offer Retry.

## Are articles already in my language translated again?

No. Words already in your language remain unchanged. Other content is prepared in
your language; missing or uncertain preparation is stated. An excerpt remains an
excerpt: LIA does not invent the rest of an article. The reader distinguishes original,
translated and mixed content and links to the publisher.

## Does News show the whole article?

Yes, whenever the publisher's page allows it. A feed often gives only a beginning, a
summary or a picture's caption: when you open an article, LIA reads its whole text on the
publisher's page, with its headings and paragraphs. If that page cannot be read (a paywall,
a refusal, an unclear layout), the words the feed gave are shown, with the link to the
publisher; an article with no readable text says so.

## Why do some titles stay untranslated, and how do I retry them?

Above the list, News counts apart the titles still **waiting for a translation** and those
LIA **could not translate**; both stay out of text search until they are ready. A title's
translation is refused when it comes back incomplete or in another language: LIA tries again
on its own, by default after an hour then after a day (three attempts at most), and again
whenever its checks change. A request whose outcome is unknown is never sent again on
its own, so that nothing is paid twice. To retry now, open the article: the retry is offered
there. A passage the article quotes in another language is left as written, and a note names
that language.

## What does « Figure to check » mean beside an article?

LIA could not find a figure of the translation in the publisher's text. It prevents neither
the translation nor the reading, and it does not say that the figure is wrong. In the
article, a note says so under the passage, with the original text, so that you can compare.
In the lists, on the home page and in the feed, the words **Figure to check** stand beside
the title or the preview concerned. LIA's help and the chat are told of it too: with the
article open, they are given the publisher's own words to take the figure from. LIA is also
told not to state it in a message of its own.

## Which AI features can I choose?

In **Settings › News › AI assistance**, independently enable three readings of your feed,
prepared at each refresh from the last day's articles: **the essentials**, one line per
sentence beside the picture of the article it rests on; the events told by several of
your sources; and the articles that speak of your topics. Under an event, **Compare the
sources** says what they agree on, where they differ and what one leaves out. **Sum up**,
beside the search, summarises every article the page shows. These readings stand under
the search bar, right above the articles.

In an article, **In brief** keeps the facts and figures; **Explain** makes the subject
understood in three parts, from a few web searches around the article (what others report,
the background, what analysts make of it, the outlook) made with your Brave key if you
connected one, otherwise with the instance's search: first the context, by dimension
(historical, political, economic, social, technological…); then the information itself,
said plainly for a newcomer, as the article states it, then decoded as an expert reads it,
with a reading between the lines; last the outlook: possible consequences, scenarios, what
to follow, and an argued expert view. **Ask a question** answers from the article alone.
What the model adds of its own (its knowledge, its reading between the lines, the
consequences and scenarios it foresees, what to follow, its view) is shown apart and
labelled: its knowledge stops at its training date. Every answer cites its
passages and shows its cost; these readings are not fact-checks, and the web pages
quoted are not verified.

## What happens when I save an article or pause collection?

Saving keeps a personal copy, including its available language versions, within the
displayed storage limits. It survives the feed's expiry and removal of its source
until you delete it. Pausing collection preserves existing articles. The dashboard
card reads the same feed and does not fetch publishers or start AI work merely because
you open it.

## Where else does LIA use my News?

Each use has its own switch, and none of them fetches a publisher or asks a model to
read your feed:

- **by voice**, in Live direct (on the phone or in the browser), LIA can search your
  articles and tell you their titles and previews: **Settings → My phone**;
- **your radio** can tell how many articles await you, never an article itself:
  **Settings › Radio › Your life on air**;
- **proactive notifications** look at the unread articles of the last day; one is
  mentioned only when it meets one of your interests, a memory or your agenda, never on
  its own: **Settings › Features › Proactive notifications**;
- **proactive discussions** can start from the articles you **saved**, never from your
  whole feed, once you allow that source;
- **the feed** and **routines** that watch the news read the same articles.

## What does News spend?

Model work follows your News allowance and the platform's usage limits. Opening an
existing article, result or dashboard card starts no model call. A request shows its
actual recorded cost and any amount still reserved. If a provider's outcome is
unknown, the request is not silently sent again; an explicit new attempt keeps the
earlier uncertainty visible.

There is no extra News-specific instance budget. The platform's general account and
instance limits still apply, and an unresolved reservation remains counted across days.

## How do I file my articles under categories and set advertising aside?

In **Settings › News › Categories and advertising**, LIA files each article under one or
more categories (News, International, Politics, Economy, Society, Culture, Sport, Planet,
Science, Opinion, Technology, Entertainment, Health, Miscellaneous) from its title and
lead. The categories show on each article; **Filters › Categories** keeps one or several,
and the **My categories** view gathers your favourites. **Set advertising aside** removes
from your feed, your views and what LIA reads of them the articles judged to be
advertising or sponsored; a button at the end of the count's line says how many and
shows them (**Show 17 ads**). An article not
judged yet stays shown. Each article is one request to the instance's decision provider,
paid from your daily News allowance like a translation: when its share for automatic work
is spent, the rest waits for the next day. It is offered only where the administrator
switched it on.

## How does LIA check the facts of an article?

In an article, **Check the facts** makes two requests, each counted in your usage. LIA
first lists the article's checkable claims (a figure, a date, a place, a person's act, a
quotation, an event). It then searches, for each claim, two to four reference sources
chosen for its domain, reads the best pages and gives one verdict: confirmed, mostly
confirmed, disputed, mostly false, false, or unverifiable as it stands. Each verdict
shows its evidence, the context, the confidence and what stays unverified. A verdict
never says more than its evidence: "confirmed" and "false" need one primary source or
two independent ones. When a verdict is not "confirmed", the accurate information its
evidence gives is written beside it. The check opens on its summary (verified, to
correct, unverifiable) and sets apart what the article states without showing it:
opinions and judgements, unsourced assertions, loaded wording, attempts to sway and
imprecisions, each with the article's own words and why it is flagged — passages to read
with care, never a verdict on their truth. One check verifies five claims at most and says
how many others it found; a figure that only lives in a data table or a PDF reads
"unverifiable".

## How much did News' AI cost me today, and how do I keep it in hand?

At the foot of the News page, **AI use today** shows the day's total and its calls.
Unfolded, it sets apart what LIA does on its own (translating, the essentials, your
topics, gathering events, filing under categories) and what you asked for, with the
calls, tokens and cost of each. Each automatic function stands beside its switch, the
same as in **Settings › News**; translating has no switch, since your daily News
allowance bounds it. The figures are those of your usage statistics: nothing is
estimated. Media has the same block, where every call answers a press.

See the [News user guide](../guides/GUIDE_NEWS.md) for the complete reading journey.
