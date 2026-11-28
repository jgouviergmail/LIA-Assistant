# Rafraîchissement transparent et focus conservé, partout (2026-11-26)

Demande du propriétaire (2026-11-26) : « espace de connaissances : activation/désactivation d'un
espace provoque le rafraîchissement visible de la page et la perte de focus. De manière générale
dans l'application : tout rafraîchissement de la page doit être transparent pour l'utilisateur et
ne pas perdre le focus. »

Règle déjà écrite (`apps/web/CLAUDE.md`, « A refresh is not a first load », règle propriétaire du
2026-10-21) mais tenue écran par écran : la porte de lecture la contredisait.

## Causes racines (prouvées)

1. **La porte `useApiQuery` confondait premier chargement et relecture** : `loading` vrai à chaque
   lecture, donc tout écran écrivant `loading ? <Skeleton/> : contenu` se démontait à chaque relecture
   (synchro de ressource, sondage, relecture après mutation). Cas signalé : `useSpaces` →
   `SpacesManager` remplaçait la grille par des squelettes, l'interrupteur focalisé disparaissait.
2. **La porte effaçait l'erreur au DÉBUT de chaque lecture** : l'encadré d'erreur et son « Réessayer »
   focalisé se démontaient à chaque nouvel essai ou sondage.
3. **Des hooks à drapeau propre** (`setLoading(true)` à chaque lecture, données vidées avant relecture).
4. **`disabled` posé sur le contrôle qui tient le focus** pendant sa propre sauvegarde (le navigateur
   le rend à `<body>`).
5. **Remontages et déplacements** : clé dérivée d'une révision, élément qui change de groupe ou quitte
   une vue filtrée, réordonnancement (Chrome retire le focus d'un nœud déplacé).

## Lot 1 — FAIT (non commité)

- `useApiQuery` : `loading` = la requête courante n'a rien à montrer (ni réponse, ni échec dit) ;
  `refreshing` = relecture pendant qu'une réponse ou un échec est affiché ; l'erreur appartient à sa
  requête et reste dite jusqu'à ce qu'une lecture l'éteigne ou la remplace ; `refreshOn` déclare une
  relecture en place (révision), `deps` reste l'identité. `useApplicationAccountQuery` dérive ses
  drapeaux de ce qu'il montre pour le compte courant.
- `useFocusKeeper` (+ `focusKeyProps`) : le clavier reste sur son contrôle quand une liste se
  réordonne, regroupe ou retire un élément ; dialogues et menus rendent le focus d'abord.
- Espaces : état confirmé affiché tout de suite + relecture en place annoncée (`aria-busy`),
  « occupé » propre à chaque espace, étoile focalisable pendant sa sauvegarde, échec de bascule dit
  (clé `spaces.toggle_error`, 6 langues), focus rendu au voisin / au filtre / à la carte suivante
  après suppression.
- Sites qui lisaient `loading` pour annoncer une relecture rétablis : `WorkbenchShell`,
  `useMailAnalysis`, `useMailAnalysisSettings`.
- Preuves : tests porte (`useApiQuery.refresh.test.tsx`, compte), gardien, `SpacesManager` (8 cas qui
  échouaient avant), parcours Playwright `e2e/smoke/spaces-list-refresh.spec.ts` (à jouer).

## Lot 2 — relectures annoncées et drapeaux propres

Règles :
- R1 Un hook qui expose AUSSI un drapeau de premier chargement (`firstLoad`, `initialLoading`) garde
  son `loading` « lecture en vol » : `loading || refreshing`.
- R2 Un hook qui transmet le `loading` de la porte expose aussi `refreshing` ; un consommateur qui
  annonçait une relecture (`aria-busy`, toupie d'un bouton « Rafraîchir », garde de sondage, `busy`
  refusant une saisie pendant la relecture) lit `loading || refreshing`.
- R3 Jamais un contenu conditionné par `refreshing`.
- R4 Un hook à drapeau propre passe en premier chargement + `refreshing`, données gardées.
- R5 Une valeur de `deps` qui n'est qu'un déclencheur de relecture passe en `refreshOn` là où le
  consommateur conditionne un contenu.

Sites (recensement du 2026-11-26) — hooks R1 : useBookmarks, useGeneratedAssets,
useInterestNotificationHistory, useHeartbeatHistory, usePagedSection, useRegisterJournal,
useActivityTimeline, useCapabilities, useReminders, useScheduledActions, usePeerConnections,
useRelationsOverview, useNtfySubscriptions, AdminDiagnosticsSection (dérivé local), useRelationContext.
Hooks R2 + consommateurs : useDiscussionCatalogue/ConversationSwitcher, useHubCounts/NotificationsHub,
useOfficialWeatherWarnings, useWriting/WritingLibrary, WritingAssistUsage, Psyche (History,
LLMSummary), useFocus/FocusHistory, useTheatre/TheatreHistory, useTrainingOutcomes/TheatreSavedView,
LanguageNotebook, useJevDebug/JevDebugSection, useWeatherPage/WeatherPage, DiscussionHistory,
useMeetingPreferences/MeetingsSettings, usePlugins/PluginsSettings, useLostOriginals,
useVoiceLibrary, useSmsSettings/SmsSettings, useSkillLibrary (2 onglets), useHeartbeatSettings,
AdminJevSection, useWorldOwnerPreferences/WorldHomeControls.
Hooks R4 : useConnectorItems (PreferenceDropdown), useHealthMetrics (vide ses données), useMeetingList,
useGmailLabels, useSavedLastLocation (identité d'objet), useSandboxEgress (surcharges perdues),
usePlaceRoute (à instruire), useRelationDebrief (effet lisant `loading` brut — à instruire).
Choix de conception à instruire : `useRelationDetail` (spinner volontaire, commentaire du code),
`useBriefing` (barrière SMS volontaire).

## Lot 3 — remontages et déplacements — FAIT (non commité)

FilePreview `key` avec `modified_at`, `SignatureForm key={signature}`, `DetailBar` clé par libellé,
TicketCard (la carte quitte sa colonne), sections de l'analyse des mails, `LightsTool` (type racine
qui change), `MessageList` groupé, `WorldAvatarEditor key={editor}`, échec d'une page suivante qui
retire les lignes affichées (FileList, ContactsTool), `useMailTriage` (tri perdu à chaque relecture),
JournalsSettings (brouillon écrasé par la relecture).

Fait (chaque correctif prouvé par un test qui échoue sans lui — contre-épreuve jouée puis restaurée) :
- porte : une lecture partie puis annulée ne « charge » plus (`sent`) ; gardien : suit le NŒUD de sa
  zone (tableau monté après lecture), un élément clé non focalisable confie le focus à son 1er contrôle ;
- tableau de travail : clés `card`/`door`/`status`/`holder`/`category`/`picker`, gardien dans
  `WorkboardPage` (bureau : la carte suivie dans sa nouvelle colonne ; téléphone : la carte à sa place,
  puis la liste des colonnes) ; flèches de colonne en `aria-disabled` (le dernier appui les désactivait) ;
- analyse des mails : pastilles, lignes, sections, « Afficher plus » clés + gardien du panneau ;
- lampes : un seul arbre de groupes, gardien, interrupteur d'une lampe injoignable en `aria-disabled`
  (garde `busy-not-disabled` : déclaration retirée) ;
- courriel : `MailLine.key` (fil de la conversation), coche et clé React ; pièce jointe clé nom+place ;
  tri de la boîte (`useMailTriage`) gardé si la relecture ne fait que retirer/réordonner ;
- `CalendarTarget` : focus une seule fois par calendrier demandé ;
- monde : `useArrivalFocus` (éditeur relu après conflit, « Modifier »/« Annuler »/« Réessayer »),
  « Réessayer » de la messagerie gardé occupé pendant la reconnexion puis focus au champ suivant ;
- `useHandOnLeave` : action d'`EmptyState` (tous les « Réessayer » des Outils), `ToolSelectionBar`
  (barre partie avec la sélection), « Réessayer » d'`AssistPanel` gardé monté et occupé ;
- `ConversationCleanupStatus` : « Réessayer » gardé à travers les sondages (porte) — test ajouté.
Non fait : `MailAnalysisBar` (transmission après rétablissement) — une autre session y travaille ; la
porte y corrige déjà le démontage pendant la relecture.

## Lot 4 — `disabled` sur le contrôle focalisé pendant sa propre action — FAIT (non commité)

Recensement exact (analyseur TypeScript, 2026-11-26) : 177 attributs `disabled={…occupé…}` dans
76 fichiers, dont 107 sur `<Button>`. Règles : le bouton pressé par SA propre action → `isLoading` ;
un contrôle désactivé par l'action d'un AUTRE (Annuler près d'un Confirmer) reste tel quel ; champ
texte d'un formulaire en cours d'envoi → `readOnly` ; case/interrupteur/liste → `aria-disabled` + garde
(ou `busy`) ; `AlertDialogAction` → `aria-disabled` + garde ; tout formulaire concerné refuse un second
envoi dans son `onSubmit` (Entrée soumet même si le bouton n'est qu'`aria-disabled`). Exécuté par
cinq agents sur des groupes de fichiers disjoints, chaque diff relu.

Fait : les sites du bouton pressé convertis ; `usePressedButton` (un seul sablier, sur le bouton
pressé) appliqué aux groupes à drapeau partagé (carte de validation, pagination et minuteur de
concentration, comptes de preuve, tableaux de tarifs, personnalités, configuration LLM, comptes,
raccourcis) ; quatre sites hors recensement trouvés par la garde (journaux, santé, pièce jointe du
chat, bouton « Accueil » du monde). Garde `pressed-not-disabled.guard.test.ts` : 52 déclarations
légitimes (Annuler, champ voisin sans formulaire, élément de menu, premier chargement…) et 2 DETTES
(ensembles de champs de `ApplicationPersonalMCPConfigurationCard` et `EmailShareDialog`, dont les
champs ne savent pas encore être en lecture seule ; celle d'`EmailShareDialog` éteinte au lot 5).
Reste hors de cette classe : une confirmation
qui se résout fait disparaître ses boutons (le compositeur serait la bonne cible) ; un bouton
désactivé par le RÉSULTAT de son action (formulaire vidé, liste vide, permission refusée).

## Lot 5 — revue à froid et parcours Playwright (27/11) — FAIT (non commité)

Quatre relectures à froid (primitives/hooks, Outils/tableau/monde, réglages, app/chat/auth) et un
passage Playwright complet. Défauts corrigés, chacun prouvé par un test qui échoue sans lui
(contre-épreuve jouée puis restaurée) :
- gardien : un focus en route (Tab, clic) n'est pas perdu (`focusIsLost` lit le `relatedTarget`,
  pas le `<body>` transitoire où tournent les microtâches) ; une couche ouverte depuis la liste
  « parque » la marque et déplace son propre focus. Mesuré dans Chromium : chaque Tab dans le
  panneau d'un ticket renvoyait le focus à la carte, et le champ du contrat écrivait le ticket
  trois fois (`workboard-contract-order.spec.ts`) ;
- la page ne choisit jamais un champ de saisie pour la personne (`focusInto(…, { fields: false })`
  pour les replis, les relais, le contrôle venu à la place) : recherche des espaces sur téléphone,
  recherche des Fichiers, composeur du monde ;
- `useTriageScope` : la portée appartient à la liste affichée (dossier, recherche, regroupement),
  couvre chaque message d'un fil, et « Priorité » vidée par une relecture rend l'ordre de la boîte ;
- `usePressedButton` : un appui est oublié quand son acte se termine, et `inFlight` distingue l'acte
  en vol de l'issue inconnue (Concentration : rien ne tourne, tout refuse) ; onboarding, carte de
  validation, pagination de la bibliothèque (liste remontée par page, pagination stable),
  demandes de pairs, pouces de retour ;
- primitives : un contrôle qui refuse (`aria-disabled`, pas occupé) est atténué comme un désactivé
  (`Button`, `Checkbox`, `FilterChip`) ;
- lampe nommée par une carte : focus à l'arrivée seulement ; son interrupteur a sa clé ;
- « Réessayer » d'un document affiché, du monde (avatar, admission) : relais ou état occupé ;
- signature de la boîte : formulaire offert une fois la signature lue, texte gardé comme l'API le
  stocke ; `StepUpDialog` rendu à la personne dans l'application native, champs en lecture seule ;
  `EmailShareDialog` sans `<fieldset disabled>` (une dette de la garde éteinte) ; menu de
  personnalité refusé pendant un enregistrement ; commentaire du 👎 gardé pendant l'enregistrement
  du verdict ; `LiveExtendDialog` ramené à l'action simple (le dialogue part avec l'appui) ;
- boutons désactivés par le RÉSULTAT de leur acte, le focus encore dessus : « Envoyer » d'une
  diffusion (formulaire vidé), « Tout supprimer » des intérêts et des souvenirs (rien à supprimer,
  `blocked` de `SectionToolbar`), « Activer » des notifications (permission refusée), « Connecter »
  d'Apple (champs vidés) ;
- règle générique dans les primitives (`ui/held-disabled.ts`) : un `Button`, un champ, une case,
  un interrupteur ou une pastille désactivé PENDANT qu'il tient le clavier le garde, en refusant
  (`aria-disabled`, lecture seule pour un champ), jusqu'à ce que le focus parte — la classe
  « désactivé par le résultat de son acte » (135 conditions `disabled={!…}` recensées) n'a plus à
  être prévue site par site ; un déclencheur de menu refuse aussi le pointeur et les touches
  d'ouverture tant qu'il refuse ;
- complexité : `restoreFocus`, `useMailTriage` et le serveur simulé de Concentration décomposés
  (cliquet tenu sans relever de plafond) ;
- trois défauts d'autres sessions trouvés par Playwright : tri de la boîte qui lisait l'analyse sur
  une instance qui ne la monte pas (`analysisMounted`) ; parcours obsolètes face à la source d'un
  enregistrement (`record-sources`) et à la gouttière fluide (`gutter-page`).

## Lot 6 — « Réessayer » partout, revue à froid des primitives (27/11) — FAIT (non commité)

Réponse à la question du propriétaire (« est-ce générique, optimal, fiable et robuste ? ») :
- `RetryButton` (`ui/retry-button.tsx`) : le « Réessayer » d'une lecture échouée dit qu'il relit
  (`busy`), refuse un second appui et transmet le clavier en partant (`useHandOnLeave`) ; adopté
  par ~80 sites (deux agents de balayage par domaines, plus le noyau) ; `EmptyState` accepte `busy`
  sur son action ; un acte refusé puis retenté garde son refus affiché (Rédaction) ;
- `useHandOnLeave` : la position retrouvée à chaque niveau (le bloc d'échec qui part avec le
  bouton), mais cherchée « après ce qui précédait » dans la seule région la plus proche (sinon une
  puce quittait sa ligne pour le message suivant) ;
- `useFocusKeeper` : une couche ouverte depuis une couche attend qu'elles soient TOUTES fermées
  (confirmation sur le panneau d'un ticket) ; un focus lâché dans une couche n'est jamais repris ;
  une cible de Tab désactivée par le commit du flou est perdue tout de suite ; un champ n'est rendu
  qu'à qui tapait dans un champ ; écouteurs non dupliqués au rechargement à chaud. Prémisse corrigée
  : React refocalise un nœud qu'il ne fait que DÉPLACER ; le gardien sert aux remontages, retraits
  et couches (aide `__tests__/chrome-focus.ts`, ordre des événements de Chrome) ;
- `useRefreshOn` : plus de seconde lecture quand la requête s'active par le même changement ;
  `refreshOn` au lieu de `deps` pour les relectures pures (avatar ×3, Live, radio ×2, monde,
  résumé du tableau, résumé psyché, sections paginées, historique et propositions de Rédaction,
  météo des jours) ;
- primitives : tenues, elles taisent les gestionnaires de l'appelant (`silencedWhileHeld`), comme
  le `disabled` du DOM (appui long du micro, Entrée qui renvoie) ; `Switch` occupé non atténué ;
  garde `busy-look.guard.test.ts` (un bouton occupé ne porte pas ses propres classes
  `aria-disabled:`) ; `SelectionBar` rend le clavier à sa case « tout sélectionner » quand ses
  actions partent ; le bouton « effacer » de la recherche rend le clavier au champ ;
- garde `pressed-not-disabled` élargie (mots des noms composés, constantes locales qui
  transmettent une valeur, jamais un nom de propriété ni le résultat d'un appel) : 35 sites
  révélés, corrigés (`isLoading`, `readOnly`, `aria-disabled`, `usePressedButton`) ou déclarés ;
- `usePressedButton` : un acte qui lève oublie son appui ; limites documentées ;
- tri de la boîte : un archivage qui complète la page par la fin garde le tri ;
- tests renforcés : échec gardé pendant un sondage, état vide borné à sa région, double d'`URL`
  limité, champs câblés dans `held-disabled.test.tsx`.

Revues à froid du lot 6 (primitives, puis lot complet), défauts corrigés et testés :
- couches imbriquées toutes attendues, lâcher dans une couche respecté, cible de Tab désactivée,
  masquée ou inerte lue comme perdue, champ de même nom rendu dans une carte remontée ;
- `useHandOnLeave` borné à la région la plus proche (une puce ne quitte plus sa ligne) ;
- primitives tenues silencieuses (`silencedWhileHeld`), logique commune `useHeldPressable`
  (complexité de `Button`/`FilterChip` revenue sous 15), apparence occupée jamais atténuée ;
- `LeavingButton` partagé (clé d'API, téléphone) et `RetryButton` bâti dessus ; `ReadFailure` ne
  reprend le clavier que s'il était perdu ; tri gardé sur un complément de page jugé par les dates ;
- gardes : `inFlight`, état comparé, toutes les constantes d'un nom, boutons enveloppés ;
- parcours `retry-keeps-focus.spec.ts` (hydratation sur le champ de recherche, assertion précise) ;
- agents : réglages (pressions, modales, pertes de focus à la suppression d'une ligne), « Réessayer »
  partout (~80 sites), quatre écrans (échec gardé pendant un nouvel essai, pagination, remontage).

Preuves du 27/11 (13 h 45) : `task lint:frontend` exit 0 (ESLint, cliquets a11y/react-hooks/complexité/
double transtypage, `tsc` non incrémental), `task lint:docs:preview` exit 0, suite vitest complète
25 290 verts / 17 rouges, tous dans des fichiers d'autres sessions (cartes Média diffusions/films,
budget des guides, page réunion, garde `busy-not-disabled` sur `MediaAiringAlertField.tsx` neuf) ;
Playwright hermétique 562 tests (63 specs) : 560 verts, 1 aléa Média vert au second passage,
`generated-assets-gallery` réaligné sur la formulation et la lecture native actuelles de la Rédaction.

## Vérification

vitest (suite complète), `tsc --noEmit --incremental false`, `task lint:frontend` (ratchets),
Playwright hermétique (build autonome dans `lia-web-dev`, port libre), revue adversariale exhaustive
de chaque fichier du diff, captures (bureau + 390/320, clair/sombre). Documentation : amendement
ADR-206, `apps/web/CLAUDE.md` ligne 22.
