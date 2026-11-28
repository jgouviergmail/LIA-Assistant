# ADR-206 : une primitive porte son contrat, et un écran vide a une porte de sortie

- **Statut** : accepté
- **Date** : 2026-08-05
- **Portée** : `components/ui/{field,input,textarea,skeleton,loading-spinner,search-input,alert,pagination,empty-state}.tsx`, `eslint.config.mjs`, `styles/globals.css`, réglages Langue / Fuseau, page de retour OAuth

## Contexte

Un audit UX/UI transversal a mesuré quatre écarts que les gardes en place ne
pouvaient pas voir, chacun pour une raison différente.

**La garde d'accessibilité mesurait une fraction de l'interface.** `jsx-a11y`
n'inspecte que les éléments DOM natifs. Sans table de correspondance, tout ce qui
passe par `<Input>`, `<Label>`, `<Button>` lui est invisible : la baseline
affichait `0` en ne regardant que le HTML écrit à la main. La table a été
essayée puis **rejetée** — la règle analyse chaque élément isolément, donc un
`<Label htmlFor="x">` voisin d'un `<Input id="x">` lui apparaît comme un champ
sans étiquette : 96 signalements, dont tous les cas échantillonnés étaient du
code correct. Le dépôt documentait déjà cette limite dans `login-form.tsx`
(« static analysis cannot resolve it across elements »).

**Une erreur de saisie était visible sans être annoncée.** `aria-invalid`
n'apparaissait nulle part dans les 643 fichiers : `Input` peignait une bordure
rouge et un paragraphe rouge, sans lien programmatique entre le champ et son
message. WCAG 3.3.1 et 1.3.1 sont tous deux de niveau A. L'identité du champ
venait par ailleurs du **texte de l'étiquette** (`label.toLowerCase()`), donc
deux champs homonymes partageaient un `id` et l'identifiant changeait de langue.

**Les primitives parlaient anglais.** `LoadingSpinner` annonçait « Loading… »
par défaut sur ses ~90 appels, `Skeleton` posait un `role="status"` par
rectangle — 24 régions live pour un tableau de cinq lignes — et `CardSkeleton`
peignait `bg-white`, soit une carte blanche sur le thème sombre. `Pagination`
gardait des libellés **français** en valeurs par défaut.

**Un état vide était un cul-de-sac.** Sept états vides, quatre remplissages
verticaux, deux tailles d'icône, quatre manières d'atténuer une icône — et
surtout **un seul des sept proposait une action**.

## Décision

**Le contrat d'un champ vit dans une seule place.** `ui/field.tsx` expose
`useFieldA11y` (identité par `useId`, `aria-invalid`, `aria-describedby`
**additif** — un indice déjà posé par l'appelant survit à l'erreur) et
`FieldFrame`, qui rend l'étiquette avec la primitive `Label` au lieu d'un
`<label>` dont les classes en étaient déjà la copie exacte.

**Le nom accessible des contrôles du design system se garde sur le DOM RENDU**,
pas dans ESLint. `form-control-names.guard.test.tsx` ne signale que ce qu'une
analyse statique peut trancher sans deviner : un contrôle sans `label`, sans
`aria-label`, sans `aria-labelledby` et sans `id` n'a **aucun** mécanisme
capable de le nommer. Un `placeholder` n'en est pas un — il disparaît à la
saisie. 27 contrôles ont été nommés, la garde est à zéro et sa liste de gel
est vide.

**Une primitive n'invente jamais une chaîne, et la contrainte de rendu décide
comment.** `LoadingSpinner`, `alert`, `pagination` et `search-input` résolvent
leurs libellés depuis la locale active. `Skeleton` ne le peut pas —
`dashboard/{settings,spaces}/loading.tsx` sont des composants **serveur** de
l'App Router — donc il devient **décoratif** (`aria-hidden`) et n'annonce que si
l'appelant lui passe un libellé déjà traduit : une région live par section, non
plus une par rectangle.

**Un écran vide a une porte de sortie, et le type l'impose.** `ui/empty-state.tsx`
n'accepte `variant="page"` qu'avec une `action`. `reason` sépare « rien n'existe
encore » de « le filtre n'a rien trouvé », qui appellent des mots et des sorties
différents.

**L'état sélectionné se dit, il ne se désactive pas.** Poser `disabled` sur le
bouton que l'utilisateur vient d'activer le retire du parcours de tabulation et
le **défocalise** : le focus retombe sur `<body>`. Les sélecteurs de langue et de
fuseau portent `aria-current` et gardent leur garde dans le gestionnaire — c'est
la garde, jamais l'attribut, qui empêche la double soumission (règle déjà écrite
dans `apps/web/CLAUDE.md`, constatée sur `PeerConnectionsSettings` le
2026-07-31).

**Un jeton réclamé par un utilitaire doit exister.** Huit composants demandaient
`ring-offset-background` sans que `--color-ring-offset-background` soit déclaré :
Tailwind n'émettait rien et l'écart retombait sur son **blanc** natif, soit un
halo blanc autour de chaque contrôle focalisé sur le thème sombre.

## Le même statut porte le même ton, partout

ADR-205 a réglé UNE famille de statuts — la priorité des notifications. Toutes
les autres surfaces continuaient de décider seules, et le même sens portait
jusqu'à trois couleurs : « fonctionne » était bleu sur les serveurs MCP et les
actions programmées, vert sur les sources Drive, les documents et les espaces,
et **gris** sur les appels récents — où `failed` et `completed` étaient, de ce
fait, la même pastille. « En cours » était `info` sur Drive, `outline` sur les
actions et les documents, et une teinte bleue écrite à la main sur les appels.

**Le vocabulaire de cycle de vie est partagé, donc la table l'est aussi.**
`error`, `completed`, `active`, `syncing`, `pending` veulent dire la même chose
d'où qu'ils viennent : `lifecycleTone` les fait tomber dans cinq familles —
`success` (ça marche), `info` (ça se passe maintenant), `destructive` (ça a
échoué), `warning` (à surveiller, rien n'est cassé), `secondary` (inerte). Un
écran n'ajoute une correspondance que si son domaine nomme réellement autre
chose (`callOutcomeTone` : un interlocuteur qui décline est un fait, pas une
panne — donc neutre, jamais rouge).

**`alert` reste le seul fond solide**, réservé à la hiérarchie de priorité :
`lifecycleTone` ne le renvoie jamais, et un test l'énonce.

**Tout variant de `Badge` vient d'un jeton.** `success` et `destructive`
peignaient `green-100` / `red-100`, valeurs fixes hors des cinq thèmes et hors
de la garde de contraste — et `lifecycleTone` route la majorité des statuts
vers ces deux-là précisément. Le commentaire qui les justifiait (« fonds opaques
pour éviter que le dégradé transparaisse ») décrivait un risque disparu :
mesuré, `Card variant="gradient"` n'a **aucun** site d'appel. Les deux paires
résultantes étaient déjà couvertes par la garde.

**Le bouton qui confirme dit ce qu'il fait.** `AlertDialogAction` rendait
`buttonVariants()` sans variant : le bouton qui valide une suppression
irréversible sortait dans le même bleu que « Enregistrer », et n'acceptait
aucune prop `variant` — de sorte que le seul moyen de le rendre rouge était de
réécrire les classes sur place. Dix-sept sites l'ont fait, et ils ont dérivé
aussitôt : trois oubliaient `text-destructive-foreground` (le libellé gardait
`text-primary-foreground`, dont le contraste n'était la responsabilité de
personne) et un atteignait `bg-orange-600`, hors thème et hors garde. Le variant
est désormais une prop résolue par `buttonVariants`. Deux niveaux de destruction
côte à côte (« tout supprimer sauf les épinglés » / « tout supprimer ») se
distinguent par `warning` et `destructive`, deux paires que la garde couvre.

**Le déclencheur et la confirmation ne portent pas le même poids.** Les icônes
de suppression en bout de ligne restent `ghost` : dix-huit boutons rouges pleins
dans une liste diluent le signal au lieu de le porter. C'est la confirmation,
elle, qui doit être rouge.

## Conséquences

- Un `aria-label` **redondant** avec le texte visible est retiré, non traduit :
  le bouton de langue est nommé par ce qu'il affiche, donc localisé par
  construction et conforme à WCAG 2.5.3 (*Label in Name*).
- Une clé déjà présente est réutilisée avant d'en créer une : `common.loading`,
  `common.close`, `common.search`, `settings.search.clear`. Deux clés seulement
  ont été ajoutées (`common.pagination.label`, `common.pagination.page_info`).
- Le squelette des réglages ne dessine plus les sections réservées aux
  administrateurs, et adopte la géométrie de la page réelle : il promettait un
  contenu que la plupart des comptes ne voient jamais, avec des gouttières en
  double qui décalaient la page à l'arrivée du contenu.
- La prop `error` de `Input`/`Textarea` reste **inutilisée** : les erreurs de
  formulaire passent aujourd'hui par `toast.error` (331 appels, 5 s). Le contrat
  est désormais correct pour le jour où elles reviendront en ligne — c'est un
  chantier distinct.

## Alternatives écartées

**Mapper les composants dans `jsx-a11y`.** Mesuré : 96 signalements, échantillon
intégralement composé de code correct. Geler cela aurait figé du bruit et masqué
les vrais cas.

**Rendre le spinner muet par défaut.** Séduisant contre le bavardage, mais dix
suites de tests s'appuient sur son `role="status"` comme signal de chargement —
ce rôle est l'information, pas un détail d'implémentation. Seule la chaîne
anglaise devait partir.

**Migrer les 27 champs vers la prop `label` de `Input`.** Plus court, mais
`FieldFrame` ajoute `space-y-2` : 27 champs auraient bougé. `htmlFor`/`id`
corrige l'accessibilité à rendu strictement identique.

## Amendment 2026-11-26 — the read door owns the meaning of `loading`, and a list keeps the keyboard

Scope: `hooks/useApiQuery.ts`, `hooks/useApplicationAccountQuery.ts`, `hooks/useFocusKeeper.ts`,
`hooks/useHandOnLeave.ts`, `hooks/useArrivalFocus.ts`, `hooks/useAdoptedValue.ts`,
`hooks/usePressedButton.ts`, the refusing look and the held focus of the primitives
(`ui/held-disabled.ts`, `ui/button.tsx`, `ui/button-variants.ts`, `ui/input.tsx`,
`ui/textarea.tsx`, `ui/checkbox.tsx`, `ui/switch.tsx`, `ui/filter-chip.tsx`,
`ui/native-select.tsx`), the controls that leave with what they answered (`ui/retry-button.tsx`,
`ui/empty-state-button.tsx`, `ui/selection-bar.tsx`, `ui/search-input.tsx`), the knowledge-space
list (`components/spaces/`), every
reader of `loading` announcing a re-read, and the screens a re-read remounted (workboard, mail, mail
analysis, lights, world, assists).

**Context.** Switching a knowledge space on or off reloaded the list visibly and lost the keyboard
(owner report 2026-11-26: « tout rafraîchissement de la page doit être transparent pour
l'utilisateur et ne pas perdre le focus »). The cause was the read primitive: `useApiQuery` raised
`loading` on EVERY read, so any screen writing `loading ? <Skeleton/> : content` unmounted its
content on each re-read (a resource sync, a poll, a mutation's refetch), the focused switch with it.
The owner rule of 2026-10-21 was written in `apps/web/CLAUDE.md` and held screen by screen with
`firstLoad` flags; the census of 2026-11-26 counted 19 hooks whose consumers still swapped content,
13 of them on every re-read. The same primitive cleared `error` when a read STARTED, so an alert and
its focused retry unmounted on every retry and every poll.

**Decision — the primitive says what a screen may show.**
- `loading` is true only while the current request has nothing to show — no answer and no stated
  failure — from the very render that changed the request (its read about to leave) until that read
  ends; a read that left and was canceled loads nothing.
- `refreshing` is a re-read while that answer, or that failure, stays on screen: it is announced
  (`aria-busy`, a refresh button's busy state), never a reason to swap content.
- A failure belongs to its request (`requestKey`: endpoint, params, config, `deps`) and stays said
  until one of its reads lands or fails again; another request's failure is never shown.
- `deps` name a request; `refreshOn` declares values that only re-read the same request in place
  (a revision, a job state, a stamp, a refresh key). Both are JSON values
  (`RequestIdentityPart`). A read effect the same commit installed — a new request, a query just
  enabled by the very change — reads it itself: `refreshOn` adds no second read (measured
  2026-11-27: the world's asset counts were read seven times instead of four).
- `useApplicationAccountQuery` derives its flags from what IT shows for the current account
  lifetime: an answer of an earlier lifetime stays hidden, so its read is a load.
- A hook that also exposes a first-load flag (`firstLoad`, `initialLoading`, `hasLoaded`) keeps its
  documented `loading` as « any read in flight » (`loading || refreshing`).

**Decision — a list keeps the keyboard.** `useFocusKeeper(container, { fallbacks })` follows the
control holding the focus by its `data-focus-key` (`focusKeyProps`), or the keyed item containing it,
and gives a lost focus back to the same element, else the same key, else the control of the same
kind now at its place, else the first fallback that really takes it. A dialog or a menu holds the
focus without ending the mark; a focus the person moved or let go of is never taken back. Measured
2026-11-26/27: Chrome blurs a focused node React removes or MOVES, synchronously inside the DOM call
(`blur` and `focusout`, no `relatedTarget`, the node still attached), where jsdom fires nothing;
React gives the focus back to a node it only moved, right after its mutations. So the keeper is
what gives back a control REMOUNTED (regrouped under another parent, keyed anew), REMOVED, or whose
layer closed; vitest reproduces Chrome's order with `__tests__/chrome-focus.ts`
(`emulateChromeBlur`), and `e2e/smoke/spaces-list-refresh.spec.ts` proves it in the browser. The keeper follows its region's NODE (a board drawn once loaded is followed from the commit
that shows it), and a keyed item that cannot take the focus itself (a card a phone does not focus)
hands it to its first control.

**Decision — a focus on its way is not lost, and a layer moves its own focus** (2026-11-27).
Between the `focusout` of the control a Tab or a click leaves and the `focusin` of the one it
reaches, the browser shows `<body>` as active, and the microtasks queued meanwhile run right there —
React commits a blur handler's update in one. `focusIsLost()` (`hooks/useFocusKeeper.ts`, the one
predicate of the keeper, `useHandOnLeave` and `useArrivalFocus`) reads the move the `focusout`
announced (`relatedTarget`) instead of the transient `<body>`. A dialog or a menu opened from the
list PARKS the mark: whatever moves inside it is its own (a trap brings the focus back, a removed
control hands it to the layer), and the keeper acts again only once EVERY layer it passed through
is gone — a confirmation opened from a ticket's panel gives the keyboard back to the panel, never
to the board behind it. A focus let go of inside such a layer (a click on blank space while a menu
fades out) is the person's, never taken back at a later commit. A move whose target its own blur's
commit disabled, hid or made inert is given up by the browser (no `focusin`): `focusIsLost()`
reads it as lost at once. Measured
2026-11-27 in Chromium (`e2e/smoke/workboard-contract-order.spec.ts`): each Tab inside a ticket's
panel was read as a lost focus and sent back to the board's card, the panel's trap brought it back,
and the field's blur wrote the ticket three times; jsdom runs no microtask inside a programmatic
move, so only a browser shows it.

**Decision — the page never chooses a field for the person.** The control the person held takes
the focus back as it is, a field included — and a keyed card gives a field only to the person who
was typing in one, the very one of the same name in its remounted card; anything else the page chooses — the control now at its place, a fallback, a
hand-off — is never a field where typing begins (`focusInto(…, { fields: false })`): typing would
land there unasked, and on a phone its focus raises the keyboard. A choice is entered where Tab
enters it, at its checked option: an unchecked radio would have Space choose it. A field the person's press asked
for is not the page's choice: what is drawn in place of the pressed control (`useArrivalFocus`, an
editor read again), and the search box's clear button, which gives the keyboard back to its field
for the next search.

**Decision — a row keeps its identity, and what replaces a pressed control takes the keyboard.**
- A key names what a row IS across re-reads, never what a read happened to say: a conversation's
  mail line is its thread (`MailLine.key`), not its newest message, and a tick holds that key; an
  attachment is its place and name, not a Gmail handle that changes on every read; a group of lamps
  is ONE tree whether a lamp answers or not.
- A field the person may be editing adopts the server's value only while untouched
  (`useAdoptedValue`), never through `key={value}`.
- `useHandOnLeave`: a button, or a bar of them, that leaves the screen holding the focus (a Retry
  that worked, an empty state's action, a selection bar gone with the selection its act settled)
  hands it, once the commit is over, to what replaced it: the first control after what still
  precedes its place in the nearest region still on screen (the failure block it answered may have
  gone with it), else that region's first control (a message's row, never the next message), else
  the next region up — never past a named region, never a field. `LeavingButton` (a Save whose row
  leaves, a Remove with what it removed) and `RetryButton` built on it (every Retry of a failed
  read), `EmptyState`'s acting button, the actions of `SelectionBar` (to its page checkbox) and
  `ToolSelectionBar`, a pager button reaching an end and a peer request's answers carry it; a link
  that navigates does not. A control that leaves with its whole layer (a dialog closing) moves
  nothing: the layer gives the focus back itself, later (Radix, in a timeout). `ReadFailure` gives
  the recovered screen the keyboard only when the failure took it (`focusIsLost()`), never from
  where the person moved it meanwhile.
- `useArrivalFocus`: what is drawn in place of the control the person pressed (an editor read again
  after a conflict, the summary back from Cancel) takes the focus on its first control, once.
- Both move the focus only while it is lost to `<body>`, never from where the person put it; a
  Retry stays mounted and busy while its retry runs (the door keeps the failure said):
  `RetryButton` takes `busy` (any read of that request in flight) and refuses a second press, and
  an act tried again keeps its refusal said until its answer lands (the theme, the icon style, a
  Word insertion, a draft's save: the failure is cleared on success only).

**Decision — a control is never disabled by the act it started.** Census of 2026-11-26 (the
TypeScript parser over `src/`): 177 `disabled` attributes naming an act in flight (`saving`,
`pending`, `busy`, `loading`…) in 76 files — the pressed button, or the field Enter was pressed in,
blurred on every save. The pressed `Button` takes `isLoading`; a text field of the form being sent
takes `readOnly`; a checkbox, a radio or a confirmation (`AlertDialogAction`) takes
`aria-disabled` and a refused change; a form whose button is only `aria-disabled` refuses a second
submit that reaches it all the same in its `onSubmit` (the busy button itself refuses Enter's
implicit submission); several buttons sharing one flag take `usePressedButton`, so only the
pressed one says it is busy — only while its act is in flight (an act whose answer was lost refuses
every press and spins none), and a press is forgotten once its act is over; a condition the press
itself can flip (an end reached, a config reset) is said with `aria-disabled`, never `disabled` —
and so is what the act brings (a form emptied once sent, nothing left after « Delete all », a
permission the browser denied, fields a connection clears): the toolbar's `blocked`, a guard in
the handler. No call site can be trusted to foresee every such case, so the primitives make it
hold (`ui/held-disabled.ts`, 2026-11-27): a `Button`, a field, a checkbox, a switch or a chip
disabled while it holds the keyboard keeps it, refusing (`aria-disabled`; a field read-only, a box
or a switch its toggle), until the focus leaves — then it is plainly disabled, out of the tab
order; a trigger of a menu or a popover (`aria-haspopup`) also refuses the press and the keys that
would open its layer while it refuses. Held, a primitive also silences the caller's interaction
handlers (`silencedWhileHeld`: click, mouse, pointer, touch, key, clipboard, drag), as the DOM's
`disabled` would: a press-and-hold microphone starts no recording, an Enter handler sends nothing
twice; focus and blur still reach the caller. The primitives draw a refusing control as they draw a
disabled one (`Button`, `Checkbox`, `FilterChip`, `Switch`: dimmed, `not-allowed`), a busy one
keeping its spinner and its wait cursor, never dimmed — and a call site adds no `aria-disabled:*`
class of its own to a Button or a chip that can be busy, which would dim it
(`components/ui/__tests__/busy-look.guard.test.ts`).
`components/ui/__tests__/pressed-not-disabled.guard.test.ts` refuses any new `disabled` naming an
act in flight — by any word of a compound name (`savingHome`, `addBusy`, `isReindexing`), two words
together (`inFlight`) or a compared state (`status === 'saving'`), and through every local
constant of that name that passes a value on (`const blocked = busy || managing`) — unless it
is DECLARED with the reason it is not the control that act started from (a Cancel beside the
Confirm that is saving, a menu item whose menu closed, a button that only opens a form), or that
the pressed control says its own state while the primitive holds it; the declaration only shrinks,
and one entry is marked DEBT (the personal MCP configuration's fieldset, whose fields cannot be
read-only yet). `usePressedButton` forgets a press whose act throws, and asks for the act's
promise: an act that returns nothing and starts nothing keeps its press until the group's next act
ends.

**Consequences.**
- The knowledge-space list shows a confirmed change at once and re-reads in place (`aria-busy` on
  the lists); only the switch or star being saved is busy, never `disabled`; a failed toggle is
  said (`spaces.toggle_error`); a card leaving the « active » view, or a deleted space, hands the
  focus to its neighbour, then to the filter, the action clearing the filters, or the screen's first
  control — never to the search.
- Every reader of `loading` that announced a re-read moved to `refreshing`; hooks with their own
  read state (`useConnectorItems`, `useGmailLabels`, `useMeetingList`, `usePlaceRoute`,
  `useSavedLastLocation`, `useSandboxEgress`, `useHealthMetrics`) follow the same contract.
- A card moved to another column or lane, a mail moved to another section of the inbox analysis, a
  lamp that stops answering, a chip whose count fell to nothing: the keyboard follows it, or goes to
  the one now at its place (`useFocusKeeper` on the workboard, the analysis panel, the lamp groups).
- A mail triage survives a re-read of the same listing that only takes mails away or reorders
  them, the newest of a conversation included, and the page refilled at its end after an act took
  some away — mails older than every one kept, judged by their dates so a refilled reply joining
  its conversation's line still counts (a refilled mail, never weighed, ranks as an ordinary
  one); a mail it never covered
  arriving above the page, more mails loaded than left, another folder, search or grouping starts
  over; « Priority » emptied by such a re-read gives the
  mailbox's order back, never a blank list. A calendar named by a card takes the focus once, when
  first known, and a later failed refresh is said by its status without taking the keyboard; a
  lamp named by a card takes it on arrival only, never again when a re-read moves it.
- A form is offered once what it would replace was read: the mailbox signature's form waits for
  the stored signature, says a failed read with its Retry, and keeps what it saves as the API stores
  it, so it adopts a change made elsewhere afterwards.
- An unreachable lamp's switch, and the phone board's end arrows, say their state with
  `aria-disabled` and refuse the press: they could become unusable under the very press that
  holds them.
- Withdrawal on a FAILED re-read is unchanged (2026-10-21), and so is `useBriefing`'s deliberate SMS
  barrier.

**Alternatives rejected.** A `firstLoad` sweep consumer by consumer left the trap in the
primitive for the next screen — the knowledge-space list is that next screen. Renaming `loading`
everywhere would have broken ~160 callers for the same result.

## Références

- ADR-205 — un statut nomme un ton, il n'écrit pas ses couleurs
- ADR-061 — un sous-système désactivé est absent, jamais grisé
- Audit AC-002 — garde de contraste du design system
