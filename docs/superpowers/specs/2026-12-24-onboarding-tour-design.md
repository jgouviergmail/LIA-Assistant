# A guided tour that is played, not told — design

- Date: 2026-12-24
- Status: direction approved by the owner on 2026-12-24 (conversation, on the clickable mock-up: « ok c'est
  bien »), including the three points of section 3; this document approved the same night (« ok »). Revised
  after his question « es-tu sincèrement pleinement satisfait ? »: every claim it made about the application
  was read again in the code, and section 13 lists what that reading changed. Nothing is built.
- Mock-up (private to the owner, not versioned): <https://claude.ai/artifact/QAkpsiiWg2fsyDctvoLeBv>, which
  now shows its second version; both versions, and the tools that cut the pictures, are kept in
  `C:\Users\jgouv\LIA-sauvegardes\2026-12-24_parcours-accueil\` (`maquette` is the one he approved,
  `maquette-v2` the corrected one). The mock-up is the reference for the look, the motion and the French
  copy; this document says what is built and by which doors.

## 1. Why

A new account opens LIA on a dialogue of seven pages (`apps/web/src/components/onboarding/`): one icon in a
tinted circle, a title, a paragraph, sometimes a list of icons, and on the last page twelve folds of example
sentences. It tells; it shows nothing of LIA, and nothing in it moves or answers. The owner's words
(2026-12-23): the tour is « assez basique »; he wants it modernised, completed, « dynamique et vivant », of a
quality that impresses, reassuring to handle, so that the person arrives knowing how LIA works and what its
main functions are, and is sent to the help page and the user guide at the end.

What the present tour does not say at all: that LIA shows its steps and waits for an agreement before
anything that commits the person; that what LIA remembers can be read, corrected and erased; that LIA speaks
first at the right moment; where things are in the application. What it does say, it says as settings to go
and change elsewhere.

## 2. Goals, non-goals, anti-goals

**Goals.** In a few minutes a newcomer has (a) seen and handled the loop « you ask, LIA prepares, you
decide », (b) seen what memory changes and that it is theirs to erase, (c) seen the messages LIA sends on
its own and turned notifications on if they wish, (d) given LIA a tone, a face and a colour, (e) seen the
plan of the application and where to start, (f) left with a first request written in the chat, or through
the door of the user guide or of the help page. The tour works on a phone first, in the three display
modes, in every accent and font, in six languages, and on an instance whose operator switched a capability
off: it then shows less, never something the instance does not do.

**Non-goals.** Changing the companion (its rig, its models, its theatre: the tour only shows it, through
the existing renderer). A step-by-step setup of the connectors, of the home address or of a passkey: the
home page's list (`StarterChecklistCard`) and the guide's first steps already carry them. Coach marks on the
real interface. A resumable position stored on the server.

**Anti-goals.** A demonstration that calls a model, a provider or the person's data: the tour costs nothing
and answers at once. A figure or a claim the application does not hold: a duration nobody measured, a
display the account has not switched on, a capability this instance does not offer, a name the product
does not use. A setting the tour would write behind the person's back, or through a door other than the
setting's own. A tour one cannot leave, or that comes back after being left. A tour whose failure to load
takes the application down with it.

## 3. What the owner decided

1. The direction of the mock-up: the companion presents, the demonstrations are handled, eight steps in
   three acts.
2. The tour writes real settings while it runs: the tone, the companion, the colour and the display mode,
   and the device's notifications.
3. The five personalities put forward: `normal`, `friend`, `professor`, `enthusiastic`, `cynic` (their
   codes in the catalogue).

Carried over from earlier decisions: LIA is « un assistant », named, never « elle » (2026-12-20); the
copy says « tu » and LIA speaks in the first person in this tour (design system, *Content fundamentals*);
every screen is looked at on a phone before it is called done (2026-11-19).

## 4. Approaches considered

- **A — A better slideshow.** Keep seven pages, redraw the illustrations, rewrite the copy. Cheap, and
  still told, not shown: it does not answer « dynamique et vivant » and teaches no gesture.
- **B — Coach marks on the real interface.** A spotlight walks the header and the chat. It teaches where
  things are, on the real thing; it is brittle (the header's destinations live in a menu below the `dock`
  breakpoint, and the row changes with what the instance offers), it cannot show a turn without spending
  one, and it is the kind of tour people close.
- **C — A played tour, presented by the companion (chosen).** A dialogue whose stage plays LIA's own
  interface in miniature, scripted, and answers the person's gestures; the settings worth choosing on day
  one are chosen in it. It shows what A tells, spends nothing, and does not depend on the real screen's
  geometry. What B does best (where things are) is one step of it: the plan.

The owner approved C on the mock-up.

## 5. The tour

### 5.1 Steps

| Act | Step (id) | What LIA says, in substance | What the stage plays | What the person does |
| --- | --- | --- | --- | --- |
| Understand | `welcome` | Who LIA is, in one sentence; the programme | The three acts, each with the steps it holds, counted from the table | Starts, or leaves |
| | `loop` | You ask, I prepare, you decide | A chat turn: the request typed, the steps ticked, a draft with its three answers, the outcome; its cost only where the account displays it | Confirms, edits or cancels; tries two other requests that only read |
| | `memory` | I keep what matters to you | A fact said once, kept, then used « three weeks later » | Erases the memory and sees the answer change; restores it |
| | `signal` | I do not only speak when you write | A day: one notice per kind of message this instance sends, under the application's own names: a reminder always, an initiative and an interest where they are offered | Gives a verdict on a proactive notice, final as in the chat; turns notifications on for this device |
| Make it yours | `tone` | Choose how I speak | One question, answered in the chosen tone, the same facts marked in each | Chooses a personality |
| | `look` | My face, your colours | A miniature of the home page, with the companion on it | Chooses a companion, a colour, light or dark |
| Start | `plan` | Start with the essential, the rest will wait | The application's destinations, grouped as in the header | Touches a page to read what it is for |
| | `start` | Your first request | The chat's three starters; the home page's own list of next steps | Chooses a sentence; opens the chat, the guide or the help page |

The steps are ONE table (`id`, act, component, and what the step needs to be true), in a module of the
tour. A step is offered when what it describes exists here: `memory` asks that the instance offers the
memory (`capabilityEnabled(config?.capabilities, 'memory', Boolean(config))`, the rule
`lib/notifications/events.ts` already applies to a capability that has no deployment flag) and that the
account has not switched its own off (`user.memory_enabled`); the seven others are always offered, and
what they show inside follows the same principle (section 6). The count shown (« Étape 2 sur 8 »), the
progress bars, the navigation and the first step's programme derive from the OFFERED steps, so no sentence
writes « eight ». `ONBOARDING_TOTAL_PAGES` and `ONBOARDING_SCROLL_BEHAVIOR` (`apps/web/src/lib/constants.ts`)
go, and so does `ONBOARDING_TOTAL_PAGES` in `apps/api/src/core/constants.py`, which nothing reads.

### 5.2 Frame

A dialogue over the application (the existing `Dialog`, the overlay it already draws), no close cross and no
dismissal by Escape or by a click outside, as today: the ways out are named buttons.

- **Top:** LIA's mark and « Visite guidée »; the three acts with one bar per step; « Passer la visite ».
  On a narrow frame the row is one line: the mark, the name of the act being read, the bars, « Passer ». A
  name drawn above its own two bars is wider than they are and pushed the whole frame wider than the screen
  (measured on the mock-up at 390 px): the act's name stands beside the mark there. Under 360 px the name
  goes too and the bars stand with the way out: with the longest act's name the row was 2 px too wide at
  320 px in French, and it is longer in German.
- **Body, wide:** two columns. Left, LIA's words as one block centred on the height: the companion and its
  line, the title, a short paragraph, then what the person can choose. Right, the stage, as tall as the
  frame.
- **Body, narrow** (the frame's own width, by container query, never the window's): the words, the stage
  under them, then the choices. The body scrolls; while a demonstration plays, its newest moment is kept in
  sight by scrolling the body alone.
- **Bottom:** « Précédent », the step's rank, one primary button (« Commencer la visite », « Continuer »,
  « Ouvrir le chat »). The primary button is always in sight; a step never waits for the person to have
  played with its stage.

A frame too short for a step scrolls its body; a scene is never squeezed. The mock-up measured this twice
the hard way: a box that clips its content has no content minimum, and an item stretched across flexible
rows is cut to them. The same holds sideways: what no longer fits on a line wraps (a draft's three answers
at 320 px, a gesture's label), it is never narrowed until its words touch its edge.

### 5.3 The companion

The person's own companion presents: the style of this device (`useEyesWidgetStore`), the variant of
`useLiaGender`, drawn by the one renderer boundary (`components/eyes/EyesFace.tsx`) the way the public
home's hero draws BIP (`components/landing/home/HeroCompanion.tsx`): alive, `gaze={null}`, an `expression`
handed by the page, the renderer loaded apart with the model's still picture holding its place. Its size
is one of the renderer's own presets, because a companion is drawn in `em` and its preset IS its scale
(`styles/eyes.css`: for a 3D model, `md`, `lg` and `xl` give a frame of 78, 114 and 166 px): `lg` beside
the words and `md` on a narrow frame, `xl` and `lg` on the first step. Nothing is scaled by a transform, which would blur a
canvas. Sleep scenes are excluded (`allowSleep={false}`): the host does not doze while the person reads.
The floating companion of the application stays where it is, under the dialogue's veil (`z-30` under the
overlay's `z-50`, by its own design): it is not hidden, moved or changed.

The tour sets an `expression` of the shared vocabulary (`components/spirit/catalogue.ts`) per moment: it
wakes on the first step (`sleep`, `sleepy`, `neutral`, `joy`), looks `searching` while the steps tick,
`question` while a draft waits, `joy` on an outcome, and takes the face of the chosen personality on the
tone step. It says one short line per moment, in a bubble on LIA's side, written as the chat writes.

No change to the rig, to a model or to the theatre. `speaking` is not used: nothing is heard (ADR-294: the
voice the person hears opens the mouth). A line's room is reserved by its own words before it is written, so
nothing moves while it types.

### 5.4 Motion

The product's one curve and three durations (design system, *Motion*): a step's parts rise 8 px and fade in,
one after the other; a message enters as in the chat; the step that leaves fades and slides 14 px in the
direction of travel. Opacity, translate and scale only. Every sequence is under five seconds or waits for the
person, and each stage has a replay control, as the guide's scenes do.

With reduced motion every sequence resolves to its END state at once and nothing plays by itself; the
mock-up runs its sequences without leaning on timers in that case, which is also how a still step is drawn.

### 5.5 Copy

French is written first (the mock-up's copy is the draft to start from), then the five other languages. LIA
speaks in the first person; titles are sentence case; a figure is written in the application's language
(`lib/format`); a demonstration is labelled as one (« Démonstration », « Données fictives : rien n'est
envoyé »), and says that the person's real mail and calendar come with the accounts they link. The first
step's sentence carries the product's line, not a list of services: « J'apprends à te connaître, je te fais
signe au bon moment, et j'agis pour toi : rien ne part sans ton accord. » Two words of the mock-up's first
draft went: « toujours », since a request that only reads asks for no agreement, and « je prends les
devants », which a new account does not get until it switches the initiatives on. Where the memory step is
not offered, the sentence opens on « Tu me demandes avec tes mots » instead of « J'apprends à te connaître ».

A sentence the application already says is not written a second time: the names of the kinds of message,
the labels and acknowledgements of a verdict, the button and the refusals of the notifications, the
sentences of the home page's list, the three answers of a draft and a page's description are the keys the
application reads elsewhere (section 6).

## 6. What is real, what is played

**Played, scripted in the tour's own texts:** the chat turns, the memory, the day's notices, the home page
in miniature. No request leaves the browser for them: no model, no connector, no register row, no spend.
What is played mirrors what THIS account would see, never more.

**Real, each through its own door, saved when chosen and whatever the way the tour ends:**

| Choice | Door | Kept |
| --- | --- | --- |
| Personality | `usePersonality().updatePersonality` (the list is the server's, `GET /personalities`) | the account |
| Companion | `useEyesWidgetStore().setStyle` | this DEVICE (ADR-342), said so on the step |
| Colour | `useColorThemeChoice().choose`: the act of the settings' own selector, taken out of it | the account |
| Light or dark | `useThemeMode().apply` (`lib/theme-preferences.tsx`), whose provider already writes the account | the account |
| Notifications | the application's prompt (`components/notifications/NotificationPrompt.tsx`, `useFCMToken`) | this device |
| First request | `chatDraftHref(lng, sentence)`: written in the composer, never sent | — |
| Guide, help | `guideHomeHref(lng, GUIDE_FIRST_STEPS_ANCHOR)`, `helpHref(lng)` (`lib/user-guide/links.ts`) | — |

Rules that follow:

- **Colour.** The account holds a colour (`users.color_theme`, never null, `default` at birth), and
  `ColorPreferencesSync` (mounted by the root layout) applies it at every page load. A choice written to
  the browser alone (`useColorTheme().setColorTheme`) is therefore undone at the next reload. The settings
  write both, inline (`ThemeSelector.handleThemeChange`: local, then `PATCH /users/{id}`, then a refresh of
  the profile). That act becomes one hook, `hooks/useColorThemeChoice.ts`, read by the selector and by the
  tour; the selector's three tests pass unchanged, which is the proof the door did not move. The swatches'
  colours (the selector's `THEMES` table, a light and a dark value per accent) move beside the list of
  accents in `lib/color-themes.ts` and are read by both: a nested `data-theme` cannot draw them, since the
  dark variant of an accent is selected on the element that carries BOTH the accent and `.dark`.
- **Tone.** The hook already gives the personality in force: `currentPersonality` is resolved by the
  server, and for a new account it is the instance's default while `currentPersonalityId` is null. The tour
  reads the former and recomputes nothing. The cards are the five codes of section 3 that the server's list
  holds, plus the one in force when it is not among them, drawn as the settings draw a personality
  (`OptionCard`, `AnimatedEmoji`, title and description from the server). A sample answer is authored for
  the five; a personality without one shows its own description on the stage. The number of personalities
  written in the paragraph is the length of the server's list, never a literal. Pressing the card already
  in force writes nothing: the store's own rule.
- **Companion.** The cards are the eight 3D models that are characters (`MODELS[id].body` is not
  `'monitor'`, `components/eyes/model/catalogue.ts`), each announced as the settings announce the choice
  (`aria-current`); the six screens and the drawn styles stay in the settings, and the step says so. The
  mock-up's first version showed ten, two of the six screens among them, picked for no reason: a rule the
  catalogue can state replaces it.
- **Where a choice is kept.** As the table reads. The step says « sur cet appareil » for the companion and
  for the notifications, and nothing for what the account keeps.
- **Cost.** A new account does not display what a request cost: `users.tokens_display_enabled` is false at
  birth and the chat shows the line only when it is true (`ChatMessage`). The demonstration's cost line and
  LIA's sentence about it are drawn under the same condition, and not otherwise.
- **The day's notices.** One per kind of message, keyed by the application's registry of notification
  events (`lib/notifications/events.ts`): `reminder`, always offered; `heartbeat` and `interest`, shown
  where `notificationEventOffered` says the instance offers them. Each wears the event's own name
  (`noticeEventLabelKey`: « Rappel », « Initiative de LIA », « Centre d'intérêt ») and glyph
  (`NOTIFICATION_EVENT_ICONS`). The verdicts are the chat's own, drawn by its own chip
  (`ActionChipButton`): two on an initiative, three on an interest, none on a reminder, with the labels and
  the acknowledgements the chat uses (`heartbeat.feedback.*`, `interests.feedback.*`), and final once given
  (`ProactiveFeedbackButtons`). The paragraph says that initiatives are switched on in the settings, under
  the section's real title (`heartbeat.settings.title`): a new account has them off
  (`users.heartbeat_enabled`), and the first draft's « je prends les devants » promised them as given.
- **Notifications.** One door, and its words. The card offers the application's own button
  (`notifications.enable_button`), which opens the application's prompt; the prompt already says every
  case in the application's words (a refusal by the browser, an iPhone that must install LIA first,
  notifications already on) and the tour adds no sentence of its own for them. Where the hook says before
  any press that nothing can be received (`isSupported`, `isConfigured`), the card shows the application's
  sentence for it (`notifications.unsupported`, `notifications.not_configured`) in place of the button. The
  card says « activées sur cet appareil » only from the prompt's `onSuccess`: « permission granted » alone
  is not « enrolled » (the prompt's own note of 2025-01-31).
- **Plan.** Built from what THIS instance offers this account (`offeredNavEntries`,
  `components/dashboard/offered-destinations.ts`), with the destinations' own icons
  (`lib/dashboard-nav-icons.ts`) and groups; a group shows its pages, its settings sections stay in the
  settings. Each page's sentence is the user guide's (`pages` of
  `apps/web/src/data/user-guide/text/<lng>.json`): never a second set, which is also why the three pages
  named beside the stage (home, chat, tools, less what is not offered) carry those same sentences. They
  reach the tour through one loader inside the guide's library (`lib/user-guide/page-sentences.ts`: six
  literal `import()`, one per language, so only the language being read is fetched, about 50 kB once in an
  account's life) and are resolved like every text of the guide (`resolveGuideText`, `guidePlainText`). The
  guide's own reader (`lib/user-guide/texts.ts`) holds the six languages and stays the server's.
- **First request.** The three sentences are the chat's starters (`CHAT_STARTER_IDS`,
  `lib/chat-starters.ts`): they resolve whatever the account has connected, which is why the chat chose
  them. Under them, what comes next is the home page's own list (`StarterChecklistCard`): its title
  (`dashboard.checklist.title`) and its first items for this instance (`visibleChecklistItems`,
  `checklistFlags`), less « choose a personality », which the tour has just offered; nothing is named once
  the person has dismissed or completed that list (`shouldRenderChecklist`).
- **The person's name.** The first step greets by the first word of `full_name`, the order the sign-up
  form asks for (`auth.full_name_placeholder`); a name the account does not hold is not guessed, and the
  sentence then carries none. An account that typed its family name first is greeted by it: a known limit
  of a field that holds one string.

## 7. Completion

Unchanged contract: `PATCH /auth/me/onboarding-preference` with `onboarding_completed: true`, on the last
step's button, on « Passer la visite » and on every door that leaves (guide, help, chat). The door persists
FIRST and navigates on success; on failure the person stays in the tour and a toast says so. The button
pressed stays focused and busy, never disabled (`usePressedButton`). The behaviours pinned by
`components/onboarding/__tests__/OnboardingTutorial.test.tsx` are kept, on the new steps.

The tour opens where it does today (`DashboardLayoutClient`, while the flag is false) and is replayed from
the help page (`FAQPageClient`), whose button is renamed « Revoir la visite guidée ». An account that had
closed the old tour is not shown the new one. `onboarding_completed` stays a preference the assistant may
change (`core/i18n_application.py`). No server change, no migration.

The tour is loaded apart, so it can fail to arrive (a deployment between two loads, a network cut). It is
mounted inside the application's feature boundary (`components/errors/FeatureErrorBoundary.tsx`, with an
empty fallback): a tour that does not load, or that throws, shows nothing and leaves the page standing; the
flag is still false, so it is offered again at the next load.

## 8. Build

- `components/onboarding/`: the dialogue, the steps table, one component per step, the host (companion and
  line), and one hook that runs a sequence (a typed list of moments, cancellable, instant under reduced
  motion). Each demonstration's state is a small pure machine (the draft: waiting, sent, cancelled; the
  memory: kept, erased), tested without the DOM.
- The miniature interface is the guide's where the guide draws it: `SceneBeatView`
  (`components/user-guide/scene-beats.tsx`) for the moments nobody handles (the two bubbles, the steps
  being ticked, the outcome, the tiles of the home page). What the person handles is the tour's own, with
  real controls: the draft and its three answers, the memory and its erasure, a notice and its verdicts.
  No guard forbids the import (the only folder boundary guarded today is the recurrence editor's). The
  guide's drawings need no stylesheet to stand: their motion alone lives in `styles/user-guide.css`, which
  the guide's routes load and the tour does not; the tour's motion is its own. The guide is another
  session's uncommitted work: it is told before a file is added to its library, and nothing of its own is
  edited.
- Loaded with `next/dynamic`: only a new account, or a replay, pays for it. Its motion lives in one sheet
  of its own, imported by the tour's component as the maps import theirs (`components/maps/MapsShell.tsx`).
- Tokens and primitives only (`Button`, `OptionCard`, `FilterChip`, the two panel corners, the neutral line
  colour): the fixed palette hues of the old illustrations go, and their allowances with them
  (`ui/__tests__/raw-colour.guard.test.ts`, `styles/__tests__/text-opacity-baseline.json`). The entries of
  `ui/__tests__/pressed-not-disabled.guard.test.ts` follow the files; the allowance of
  `__tests__/lia-neutral-pronoun.guard.test.ts` for an example sentence of the old last page goes with it.
- The texts stay under `onboarding` (the dashboard already scopes it, `i18n/scoped-translations.ts`).
  `onboarding.skip` keeps its key: `app/[lng]/dashboard/__tests__/layout-inactive-guard.test.tsx` reads it.
- Removed: the seven page components, `OnboardingIllustration`, `OnboardingPageLayout`, and the old
  `onboarding.*` texts in the six languages. Their example sentences are not lost: the help page already
  carries its own, and they open the chat the same way.

## 9. Accessibility

Native buttons and links with translated names; one title per step, which takes the focus on a step change
so that a screen reader starts there; the step's rank announced politely. A stage is a picture of the
interface: what it shows is said in words beside it, and its controls (confirm, erase, a verdict, a page of
the plan) are real controls with names and states (`aria-pressed`, `aria-current` where the settings use
it). Left and right arrows move between steps; they are ignored from a field, and from anything the
dialogue does not contain itself: React hands a portal's key presses to its parent, so the notifications
prompt opened over the tour would otherwise turn its pages. The tour's own controls are 44 px on a phone;
a verdict under a notice is the chat's own chip, at the chat's size. Nothing depends on colour alone: a
chosen card wears the accent AND a check. The text follows the person's font and text scale.

## 10. Proof

- Unit: the completion contract (ported), the steps table (rank, progress, first and last, and one step
  less where the memory is not offered), each demonstration's machine, the rules of section 6 (a
  personality without a sample, the personality in force when the account chose none, a colour written to
  the account, a cost line shown only to an account that displays it, a notice absent where its kind is
  not offered, a device without notifications, an instance without the tools, a list of next steps that
  was dismissed), a tour that fails to load, an arrow pressed inside the prompt, the names of the controls
  in English and French, the end state under reduced motion.
- Browser, hermetic (`apps/web/e2e/smoke/`): a new account walks the steps and lands in the chat with its
  sentence written and one completion sent; the way out by « Passer »; the keyboard; the colour chosen is
  still there after a reload; a 390 px and a 320 px frame with no sideways scroll; axe in light and dark.
- By eye, before it is called done: every step at 390 px, 320 px and on a desktop, in light, dark and OLED,
  with a long German title and the text scale raised.
- Gates in proportion to a change of the web's interface: the tour's tests, the guards named above, lint
  and types once, the journey, the six-language parity.

## 11. Documentation

The help page's entries that describe the welcome, in six languages; the guide's first steps if a sentence
of the tour contradicts them (they are read first); the changelog entry at release. One short ADR records
what must not be undone: a tour's demonstrations are scripted and spend nothing, its settings go through
their own doors, its steps are one table. `docs/INDEX.md` and the living maps follow the ADR.

## 12. Left to the builder

- Whether the host keeps its idle life (the hero's way) or stands still between two expressions (the
  settings previews' way, `life={false}`): to be judged on the screen, both being existing props. The
  sizes, the door of the plan's sentences and the split into lots are settled (sections 5.3 and 6, and the
  plan).

Calls made in this document, for the owner to check while reading: Escape stays inert; no position is kept
across a reload; an account that closed the old tour does not see the new one; the help page's button is
renamed; the old example sentences are removed with the old last page; one short ADR; the eight companions
rather than the mock-up's ten; a greeting by the first word of the name.

## 13. What reading the code changed (2026-12-24)

The first version of this document, and the mock-up, stated things about the application that had been
remembered or assumed. Each was read in the code; these were wrong, or not true by default.

| Stated | Read | Now |
| --- | --- | --- |
| The colour is kept by `setColorTheme` | Local only; the account's colour is re-applied at each load (`ColorPreferencesSync`) | The settings' act, as one hook; a reload is in the journey |
| « Et tu vois ce que ça a coûté » | The cost display is off at birth (`tokens_display_enabled`) | Drawn only for an account that displays it |
| « Je prends les devants » ; three proactive notices | Initiatives are off at birth (`heartbeat_enabled`), and an operator can switch them, the interests and the memory off | Notices keyed by the registry of events; the memory step offered where the memory is; the sentences say « si tu actives » |
| « Toujours avec ton accord » | A request that only reads asks for none | « Rien ne part sans ton accord » |
| Durations of the acts (« 1 min », « 30 s ») | Measured by nobody | The number of steps, counted from the table |
| Three sentences of what comes next, a passkey among them | The home page's list has eight items, none of them a passkey | The list's own title and items |
| Three first requests written for the tour | The chat has three starters that resolve with nothing connected | The chat's starters |
| A sentence per page beside the plan (« sans IA, sans coût » for the tools) | The guide holds one per page; the tools may ask a model where the instance allows it | The guide's sentences alone |
| A sentence of the tour for each state of the notifications | The prompt says them all; « granted » is not « enrolled » | One button, the prompt's words |
| « Utile », « Pas utile », two thumbs on every notice | The chat's verdicts have their names, are two or three by kind, final, and none on a reminder | The chat's chips and words |
| The companion drawn « as the guide's welcome draws it », at 124 and 84 px | The guide scales a 40 px portrait; the hero draws `EyesFace` alive at a preset | The hero's way, presets `md`, `lg`, `xl` |
| Ten companions | Fourteen 3D models: eight characters, six screens | The eight characters |
| The current tone from `currentPersonalityId` | Null for a new account; the server resolves `currentPersonality` | The resolved one |
| « If a boundary guard refuses the import » | No such guard; the guide's stylesheet is route-scoped | Stated; the tour brings its own motion |
| A dynamic import of « the language's file » | A variable path leans on the bundler's context modules | Six literal imports, in the guide's library |
| Nothing on a tour that fails to load | A rejected lazy component throws to the nearest boundary: the dashboard's | The feature boundary, empty fallback |
| Arrows move between steps | A portal's key presses reach its React parent | Ignored from what the dialogue does not contain |
| 390 px measured | At 320 px the row of the longest act was 2 px too wide, the loop step 9 px | The act's name goes under 360 px; answers and labels wrap |

Still not verified, because it takes the built tour to see it: the companion at `lg` and `xl` inside the
dialogue (sharpness, weight, idle life against a scripted expression), the nested prompt's focus on a real
phone, the six languages at 320 px and at a raised text scale. The plan names each as a check with its
measure.
