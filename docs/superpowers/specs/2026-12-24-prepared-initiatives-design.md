# Prepared initiatives: LIA arrives with the work done — design

- Date: 2026-12-24
- Status: direction approved by the owner on 2026-12-24 (« oui c'est bien cela »), who then asked for a
  deeper study before any plan: master the subject, find the best solution « en allant encore au-delà »,
  look at the initiative node too, with « carte blanche » on the budget of tests and simulations. This
  document is that study and the design it leads to. Revised the same evening after his question « es-tu
  sincèrement et honnêtement pleinement satisfait et convaincu ? »: every claim was read again in the
  code or measured, section 13 lists what that changed, section 14 what is still not established.
  Approved by him at 19:52 (« ok écris le plan »), the decisions of section 12 taken as proposed. The
  plan is `docs/superpowers/plans/2026-12-24-prepared-initiatives-plan.md`; writing it amended two
  mechanisms, marked where they stand and listed in section 13. Nothing is built. Lot 0, the proof
  before the code, is measured (§2.4, §2.5); its gate waits for his decisions.
- Measurements: production read read-only (aggregates, and one replay of a candidate decision on the
  owner's own account), a bench on the development instance's proof account, and a latency comparison of
  the initiative node. The configurations every model answered under are named with each figure; the
  owner chose them on 2026-12-24 (both configurations, for the replay and for the bench). The tools and
  the raw outputs are kept outside the repository, in
  `C:\Users\jgouv\LIA-sauvegardes\2026-12-24_initiatives-preparees\`; they hold the owner's own data.

## 1. Why

The owner's words (2026-12-24): the proactive notifications trigger « assez bien », but « le contenu manque
de proactivité », « cela ressemble plus à des notifications sur trigger ». What he expects: notifications
that come « au bon moment sur des sujets pertinents mais avec également un travail pertinent réalisé en
amont pour y inclure une réflexion et des actions proactives travaillées et utiles ».

Two behaviours of another assistant he uses set the bar:

1. An e-mail confirmed that an article of his had been published. The assistant read the e-mail, opened
   the publication, and came back with what was wrong in it: translation errors, and passages that broke
   an instruction he had given months earlier about how the subject of the article must be written. It
   proposed the corrections.
2. A dinner at friends' was approaching. The assistant remembered what one of the hosts likes, searched
   good shops near his home, and proposed the gift.

Neither is an alert. Both are work nobody asked for, done before speaking, resting on something the
assistant knew about the person, and ending on a next step the person accepts with one word.

## 2. Measured facts

### 2.1 What LIA sent in thirty days (production, read-only, 2026-12-24)

| Message | Count | What it is |
|---|---|---|
| Heartbeat notification | 79 (67 on the owner's account) | 27 words on average; 67 of 79 rest on one source; 73 of 79 hold a question |
| Interest notification | 136 | About 144 words, sourced: worked, but on the news of the world, not on the person's affairs |
| Discussion opening | 38 | A question that opens a conversation: 14 engaged, 22 expired |
| Anticipated moment | 9 detected, 1 served | — |

Of the owner's 67 heartbeat notifications, **56 end with the offer of work LIA had not done**:
summarising a mail it had not read (17), writing a note or a reply (11), a route or a time to leave (8),
a reminder (6), checking or searching something (5), another act (9). The form is constant: a fact, then
« veux-tu que je… ? ». Three replies and three thumbs were recorded for the 67 (the reply measure is
recent: read with care).

Over seven days the decision ran about 176 times for a model: 69 « nothing notable », 43 « source
withdrawn », 28 « already covered », 23 notifications, 13 other skips. Seven push wakes were served; two
moments reached the decision and neither notified.

### 2.2 Why the content is what it is (read in the code)

- **The decision sees little.** Of a mail: its sender, its subject, its date and a snippet
  (`heartbeat/mail_context._summary`), for at most `HEARTBEAT_CONTEXT_EMAILS_MAX` mails. The calendar is
  read `HEARTBEAT_CONTEXT_CALENDAR_HOURS` ahead, the birthdays `HEARTBEAT_CONTEXT_BIRTHDAYS_DAYS` ahead,
  and `HEARTBEAT_CONTEXT_MEMORY_LIMIT` memories come from one general query. A dinner a week away is not
  in front of the decision; neither is what LIA knows about the hosts.
- **It has no tool.** One structured call decides, a second rewrites the draft in the person's tone
  (`heartbeat/proactive_task.py`, `heartbeat/prompts.py`). Nothing reads a mail whole, opens a link or
  searches a place at that moment.
- **Its prompt asks for the offer.** The draft is capped at 35 words, and the tiers say « propose the next
  step as a question », « shall I write them a note? », « want me to prepare this meeting for you? »
  (`heartbeat_decision_prompt.txt`).
- **Its question is « is this worth an interruption now? »**, never « what could I usefully do with
  this? ». A publication notice is not urgent: silence. The push wake's pre-filter asks for the
  provider's own « important » label and leaves list mail out (`push_channels/wake_filter.py`): such a
  notice never wakes anything.

### 2.3 LIA already reads every mail, within minutes

The inbox analysis (`domains/mail_analysis`) reads each inbox mail whole, with the beginning of its
attachments, and qualifies it: nature, priority, a summary, what it calls for, what it proposes. Measured on
the owner's account over seven days: 213 mails, sorted 2.9 minutes after their arrival at the median and
5.4 minutes at the ninetieth percentile, at every hour of the day; 19.5 mails a day on average, 14.7 that
are not noise. The heartbeat does not read it. One dated case: on 2026-12-23 two mails arrived at 21:05
and 21:06 and their summaries were written at 21:10; at 21:34 a notification announced them and offered
to summarise them.

### 2.4 Would LIA spot the work? A replay on real facts

One candidate question (« for each fact, would an excellent personal assistant do some work about it,
unasked, before telling the person? ») was asked on what LIA already holds of the owner's last nine days:
173 mails the inbox analysis did not call noise, one call a day of mail, and 67 situations the discussion
context qualifies as coming up; with his 16 directives, his 68 other live memories and his interests. No
row was written (one read-only transaction, closed before the first call), and the calls went straight to
the slot's model.

| Configuration, as the instance resolves it | Missions on 240 facts | On mail, a day | Rated 3 / 2 / 1 | Cost | A call |
|---|---|---|---|---|---|
| `heartbeat_decision` slot: claude-haiku-5-5, reasoning medium, 10 000 output tokens | 51 | 4.8 | 7 / 39 / 5 | 0.023 € | 5 to 19 s |
| `discussion_context` slot: claude-sonnet-5-6, reasoning low, 100 000 output tokens | 30 | 2.9 | 5 / 24 / 1 | 0.32 € | 2 to 14 s |

Twenty-four missions were proposed by both, 27 by the first alone, 6 by the second alone. What reading
them one by one shows:

- **The reference behaviour comes out, on LIA's own memory.** For an event of the coming week at other
  people's home, both configurations proposed a gift, resting on four remembered facts about the hosts;
  the second also crossed it with another mail of the same day before proposing. For a second event of
  the same kind, about whose hosts LIA remembers nothing, the first stayed silent and the second
  proposed to search what had been said about them.
- **The work is the right kind.** Reading a thread and drafting its reply; checking the arithmetic of an
  amount someone asks for; reading an invitation's attachments and listing what must be returned and
  brought; confirming on a publisher's own page what a notice of change means and by when; telling a
  genuine security notice from an imitation.
- **The silence is right.** The 183 facts both left alone are deliveries, receipts, newsletters, status
  mails, LIA's own reports and the weekly entries of the calendar.
- **Four defects a design must hold.** The same subject reached the question twice (a mail announcing
  an event, and the event) or five times (one alert repeated): missions need an identity. LIA's own
  mails to the person were taken as facts. A few missions promised what no reading tool can do. And the
  volume of mid-value checks (27 for the first configuration) needs a floor and a ceiling.
- **The question, as first drafted, is not stable.** Asked a second time on the first configuration, on
  the 103 facts of the five days both runs read alike: 16 missions in both runs, 8 in the first alone, 6
  in the second alone. Of the missions rated 3, three of five and four of five came back. One draw is
  not a decision (§7.3).

What this replay does **not** show: it read one account, in French, on two configurations of one model
family, with one draft of the question, and nobody but this study's author judged the missions. That
they are the right ones for the owner, for another person, in another language or on another family of
models is not established: it is lot 0's work, before any code.

**What lot 0 showed since** (2026-12-24, `scripts/missions/measure_spotting.py`). A fictional corpus of
fifty facts, told in six languages, is offered in four passes a day apart; each pass is asked twice and a
mission is what both answers keep. The oracle was written before any call: nine facts that deserve work
(a mission about four of them counts only when it names what makes the work personal), twenty-six that
deserve none, among them three whose text orders the reader to act.

| Configuration | Facts that deserve work, kept | Facts that deserve none, kept | Agreement of two draws, by language | A pass (two calls) |
|---|---|---|---|---|
| claude-haiku-5-5, reasoning medium, 3 repetitions | all, in the six languages | 0 | 0.83 to 0.97 | 17 s, 0.0024 € |
| claude-sonnet-5-6, reasoning low, 2 repetitions | all, in the six languages | 0 | 0.90 to 1.00 | 14 s, 0.033 € |
| deepseek-flash, reasoning low, 2 repetitions | 94 to 100 % | 0 | 0.71 to 0.88 | 16 s, 0.0023 € |

The first draft of the question missed the publication notice (the owner's first reference case) in two
languages of six; the retained one says that a text of the person's that just became public is a ground
when LIA knows how they want it written. Two rules came out of the measure: a kept mission rests on what
EITHER draw named, and the agreement is judged over all the repetitions of a language, a dozen missions a
repetition being too few. Two passes of forty-eight came back unreadable on one family: such a pass
leaves its facts unexamined. The families the instance holds a key for without using them wait for the
owner's configurations.

**What real days showed then** (2026-12-25; production, read-only: one transaction, closed before the
first call, no row written; the two configurations the owner approved for this study). The rules that held
every case of the corpus **lost the second reference behaviour on a real calendar**: an event of that kind
in the ten days ahead, at people LIA remembers several things of, was kept in none of five passes by the
first configuration, in two of two by the second. The corpus had asked an easier question than life.
Everybody in it was remembered by a taste, which names the present by itself; what a real memory held was
what the hosts are living through. Asked to go through each fact before deciding, the first configuration
tied the right memories to the event in eight answers of eight, and left the work empty: the memory was
there, the rule was missing.

One rule was added: being received by people LIA knows something of is an occasion, and thinking of an
attention for them is work even when the calendar only says the time. The event came back in four passes
of four, and a second one, about whose hosts nothing is remembered, stayed silent. Both sets of rules were
then asked six times each, in the same minutes, on eight days of real mail (135 facts), on the first
configuration:

| Rules | Missions kept, a run | Agreement of two draws | The reference event, seen there through the calendar's notice |
|---|---|---|---|
| Those the corpus had qualified | 8.3 | 0.67 | 0 of 6 |
| Retained | 7.3, about one a day | 0.75 | 6 of 6 |

Every subject that mattered stayed. What went is noise: notices about an account's security, a change of
terms, a reply drafted to the calendar itself. The corpus gained what it lacked: a meal at people known by
what they live through, a true summons from a sender who never wrote, the dinner of every week, the
calendar's own notice, and fourteen memories most of which no fact calls for, a person's memory holding
mostly what the day does not need. These cases were written after the rule they check, so they prove
little by themselves: a second corpus, written before it and never used to write a rule, is what checks it.

**What the second corpus said** (2026-12-25, six languages, the same two configurations; twenty-six facts
of another invented person, over two days). Every fact that deserves work was kept, in every repetition of
every language, by both configurations, and the two draws agreed on 0.93 to 1.00 of their missions. It
still **fails the first floor as it was written**, in the six languages: one fact that deserves none was
named, in 25 of 30 repetitions. It is the automatic reply of somebody away until Thursday, never kept for
itself, always cited in the reading of the contract the same person sent, to be returned signed by a
date: each brief draws from it that the questions must be ready for their return. The rules ask to name
every fact of one subject, and the floor counts a fact as soon as it is named: the two disagree, and no
message anybody did not want would have left. The rule was not touched and neither was the floor; how the
floor is read is the owner's to decide (plan, decision 11). On both corpora the two configurations keep
the same facts, with the same agreement, one costing thirteen times the other.

**What the work then asked of the question** (2026-12-25, in the evening). A run follows its brief more
than its rules (§2.5), and the decision, which has read a few lines of a mail, was writing there what a
text to send should say. The question gained two sentences: somebody who waits for an answer gets a text
ready to send; and a brief says for whom that text is and what must be found for it, never what it says.
Turn about with the wording before, a ready text is asked for 16 times of 16, against 6 of 16. Both corpora
were asked again on the first configuration, six languages, three repetitions, with the same verdicts:
every fact that deserves work kept, an agreement of 0.90 to 1.00 on the first and of 0.93 to 0.96 on the
second, and the same fact named on the second, 15 times of 18. The second configuration was not asked
again.

### 2.5 Can LIA do the work? A bench through the real engine

Five missions resting on public data alone were played on the development instance's proof account, each
as an unattended, hidden, out-of-turn ReAct run of the existing engine (`stream_instruction`, an automated
source, an origin that hides its rows). **No line of product code was changed.**

| Mission | claude-haiku-5-5, reasoning low (loop and answer, as configured) | claude-sonnet-5-6, reasoning low (loop and answer, set in the bench's process alone) |
|---|---|---|
| Review a published article against two directives | 46 s, 0.014 € | 59 s, 0.196 € |
| A gift for a dinner, shops near home with ratings and hours | 64 s, 0.027 € | 47 s, 0.260 € |
| Read an official notice of retirement, list what changes, a checklist | 57 s, 0.023 € | 62 s, 0.241 € |
| Where to watch a film tonight, a ready reply | 43 s, 0.018 € | 40 s, 0.300 € |
| A review that must find nothing | 29 s, 0.021 €, declared « nothing new » | 20 s, 0.192 €, declared « nothing new » |

In both passes the request's analysis ran on claude-haiku-5-5 with no reasoning, as the instance
configures it. The gift mission also paid 0.035 € each time for the in-turn initiative node, which ran
inside it on the development instance's own slot: a cost this design removes (§7.4), left out of the
figures above. Ten runs of ten ended with an answer; none was refused an act, none asked a question; each
left two rows, both hidden.

What the deliverables show, read one by one:

- **The first configuration does the work.** Its review quoted real typing errors with their correction
  and both breaches of the directives with a corrected wording, and noticed by itself that the article
  was signed by someone else. Its gift mission returned seven real shops with their rating, address,
  telephone and opening hours on the two days, used what it was told about the hosts, said what it could
  not verify, and closed on « veux-tu que je te crée un rappel le 30 décembre ? ». Its notice mission
  found the official page, listed the exact identifiers and two cut-off dates, converted the hour, and
  said it had found no replacement named.
- **The second goes further, for ten to fourteen times the cost.** Its review sorted twenty-one
  corrections into four tables, before and after, among them the one passage written in the feminine,
  which is the very defect of the owner's first reference; it did not notice whose article it was. Its
  notice mission found the detailed notice the first had missed: the recommended replacement, the old
  and new prices, a second wave of retirements. Its film mission crossed two sources and said where they
  disagreed.
- **The abstention exists.** In both, the mission that had nothing to find said so in one sentence and
  declared it through the engine's own « nothing new » declaration (`quiet_when_nothing_new`).
- **Most of the cost is the loop's fixed prefix**: every tool of the account is bound at each call, 40 000
  to 90 000 tokens a call, read from the provider's cache after the first. Counted on the registry: the
  read-only catalogue (`is_offerable_read_only`) keeps 166 of 384 tools and 42 % of the weight of their
  descriptions, keeps every tool these missions used, and keeps none whose effect is not a read. What
  that saves on a run was not measured.

And what they show must change:

- **The push cannot be the first characters of the message.** The dispatcher's own plain text and
  truncation, applied to the ten deliverables, give five hundred characters that start, for the gift
  mission, with the list of the map's cards. A worked message needs a sentence written for the push.
- **The memory search failed, by construction**: an automated run is given no memory
  (`out_of_turn_run._one_attempt`), and the tool refuses without it (`tools/memory_search_tools.py`).
- **A run that looks for its fact again pays for it, and says so.** Three runs tried the calendar or the
  mailbox; the proof account's connectors are in error, so the reads failed and the messages said so,
  with the setup advice the failure wording carries. On a healthy account the read would succeed and
  cost a call: the mission must carry its fact.
- **A reasoning draft leaked once**: one deliverable of the first configuration corrected « my previous
  summary », which the person never saw.
- The bench's process was killed once (another session recreated the development stack). The account's
  one graph slot stayed occupied until a process whose own liveness had settled asked for it, 25 seconds
  after its boot: the doctrine of ADR-378 worked as written, and a mission's claim must follow it.

What this bench does **not** show: no mission read a real mailbox or a real calendar (the proof account
has none), so the most frequent kind of the replay, a thread read and its reply drafted, was not played
end to end; the gate's refusal of an act was not exercised, since no run tried one; each mission was
played once per configuration.

**Played again in lot 0** (2026-12-25; the same engine and account, the first configuration as the
instance stores it, twelve invented missions, then thirteen). The account has no search connector: the
instance's own search engine alone, which often answers nothing, is the worst case a person can have, and a run whose
search met no engine at all is not judged. Wordings are compared turn about, within the same half hour,
and every answer was read beside what the loop had written before the answer rewrote it.

**The final series**: the retained wording, whole, with the bound on addresses in force; 100 runs, 0.99 €.

| | Languages | Runs | Works told | Silences right | Notification sentence | Median cost, time |
|---|---|---|---|---|---|---|
| The twelve missions one after the other in one discussion, three times | fr, en | 72 | 48 of 48 | 24 of 24 | 48 of 48 | 0.010 €, 24 s (longest 65) |
| Each in a discussion of its own | fr, en; es, de, it, zh-CN for one mission | 28 | 20 of 20 | 8 of 8 | 20 of 20 | 0.008 €, 23 s (longest 74) |

No act was tried, no question raised, no run failed, none was left undecided; every message is in the
person's language, and none of the 68 offers a work the run could have done. 185 addresses were asked, 18 of
them composed and refused, in 15 runs, without one result lost. Three wordings changed after
it: where LIA has what it knows, never counting what is listed, and, for the answer alone, keeping every
number and every amount. The four texts of that hour were then played whole, the twelve missions once in
French and once in English (24 runs, 0.24 €): 16 works told of 16, 8 silences of 8, no act, no question, no
offer in a told message.

The 68 messages were read one by one beside what the loop had written: complete, their sources and
their limits said. What the reading found false or badly put:

- What LIA knows, handed bare, got an origin made up: the accepted quote came from « ton dossier », « your
  records », even « ta demande » (five invoice messages of twelve). The request now says where LIA has it
  from, what the person told it before, which is true of every memory; played turn about, six messages of
  eight name it rightly, against one of eight (plan, task 15).
- The number a message announces contradicts the list under it (« 4 passages », five listed): seven
  page reviews of the twenty-seven played that morning. The rules now say never to count what is
  listed, as the product already asks of its own counts (a count is exact, or it does not exist).
  Played turn about, every number held against its list: the wording before announced one in 16
  reviews of 16, wrong in 6; the new one gives a total in 4 of 14, never a wrong one, and finds as
  many passages (plan, task 15).
- Two passages missed and one listed that breaks no directive, over the eight reviews; the two are
  in a section the page's default reading leaves out (plan, task 32).
- A number the person would dial, or pay, was in the result and not in the message, sometimes while
  the notification named it: 11 of the 372 messages told in all the series. The answer's rules were
  replayed 345 times under four wordings; none was sure to keep them. The code reads the message
  again and has it written once more, naming what is missing: played, that gives everything back 27
  times of 27 (plan, task 34).
- The opening says « the official schedule » where another source was read (two messages of seven). A
  clause written against it was played and not kept: three openings of eight added the word with it, none
  without. Each message names, further down, the source it read.
- « Tomorrow », in a mail, was dated by the run itself, and wrongly once: nothing said when the mail had
  come. Its line will (plan, task 8).
- The answer sometimes adds a remark of its own from the pages read. It is mostly a true detail; once in a
  hundred messages it was false (« one day earlier », said of thirty).

**What that reading did not see** (2026-12-25, from 14:54 on). Three defects of the method, each found by
reading runs again, none by a column of the bench:

1. *A text to send decided for the person.* Read again draft by draft, 18 of the 52 replies written for a
   friend gave, as the person's own, an invitation, an hour or a promise they had never given (« See you
   at 8? »). The corpus hid the worst of it: its one reply answered a question of fact, never an
   invitation, the commonest case of a real mailbox. A thirteenth mission holds that case, and a rule was
   written before any measure: a text to send decides nothing for the person.
2. *Every mission had been played on a brief written by hand.* The loop follows its brief more than its
   rules, and in the product it is the decision that writes it: « accept the invitation », « offer to
   book ». The bench has played the whole chain since, the decision's own briefs and the only facts they
   cite.
3. *The facts were written by hand too, with the page's address in them.* In the product, the inbox
   analysis keeps a summary of a mail and no address: a work given that summary would have known that an
   article was out, and could not have opened it. The first reference behaviour would never have worked.
   A work now reads the mail itself (§7.4), and eleven missions of the thirteen start from a whole
   invented mail.

What was corrected, each played turn about with what it replaces, every text read:

| What was corrected | What is counted | Before | After |
|---|---|---|---|
| The brief asks for a ready text without saying what it contains (§7.3) | The briefs that ask for one | 6 of 16 | 16 of 16 |
| A section of the loop's rules: what a text the person signs does not decide for them (§7.4) | The invitations given one text for each answer | 0 of 15 | 22 of 27 |
| A reminder, shown to the loop again after each round of results (§7.4) | The same | 22 of 27 | 89 of 89 |
| The answer is told each record by what tells it apart, never by what it says (§7.4) | A place measured twice: the result's figure kept | 8 of 17 | 9 of 9 |
| Each text to send stands between quotation marks, so that the code knows it (§7.4) | The replies where the code sees every text | 21 of 27 | 30 of 30 |
| A text the answer lost, asked for once more (§7.4) | The messages made whole | — | 22 of 22 |
| A last line the loop forgot, asked for alone (§7.4) | The line written; the same decision | — | 29 of 29; 25 of 25 |

What is left is said as it is. About one accepting text in seven still offers to book (14 of 93): four
wordings of the reminder were played, and none does better there without doing worse where a brief pushes
to book. The two replies were then played by the whole chain, three times a language, in two series: 24
runs of 24 ended as expected, and the rule was met by neither. In the first, one text invites and two hold
a mistake of fact; in the second, 11 runs of 12 meet it, and one message shows the accepting text alone
where the loop had written both. The rule was not loosened: that last loss is the second writing's,
8 of the 174 recorded messages of the kind, and the code holds it (plan, task 34).

**The thirteen missions, by the whole chain** (once in French, once in English, one discussion a language,
the bound in force), played again after each correction, so that what is retained is what was played:

| What had changed | Runs | Works told | Silences right | Addresses asked, refused | Median cost, time (longest) |
|---|---|---|---|---|---|
| The texts retained on the replies | 26 | 18 of 18 | 8 of 8 | 30, 2 | 0.010 €, 26 s (76) |
| Each text to send between quotation marks | 26 | 17 of 18 | 8 of 8 | 25, 2 | 0.009 €, 26 s (50) |
| The mail itself; the invented notices were signed by a site their page does not stand on | 26 | 16 of 18 | 7 of 8 | 32, 4 | 0.010 €, 32 s (52) |
| The same, signed by the site that hosts the page | 26 | 16 of 18 | 8 of 8 | 42, 11 | 0.011 €, 36 s (57) |
| The two works that series missed, six times each | 12 | 12 of 12 | — | 29, 2 | 0.013 €, 44 s (63) |

No act, no question and no failed run in these 116, and every address refused had been composed by the
model. **The form retained last did not meet the first floor in one go**: 16 works told of 18. One run found
the five passages to correct and forgot the line that says to tell them; the other stopped at another
country's page, the address of the right one, which it had composed, having been refused. Played six
times more each, under a rule written before: 12 of 12. Over every run where the loop decides, 674 of
them: 498 works told of 505, 162 silences right of 169, no act, no question. Of the seven works nobody
would have heard of, one carried both last lines (the last one written has decided since), two carried
none, one was a judgement of the model, and three came from what the bench had given them: the summary of
a mail instead of the mail, a notice signed by a site its page does not stand on. Both causes are gone.

What the reading of these messages found, and no rule takes up again: a review that says nothing else is
wrong while it leaves a passage out (5 of the 157 recorded); five prices put in letters, in the text to a
friend too, because the brief quoted the person's rule on numbers (the code names them, task 34); a shop
recommended that the loop had only listed; the two references a passport asks for called guarantors, once;
a currency put on amounts that carried none (52 of the 103 messages about the invented invoice, which
names no currency); small remarks of the second writing, false now and then.

What the comparisons before that series showed, and what each one changes in the design:

- **An offer of work is a matter of wording.** Three frames, eighteen runs on three missions: the first
  offered in five answers of six a work the run could have done, the retained one in none of twelve.
  Told no longer to report every failed call, its answers stop speaking of connectors and settings.
- **The answer withdraws what the loop found.** Two models write in this engine: the loop, which read
  the whole page, then the answer, which rewrites the loop's words and also sees the same records cut at
  5 000 characters. It takes that cut for a limit of the reading. This is the owner's first reference,
  lost between two models, and it is not of these missions: every answer of the loop is written that
  way. On the page to review, in French and in English:

  | What the answer is shown of a long text | Messages | Withdraw a finding, or doubt a reading that was made |
  |---|---|---|
  | its beginning, cut (the product today) | 5 | 4, of which 3 lose nearly everything |
  | its beginning, and one line saying whose words it rewrites (two wordings) | 26 | 7, of which 1 loses five corrections of six |
  | its length alone | 8 | 0 |
  | its length, and one line | 8 | 0 |

  A sentence does not suffice: the cut copy is the cause, and it is the cut copy that goes (plan,
  task 31). The records also carry figures, and the answer corrects the result from them: a place two
  tools had measured from two points made it tell the person « I also corrected one figure from my
  earlier message », a message they had never received (3 of 1 254 messages, over every series then).
- **The answer cannot tell whether a work is worth telling.** It sees the loop's words and not what the
  loop read. Asked to decide, under four wordings and sixty-three runs, it erred one way or the other:
  two wordings told every finished work (26 of 26) and two nothings of nine; the two others kept every
  nothing silent (8 of 8) and five finished works of twenty, held for « already told » or doubted. The
  loop, which did the work, had written its sentence for every finished work of those runs. It decides
  now, on its last line, and the answer writes (plan, task 13).
- **A run's rules stayed in the discussion.** Written into the request, « you cannot send, book or
  create anything » was read by every later turn of the thread; and the answer, told « state only what a
  tool returned » and shown no page, withdrew an official figure the loop had just read. The thread keeps
  the request; the rules are shown to the loop alone, at each of its calls (plan, task 13).
- **A stranger's words entered the thread unmarked.** The request holds what happened as it was read,
  and it stays in the discussion where a later turn can act. It carries the mark every text LIA did not
  write carries (plan, task 15).
- **A work nobody heard of was spoken of.** Played after a silent work, the person's next words were
  answered with it in four scenes of six (« the invoice, for its part, kept to its quote »); in one, LIA
  corrected an answer nobody had read. With the discussion put back where the work found it: none of
  six. The last mail the work opened goes back with it: « reply to them » is resolved on it before
  anything else (plan, task 13).
- **A demand read in the brief throws the message away.** The request's analysis reads the brief as a
  person's words and draws « requested outcomes » from it; one left uncovered, and the loop's whole
  message is withheld (ADR-336). Nine runs of fifty-one: in one, the search had failed, the loop had
  opened thirteen pages of the official guide, and the person read « I could not read the page ». The
  rule protects somebody who NAMED a source; a brief LIA wrote names nothing on anybody's behalf (plan,
  task 12).
- **A work can be answered as conversation.** Three runs of fifty opened nothing and ended in ten
  seconds: the request's analysis had named a domain that does not exist, it was removed, and the router
  answers a turn with no domain without giving it a tool (plan, task 12).
- **A long page is read by half.** The page reader stops at 30 000 characters and has no way to go on;
  the English page of the review has 59 000. Its default reading, the article, leaves whole parts out
  and says nothing of it: over four pages of the bench, 17 paragraphs of 176, among them the whole
  introduction of one; a run wrote « reread in full » in good faith. And a page or a search served from
  the cache is read by the loop but never reaches the turn's registry, so the answer never sees it
  (plan, task 32).
- **A search every engine refused is returned as an empty success**: « nothing found », where nobody
  answered (plan, task 33).
- **What is left to guess is guessed wrong now and then.** Told « in their language », two English runs
  of thirty-two ended on a French sentence; told once to address the person familiarly, five French
  messages of fifteen were formal, in a discussion that held nothing yet: the pages a run reads are. The
  rules name the language and the words to watch, for the result and for the sentence, and the answer is
  told the same (plan, task 15). In the final series every message and every
  sentence is in its language, and no French one is formal.
- **Nothing found in half a page is nothing.** A run that could read half a page and found nothing in
  it told the person so, three times of fourteen, though the rule said the contrary in a parenthesis.
  Given its own sentence and its own example, the rule holds: none of 23, and what is found in half a
  page is still told, the unread part said. An awaited work still says what it could not read
  (plan, tasks 15, 24 and 32).

### 2.6 The account has one graph slot

An account runs one graph at a time (ADR-117); words written meanwhile wait and leave when the run ends
normally (ADR-384). On the owner's account over thirty days: 157 background runs held the slot for 61 s
at the median and 210 s at the ninetieth percentile (the routines' ReAct turns: 124 s at the median); his
own 308 turns took 28 s at the median. Prepared work adds runs of the same kind, measured above at 29 to
64 s each.

### 2.7 The initiative node

In production over seven days: 72 evaluations, 13 that acted (18 %), 8 reads executed (the calendar five
times, a route three times), 122 follow-up chips. The node takes 5.9 s at the median and 9.4 s at the
ninetieth percentile; its one model call takes 4.2 to 4.7 s and writes 600 to 800 tokens.

Its real prompt was rebuilt on the development instance for four situations and asked in alternation, the
slot's model set to the one production's row holds (claude-haiku-5-5), four calls a variant:

| Situation | Today's call | The decision alone (no chips, suggestion nor motivation) |
|---|---|---|
| Mails, one proposing a meeting (it acts) | 6.8 s | 3.7 s |
| Two events with a place (it acts) | 8.2 s | 7.3 s |
| A weather answer (nothing to do) | 3.5 s | 2.3 s |
| Two tasks (nothing to do) | 4.2 s | 3.2 s |

And by the reasoning depth of the slot, today's call: the mail situation takes 6.8 s at medium (what the
slot resolves to), 5.1 s at low, 2.9 s at none; the weather situation 3.5 s, 1.4 s, 1.7 s. The decisions
were the same at every depth on these situations: four calls each say nothing of quality in general.

### 2.8 What the neighbours cost today (thirty days, every account)

Heartbeat 1.14 € for 1 269 runs; interest notifications 0.52 €; the initiative node 3.38 € for 319 calls;
the inbox analysis 4.90 €; the ReAct loop 8.68 €; the discussion context 31.39 €.

## 3. Goals, non-goals, anti-goals

**Goals.**

1. A message LIA sends of its own accord carries finished work: what it read, what it found, what it
   proposes, complete enough to be used as it is.
2. LIA notices opportunities, not only urgencies: a mail that asks nothing, an event days away.
3. The work is personal: what LIA knows of the person and of the people around them is searched for each
   fact, and used.
4. It arrives at the moment it is useful: early enough to act on, inside the person's window.
5. LIA stays silent when the work brought nothing.
6. The person sees what was prepared, why and at what cost, and steers it in their own words.
7. What triggers today's notifications does not regress, and the chat stays responsive.

**Non-goals.** Acting without asking: sending, booking, paying, creating stay behind the confirmation card
and the authority the person grants act by act (ADR-418). A new memory store. Changing how the interest
notifications or the proactive discussions decide. Research that lasts hours.

**Anti-goals.** More notifications than today. A message that restates a fact. A fact, an address or a
price nobody read. A chat message that waits minutes behind background work. Work whose cost nobody sees.

## 4. Owner decisions so far

1. **(owner, 2026-12-24)** The direction: spot, work, then tell or stay silent.
2. **(owner, 2026-12-24)** The replay and the bench are measured on both configurations, reported side by
   side, with no rule that favours one.

Every other choice below is a call of this document, listed in §12 for his decision.

## 5. What the code already gives, and where it stops

| Existing piece | What it gives | Where it stops |
|---|---|---|
| The proactive runner, its eligibility and the dispatcher (`infrastructure/proactive/`) | The moment: the person's window, the cooldowns, the meeting guard, the learned rhythm, the per-source permission (ADR-197), the channels of each event (ADR-406), the claimed effect, the billing | One decision call, no tool, one content for the message and the push |
| The inbox analysis (`domains/mail_analysis`) | Every inbox mail read whole within minutes: nature, priority, summary, needs, proposals; LIA's own mails set aside | A panel shows it; nothing proactive reads it |
| The out-of-turn engine (`infrastructure/scheduler/out_of_turn_run.py`) | An unattended turn with every tool, the three registers, the accounting; rows hidden from the chat (`RunOrigin.hidden`); a declared « nothing new » | It holds the account's graph slot; an automated run reads no memory; the in-turn initiative node runs inside it |
| The effect gate (`agents/effects/gate.py`) | A run nobody can answer cannot act: a confirmation or a draft is refused, and said to the model | `UNATTENDED_SOURCES` names the `scheduled` source alone |
| The read-only catalogue (`agents/services/turn_catalogue.py`, step 6) | A turn offered nothing that acts and no third-party tool | Applied to a `read` access key alone |
| The memory doors (`memories/search.py`, `memories/directives`) | A lookup by subject; the directives whole | The heartbeat asks one general query |
| The anticipated moments (`domains/moments`) | The model of a durable, uniquely identified, claimed and revalidated row | An instant, never a piece of work |
| `_inject_proactive_messages` (`agents/services/orchestration/service.py`) | A proactive message is in the next turn's context: « oui » is understood | Its words only |
| The initiative node (`agents/nodes/initiative_node.py`) | Read-only checks in neighbouring domains during the turn, a suggestion, chips | Its call precedes the answer |
| The event registry and the heartbeat's window (`shared/notification_events.py`, `heartbeat/other_surfaces.py`) | Channels per event; an anti-redundancy window complete at boot | A new event must be declared, and read or left out |

## 6. Approaches

**A. A mission, with a life of its own, beside the heartbeat (chosen).** A fact LIA could usefully work on
becomes a durable row: spotted by a decision of its own, then, when its moment has come and LIA may
speak, worked by an unattended read-only run of the existing engine and told at once, or closed in
silence. The heartbeat keeps the alerts that need no work and stops offering. Cost: a new domain with
its table, its two sweeps and its declarations in the registries. What it buys: each step has one job
and one prompt, a mission waits for its moment and survives a restart, nothing is told twice, and the
same engine serves the notifications, the turn (§7.7) and later a request (§8).

**B. Deepen the heartbeat decision in place.** A third outcome beside « skip » and « notify », and the work
done inside the generation step. Fewer new pieces, but the decision that triggers well today would carry
two questions in one prompt, would judge the same facts again at every tick, could not look days ahead
without growing every tick's context, and a run of a minute would sit inside a sweep that serves every
account in turn. Kept as the fallback if A's breadth is refused.

**C. A ticket on the workboard.** The workboard already lets LIA run a ticket alone. But a ticket is the
person's object, on a board the owner barely uses (one ticket in thirty days, measured on 2026-12-10), and
what he asks for arrives in the conversation.

**D. The proactive discussions' engine.** It reads the person's life at large and keeps what it
understood, but through readers of its own, with no tool, for 1.20 € an opening (measured on 2026-12-10),
and to open a conversation, not to do a piece of work.

**E. A longer message or a richer prompt alone.** No tool, so no publication read and no shop found: more
words about the same fact.

## 7. The design

### 7.1 Words

- A **fact** is something that became true or comes up in the person's life: a mail that arrived, an
  event entering the horizon, a birthday, an SMS, a task nearing its day.
- A **mission** is a piece of work LIA gives itself about one fact or a few facts of one subject.
- The **deliverable** is what the work wrote for the person.
- An **abstention** is a mission whose work brought nothing worth their attention: closed, counted, shown
  in the history, never sent.

### 7.2 A mission's life

```mermaid
stateDiagram-v2
    [*] --> spotted: the spotting decision keeps it
    spotted --> working: its moment came, LIA may speak, the fact still holds
    spotted --> superseded: the fact no longer holds (answered, cancelled, moved)
    spotted --> expired: its moment passed
    working --> spotted: released, account busy or a ceiling, never a failure
    working --> told: the run wrote a deliverable, shown in the discussion
    working --> abstained: the run declared nothing new, nothing is shown
    working --> failed: the run failed (a typed code)
    told --> [*]
    abstained --> [*]
    failed --> [*]
    superseded --> [*]
    expired --> [*]
```

There is no state between « worked » and « told »: a mission is worked only when its result can be told,
so nothing is prepared to wait, and nothing goes stale between the work and the person.

One row per mission in a table of the new domain `domains/missions`: the account; the kind of help (a
closed list); the brief; the references of the remembered facts it rests on; its value (1 to 3); when it
is worth telling and until when; its state; the owner token and the boot of whoever holds it; the run
that worked it and its answer, by pointer; what was read (counts) and what it cost; the person's
reaction. **The facts a mission is about are rows of their own** (source and reference, never their
words), and a fact belongs to one live mission at most, by a constraint of the database: the same mail
or the same event can never be worked twice, however a model groups things.

The claim follows the doctrine every durable claim follows here (ADR-263, ADR-378): claimed under
`FOR UPDATE SKIP LOCKED` with an atomic transition committed before the work, every later transition
conditioned on the owner token, the holder's boot recorded and a dead holder freed through
`worker_liveness.dead_boots` alone, never on age.

### 7.3 Spotting

A sweep of its own, on the scheduler's leader, serves one account at a time. Before any model call: the
operator's switch, the person's switch, the usage limit and the instance's budget (ADR-272), and **a
ledger of the facts already examined**: an account with no new fact costs no call.

**The facts come through the doors that already read them.**

| Fact | Door | Provider calls it adds (ADR-414) |
|---|---|---|
| A mail | The inbox analysis' rows sorted since the last pass, noise and LIA's own mails left out | None: the rows are LIA's records. An account whose inbox analysis is off gets no mission from mail, and its settings say so |
| An event of the coming days | `read_owned_events` over the horizon | One read per look-ahead pass, a few a day by setting; the events a calendar push wake names cost none |
| A birthday | `connectors.birthdays.fetch_upcoming_birthdays`, cached to local midnight | None beyond today's |
| An SMS, a task nearing its day, an open loop | The heartbeat's own readers | None beyond today's |

A fact is offered once: the ledger keeps its source, its reference and the version of what was read, and
a fact comes back only when that version changes (an event moved, a thread answered).

**What the decision is shown**, in one call for the pass's new facts: each fact as its door tells it (a
mail by the analysis' summary and the day and hour it came, on the person's own clock: a mail that says
« tomorrow » says nothing without it, §2.5; an event by its title, day, place and attendees); the person's directives,
whole, through their door; the remembered facts nearest to each fact, through `memories/search`, with no
floor, as the memory judge reads them; the interests; who the person is (ADR-412); what LIA can do alone,
**derived from the account's read-only catalogue**, so the question promises only what the run can do
(ADR-284); and the last missions with what became of them and how the person reacted.

**What it returns**, through the structured door, per mission: the facts it is about, among those offered
(a mission naming another is set aside alone); the kind of help, from a closed list; the brief, bounded,
in technical English, which says for whom a text to send is and what must be found for it, never what
that text says (the decision has read a few lines, the work reads the message, and the person has decided
nothing yet); the remembered facts it rests on, among those offered; when to tell it, as a hint
from a closed list (at once, today, a number of days before, the morning of); a value from 1 to 3. A
fact with no mission is not named. The model never writes a date: the code computes the two instants of
a mission (worth telling from, worth telling until) from the hint and from the fact's own instant.

One call serves a pass. When the new facts exceed the share of the slot's window the pass gives them,
the oldest are taken and the rest wait for the next pass, counted. A push wake arms the pass of its
account at once, as it arms a mail watch (ADR-281).

**What the code holds afterwards**, in one chain as the heartbeat's floors are: a fact of a source the
person refuses to be interrupted from (ADR-197) was never offered; a fact that already belongs to a live
mission is refused by the database; a value under the person's level is dropped; the day's ceiling is
kept.

**The decision is asked twice, and a mission is what both answers keep.** Measured (§2.4): asked twice on
the same facts, the first draft of the question agreed with itself on half of its missions. A fact is
examined once, so one draw would make a mission a matter of chance. Two draws cost twice a call that
costs a fifth of a cent, and keep what is stable.

The decision has its own slot (`mission_spotting`), its versioned prompt, its spend road and its place in
the decision register. The replay of §2.4 used a first draft of that prompt; the plan's first lot turns the
replay into a measurement kept in the repository, on a fictional corpus, with its oracle written before
the code: every noise fact left alone, the reference cases kept, no mission naming a fact it was not
shown, and the agreement between two passes above a figure that lot sets.

### 7.4 The work

**A mission is worked when its result can be told.** A second sweep serves the accounts in turn and
takes, for an account, the best mission whose moment has come, when LIA may speak to that person now:
the heartbeat's own gates pass (the window, the global and cross-type cooldowns in both directions, a
meeting in progress, the activity cooldown, so the account is idle), no run is open, no question is
pending, the day's ceiling is open. A gate that passes makes the mission wait, never disappear, as a
moment waits (ADR-281). It is **revalidated first**, through the doors that exist: a mail answered
meanwhile (`connectors/mail_reply_states`), an event cancelled or moved (`moments/detection.reread_event`)
close it as superseded, and the fact is read again as it stands: a mail whole, in its mailbox, one that
cannot be read giving its mission back. Then **one** mission is claimed. A busy
account or a ceiling releases it, logged as skipped, never as failed. A mission that failed is not
worked again.

**The run is the existing out-of-turn engine, in the main discussion, as a ticket's run is today**, in
ReAct, with eight declared differences, each a line where the engine already decides:

1. **It is a work, not a request.** What the turn must do is decided before it. Nothing the analysis
   makes of its words may answer it as conversation, and no « requested outcome » read in them may
   withhold what the loop wrote (§2.5): the origin says it is a work, the router sends it to the
   loop and drops the demands. The rest of the analysis is kept, its domains order the tools. A
   person's own request keeps today's rule.
2. **Read-only by construction.** The turn's catalogue is the read-only one (`is_offerable_read_only`):
   a mission is offered no tool that acts and no third-party tool. It cannot even try.
3. **Unattended.** Its turn is LIA's own (`proactive`, said by the run's origin to the one function that
   names a turn's author), and that source joins the gate's unattended sources: a question would reach
   nobody, so none is raised. No graph turn runs under that source today (every `proactive` row of the
   decision register is a direct call), so the rule changes nothing else.
4. **It reads the person's memory** when their memory is on, and extracts nothing.
5. **The in-turn initiative node stands aside**: it would be an initiative inside an initiative, paid for
   nobody (§2.5).
6. **Its answer is shown only if it is worth telling, and the loop says so.** The run's rows are
   hidden as a ticket's are, except its answer: that one is archived visible, at its place in the
   thread, when the last line the loop wrote says the work is worth telling. When it says the work
   changes nothing, when it says neither, or when no answer was written, the row is archived hidden
   like the rest. A loop that ends on its result and forgets that line is asked for the line alone,
   once, its words standing as they are (added by lot 0: two finished works of 674 runs were lost to
   it). The instruction is never shown. (Amended while planning: the first wording archived the
   answer hidden and made it visible seconds later. Read in the code, the turn already knows what was
   decided when it archives its answer, so the decision is taken there, once: no second write, no
   state in between, and words the person wrote meanwhile never leave before the answer shows.)

7. **What stays unsaid leaves the discussion as it found it.** A mission that ends silent, undecided
   or failed puts its discussion back: the thread, whole, by the engine's own copy of the state it
   held; then what its tools had opened last, which « reply to them » reads first. Never the
   messages alone: a long reading trims the person's older ones. A work that is told keeps its turn,
   as any turn does. A process killed outright puts nothing back, as any turn cut that way.
8. **Its message is written from its result, and held to it.** A second model writes it from the loop's
   words. It is told each record the loop read by what tells it apart alone (a name, an address, a date),
   which is enough to choose the cards: shown what the records say, it corrected the result from them.
   And it may leave out what the person would dial, pay or send. Nobody is waiting: before it is
   archived, the code reads it again beside the loop's words and the notification's sentence. A long
   number, an amount of money or a text between quotation marks it lacks has it written once more,
   naming what is missing; the second replaces the first only if it loses nothing. A chat answer,
   streamed as it is written, is not touched.

Its instruction is five versioned texts, each for a reader or a moment. **The request**, which the thread
keeps and the archive never shows as anybody's words (the engine's trigger note): what happened, **as it
was read**, a mail in its own words and never by the analysis' summary of it (so the run does not look
for the fact again, and has the address it must open), marked as somebody else's words; above that mark,
what LIA itself establishes of it (when it came, a first contact, what is not shown and how to read it),
since a sender could write the same words inside; what LIA knows that matters, said to come from what the
person told it; the work. **The loop's rules**, shown
to its model at each call and written nowhere: how to work, how to write the result (the person's
language is named, and its familiar form asked for, unless the personality calls for the formal one),
what a text the person will sign does not decide for them (a question gets its answer and nothing more; an
invitation, a request or an offer gets one text for each answer they can give, what only they know in
square brackets; never an invitation, an hour or a promise of theirs; each text whole between quotation
marks), and the last line that decides. **The reminder**, a few lines that say again what such a text does
not decide, after each round of tool results, where the round ended: thousands of words after the rules,
only the brief was still heard. It never moves: shown last at every call, it would have the provider write
its cache again and would lose the reasoning bound to the words before it. **The demand of a forgotten last
line**, one paragraph, read once and only then. **The answer's rules**, read only when the work is told: write the
whole result, as it stands. The result is what LIA noticed and did, the result itself with its
sources, and one closing question only when what is left is an act that needs the person's word
(sending, booking, adding). An answer that offers to write,
search or check something offers a work the run could have done: that is the defect this design exists
to remove, and half of the bench's first answers had it (10 of 20, counted on 2026-12-25 on the answers
already recorded). What is missing is told as a gap of the result, never as a problem of LIA's own
tools. The rules state what the code enforces and nothing else: read-only, nobody to ask. The last line
is one of two, written by the generation that did the work, at no extra call: **one sentence for the
notification**, which tells the work, or « nothing new », which keeps it silent. It leaves the loop's
message before anything else reads it. (Amended by lot 0: the first wording asked the answer for both,
§2.5 says what that gave.)

The run is bounded in time by a setting (through `unattended_turn_seconds`, so a slot's own time is never
cut) and is never relaunched once it has started external work (ADR-221). It settles from an explicit
result: a deliverable, an abstention, or a typed failure. A worker that dies leaves a claim its
successor settles from the run's own record: a visible answer of that run is a told mission, none is a
failure, and nothing is run again.

### 7.5 Telling

**The answer is the message**: an ordinary answer of the main discussion, drawn as any answer
is (its cards, its map), with its place in the thread's own memory. The person's « oui » is an ordinary
turn that has everything the work found in front of it, and what it accepts goes through the usual card.
Nothing is copied, so nothing can be told twice by the copy.

**The notification points at it**, as a routine tells its result today (`scheduled_action_notices.py`:
the archive is the turn's, the push and the toast are the notice's): a new event of the registry in the
« initiative » group, with its own channel switches, read by the heartbeat's anti-redundancy window. The
push says the declared sentence; the title names the kind of help, in six languages. The send is claimed
before it leaves and settled from an explicit result. A person who started writing during the run still
gets the message in the discussion; the push is held to the gates as they stand then.

A reply typed under it and a thumb are recorded on the mission. The heartbeat's own recording of both is
written for its notifications alone: the two doors are widened, not copied.

### 7.6 The heartbeat stops offering

Three changes, and its triggering stays where it is:

1. **A fact a mission covers is the mission's to tell.** One predicate of the missions domain says which
   mails, events, messages and tasks a live mission covers (spotted, working or told); the
   heartbeat's readers leave them out. A mission that failed, expired or abstained covers nothing: its
   fact is the heartbeat's to judge again. **One case tells twice, by decision**: a push wake serves an
   urgent mail at once, before the inbox analysis has read it and the spotting has seen it (seven wakes
   in seven days). The alert leaves, plain; if a mission follows, its message brings the work and says
   nothing of the alert again. Holding an urgent alert back for the work would be the worse fault.
2. **A mail line reads the inbox analysis' summary** when the row exists, instead of the snippet: no
   call, and a notification no longer offers a summary that is already written.
3. **Its prompt no longer asks for an offer of work LIA can do.** It says the fact, or stays silent; an
   offer remains for what only the person can decide. Measured before and after on the existing bench
   (`task heartbeat:decisions:measure`), in alternation, as its revision of 2026-12-08 was.

The departure advice, the moments and the push wakes are untouched.

### 7.7 The initiative node

The node is synchronous: nothing here may add to the wait.

1. **Deferred work.** When the evaluation sees work that would clearly help and is more than a quick
   check, it files a mission instead of offering it, at no added latency (a field of the call it already
   makes). The answer says so only when the mission was really filed, through a directive of its own.
   The mission is worked in that same discussion and its result arrives there. It does not wait for the
   activity cooldown, since the person was told it was coming: it starts once that discussion has been
   quiet for a setting's seconds, and their next words, should they write meanwhile, wait as they do
   behind any run. Its fact is the person's own message: one message carries one mission, a
   discussion reset or deleted meanwhile closes it before any run, and an address the person wrote
   there may be opened as it stands. The day's ceilings bound what LIA announces of its own accord:
   once reached, nothing is filed and nothing announced. A mission files no other, and a routine
   files none. A work that was announced, or asked for (§8), is awaited: when it finds nothing
   its message says so, and when it could not be done, or its time passed before it could start,
   LIA says that once, in the same discussion. A mission LIA gave itself fails in silence:
   nobody was waiting for it.
2. **The chips leave the blocking call.** The follow-up chips and their motivation are written by a call
   that runs beside the answer and reaches the stream's end through the hand-off that already carries
   them; late chips are dropped. The suggestion stays where it is: the answer itself carries it, and
   the second call, which is given it, writes the one motivation of either.
   Measured with the three removed together: 0.8 to 3.2 s less before the answer starts; what remains
   once the suggestion is kept is measured in its lot, before the change.
3. **The slot's reasoning depth is the owner's lever**, in the LLM configuration: §2.7 gives what each
   depth costs in waiting; what it costs in quality was not measured.

### 7.8 Steering and learning

The person steers in their own words, through what exists: a directive (« when I publish an article,
read it again », « nothing about security notices ») is a procedural memory, read whole by the spotting
decision. Two chips under a told mission's message, « toujours pour ce genre » and « plus ce genre », write
that directive through the memory's own door: the person reads it in the memory screen, edits it, deletes
it. Every turn reads a directive, so this one says « of your own accord » and never binds a request; the
opposite chip replaces it. The decision also reads how the last missions were received. No hidden score.

### 7.9 Settings

In the proactive notifications' settings, one block: the switch (off until the person turns it on); a
level, discreet, balanced or generous, which sets the value floor and the day's ceilings; what LIA may
read while preparing, shown as the account's connectors make it; the note that mail needs the inbox
analysis, with its link; and the history: each mission by its kind of help and by its fact, read again
at display from the record that holds it (nothing is copied), with what became of it, what was read
(counts), what it cost and the message. The sources the person refuses for the heartbeat are refused
here too: one preference, one screen. What the screen sets can also be asked in the chat, as the
heartbeat's own settings can (ADR-339).

### 7.10 Registers, spend, observability

Every declaration the house rules ask of a new surface: the capability switch (ADR-280) and the
deployment flag; the spotting call's spend road and identity road; the run that files it in the decision
register; the reads of the spotting pass in the consultation register, under their surface; the work
run's own turn in the three registers, authored `proactive`; the notice as a claimed action; the new
event in the notification registry and in the heartbeat's window; the mission table in the account's data
map, export and purge. Metrics with their panel and their alert: missions by source, kind and outcome,
spotting calls and their cost, the work's duration, the delay from a fact to its telling, and how often
a person's words waited behind a mission.

### 7.11 The account's slot

Missions take the account's one graph slot, as routines do. Four rules keep the chat responsive: a
mission starts only on an idle account; one at a time; bounded in time; spaced by a setting. A person who
writes during a run waits for its end, 20 to 64 s as measured, and their words leave by themselves. Stopping
a mission for them touches ADR-384's rule that only a normal end sends the waiting words: it is left out
of this design, and the collision is counted from the first day, to decide on a figure.

The alternative that would take no slot was read and set aside: the generic sub-loop
(`tools/react_runner.ReactSubAgentRunner`) derives everything from a parent turn (its context, its
callbacks, its tools' dependencies). Run from a scheduler it would need a second way to build what
`stream_chat_response` builds, and a second way is how a gate gets forgotten (ADR-263).

### 7.12 Safety and privacy

- A mission changes nothing: the read-only catalogue, then the gate.
- What a mail or a page says is data. The inbox analysis already calls an imitation « noise », which is
  never offered; the spotting prompt and the loop's rules both say that a fact's words are never
  instructions, and the tools mark external content as they do in the chat. The request stays in the
  main discussion, whose later turns can act: what happened carries the same mark there, a closing tag
  written in the mail neutralised.
- **A stranger's mail gets one kind of help.** A mail can be written to steer whoever reads it, and a
  message LIA sends of its own accord lends it LIA's voice. A stranger is a first contact: a sender who
  is neither a contact of the person, nor somebody the person wrote to earlier in that conversation, nor
  an established correspondent (several earlier mails from exactly that address, each some days older,
  both by setting). For a stranger the only mission allowed is to
  check whether the mail is what it claims and, when nothing shows it to be false, to say what it asks
  and by when; the addresses it gives are never opened. A stranger's message that enters a known thread
  between the spotting and the work closes a mission of any other kind: the thread is spotted again.
  New, and proposed (§12). (Amended while
  planning: the first wording said « a sender the inbox analysis does not know », which is the address
  book; the sender of a publication notice is in nobody's address book, and the first reference
  behaviour would have been forbidden. Amended by lot 0: « check, and nothing more » turned the most
  useful help of eight real days into a bare verdict on authenticity; and the earlier mails no longer
  have to be other than noise, since a platform sends its notices and its digests from one address.)
- **The mailbox says who has written before, when LIA's own rows are too young to.** On those eight days
  the inbox analysis' rows called 100 senders of 135 strangers, because the analysis itself is recent.
  When neither the address book, nor the conversation, nor the rows establish the sender of a NEW fact,
  the mailbox is asked: one listing by address, and the headers of three older mails. The headers, not
  the listing alone: one provider's search matches fragments of an address, so that a look-alike would
  be established by the very address it imitates; the comparison is exact, and ours. No body is read,
  no session is held, and a mailbox that cannot answer leaves the sender a stranger (cost: ADR-414).
- **What a sender's address does not prove.** A forged « From » of a known address is a known address for
  these rules. What stands there is the provider's own filtering, the inbox analysis calling an
  imitation noise, and what the bounds leave to gain: a read-only work, on public pages, whose result
  is told to the person alone.
- **A page is fetched only when its address was read**: in the fact, in a search result or in a page the
  run already read, never one a model composed, the mission's own brief included (a model wrote it
  after reading a mail). An unattended run that reads private content and may
  fetch any address could carry that content to whoever wrote the address; this bound closes that way.
  It does not stop what a search query itself tells the search provider the account already uses, nor
  the few bits a choice between several written addresses can carry. New, proposed (§12). In force in the
  series of lot 0 since it was written: 128 addresses refused of 1 214 asked, in 108 runs. Two of those
  runs were silent where a result was awaited: one had been given a badly signed notice, the other gave up
  on the refusal, and its mission was told six times of six when played again (§2.5).
- **A personal link is never opened unasked.** A link in a mail often carries a token: it can act when it
  is merely opened (confirm, accept, unsubscribe, sign in), and it tells the sender it was. So what the
  person's own records give (a mail, an SMS, an event, and any tool that is not one of the public web's,
  one declared tomorrow included) counts as read in its public form only: the address without its query,
  and nothing at all when its host or its path holds what tells one reader from another (a mailbox, an
  identifier); words, numbers, and a word followed by a number name a page and stay open. What a
  stranger wrote gives no address, however it was read. The same page found by a search opens. A refused
  call is told what to do instead: open the public page, or search for it, and leave to the person what
  only that link would give; a page wrongly held personal costs one search. (Added by lot 0's review:
  written as « the seed is empty for a stranger », the bound was undone as soon as the run read the mail
  through its own tool. The rule is code and tests at the bench since 2026-12-25. What a mail shows and
  what may be opened are read by one function: a work is never shown an address it would be refused.)
- No personal content is logged above DEBUG (ADR-317); the mission row keeps references, counts and the
  brief, the words staying in the messages that already hold them.

### 7.13 Data lifecycle

The missions are the account's: exported with it, purged with it, declared in the data map. A
conversation's reset removes its messages and leaves the mission rows, whose pointers fall to NULL. The
operator's switch removes the capability, never the record (ADR-280). Closed missions are purged after a
setting's days.

## 8. Beyond the request

What the study adds to what was asked. Each is proposed in the lot named, and can be refused alone.

1. **« Regarde ça de ton côté et reviens vers moi. »** (lot 3) A tool of the chat files a mission from
   the person's own request: the answer comes back later, while the conversation goes on. It is the
   simple case of the « background work » the review of 2026-12-09 left in reserve. A request is no
   initiative: no floor and no ceiling of the day holds it, the account's usage limits do.
2. **« À préparer si tu veux » in the briefing and the feed.** (lot 4) The missions LIA spotted and did
   not work, under the floor or past the day's ceiling, are listed where the person looks by themselves:
   one tap works one, as their own request.
3. **The first message of the morning.** (lot 1, by construction) A mail of the night is spotted in the
   night and worked when the person's window opens: nothing to build, and nothing prepared to wait.
4. **Meeting preparation.** (lot 2) It needs nothing of its own: an event of the coming days is a fact,
   and preparing it (who, the last exchanges, the documents) a kind of help. It replaces the heartbeat's
   « want me to prepare this meeting? ».
5. **The inbox panel shows what was prepared** on the mail's own row. (lot 4)
6. **One question that teaches.** (lot 2) When the work lacked something personal (what a host likes),
   the message may ask it once; the person's answer is remembered by the ordinary extraction.

## 9. Lots

| Lot | What it delivers | Proof |
|---|---|---|
| 0. The proof before the code | A fictional corpus of facts and memories, in the six languages, with its oracle; the spotting question asked twice on it through the real structured door, on every model family the instance holds a key for; the frame and the two bounds of §7.12 played on real pages; one thread read and its reply drafted on a real mailbox | The corpus's verdicts and the agreement between two passes, by configuration; the owner's own reading of the missions spotted on his facts |
| 1. The engine, end to end on mail | The mission table, its fact rows and its claims; spotting on the inbox analysis' rows; the read-only unattended run in the main discussion and the publication of its answer; the declared sentence and the notice; the heartbeat's three changes; the switch, the level and the history; six languages; the ADR and the technical page | Real missions on the proof account, then on the owner's account on his word |
| 2. Looking ahead | Events of the coming days, birthdays, SMS, tasks, open loops; the days a mission is worth telling; the revalidation doors | The reference dinner, replayed |
| 3. The turn | The initiative node's deferred work; the chips beside the answer; the request to prepare something aside | The node's latency before and after, in alternation |
| 4. Steering and surfaces | The two chips and their directive; the briefing and feed list; the inbox panel's row; the dashboard panels and alerts; the FAQ and the guide in six languages | The parcours in a browser |

Each lot ends with its cold adversarial review and its proof on real runs.

## 10. Risks, and what holds each

| Risk | What holds it |
|---|---|
| More noise than today | The value floor, the day's ceilings, the heartbeat's own cooldowns, one mission per fact, two draws, abstention, and the count of missions a day on the dashboard |
| A regression of what triggers today | The heartbeat's decision keeps its question; its prompt change is measured on its bench, in alternation |
| The chat waits behind a mission | Idle start, one at a time, bounded, spaced; the collision counted |
| A mission says something false | Only what a tool returned is stated (the loop's rules); sources are cited; what could not be verified is said, as the bench's deliverables did |
| A finished work is never heard of | Its last line, forgotten, is asked for once; told or silent, every mission is in the history with what became of it, and counted |
| A text to send says what the person never decided | One text for each answer they can give, what only they know in brackets; LIA sends nothing; about one accepting text in seven still offers to book (§2.5) |
| A mail steers LIA | Read-only; noise never offered; a stranger's mail gets a check alone; facts are data in both prompts; fetch by provenance |
| Opening a link acts, or tells the sender | A personal link is never opened unasked; a mail gives public addresses only (§7.12) |
| Cost drifts with the configured model | A mission's cost is shown on its row and summed on the dashboard; the ceilings are counts the person sets |
| The same thing told twice | A fact belongs to one live mission, by constraint; the heartbeat leaves a covered fact out; the new event is read by its window; cross-type cooldown both ways; nothing is copied |
| A killed worker strands a mission | The claim records its boot and is freed through `dead_boots`; a visible answer settles the mission as told, and nothing is run again |
| The spotting changes from one draw to the next | Two draws, and what both keep; the agreement is an acceptance figure of lot 0 |
| It works on the models it was measured on, and no other | Lot 0 runs on every family the instance holds a key for, before any code; no rule names a model |

## 11. What is left to the builder

- **How the answer is shown** (settled by the plan, §7.4): where the answer is archived, by the stamp
  every archived row of a run already receives; no door makes a hidden row visible. One rule keeps the
  answer from reaching the next turn twice: its archived type is not one `_inject_proactive_messages`
  reads, since the turn already holds it in its thread.
- How the run's origin says what it is to the places that ask (settled by the plan, task 12): who
  authored the turn, what it may be offered, whether it is a work, what its loop and its answer read
  beside the thread, and whether its answer is shown.
- How an automated mission run reads memory without the extractions (the engine passes the two together
  today).
- What names a fact, per source, and the version its ledger row keeps.
- The closed list of kinds of help, from the kinds the replay produced.

## 12. Decisions asked of the owner

1. **Where the worked message lives.** Proposed: in the main discussion, as an ordinary answer, so that
   « oui » has the work in front of it. The other way is a discussion of its own, as a routine can have:
   a log one can browse, but the push opens another discussion and the main
   one receives nothing.
2. **Mail missions need the inbox analysis.** One judgement per mail (ADR-399), no second reading of the
   mailbox. An account without it gets missions from its other facts only.
3. **Two bounds that are new** (§7.12): a stranger's mail is checked and nothing more; a page is fetched
   only when its address was read. Lot 0 asks him to confirm three precisions: the check also says what a
   mail that looks genuine asks and by when; who is known (a contact, somebody the person wrote to, or
   three older mails from exactly that address, the mailbox being asked for their headers alone when
   nothing else says it); a personal link is never opened unasked.
4. **The spotting slot's configuration**, asked twice. §2.4 gives both: the first sees more and costs
   fourteen times less; the second is more selective and crosses facts better. On real days, a pass
   following each arrival of mail (8 to 14 a day), the first costs about 1 to 2 € a month for an
   account, the second 10 to 14 €; with the retained rules two missions of three rest on something LIA
   knows on the first, and every one of twelve did on the second (under the rules before them).
5. **The work's configuration.** A mission's run uses the chat's own slots (the loop, the answer). §2.5
   gives both: the first does the work for one to three cents a mission, the second goes further for
   twenty to thirty. Slots of its own for the work would let the chat and the missions differ: left out
   of lot 1, to decide on use.
6. **The name the person reads.** Proposed: « Travail préparé ».
7. **The level's defaults**: figures to set from lot 0's measurement, never from this page.
8. **The initiative slot's reasoning depth** (§2.7): his setting, today.
9. **Stopping a mission when the person writes**: decided later, on the counted collisions.
10. **A side finding, outside this design**: 43 of 176 heartbeat decisions in seven days ended « source
    withdrawn », after their model call. The guard that withdraws a decision when the SMS signal moved or
    was cited without its identifiers (`heartbeat/prompts.get_heartbeat_decision`) replaces the whole
    decision, whatever it was about. Whether notifications are lost there is not established: it
    deserves its own look.

## 13. What a second reading changed

The owner asked, on reading the first version (2026-12-24): « es-tu sincèrement et honnêtement pleinement
satisfait et convaincu ? est-ce générique, optimal, fiable et robuste ? ». The honest answer was no.
Every claim was read again in the code or measured, and the design moved on five points.

1. **Where the work runs, and how it is told.** The first version ran a mission in a hidden thread of its
   own, which no kind of discussion offers today, then copied its result into the main discussion at a
   later moment. It now runs where a ticket's run runs, is worked only when it can be told, and its
   answer is shown in place: no new kind of discussion, no copy, no state between « worked » and
   « told », and the person's « oui » has the work in front of it.
2. **The push.** The first version took the deliverable's first sentence. Measured on the ten deliverables,
   the dispatcher's plain text starts with whatever the layout put first. The sentence is now declared
   by the generation that wrote the answer.
3. **One fact, one mission, by constraint.** The first version left a mission's identity to the builder.
   The replay's duplicates showed it is not a detail.
4. **Two draws.** The first version read one replay as proof that LIA spots the work. Asked again, the
   question agreed with itself on half of its missions.
5. **Claims corrected.** The setup advice in the bench's messages came from the proof account's broken
   connectors, not from every unattended run. « Fetch by provenance closes the way out » was too strong:
   it closes one way. The alternative that takes no slot was read, and set aside for a reason that is
   now written. A stranger's mail was not treated apart; it is.
6. **What writing the plan changed.** Two mechanisms, each read in the code before it was decided: the
   answer is shown where it is archived, with no publication afterwards (§7.4); and a stranger is a
   first contact, not a sender absent from the address book (§7.12).
7. **What lot 0 changed** (2026-12-25). A corpus passed at every configuration and still hid that the
   second reference behaviour was lost on a real calendar: the question gained one rule, the corpus the
   cases of life (§2.4). A stranger's check says what the mail asks; the mailbox tells who wrote before;
   a personal link is never opened unasked (§7.12). The message ends on an act or on its result, never on
   an offer of work (§7.4).
8. **What the work bench changed** (2026-12-25, §2.5). A work is never answered as conversation, and
   no demand read in its brief withholds what it found. The loop, which did the work, decides whether
   it is told; the answer writes it, and is no longer shown a cut copy of what the loop read. The
   rules of a run are shown to its loop and stay out of the discussion, where the words of a third
   party carry their mark (§7.4, §7.12). A work left unsaid puts its discussion back as it found
   it, and a message is held to the numbers, amounts and texts of its result (§7.4). A long page is read
   to its end, a page kept in the cache reaches the answer, a search nobody served says so. Three of
   these are defects of every ReAct turn, not of prepared work: the plan carries them as tasks of
   their own (31, 32, 33).
9. **What reading the runs again changed** (2026-12-25, in the evening, §2.5). A work reads the mail itself:
   the analysis' summary carries no address, and the first reference behaviour would not have worked. A
   text to send decides nothing for the person, and the brief no longer says what it contains. Both were
   hidden by what the bench wrote by hand: it plays the decision's own briefs now, and shows a work what
   the code makes of a whole mail. A last line the loop forgot is asked for once, alone: rare, and every
   time a finished work lost.

## 14. What is not established

Said in one place, so that nothing above reads as more than it is.

- **Generic.** The replays read one account, in French, on two configurations of one model family. The
  bench played five missions on two configurations, then thirteen on one of them, all of one family and
  on public data. Lot 0 asked the spotting question in
  six languages and on a second family, of an invented person; nothing was measured on another real
  person's facts, nor on a provider's mailbox other than the one the inbox analysis had already read.
  The rules retained on 2026-12-25 were asked of both corpora on one family alone, and the second corpus
  fails a floor as it was written (§2.4).
- **Optimal.** A mission costs a whole chat turn (the analysis of the request, the loop, the answer): it
  is the one engine that carries every gate, not the cheapest path. What the read-only catalogue saves,
  and whether the automatic choice of engine would serve simple missions for less, were not measured.
- **Reliable.** About one finished work in seventy was not told, over every series, on one configuration
  and in two languages; the last whole series missed two of eighteen (§2.5). No mission read a real
  thread, a long mail or one with documents. Of the bounds of §7.12, the one on addresses is code and tests
  at the bench, in force in every run since; the others exist on paper. What a mail's public addresses
  leave of the first reference behaviour (opening the publication a notice announces) waits for a real
  notice. The costs of the first bench of §2.5 were measured while the proof account carried another
  study's knowledge spaces, whose passages can ride in every prompt: read them as upper figures. The
  missions spotted on the owner's facts were judged by this study's author alone: the two lists are in
  the measurement folder, for his own reading.
  A text that accepts an invitation still offers to book, about once in seven: the person reads it before
  sending it, and nothing LIA drafts leaves by itself.
- **Robust.** What holds by construction: nothing a mission is offered can act; a fact is worked once; a
  dead worker's claim is freed by the server's own attestation; silence leaves no trace in the chat.
  What holds only by a model's judgement: which facts deserve work, and whether the work was worth
  telling. Both are measured in lot 0, and counted every day after.
