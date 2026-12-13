# ADR-208 : une rangée expose ses actions d'une seule façon

- **Statut** : accepté (arbitrage propriétaire 2026-08-05)
- **Portée** : les écrans de réglages à listes et leurs barres d'outils —
  mémoire long terme, centres d'intérêts, journaux personnels, actions
  planifiées, connexions entre utilisateurs, notifications proactives,
  authentification forte

## Contexte

Les trois écrans « éléments dans des catégories » partageaient la même
architecture et **trois patrons d'actions différents**. Mémoire et intérêts
révélaient leurs boutons au survol (`opacity-0 group-hover`) : au clavier, le
focus se posait sur des contrôles **invisibles** — le dépôt connaît pourtant le
patron correct (`group-focus-within`, utilisé ailleurs). Sur mobile, un tap
n'importe où sur la carte (gardé par `window.innerWidth` dans le onClick)
ouvrait un Dialog plein écran d'actions, dupliqué ~70 lignes par écran — et ce
handler avait déjà forcé l'exil du disclosure d'explication hors de sa carte.
Les journaux, eux, montraient leurs actions en permanence. Trois écrans, trois
grammaires, pour le même geste.

Les barres de section avaient les mêmes divergences : le CTA « + Ajouter »
perdait son libellé sur téléphone pendant que « Tout supprimer » gardait le
sien — le bouton destructif devenait le plus lisible de la barre — et
« Exporter » était purement supprimé sous `lg`, une amputation de
fonctionnalité que rien ne justifiait.

## Décision

**1. Les actions d'une rangée passent par `RowActions`** (`ui/row-actions.tsx`).
À partir de `sm` : icônes ghost **toujours visibles**, la suppression portant
son rouge au repos (ADR-207 : un code que le pointeur doit révéler n'est pas un
code — le clavier non plus). Sous `sm` : un « ⋮ » ouvrant un `DropdownMenu`
léger — un tap de moins que l'ancien Dialog, et le déclencheur **nomme la
rangée** (`common.actions_for`), car dix « ⋮ » anonymes se lisent pareil au
lecteur d'écran. Le hover-reveal, le tap-n'importe-où et les trois Dialogs
mobiles sont supprimés.

**2. La barre d'une section à liste passe par `SectionToolbar`**
(`settings/SectionToolbar.tsx`). Le CTA principal est plein et **toujours
labellisé** ; les secondaires existent à toutes les tailles (inline dès `sm`,
menu « ⋯ » en dessous) ; la destruction de masse reste visible partout, même
géométrie que ses voisines.

**3. Ce qui se consulte se replie, ce qui se scanne reste visible.** Les
métriques épistémiques des journaux, les occurrences suivantes d'une routine,
les bloqués et le journal d'accès des connexions passent derrière
`SettingsDisclosure` (badge de compte) ; le niveau L0-L3, le statut et la
prochaine exécution restent en carte. La planification se **synthétise**
(« En semaine à 08:00 », `lib/schedule-label.ts`) au lieu d'énumérer cinq
jours ; la carte d'une routine passe de ~8 lignes toujours visibles à 3.

**4. Un contrôle dupliqué devient un composant.** Fréquence min/max et fenêtre
horaire, copiés trait pour trait entre notifications proactives et intérêts —
avec les quatre Selects **anonymes** dans les deux copies — deviennent
`FrequencyControls` (`MinMaxPerDay`, `HourWindow`), nommés.

## Conséquences

- ~250 lignes de duplication supprimées (3 Dialogs, 2 copies de contrôles) ;
  le disclosure des intérêts revient dans sa carte.
- L'export redevient accessible sur téléphone et tablette (menu « ⋯ »).
- Les trois blocs d'authentification forte partagent le même en-tête
  empilable mobile et le même niveau de titre (`h4`).
- Les connexions se lisent en trois zones (visibilité en carte, découverte et
  demandes, connexions) au lieu de six blocs plats ; le `<select>` natif
  artisanal rejoint le `Select` maison.
- Boutons anonymes nommés : suppression des intérêts bloqués, édition et
  suppression des journaux, les quatre Selects de fréquence.

## Alternatives écartées

**Tout en menu « ⋮ », desktop compris.** Rangées plus épurées, mais chaque
action passe à deux clics là où la densité d'un écran de bureau n'y oblige
pas.

**Conserver le hover-reveal en ajoutant la révélation au focus.** Corrige le
défaut clavier, conserve la divergence des trois grammaires — et un contrôle
invisible au repos reste un contrôle que l'œil ne découvre jamais.

## Amendement 2026-11-27 — une action épinglée

Une action déclarée `pinned` reste une icône à côté du « ⋮ » là où les autres se replient, et
n'entre jamais dans son menu : un seul nœud à toutes les largeurs, si bien que le focus qu'elle
tient survit à un changement de largeur. Première utilisation : la suppression d'un e-mail
(demande du propriétaire), toujours à un geste dans la liste des Outils. Une action peut aussi
ouvrir une page de l'application (`to`, lien Next qui garde le défilement), comme « ouvrir
l'e-mail » des cartes de l'analyse de la boîte.

Le « ⋮ » dit lui-même qu'un de ses actes est en cours (`aria-busy` et la roue à la place des trois
points), comme l'icône de l'acte le dit là où les actes sont posés : le menu s'est fermé sur le
geste, rien d'autre ne le dirait. Et un élément du menu désactivé ou en cours est enfin annoncé
comme tel : Radix écrit `aria-disabled` sur un élément désactivé puis étale nos propriétés
par-dessus, et la seule mention de `blocked` l'effaçait (défaut mesuré par le test de la primitive).

## Amendement 2026-12-05 — le « ⋮ » d'un téléphone seul, et le glissement

`phoneOnly` dessine le « ⋮ » nommé sous `sm` et rien au-delà : pour une rangée dont les actes se
tiennent, à partir de `sm`, dans une fiche à un geste (une tâche, demande du propriétaire). Aucune
icône n'est rendue qu'aucune largeur ne montre. Le même jour, la suppression d'un e-mail rejoint
le « ⋮ » d'un téléphone : le glissement de la rangée, à gauche comme à droite, est devenu ce geste
(`ui/swipe-row.tsx`, ADR-369 amendement 2026-12-05 (b)). Le glissement est un raccourci, jamais le
seul chemin : l'acte reste nommé dans le « ⋮ » ou la fiche.

## Amendement 2026-12-12 — les icônes d'une réponse de LIA se montrent au survol ou à la sélection

Demande du propriétaire : sous une réponse de LIA, les boutons icônes (copier, conserver, partager,
télécharger, l'avis, les réponses d'une discussion, la trace, « Répondre ») ne s'affichent qu'au
survol de la bulle (ordinateur) ou à sa sélection (ordinateur et téléphone). C'est l'exception que
cet ADR refusait aux rangées : elle est tenue sans en reprendre le défaut mesuré, une action
invisible que le clavier atteint. La rangée repliée n'a ni hauteur ni opacité, jamais
`visibility: hidden` ni `display: none` : la tabulation l'atteint, et l'atteindre la montre (un focus
visible dans la bulle). Elle se montre aussi tant qu'un de ses contrôles est ouvert, occupé ou dit
une erreur. Une sélection est UNE bulle pour la page (`lib/chat-bubble-selection.ts`) : un clic ou un
toucher sur la bulle la prend, un second la rend, un clic ailleurs ou Échap la termine ; un contrôle,
un lien, une sélection de texte ou un double toucher n'en prennent aucune. Restent toujours visibles
ce que la personne est priée de décider là (réessayer, un pair, un ticket, un rappel qui a sonné) et
ce que le tour a fait (ADR-263). Sur un écran tactile, plus aucune lueur de survol collante : elle
se lisait comme la sélection que le toucher venait de rendre. Preuve à vrai navigateur :
`e2e/smoke/chat-bubble-toolbar.spec.ts` (survol, sélection, clavier, trace ouverte, toucher).

## Références

- ADR-205 — un statut nomme un ton ; ADR-206 — une primitive porte son
  contrat ; ADR-207 — une action a une altitude
