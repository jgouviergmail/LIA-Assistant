# User guide

> The guide inside the application, at `/dashboard/faq/guide`: the first steps of a new
> account, the whole application at a glance, then one illustrated chapter per theme. This
> page says what it is made of, how to change it, and what keeps it true.

It opens from the help page, between « How LIA works » and the questions. The help page
answers a question; the guide shows how to live with LIA, from a use to the settings it needs.

## What it is made of

| Piece | Where | Holds |
|---|---|---|
| Structure | `apps/web/src/lib/user-guide/chapters.ts` | the chapters, their family, the pages, settings and help sections each one covers; the first steps; what is left out, with its reason |
| Words | `apps/web/src/data/user-guide/text/fr.json` and its five translations | everything the reader reads, French being the source |
| Pictures | `apps/web/src/lib/user-guide/visuals.ts` | an icon and a scene per chapter, as data |
| Assembly | `apps/web/src/lib/user-guide/view.ts` | on the server: one language, every reference replaced by today's label |
| Pages, elsewhere | `apps/web/src/lib/user-guide/page-sentences.ts` | what each page is for, read in the browser by the welcome tour, one language at a time |
| Availability | `apps/web/src/lib/user-guide/offer.ts`, `apps/web/src/hooks/useGuideOffer.ts` | what this instance and this account can open |
| Search | `apps/web/src/lib/user-guide/search.ts`, `apps/web/src/hooks/useGuideSearch.ts` | from a few typed words to the sentence that answers |
| Search words | `apps/web/src/data/user-guide/search.json` | what people type instead of the guide's own words, by chapter and by language |
| Screens | `apps/web/src/components/user-guide/`, `apps/web/src/styles/user-guide.css` | the drawing, the motion |
| Interface words | `user_guide` in `apps/web/locales/<lng>/translation.json` | buttons and headings, not the content |

## A text never writes the name of a screen

It writes a reference, and the reader sees the label the application uses today, in their
language:

| Reference | Becomes |
|---|---|
| `[[page:chat]]` | a link to a page of the header (`home` is the root) |
| `[[setting:connectors]]` | a link to a section of the settings |
| `[[label:chat.hitl.actions.confirm]]` | any label of the interface, by its translation key |

So renaming a screen renames it in the guide. Removing one stops the build or a test, never the
reader. The path of a setting (« Settings › Features › … ») is written by the page from the
settings' own table: a text never spells it.

A sentence, a setting or a chapter that names something this instance does not offer is left out
on its own: nothing has to be declared. Do not make a whole paragraph depend on an optional page
when only half of it does: split it.

## A plain word does not follow the application

« Two weeks », « off at first », « a dollar icon »: nothing renames such a word. Each fact the
guide states that way has a line beside its source, with the passages that state it:

- what a new account starts with (what is on, what waits for a switch, what the home page
  shows): `apps/api/tests/unit/test_user_guide_defaults_guard.py`;
- the rest, held by the web application:
  `apps/web/src/lib/user-guide/__tests__/facts.guard.test.ts`.

A sentence that states a new one adds its line there. Say what is off at the start: a newcomer
who reads « LIA warns you » and sees nothing come believes the application is broken.

**What no test sees**: where a control stands (« at the top of the chat »), and what a gesture
does. Whoever moves one looks for the sentences on its page, and each release rereads the
chapters of what it changed:

```bash
grep -n "page:tools\|setting:connectors" apps/web/src/data/user-guide/text/fr.json
```

## Change it

The reader is no expert. Say what they see and do, not how it is built: « the person who runs
your server », not « the administrators of the instance ». French says « tu », and LIA is named,
never « she ».

### Reword a sentence

1. Edit `fr.json`, then the same sentence in the five other files. There is no unbreakable space
   to type: `typography.ts` sets them, before a French sign, in an hour, in a temperature.
2. Record that the translations are up to date again:

   ```bash
   node apps/web/scripts/user-guide-stamp.mjs              # what is behind
   node apps/web/scripts/user-guide-stamp.mjs mail voice   # these parts are translated again
   ```

A part is a chapter, or `welcome`, `first_steps`, `pages`. Each translation keeps, in its `src`
block, a fingerprint of the French it was made from. The command never judges a translation: it
records that somebody redid it.

A sentence of `pages` is read outside the guide too, in the welcome tour: it stands on its own
(« the user guide », never « this guide ») and stays short.

### A new page, a new setting, a new help section

The coverage test fails and names it. Two answers:

- it belongs to a theme: add it to that chapter in `chapters.ts` (`pages`, `requires`, `refines` or
  `faq`). A setting also needs its sentence, « what it changes here », under `settings` in the six
  files; a page needs its line under `pages`;
- it is not for the reader: give it a reason in `GUIDE_LEFT_OUT`.

`requires` is what the theme does not work without, in the order to do it. `refines` is the rest,
the most useful first.

### A new function, with no page or setting of its own

No test asks for it: whoever builds it finds the chapter it belongs to, then its place there.

- A **case**, when it is one of the three reasons to open the chapter: it replaces the weakest
  of the three.
- A **step**, when it changes how the thing is done. Four at most.
- A **tip**, when it is good to know: a limit, a cost, a habit. Three at most.
- Nothing, when none of these is true: the help page tells it, and the chapter links to it.

The numbers are tested. A guide that takes one sentence per function ends up read by nobody.
Then write what a beginner would type to find it (« A search that finds nothing », below).

### Add a chapter

1. Its entry in `GUIDE_CHAPTERS`, inside its family: the table is the reading order.
2. Its icon and its scene in `GUIDE_CHAPTER_VISUALS`: it does not compile without them.
3. Its text in the six files, then the stamp command.

A chapter goes from the use to the settings: `cases` (a situation, a sentence to say when there is
one, what comes back), `steps`, `settings`, `tips` (limits, costs, good habits). It stays short:
three cases, four steps and three tips at most.

### Rename or withdraw a chapter

Its name in `GUIDE_CHAPTERS` is its address (`/dashboard/faq/guide/mail`). Change it or take it out
of the table: the type check, then `texts.guard.test.ts`, name what still holds the old one (its
picture, its words, its search words, what beginners type). An address that names no chapter opens
the guide, so an old favourite never ends on an error.

### A search that finds nothing, or the wrong chapter

The title of a chapter, the names of the pages and settings it teaches and every word of its
page are found on their own. What people type instead needs an entry:

1. Write what was typed in `apps/web/src/lib/user-guide/__tests__/beginner-queries.ts`, under the
   chapter it should lead to and in its language: `search.guard.test.ts` fails.
2. In `search.json`, under the same chapter and language, put it to the right of the word the
   chapter uses: `"budget": "prix, tarif, payer"`. The left side is always said by the page,
   that is what the answer shows and marks. With nothing on the right, it says that the chapter
   is about that very word.

`empty` holds the words that say nothing of what is looked for (« comment », « pour »), and the
guide's own names (« guide », « tutoriel »).

### Draw a scene

A scene is a list of at most six moments, each a piece of LIA's interface in miniature (`ask`,
`card`, `approve`, `notice`, `agenda`, `board`…). `visuals.ts` lists the kinds and how many words
each one reads. It is drawn in the reader's theme, colours and language, so no screenshot is ever
taken again. A new kind is one more drawing in `scene-beats.tsx` and one more line in the test
that counts the words.

### Add a language

One more file in `text/`, its line in `texts.ts`, its name in `GUIDE_TRANSLATIONS`
(`apps/web/scripts/user-guide-parts.mjs`).

## What fails, and what to do

| It fails | Because | Do |
|---|---|---|
| type check | a chapter names a page, a setting or a help section that is gone | remove or replace it |
| `coverage.guard.test.ts` | something new is taught by no chapter | name it, or leave it out with a reason |
| `texts.guard.test.ts`, « of none that is gone » | a chapter was withdrawn, not its words | take them out of the six files and of `search.json` |
| `texts.guard.test.ts`, « stays short » | a chapter took one sentence too many | keep what helps most, leave the rest to the help page |
| `texts.guard.test.ts`, « speaks to somebody who is no expert » | a word of the trade reached the reader | say what it is for them |
| `texts.guard.test.ts`, « only names what the application has » | a text refers to a renamed or removed label | use the new key |
| `texts.guard.test.ts`, « has the parts, the lengths and the references » | a translation lost or gained a sentence | align it on the French |
| `texts.guard.test.ts`, « translates the French of today » | the French changed | translate the part, then stamp it |
| `texts.guard.test.ts`, « has its words » | a scene and its words no longer match | count them against `visuals.ts` |
| `facts.guard.test.ts`, or `test_user_guide_defaults_guard.py` on the API's side | the application changed something the guide says in plain words | rewrite the passages the failure names, in the six languages, then state the new value |
| `search.guard.test.ts` | a rewritten sentence lost the word an entry led to, or a new name is said louder by another chapter | give the entry the word the page says now |

## Choices worth knowing

- **One language travels.** The server resolves the page; no component may import the texts or the
  assembly (tested), or the six languages would reach the browser.
- **An example is a draft.** « Try it in the chat » opens the chat with the sentence written, never
  sent: the door of the help page's examples (`apps/web/src/lib/chat-deep-link.ts`).
- **The search shows the sentence that answers**, not only its chapter, and opens the page on it.
  It runs in the page, over what the page shows here: a function this instance does not offer is
  never an answer. When nothing answers, the words go to LIA, as a draft. What was looked for
  stays in the address (`?q=`), for the way back.
- **A setting says what it holds** when the application knows (`apps/web/src/components/user-guide/SettingState.tsx`),
  and nothing when it does not.
- **The right column is not spare room.** From 1280 px it holds « On this page » and, under it, the
  companion's own place: over the text, it would hide an illustration or a sentence. On a screen
  too short for both, the list steps aside. The rubrics and that list are drawn from one
  description (`apps/web/src/components/user-guide/GuideRubrics.tsx`), and lay themselves out on
  the width of their column, never of the screen.
- **A rubric opens clear of what sticks above it.** The header, and under it the bars that come and
  go (an unread notice, a recording, the radio): the anchors add `--dashboard-bars-h` to their
  margin, or a search would open on a title hidden by a notice.
- **Motion is added, never needed.** At rest a scene is complete, which is what a reader who asked
  for less motion gets. It plays once, in under five seconds, so it needs no pause control
  (WCAG 2.2.2); a button plays it again.
- **It costs no provider call.** A page of the guide reads the account's capabilities once
  (`/capabilities`), and calls no model.

## Check a change

From `apps/web`:

```bash
pnpm vitest run src/lib/user-guide src/components/user-guide src/components/faq
```

and from `apps/api`, when the start of an account is concerned:

```bash
.venv/Scripts/pytest tests/unit/test_user_guide_defaults_guard.py
```

The browser journey, `apps/web/e2e/smoke/user-guide.spec.ts`, walks every chapter on a phone, keeps
the companion beside the page on a computer, asks a question and opens its answer under an unread
notice. It reads its words on the page: rewriting a chapter does not touch it.
