# Theatre — Product, UX and World design

**Date:** 2026-11-17. **Status:** complete framing proposal, not implemented or
qualified. The owner accepted the direction in D01, D03–D07 and D09–D11; the
detailed choices below remain proposals unless explicitly marked accepted.

[Brief](02-theatre.md) · [Owner request](02-theatre-owner-request.md) ·
[Source map](02-theatre-source-refresh.md) · [Technical contracts](02-theatre-contracts.md) ·
[Qualification](02-theatre-qualification.md) ·
[Implementation plan](../../plans/2026-11-17-world-theatre.md)

## Need, benefit and useful minimum

The person needs to find words for an uncomfortable conversation, experience a
credible objection, and try a better response before involving anyone else.
The useful minimum is one practised opening or difficult passage, an observation
grounded in what they actually said, and an editable formulation to try next.
It is not a prediction of the real person's behavior, a personality assessment,
therapy, a competence score, or an agent instructed to contact someone.

First-release situations are a small curated set: set a boundary, give concrete
feedback, ask for help, and address a disagreement. A template defines a situation,
one counterpart role, a plausible obstacle and an observable rubric. For example:
“Refuser une demande de dernière minute” → state the limit, give a short reason
if desired, and propose a feasible alternative without promising availability.
Other examples include asking a manager for priorities, telling a colleague that
interruptions are costly, or reopening a disagreement with a family member.

Written practice helps someone compose deliberately. True Live lets them practise
responding aloud and handling interruption. Both belong to the first release;
written completion alone does not close the workstream. Only separately qualified
provider/transport/device combinations may be offered for Live.

### Requirements, assumptions and decisions

| Kind | Statement | Consequence |
|---|---|---|
| Accepted | D03 isolation and explicit selected export | No ordinary conversation, personal learning, real action or ambient personal context inside the simulation. |
| Accepted | D04 true native Live; D05 modality chosen at start | A new linked attempt can change modality. No silent switch while someone speaks, no platform-paid voice fallback. |
| Accepted | D06 one actor; D07 short transient retention and explicit saved outcomes | Acting, review and saved results are distinct. A save is selective and never saves a raw recording. |
| Owner requirement | A recognizable dedicated World place; native accessibility | Build one private workspace with spatial and conventional entrances. A renamed button alone is insufficient. |
| Implicit expectation | The person owns the pace and may stop without buying feedback | Stop, review available words, edit notes, leave and delete work without a model call. |
| Proposed | Four starter template families, gentle/standard/firm resistance, one optional Workboard ticket | Small useful scope with actual native source authority; template count and wording are product choices, not measured demand. |
| Proposed | Manual wake in training; separate written coach even after Live | Avoid a fictional wake phrase reopening a paid provider, and keep the actor's voice distinct from advice. Ordinary Live wake behavior is unchanged. |
| Proposed | Transient preparation/attempt content expires 24 hours after its creation; no access or retry extends it | A precise implementation of D07; UI shows the actual deadline. Saved selected outcomes persist until deletion. See lifecycle details. |
| Evidence missing | Comprehension, device audio, vendor isolation, useful intensity, budget defaults, spatial performance | Explicit oracles and experiments are in qualification; none was run in this framing. |

No new material owner arbitration is required to make this framing reviewable.
The implementation reviewer must accept or revise the detailed proposals before
building them. An incompatible vendor finding must be reported with a proposed
unavailable offer or isolated configuration; it must not silently weaken D03/D04.

## First-release scope and vocabulary

**Scenario template:** curated, versioned, localized description and Theatre
rubric. Editing personal facts never edits the template. A template retirement
keeps the old version for readable saved results; a new start may require an
explicitly selected replacement.

**Exercise:** the person's named purpose and stable lineage identity, e.g.
“Poser une limite à mon équipe”. It groups explicitly linked attempts. Two exercises
called that are still distinct. No shared room, spectator or real counterpart
is part of an exercise.

**Attempt:** one immutable-at-start setup, modality and transcript with a new
identity, e.g. “Essai du 17 novembre, 14 h 20 — Dire ma limite sans me justifier”.
A checkpoint retry is another attempt, not a rewrite of the earlier evidence.
An exercise's original title follows its lineage; a retry's goal and next step
remain editable. To change the exercise identity/title after starting, the first
release offers “Préparer un autre exercice”, prefilled only by explicit selection.
It does not silently rename all previous attempts.

**Bilan:** the attempt's review. It can exist with the person's own notes and no
AI feedback. **Saved result:** a deliberate copy of selected feedback, chosen
phrasing and/or next practice goal, with dates and lineage. It contains no hidden
complete transcript, source ticket dump or audio.

Excluded: human spectators, human voice rooms, multiple actors, avatars impersonating
real people, automatic contact/meeting/mail imports, inference about a real person's
psychology, diagnosis, rankings, automatic follow-up reminders, automatic saving
to memory or knowledge spaces, automatic outbound messages, and unlimited scenes.
Full transcript export to real-work context is not a substitute for selected export.

### Credible resistance and useful feedback

The actor challenges the stated objective using the scenario's constraints, not
a psychological model of the real counterpart. “Douce” asks for clarification
and leaves room to formulate an opening; “Modérée” presents a plausible objection;
“Soutenue” holds a competing priority and asks for a concrete trade-off. Resistance
does not authorize humiliation, threats, discriminatory stereotypes or an
unannounced escalation. It is the person's selected practice setting, never a
difficulty inferred from their personal profile or a score.

| Situation / difficult moment | Plausible actor response | Feedback grounded in words |
|---|---|---|
| Boundary: guilt after a refusal | “Si tu refuses, qui va le faire ?” | Locate whether the person actually stated a limit; suggest a clearer alternative without obliging them to justify it. |
| Feedback: defensive reaction | “Tu exagères, je ne fais pas ça tout le temps.” | Distinguish a concrete observed example from a general accusation in the person's wording; propose a specific request. |
| Asking for help: competing workload | “Je suis déjà débordé.” | Identify whether the request names the needed help and an acceptable alternative; do not claim agreement will follow. |
| Disagreement: different priorities | “Pour moi, le plus important n'est pas ça.” | Point to an acknowledgment or clarifying question actually present, and a possible next question; do not infer hidden motives. |

An actor response must not invent new real facts about the named person or their
relationship. If the supplied scene is too vague, preparation asks for a practical
goal or uses a clearly fictional template detail. Coach feedback describes a
choice in the person's words and its possible reading, not a verdict about their
character. Downshift/Stop is always under their control.

## Journey and screen ownership

```mermaid
flowchart TD
    Entry[Native navigation or World Theatre] --> Home[Offer and one History entry]
    Home --> Prep[Editable preparation]
    Prep --> Written[Written rehearsal]
    Prep --> Live[Qualified Live rehearsal]
    Written --> Review[Review available words and own notes]
    Live --> Review
    Review --> Coach[Explicit request for separate coach feedback]
    Coach --> Review
    Review --> Save[Save selected result]
    Review --> Retry[Prepare linked retry at an acknowledged checkpoint]
    Save --> Next[Prepare next practice from chosen next step]
    Retry --> Prep
    Next --> Prep
    Review --> Export[Select and edit words for a native draft]
    Home --> History[One History with attempts and saved results]
    History --> Review
    History --> Prep
```

Preparation, practice and review each have one main purpose and one primary
action. Optional context, transcript details, provider metadata and deletion live
in native disclosures/row actions, not in a permanent wall of controls. Do not
show a preparation form beside a running microphone and completed feedback.

Use LIA's current rail and width tokens, `SectionHeader`/`HeadingRule`, native
form fields, `FormSection`, `Disclosure`, `SectionToolbar`, `RowActions`,
`EmptyState`, loading announcements and native dialogs. No independent theatre
dashboard style. The workspace is the same component in the native route and
`WorldActivityPanel`; its sensitive state is scoped to authenticated identity.

### Documentary screen sketches

The sketches specify information hierarchy, not a finished visual implementation.
French copy is representative; all shipped user text needs six-locale parity.

**S0 — First visit / nothing active**

```text
Théâtre                            Historique
Répétez une conversation avant de la vivre.
LIA joue votre interlocuteur. Vous pouvez ensuite faire le point
avec un coach distinct et réessayer un passage.

[Préparer une répétition]
À l'écrit ou à voix haute avec votre fournisseur Live.
Personne d'autre ne rejoint votre répétition.
```

No provider call occurs here. Returning with an unfinished preparation shows
“Préparation en cours — Reprendre / Annuler” without replacing the new-practice
action. A running or stopping attempt has an explicit “Revenir à la répétition”
status. Opening the feature never auto-starts an actor or reopens an old result.

**S1 — Preparation**

```text
Préparer une répétition                  Annuler
Situation       [Poser une limite          v]
Nom de l'exercice [Poser une limite à mon équipe]
Mon objectif     [Dire ce que je peux faire cette semaine]
Interlocuteur    [Un collègue]   Résistance [Modérée v]
Mode             (À l'écrit)  (En Live)

Contexte facultatif  > Ce que l'interlocuteur doit savoir
                      [Choisir un ticket]  [Écrire quelques faits]
                      Aucune autre information personnelle n'est ajoutée.

À l'écrit : les réponses de LIA utilisent votre quota habituel.
[Commencer à l'écrit]
```

The Live selection replaces the cost line and CTA:
“Voix : [fournisseur/modèle], sur votre clé. Le bilan avec LIA utilise votre quota
habituel.” / **“Commencer en Live”**. Relevant rate/estimate and availability
appear from native metadata, not a promised exact total. No paid-consent checkbox
or repeated cancellation warning. Provider settings are a secondary native link.
Clicking Start is meaningful explicit intent; the server still enforces authority.

Before start the person can edit title (new exercise), goal, voluntary facts,
relationship label, resistance, template, modality and supported voice/provider.
A linked preparation preserves its exercise title and offers an editable goal.
Cancel removes that preparation only and makes no paid request. A context ticket
picker resolves through the native Workboard route, displays the selected text
and its limit, and exposes retry on failure. Never display a populated selector
backed by a guessed endpoint. No ticket, contact or name is preselected implicitly.

**S2 — Written rehearsal**

```text
Poser une limite à mon équipe        À l'écrit · Essai 1
Objectif : dire ce que je peux faire cette semaine

Interlocuteur simulé
« C'est urgent. Tu ne peux vraiment pas le prendre aujourd'hui ? »

Vous
[Je peux le prendre demain si nous décalons…                 ]
[Répondre]

[Arrêter et faire le point]    Mettre en pause   Réduire la résistance
```

The actor always has a stable “Interlocuteur simulé” label, the person “Vous”.
No coach message appears under the actor label. Initial opening behavior is
published by the template: person opens by default; templates needing an actor
opening disclose it before Start and count it as the first paid request. A pending
reply disables duplicate send, not Stop. Streaming text is provisional until
acknowledged; an interrupted model answer is marked incomplete and not replayed.
The person's unsubmitted input is kept through same-account refresh/reconnect.

**S3 — Live rehearsal**

```text
Poser une limite à mon équipe              En Live · [fournisseur]
Interlocuteur simulé
Micro actif    [Couper le micro]
Sous-titres : « C'est urgent… »             [Afficher les paroles]

[Arrêter et faire le point]     Mettre en pause
Résistance : Modérée           Réduire
```

The actor has no ordinary chat voice control or “ask LIA” tool. Speaking over
playback interrupts the actor according to the qualified transport; a visible
interrupt control provides a keyboard/touch equivalent. Muting does not mean
standby and does not promise provider billing stops. Pause closes the provider
connection and releases capture, then shows **“Reprendre en Live”**. Training
does not run a wake-word listener. If closure is uncertain, show that state and
withhold another start; do not say “aucun coût” from client silence.

Requesting coaching or changing modality first stops/settles practice and enters
review. Resuming after coaching or selecting another modality prepares a linked
attempt. Increasing or reducing resistance prepares a linked attempt in the first
release. “Réduire” stops the current actor immediately, offers the available
checkpoint with a gentler setting and leaves Start explicit. Do not promise a
live prompt update that a transport has not proved. Stop remains immediate.

**S4 — Review and optional coach**

```text
Faire le point — Poser une limite à mon équipe
Essai du 17 novembre à 14 h 20 · Live · Répétition arrêtée

Ce que je veux retenir [                                      ]
Paroles disponibles  >  Un passage n'a pas été transcrit.
Disponibles jusqu'au 18 novembre à 14 h 20. Vous pouvez garder une sélection.

[Demander le bilan de LIA]
Le coach s'appuie sur les paroles disponibles · quota LIA habituel.
```

After a successful explicit coach request the primary action becomes
**“Préparer un nouvel essai”**. Show at most a small, configured set of grounded
observations, each with a passage link, its limited interpretation, a suggested
formulation and a retry target. Example: “Vous dites ‘je vais essayer’. Votre
limite reste difficile à identifier. Vous pourriez essayer : ‘Je peux le prendre
demain, pas aujourd'hui.’” The suggestion is a proposal, not a measured outcome.

Optional actions: **“Réessayer ce passage”**, **“Garder une sélection”**,
**“Préparer la suite”**, **“Préparer un brouillon”**. Choosing one opens its
editable preparation/selection; it does not start generation or a real action.
The person may rate usefulness or readiness voluntarily. No overall social-skill
grade, diagnosis, prediction or comparison with other people.

**S5 — Select/save/export**

```text
Garder ce qui vous sera utile
[x] La formulation que j'ai choisie      [Modifier]
[x] Mon objectif pour le prochain essai  [Modifier]
[ ] Cette observation du coach
[Garder cette sélection]   Annuler
Les paroles complètes ne sont pas conservées avec cette sélection.
```

For a real draft, select/edit words first; the preview names the destination and
leaves recipient/subject empty unless the person enters them there. Use
**“Ouvrir dans mes brouillons”**, then the native composer's explicit save/send
actions. No inferred recipient from the fictional role, no transcript attachment,
no background autosave before the explicit native save and no delayed Send from
a previous composer. Until that save adopts the words as a separate native draft,
the imported composition remains subject to its source deadline and revocation;
an invalidated imported body is withdrawn with a clear notice.
The saved external draft has its own native lifecycle; deleting a practice does
not recall a message or delete a provider draft. See the concrete handoff contract.

**S6 — One History**

```text
Historique                       [Par date] [Par exercice]
Aujourd'hui
  Poser une limite à mon équipe · 14 h 20 · Live
  Bilan disponible · Sélection gardée
  [Revoir]   … Réessayer / Préparer la suite / Supprimer cet essai

  Demander de l'aide · 10 h 10 · À l'écrit
  Paroles expirées · Objectif gardé
  [Revoir la sélection]   … Préparer la suite / Supprimer
```

Reuse `projectLocalDays`, `TimelineDayGroup` and explicit identity grouping from
SMS/Focus. Default is local-date grouping; exercise grouping is an alternative
view over the same paginated server set with an exact total. A partial group
states that more attempts exist and loads them; it never implies the current page
is the whole exercise. The server owns union/dedup/order (timestamp then ID).
One attempt with saved feedback has one row, not one row in each of two histories.

Deletion names its scope: **“Supprimer cet essai et sa sélection gardée ?”** deletes
that item and its saved selections atomically; siblings survive. A narrower
**“Retirer cette sélection”** in review removes only that saved copy. An exercise
bulk-delete is deferred. Erasing the original attempt leaves descendant exercise
identity/title snapshots; it revokes any still-dependent transient checkpoint
evidence. An independently saved selected goal can still seed editable preparation.
Expired transcript is not “empty practice”; the saved selection remains legible
without offering an impossible passage retry.

## First-time and return walkthroughs

**Written first visit:** understand the role split in S0 → choose boundary template
and a concrete goal → optionally inspect one ticket → preview written mode → Start
→ write an opening → answer one objection → Stop → inspect available words →
explicitly request coach → retry the “je vais essayer” passage → edit the new goal
→ Start again → save selected phrasing. No export or AI feedback is mandatory.

**Live first visit:** prepare the same exercise → choose a qualified personal
provider → disclose voice payer and platform coach → grant microphone only on
Start → hear the actor → interrupt and restate the boundary → pause → explicitly
resume → Stop → review evidence and any missing passage → request written coach
only over usable text → save or prepare a new attempt. If permission/connection
fails, preserve preparation and offer retry or explicit written preparation; do
not start written generation automatically.

**Return:** S0 has one History → choose an exercise/date → open its attempt and
saved selection → use the chosen next step to prepare a new linked attempt → edit
the goal/resistance/modality → Start. If the raw words expired, explain that the
next attempt starts from the selected goal, not the old scene's complete state.
An old result never replaces a deliberate “new practice” preparation.

## Failure and interruption states

| State | Visible result / control | Preservation and authority |
|---|---|---|
| Initial loading | Native skeleton and loading announcement | No false empty history or unavailable provider verdict. |
| Background refresh | Existing content remains, discreet busy state | Keep typed text, selection, disclosure, scroll anchor and focused control. Merge only newer revisions. |
| Context read failed/revoked | “Ce contexte n'est plus disponible. Choisissez-en un autre ou continuez sans lui.” | Clear revoked source-derived content; keep independently typed goal/input. No silent stale ticket use. |
| Quota/rate refusal | “LIA ne peut pas répondre pour le moment.” with the native reason/next availability | Stop and own notes remain available; draft stays. No automatic paid retry. |
| Mic denied / provider unavailable | Specific permission or availability explanation; settings link; “Préparer à l'écrit” | Remain in preparation; no audio, generation or hidden fallback. |
| Answer interrupted/unknown | “La réponse a été interrompue.”; review known words | No regenerated duplicate. New attempt is explicit after ownership settles. |
| Transcript partial | “Le bilan portera uniquement sur les passages disponibles.” | No reconstruction of unheard words, silence, tone or intent. User-edited words are labelled reported text. |
| Coach failure | “Le bilan n'a pas pu être produit.”; existing practice and notes retained | Show known/unknown cost accurately; any later request is explicit and admitted anew, never automatic rescue. |
| Revision conflict / another tab | “Cette répétition a changé dans une autre fenêtre.” | Fetch current state, preserve unsent local draft separately; never overwrite or auto-send it. |
| Stopping / unresolved close | “Fermeture de la répétition en cours.” | Stop audio locally immediately; withhold new provider work until native authority settles. Operator recovery is not a timeout takeover. |
| Expired / deleted | State names expiry or deletion and actual saved selections | Never recreate content on a late callback. Prepare from a saved goal only if still authorized. |
| Account changed/invalid | Private surface clears and audio stops | Abort requests/capture/playback; discard identity-bound state, late events and cache entries. |

Native navigation inside the same authenticated app preserves a preparation via
its short-lived server record; in-memory unsent edits are owner-scoped. A browser
crash before draft acknowledgment can lose the last unsent characters and must
not be described as guaranteed saved. Do not persist sensitive drafts in localStorage.
On mobile, the keyboard must not cover Stop or the current input; semantic focus
and a stable scroll anchor take precedence over animation.

## Dedicated World implantation

### Current-source findings

`definition.ts::WORLD` currently declares a 74 × 84 scene (version 17), with
`SITE_OFFSET_X = 6`. `house-layout.ts` authors house coordinates before that X
shift. The existing terrace is global x=6…66, y=48…55; the garden and pond are
south, and the private home is southeast. The current Focus `home-lounge` is a
private-home activity. The multimedia room already serves other activities.
An eastern line of trees includes global x=71, y=48 and y=56: the proposed access
between them needs footprint/radius checks, not just a point-to-point sketch.

Navigation compiles a width×height blocked grid and searches it with a bounded
queue. Both client and server account for actor radius; the server imports the
generated scene catalogue and limits each dimension to 128. Canvas rendering uses
chunk culling, prop indexing, depth sorting and occlusion. These facts make an
east extension plausible, not proven walkable or fast.

| Option | Benefit | Cost / conflict | Recommendation |
|---|---|---|---|
| Repurpose the multimedia room | No larger scene | Displaces current functions; a relabelled shared room fails the owner's dedicated-place requirement | Reject. |
| New garden pavilion within current bounds | Small map impact | Competes with pond, paths, trees and private-home approaches; more existing layout disruption | Keep as fallback only if extension measurements fail. |
| Dedicated pavilion east of the terrace | Distinct destination and arrival; preserves existing rooms and southern paths | Wider scene, a new path through the east landscape, catalogue/camera/minimap/performance work | Recommended proposal. |

### Proposed footprint and identity

All coordinates in this paragraph are **global tile coordinates**, proposals,
not modifications. Expand width to **98**, retain height **84**. Place the
pavilion at **x=78…94, y=35…49**; forecourt at **x=76…96, y=49…55**. Connect the
terrace's east exit near **(65.5, 51.5)** to the forecourt at **(85.5, 51.5)**.
The south entrance at y=49 has a three-tile aperture around x=84…87, leading to
an indoor arrival near **(85.5, 47.5)**. Translate by `SITE_OFFSET_X` only once
if authoring through the existing house helper. Preserve every existing spawn,
room ID, door and activity path; new prop extents must not occupy the access gap.

```mermaid
flowchart LR
    House[Existing central house] --> Terrace[Existing terrace]
    Terrace --> Walk[East walkway between retained trees]
    Walk --> Forecourt[Theatre sign and accessible arrival]
    Forecourt --> Door[Wide south entrance]
    Door --> Stage[Small rehearsal stage]
    Stage --> Private[Private native workspace]
    Stage --- Bench[Coach bench cue]
    Private --> Exit[Return to the same entrance or native navigation]
```

Use a low, warm-lit rehearsal pavilion: short stage, two empty stage marks, a
curtain backdrop, and a visually distinct side bench/lectern for reflection.
The facade reads **“Théâtre”** with **“Répéter une conversation”** as accessible
interaction text. It must remain recognizable without reading tiny canvas text.
No simulated actor is publicly performing the person's scene. Stage and bench are
static public cues; selecting either opens the same private workspace and the
appropriate currently available phase, never starts a generation.

The stage gives rehearsal a clear place; the bench gives reflection a different
visual cue. Switching to review happens in the private surface without requiring
the avatar to walk across the room. Keep front walls low/cut away and test the
curtain against actor occlusion at every entrance angle. Do not rely on camera
zoom, color or an animated character to identify who is speaking.

### Technical and accessibility implications

| Surface | Design obligation before implementation can qualify |
|---|---|
| Geometry/catalogue | Add room, path, props and authored activity once; regenerate/check server catalogue with a new version. Both sides must agree on bounds, solid tiles, entrances and actor radius. No server-only collision patch. |
| Pathfinding | Prove route from spawn/terrace to entrance and back, no sealed islands, valid radius clearance and touch approach. Keep existing destinations reachable. Grid cells rise from 6,216 to 8,232; that is a derived size comparison, not a timing benchmark. |
| Renderer | Measure visible/total props, culling, chunk caches and depth/occlusion; use existing sprite/style vocabulary. No unsupported frame-rate claim. |
| Camera/zoom | Preserve current zoom policy initially; ensure camera clamping can reach the east edge, the actor stays visible and the entrance fits portrait view. The wider world must not force tiny full-map scaling. |
| Minimap | Bounds/projection derive from the same world; add a legible destination marker and name. Do not hardcode a second width. |
| Keyboard/touch | Enter from native navigation without moving an avatar; accessible interaction list and Enter/Space open the same workspace. Touch target and arrival radius need no pixel-precise walking. Escape returns focus to the opening control. |
| Mobile/reflow | Native panel fits portrait and virtual keyboard; scroll belongs to content, not a nested full-screen trap. At zoom/reflow the Stop control remains operable. |
| Public privacy | Presence retains the ordinary World visibility policy, which may reveal the avatar's location. It never reveals scenario, counterpart, speech, transcript, feedback, microphone state or a “join practice” invitation. Proximity grants nothing. |

### Leaving, reconnecting and resuming

World transport reconnection alone retains a same-account private workspace,
following `WorldPrivateActivity`; it must not reconnect a paid voice session by
itself. A failed account revalidation clears it. Explicitly closing/leaving the
workspace stops/settles its active written request or Live connection and releases
audio ownership; the acknowledged practice remains until expiry. Leaving World
never deletes saved records. Native navigation can open the same preparation or
review afterward; no seamless live-microphone transfer is promised by current code.

A competing tab/device may view authorized history, but cannot seize an active
producer. It offers a native explicit stop request and waits for settlement.
Starting elsewhere requires fresh user action and a new connection generation
or linked attempt. World ambient sound yields to the native Live/audio priority;
it may resume only when the original owner is still present and its preferences
still allow it. Account switch aborts capture, playback and all private requests.

## Focus-feedback traceability

The first column is the owner's expressed requirement (B1–B10), not an inference
from a screenshot. The Theatre adaptation is proposed; its evidence is future work.

| Observed Focus feedback | Theatre rule / adaptation | Concrete screen or state | Acceptance evidence |
|---|---|---|---|
| B1: inconsistent hierarchy, phases mixed | Native hierarchy; one purpose per phase | S0/S1/S2/S4 | UX-01, UX-02; THE-11 |
| B2: unclear AI role | Stable “Vous”, “Interlocuteur simulé”, “Coach LIA”; coach never speaks as actor | S2–S4 | UX-01; THE-09/11 |
| B3: new work reopened old result | Explicit new/editable/cancellable preparation; no paid call on entry | S0/S1 and cancel | UX-02; THE-01/07 |
| B4: lost title/continuity | Stable exercise ID/title and independent attempt goal | S1 retry, S4/S6 | UX-03; THE-05/10 |
| B5: fragmented histories | One History; date/exercise projections, attempt→bilan link | S6 | UX-04; THE-10/11 |
| B6: deletion/continuation ambiguity | Item-level deletion; saved-copy independence; no competence grade | S5/S6 expired/orphan states | UX-05; THE-09/10 |
| B7: reuse must prepare, not execute | Selected next step seeds editable preparation | S4→S1 | UX-02/03; THE-03/04 |
| B8: remove ritual paid checkbox | Timely payer line + meaningful Start/coach action | S1/S4 | UX-06; THE-06/07 |
| B9: context picker must work | Actual Workboard source, preview, read failure/revocation | S1 context | UX-07; THE-02/05 |
| B10: keep drafts/focus/scroll | Mounted refresh, owner/revision guards, explicit missing/expired states | S1–S6 refresh/reconnect | UX-08; THE-05/11 |

## Comprehension review and product hypotheses

Documentary review asks whether the screens answer four questions without a
technical guide: **Who speaks?** Stable role headings, separate coach screen.
**What happens next?** Start, Reply, Stop, Ask for review, Save selection and Prepare
have concrete verbs. **What is saved?** Actual expiry in review/history, selective
save preview, explicit external-draft destination. **How do I stop?** Persistent
Stop in both rehearsal modes; pause and mute are not conflated. The design now
answers these questions in its copy; only observed first-time use can validate it.

| Hypothesis | Falsification / validation later |
|---|---|
| One obstacle and one retry are enough to produce useful practice | Ask pilot users to point to a usable phrase; measure voluntary retry and reported usefulness separately from generated feedback quality. |
| Gentle/standard/firm are understandable and safe to control | Observe selection and downshift without a tutorial; inspect repeated unwanted escalation. Adjust templates, not an undocumented model mood. |
| Separate coach improves role clarity without excessive friction | First-time users identify speakers and reach feedback/next attempt unaided; compare completion/abandonment with stated goals, not arbitrary time targets. |
| The east pavilion adds orientation without delaying access | Find/open/exit tasks on keyboard, touch and avatar routes; preserve all existing destinations and compare render/navigation cost with the prechange scene. |
| Transcript quality is sufficient for useful Live feedback | Provider/device matrix measures missing/interrupted/finalized text; withhold claims or the offer when evidence is inadequate. |

Pilot sample, period and numerical success thresholds must be fixed from a
baseline before results are evaluated (D11). The design provides no invented
delivery dates, performance measurements or claim of validated interpersonal benefit.
