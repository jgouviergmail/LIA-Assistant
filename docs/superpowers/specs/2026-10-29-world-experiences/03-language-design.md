# Language immersion quarter — Product and workspace design

**19 November 2026 · Proposal for review.** [Brief and LNG criteria](03-language.md) ·
[Quarter and route](03-language-world.md) · [Contracts](03-language-contracts.md) ·
[Qualification](03-language-qualification.md) · [Plan](../../plans/2026-11-19-world-language-quarter.md).

## The first useful release

An adult practising a language wants to ask for something, understand the answer, recover
from a misunderstanding and repeat a useful expression later. The first release serves
people who can attempt a short everyday exchange with a scaffold, as well as people who
want a less predictable exchange. Outcome, confidence and later evidence of reuse are
three distinct observations. A booking changed inside a simulation is a scenario outcome.
The learner's own useful/confident assessment is optional. Reusing the intent in a different
task with less help is evidence about that particular skill.

| Job | First-release outcome |
|---|---|
| Know what to do and start quickly | Select the station or café, see a one-sentence goal and editable setup, then write or start true Live. A first visit and a return without an active exercise both have a usable preparation. |
| Make oneself understood | Exchange a few turns with a single clerk or barista, confirm an ambiguous detail and see whether the agreed result fits the goal. |
| Recover comfortably | Read a short authored cue or request help on a specific line at a pause, then continue at the same acknowledged point. |
| Leave with one thing to practise | Review communicative evidence, pick up to three short targets from this repetition and later attempt a distinct context using a saved target. The number is a proposed content budget. |
| Regain control after an interruption | Stop or resume explicitly, see the last confirmed exchange and return via the same private workspace in the dashboard or World. |

Ship the station counter (change a ticket within constraints) and the café counter
(order and check a substitution). Both require understanding a reply and repairing one detail.
Start with curated scenario facts and a bounded editable title and objective variant. Allow a
short optional note about the fictional situation. The first release excludes documents,
external research, ticket/booking integrations, automatic assignment of a level, courses,
rankings, peer lessons, automated scheduling of paid practice, and acoustic assessment.
A selected short line can enter a reviewed native draft only through the deliberate export
path in the [contract](03-language-contracts.md#explicit-boundary-for-reminders-and-exports).

**Accepted direction.** [D01, D03–D07 and D09–D11](decisions.md) already establish scope,
fiction isolation, true Live, deliberate cross-mode transfer, configured models, retention
principles, bounded exposure and independent availability. The quarter, content, initial
languages, presentation and revisit interval below are proposals. The [handoff](03-language-handoff.md)
records the material Language retention choice.

| Hypothesis | Implication and how to validate |
|---|---|
| A place cues the goal before the conversation starts | People should be able to identify the venue and name an appropriate task after noticing the sign/counter. Compare first-use routes and task recall against the classic entry with identical tasks. |
| More than one correct phrase is common | A human-authored rubric and paraphrase corpus make semantic success testable across writing and Live. |
| Learners want help without losing their role | Test that a person can find one hint at a pause and continue without losing unsent words, speaker identity or the acknowledged checkpoint. |
| A selected expression gives a reason to return | Test voluntary return from History and independent reuse in the other scene with little or no help. |
| Recognition language and voice settings vary | Promise a Live combination after evidence on the actual model/configuration, wire, target and device. Keep the written option prominent. |
| A long session or polished feedback can mask a failed task | During a moderated journey ask the participant to report the agreed booking/order, show the words that evidence it and distinguish confidence from attainment. |

## Language, difficulty and assistance

Use three visible concepts. **Langue à pratiquer** drives the dialogue and exercise pack.
**Langue des explications** drives authored cues and tutor/debrief text. The interface
reads its six normal locales. The owner selected English, German, Spanish, Italian
and Mandarin Chinese for conversation on 19 November 2026. English and French are
the independently chosen explanation languages. With another UI locale and no saved
explanation preference, preparation asks for one. The available Live cells bind the
selected target to a verified voice and device. Labels use the interface language.
Dialogue and authored hints use the conversation language. Preserve regional variants,
accents and the original script, including simplified Chinese.

Offer **Guidé** (clear phrasing, optional starter and a smaller number of constraints) and
**Plus spontané** (an equivalent objective with a plausible ambiguity and a second detail
to check). These labels describe the exercise. They carry no diagnosis and stay editable
before start. Curated scenario difficulty changes the facts and complexity the partner
admits. A model may adapt phrasing within the selected version. Saved targets can seed a
new editable preparation when requested from History.

Default to **Corrections après la séance**. The character responds naturally, including
a request to clarify when meaning is ambiguous. A learner who chooses **Aide sur demande**
also gets a discreet entry after an acknowledged turn. In Live the learner pauses first
and capture/playback joins before a coach request. Coach responses use a separate
collapsed private panel and never become actor speech or enter the actor's prompt.

| Control | Result and spend shown before the action |
|---|---|
| **Voir un indice** | Opens an authored cue and an authored gloss where supplied. Free of model usage. Records the cue locally for this round so self-reported reuse can be interpreted. |
| **Aide sur cette phrase** | At a stable boundary, select a line and ask for its meaning, a translation into the chosen explanation language, or a possible reformulation. One admitted LIA model call clarifies that line. Availability and estimated/known usage follow the coach offer. |
| **Voir le bilan** | Shows acknowledged dialogue and reference cues immediately. **Demander un retour du coach** explicitly requests a short evidence-based assessment using a separate LIA call. Explains that it identifies what worked and one repair to try. If evidence is insufficient, display that fact before offering a paid assessment. |
| **Commencer à l’écrit** / **Envoyer** | Start opens the composer. This release uses a learner opening. Sending one acknowledgement-bound turn asks LIA for the partner reply and uses the platform allowance. |
| **Commencer en Live** / **Reprendre en Live** | Opens the mic and the chosen qualified connector in the same user gesture, with a small key label such as « Live via votre connexion ». Reconnection after interruption requires a fresh gesture and connection. |
| **Mettre en pause**, **Terminer**, **Réessayer ce passage**, **Garder cette expression** | No separate model generation. Pause and finish join voice work. Retry prepares an editable repetition. A later start/send incurs its normal cost. Save records only the selected data. |

Use a terse inline cost line at setup, beside a paid coaching action, and in review/history.
Separate **Utilisation LIA** and **Utilisation Live sur votre clé**. Use native unit labels
and retain estimate/unknown states. A missing observation reads « Montant indisponible »,
with a measured duration or known token count where available. Zero requires evidence.
Closing remains reachable if an estimate is unavailable or a quota has been reached.

## One workspace on two surfaces

| Comparable staged source | Behavior to carry forward | Language adaptation and later oracle |
|---|---|---|
| [Focus workspace](../../../../apps/web/src/components/focus/FocusWorkspace.tsx), [Theatre workspace](../../../../apps/web/src/components/theatre/TheatreWorkspace.tsx), [World host](../../../../apps/web/src/features/world/WorldWorkspacePanel.tsx), [Focus route](../../../../apps/web/src/app/[lng]/dashboard/focus/page.tsx) and [Theatre route](../../../../apps/web/src/app/[lng]/dashboard/theatre/page.tsx) | Shared, owner-keyed panel/route with a current tab and one History. The stage remains mounted across History. Blank preparation is editable when nothing is under way. A new seed takes a new form key. | One private practice workspace. Activity entry may seed a venue, with the owner's current rehearsal still visible. Author a dirty-setup and unsent-reply oracle through tab change, source refresh, new seed, close/reopen, and A→B→A. |
| [Focus journey](../../../../apps/web/src/components/focus/FocusJourney.tsx), [Theatre journey](../../../../apps/web/src/components/theatre/TheatreJourney.tsx) and [JourneySteps](../../../../apps/web/src/components/ui/journey-steps.tsx) | Quiet three-step landmark, same native headers and semantic form groups. | « Préparer », « Pratiquer », « Revoir ». Current step is announced and focus lands at the relevant heading after a committed transition. A learner finds Start, Hint and Retry unaided. |
| [Theatre practice](../../../../apps/web/src/components/theatre/TheatrePractice.tsx), [review](../../../../apps/web/src/components/theatre/TheatreReview.tsx), [report](../../../../apps/web/src/components/theatre/TheatreFeedbackReport.tsx) and [container layout](../../../../apps/web/src/components/theatre/TheatreAttemptPanel.tsx) | Different actual speakers, restrained alternating panel grounds, readable disclosures, feedback and personal notes. | Lines labelled « Vous », « Agent du guichet » or « Barista », and « Coach · aide » in its own disclosure. Caption provenance and trouble states are text. No color-only roles, forced speech or feedback mixed into the dialogue. |
| [Focus layout smoke](../../../../apps/web/e2e/smoke/focus-session-layout.spec.ts), [Theatre layout smoke](../../../../apps/web/e2e/smoke/theatre-layout.spec.ts) and [UI alignment ledger](../../plans/2026-11-17-focus-theatre-ui.md) | Phone first-screen controls, quiet reading width, rows with breathing room, side panels measured by container, contrasting surfaces in both themes. | Use native reading tokens and dashboard rail, full-width narrow panels, adjacent context at wide container width. Repeat 320/390 CSS-px phones, a 40rem host in a wide viewport, both themes, 200% reflow and real keyboard/focus. Assert labels, reading order and reachable Stop as well as geometry. |
| [Start gesture](../../../../apps/web/src/components/theatre/useVoiceOnStart.ts), [native controller](../../../../apps/web/src/lib/live/session-controller.ts) and [departure](../../../../apps/web/src/lib/live/training-departure.ts) | Commit admission first and connect from meaningful Start/Resume. Unexpected provider termination pauses. Departure coordinates resource ownership. | One gesture, visible acquisition and cancel, no late mic after dismissal. Quota, disconnect, tab switch and website/World exit keep recovery controls. Verify permissions, real playback and manual resume. |
| [Theatre history](../../../../apps/web/src/components/theatre/TheatreHistory.tsx), [Focus history](../../../../apps/web/src/components/focus/FocusHistory.tsx) and [Focus workspace handoff](../../plans/2026-11-16-world-focus-lounge-progress.md) | Dated history, native row actions, selected copies and explicit continuity with own identity. | One History with practice rows and saved target views, exact filtered counts and stable ordering. Duplicate, passage retry and next target each use their own seed identity. Show site-local dates with the account timezone. |

The dashboard uses the normal route rail and retains the private card hierarchy. The World
host uses the same card order in a modal or native sheet with return focus to the sign,
nearby action or catalogue control that opened it. At a narrow width the optional context
moves below the active exchange and review options stack under their respective headings.
Keep title icons, borders, label/control spacing, native disclosures and explicit focus rings.
Keep actual words to the reading rail and announce settled captions in one polite region.
Use live status announcements for listening, waiting, paused and error. The input labels,
visible controls and transcript speaker names stay available under reduced motion and zoom.

### Documentary screens

~~~text
TABLEAU DE BORD  ›  Immersion linguistique           [Nouvelle séance]
[Séance] [Historique]                  Préparer · Pratiquer · Revoir

Préparer                              Votre objectif
Lieu        [Guichet de la gare ▾]    Changer votre billet pour après 17 h.
Pratiquer   Anglais                   Vérifier le prix avant d’accepter.
Explications Français
Difficulté Guidé
Corrections Après la séance           [Contexte de la scène ▾]
[Écrit] [Live via votre connexion]    [Commencer à l’écrit]
~~~

~~~text
MONDE  ›  Quartier des langues  ›  Guichet            [Fermer]
[Séance] [Historique]                Préparer · Pratiquer · Revoir

Changer mon billet · Anglais       [Objectif et réglages ▾]
Vous
Could I move my ticket to a train after five?
Agent du guichet
There is a later train. It’s ten.
[Aide sur cette phrase ▾]          Coach · aide (dans un volet à part)
                                  « It’s ten » peut désigner le prix.
                                  Demandez ce que veut dire « ten ».
[Votre réponse …]                  [Envoyer]

En Live, le champ cède la place à « Micro actif » puis « En pause ».
[Mettre en pause] [Terminer]        Les commandes restent à portée.
~~~

~~~text
REVOIR  Guichet de la gare · 19 nov.  · Anglais
Résultat de l’échange                [Demander un retour du coach]
Vous avez vérifié l’heure et le supplément.
[Voir le passage ▾]                   [Mes notes ▾]
À réutiliser
[ ] Do you mean ten euros extra?
[Garder cette expression]   [Réessayer ce passage]

HISTORIQUE  [Séances] [À revoir]    [filtre de langue]
19 nov. · Changer mon billet · Écrit · Terminée   [Ouvrir] […]
À revoir aujourd’hui · Clarifier un prix        [Préparer une scène]
~~~

The factual outcome in the review sketch is the result of the complete illustrative
exchange below. In an actual screen a read-only recap first shows available evidence and
only renders an assessment once there is an admitted result.

| State | Primary and secondary actions | Honest behavior |
|---|---|---|
| Blank, seeded or existing preparation | Edit settings, Start after the selected mode has an offer. Cancel only for a seeded/explicit preparation. | Opening a venue, viewing a tab or switching a mode buys nothing. Keep a new seed separate from a dirty editor until deliberate replacement. |
| Admission/mic opening | Progress and Cancel in place. Duplicate presses read same intent. | Ignore stale opening completions, release acquired media, never turn on the mic after leaving the intent. Permission refusal leaves a resumable state and a user-initiated written option. |
| Practising | Send or speak, optional help, Pause and Finish. | Show pending versus acknowledged evidence. No double-send or focus loss on polling. |
| Paused, quota hit or transport interrupted | Resume, review what was received, or Finish. Explicit cross-mode preparation if an eligible checkpoint exists. | Speech capture and playback stop. Show the last confirmed segment and any content gap. Keep controls during native refusal/uncertain closure. |
| Closing or unknown outcome | Show « Fermeture en cours » or a recovery message and re-read the operation. | Acknowledged Stop ends the practice semantically. New work waits for the actual shared slot/media owner to close. For an unknown paid request, distinguish recovered result from a deliberate new attempt. |
| Review and retained copy | Inspect recap, request coach, save chosen targets, choose exact passage to retry, duplicate editable setup, or launch a different goal. | Missing words or cost remain unknown. Individual delete and eligible page-scale bulk delete use native confirmation/receipt rules and report each outcome. |
| Content withdrawn, expired, or account switched | Safe empty/error state and appropriate authorized exit. | Withdraw stale private words. A kept copy can remain independent of its source. Account change clears private drafts, cached captions, queries and callbacks. |

Draft stability is scoped to the account generation and attempt/form identity. Keep mounted
forms during transparent re-fetch, History visits and responsive moves. A bounded in-memory
draft in the authenticated shell serves both hosts within one browser tab, including return
from the classic entry. Each tab keeps its own unsent words when another tab posts or refreshes
the server state. Restore durable server data by revision. Do not store private words in
the URL, durable browser cache or World state. Reload or another device can recover
explicit server-saved preparation and acknowledged dialogue. For unsaved text at risk
from tab close/full reload, explain the boundary and use existing unsaved-form handling.
Old responses may refresh their own cache entry only under the same identity and newer
revision. They cannot replace a later choice, an edited draft or a denied account.

## First visit and next visit

1. A first-time learner sees the station symbol on the quarter sign, follows the marked
   route and activates « Changer un billet ». The dashboard can begin at the same setup
   without movement. They choose English, French explanations and a guided exchange.
2. In writing they send “Could I move my ticket to a train after five?” In Live they speak
   after the mic status says it is active. The clerk offers an ambiguous “It’s ten.”
   The learner asks “Do you mean ten euros extra?” and verifies a specific departure.
3. If stuck, they reveal an authored cue or deliberately ask for help on the ambiguous
   line at a pause. They can clarify in their own words. On mobile audio loss the same
   rehearsal pauses, its confirmed watermark remains visible, and the interface offers
   Resume or a linked written preparation when enough evidence is available.
4. They Finish and review short cited evidence of asking, clarifying and confirming.
   They may select “Do you mean ten euros extra?” and confirm a supported practice target.
   They can retry the acknowledged moment from just before their clarification,
   duplicate only settings, or prepare a new
   café exercise to use the same clarification skill with a different amount.
5. Next visit, **Historique → À revoir** shows the saved target and due state with its
   own identity. It can seed an editable new practice. The learner chooses whether to
   review it today and whether they reused it. See the [rubric and walkthrough evidence](03-language-qualification.md).

Moderated acceptance asks the learner, at the point of use, to show how to start,
identify each speaker, get help, stop capture, tell what will be kept and return to an
expression. Test an initial blank state, two identically named exercises, a narrow World
panel, a physical phone with a headset/network interruption, and return to the dashboard.
The author walkthrough establishes an internally followable design. Comprehension and
the value of the scene need participant observation.
