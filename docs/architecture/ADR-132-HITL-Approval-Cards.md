# ADR-132 : Cartes d'approbation HITL one-click (Lot 1 P1-V1)

**Statut** : Accepté — implémenté (backend + frontend), preuves runtime dev.
**Date** : 2026-07-18
**Contexte produit** : P1 du chantier « UX cœur conversationnel » (specs 2026-07-18).

## Contexte

Le HITL de LIA (7 types d'interactions, `services/hitl/interactions/`) émettait
des payloads riches (`hitl_interrupt_metadata` : `action_requests`,
`available_actions` stylés, contextes typés) mais le frontend n'en rendait
rien : la réponse passait exclusivement par le texte libre, classifié par un
LLM (`hitl_classifier`) à chaque approbation. Le composant `<LARSCard>` cité
dans les docstrings backend et le hook `useDraftActions` (LOT 6) n'avaient
jamais été câblés.

L'inventaire runtime préalable (captures SSE réelles, deux modes) a établi :

- **Un seul outil `hitl_required=True` dans tout le système** (délégation
  sub-agent) : le flux dominant réel est `draft_critique` (avec connecteurs)
  et `clarification` (validations sémantiques) — le phasage a été inversé en
  conséquence (draft + destructive + for_each + tool ensemble en V1).
- **Fait protocolaire** : un flux d'interruption se termine SANS chunk `done`
  (metadata → question tokens → complete → fermeture SSE).
- Le contrat unifié `HitlInterruptPayload` est partiellement aspirationnel :
  les émissions sont des dicts par interaction ; `available_actions` manquait
  sur `tool_confirmation` et les `keyboard_shortcut` ne sont jamais émis.

## Décision

### Préambule de sécurisation (bugs latents corrigés avant l'UI)

1. **Cancel ADR-117 × pending_hitl** : un stop utilisateur après
   `save_interrupt` laissait un pending orphelin → le message suivant était
   mal routé en reprise. `_finalize_abnormal` nettoie sur `cancelled` ;
   `killed` (drain) préserve volontairement (question encore répondable après
   redémarrage). Tests d'intégration Redis réels.
2. **Cache de détection** : le cache in-memory (TTL 5 s) n'était jamais
   invalidé → un clic plus rapide que le TTL était mal routé. Extrait vers
   `utils/hitl_cache.py`, invalidé au chokepoint `HITLStore.save/delete` ;
   nouveau setting `HITL_DETECTION_CACHE_TTL_SECONDS` (borne le seul résiduel
   cross-worker).
3. **Abort de clarification** : « annule » sur une clarification bouclait
   (fast-path plan-level ignoré par le nœud, phrase complète re-planifiée
   comme information). Branche dédiée `_classify_clarification` (fast-path
   mots exacts + classifier REJECT ≥ seuil sans edited_params) → resume
   `{"clarification", "cancelled": True}` ; branche abort du nœud (contrat
   plan-rejection existant) ; edge conditionnel clarification → response avec
   signal auto-nettoyant `clarification_cancelled` (l'état persiste entre
   tours via le checkpointer). Prouvé E2E runtime.

### Option B — décision structurée, classifier bypassé

- `ChatRequest.hitl_decision` (`{message_id, action}`, optionnel — ignoré par
  les canaux). Le contenu `message` du clic est le libellé localisé du bouton
  (bulle historique + repli langage-naturel gracieux).
- `build_structured_decision` (orchestration/approval_decision.py) mappe
  déterministiquement vers le resume par type — **parité octet pour octet**
  avec le chemin conversationnel (testée) — et **fail-closed** :
  `HitlDecisionStaleError` sur pending absent, `message_id` divergent
  (désormais persisté dans le pending) ou action non supportée → chunk
  `error` typé `hitl_decision_stale` (i18n ×6) + `done`, jamais un nouveau
  tour. Double garde : lecture Redis autoritaire au router quand un clic
  arrive (le cache ne route jamais un bouton), exception typée côté service.
- Ids d'action du fil transmis **verbatim** par le front ; alias canonisés
  côté serveur (`confirm_delete`, `confirm_all`, `approve` → confirm ;
  `reject` → cancel) — source de vérité unique.
- Économie : un appel LLM classifier par approbation supprimé
  (`classifier_bypassed: true` prouvé dans les logs).

### Réhydratation et frontend

- `GET /agents/hitl/pending` (lecture autoritaire, `Cache-Control: no-store`,
  corps `null` si rien) : le chunk d'interruption n'étant pas dans
  l'historique archivé, c'est la seule source de reconstruction de la carte
  après un reload. Appelé au mount du chat quand aucun run vivant n'est
  reattaché (le replay ADR-117 ré-arme la carte lui-même sinon).
- Frontend : branche `hitl` de la FSM du chat-reducer
  (`awaiting → submitting → resolved(confirmed|cancelled|via_text)` /
  `expired`, dernier-arrivé-gagne, erreur transport ré-arme, réponse tapée
  résout `via_text` — le canal conversationnel reste premier) ;
  normalisateur `lib/hitl-payload.ts` des formats de facto (fixtures = les
  payloads capturés, null défensif hors périmètre) ; composant
  `HitlActionCard` (4 types, tonalité par sévérité, boutons pilotés par le
  fil) ; i18n `chat.hitl.*` ×6.

### Périmètre

- **V1 (livré)** : confirm/cancel sur draft_critique, tool_confirmation
  (available_actions ajouté à l'émission), destructive_confirm,
  for_each_confirmation. Clarification et plan approval restent texte.
- **V2 (différé)** : édition structurée des drafts (`updated_content`) —
  l'action `edit` est **rejetée fail-closed** tant que le chemin nœud n'est
  pas vérifié pour elle. **V3** : chips clarification/disambiguation.

## Findings consignés (hors périmètre, à arbitrer)

- **Autonomie post-refus en ReAct** : après un refus de délégation, la boucle
  a poursuivi (haïku auto-rédigé, image générée, skill importé sans
  confirmation — `import_user_skill` non gaté). Un refus ne borne pas la
  suite du run.
- **Politique validateur** : `wrong_parameters` n'est pas « confirmation-
  only » — une adresse placeholder explicitement confirmée par l'utilisateur
  ne peut jamais être acceptée telle quelle.
- `ConversationalHitlResumption` (resumption_strategies.py) n'est pas le
  chemin emprunté par le chat (approval_decision.py l'est) — clarifier ou
  retirer.

## Preuves

- ~180 tests spécifiques backend (TDD rouge→vert systématique) + 10 420 verts
  au gate unit fast ; 1 344 verts frontend (167 fichiers) ; 13 E2E Playwright
  hermétiques (dont 4 nouveaux : réhydratation, cancel one-click, stale →
  expired, réponse tapée → via_text).
- Runtime dev : bypass + 2 gardes stale tracés dans les logs ; boucle de
  clarification fermée ; carte prouvée navigateur réel (hydratation sans
  message, reload, clic Annuler → badge) en mode ReAct ; draft capturé sur
  compte réel avec `google_api_requests=0`.
- Ratchets : CC frontend amélioré et verrouillé ; hotspot backend décomposé
  (`hitl_pending.py`, `attachments_injection.py` extraits de service/router,
  fichiers gelés revenus sous leurs caps).

## Conséquences

- Le moment le plus critique du produit (approuver une action à effet de
  bord) devient un geste à un tap, sans régression du canal texte/voix ni
  des canaux Telegram/WhatsApp (non-régression testée).
- Deux modules API nouveaux (`hitl_pending`, `attachments_injection`) ;
  `.env.example` ×2 enrichis d'un setting.
- Le fix onboarding (le CTA final persiste `onboarding_completed`) est livré
  dans le même lot (volet A ; pages actionnables = lot ultérieur).

## P1-V2 — Édition inline des drafts (2026-07-19)

Extension livrée : le bouton `edit` émis par `draft_critique` (jusqu'ici
filtré côté front, rejeté fail-closed côté serveur) devient un **formulaire
d'instructions inline** sur la carte draft.

- **Investigation préalable** : le chemin `updated_content` (édition par
  champs sans LLM) est **mort sur toute la chaîne** — `_process_draft_action`
  (hitl_dispatch_node) n'a aucun appelant, `resumption_strategies` est le
  chemin apparent mort documenté au Lot 1, le draft executor l'ignore. Le
  chemin VIVANT est `action="edit"` + `modification_instructions` (texte) →
  boucle `draft_modifier` LLM → draft re-présenté (itérations, retype
  DELETE→UPDATE). La V2 route ce chemin vivant, sans réanimer le mort.
- **Backend** : `HitlDecisionRequest.modification_instructions` (optionnel,
  ≤2000) ; `_structured_resume_payload` accepte `edit` UNIQUEMENT sur
  `draft_critique` avec instructions non vides → resume
  `{"action": "edit", "draft_id", "modification_instructions"}` — parité
  exacte avec la branche EDIT du classifier, bypassé. `updated_content` seul
  reste rejeté (fail-closed).
- **Frontend** : le normaliseur garde `edit` sur les cartes draft seulement
  (filtré ailleurs — le serveur l'y rejette) ; sur la carte, `Modifier`
  bascule vers un textarea (auto-focus, Échap = retour, submit désactivé à
  vide) ; les instructions partent comme message visible (parité NL) avec la
  décision structurée. Le mode édition est **dérivé par messageId** — une
  carte re-présentée (last-wins) quitte l'édition automatiquement, sans
  effect. i18n `chat.hitl.edit.*` + `chat.hitl.actions.edit` ×6.
- **Preuves** : backend 26 tests structurés (6 nouveaux : accepté avec
  instructions, rejeté sans/blanc/mauvais type/updated_content seul) ;
  front 15 tests carte (5 nouveaux : toggle, submit+instructions, Échap,
  reset par messageId, non-draft sans toggle) + normaliseur 10 (fixture
  réelle : `['confirm','edit','cancel']` conservés sur draft, filtrés sur
  tool) ; suites 1 377 front / 10 435 backend vertes ; ratchets tenus ;
  preuve navigateur réelle (draft email de test → Modifier → instructions →
  draft régénéré re-présenté avec le sujet modifié → Annuler, rien envoyé).

## Onboarding volet B — pages actionnables (2026-07-19)

Complément du fix volet A (persistance) livré au Lot 1 : l'onboarding passe
de descriptif à actionnable, en respectant la contrainte structurelle
découverte au Lot 1 — le dialog se re-monte à CHAQUE navigation tant que
`onboarding_completed` est faux, donc **tout CTA complète d'abord la
persistance, puis navigue** (échec de persistance = on reste dans le
tutoriel, pas de navigation).

- **Page 2 (Connecteurs)** : CTA « Connecter mes services » →
  `settings?section=connectors` (seul deep-link supporté par la page
  réglages ; le param est consommé par l'auto-expand puis nettoyé de l'URL —
  comportement nominal).
- **Page 7 (Exemples)** : chaque exemple devient un bouton →
  `chat?draft=<exemple>` ; nouveau prop `ChatInput.initialMessage`
  (initializer seul, jamais synchronisé ensuite) pré-remplit l'input **sans
  jamais envoyer** — l'utilisateur garde la main. Lecture du param via un
  helper module-level (`readDraftParam`) pour ne pas toucher la worst
  function de la page chat (ratchet CC au plafond) ; même extraction côté
  ChatInput (`initialDraft`).
- i18n `onboarding.page2.cta` + `onboarding.page7.examples_hint` ×6.
- Preuves : 7 tests (CTA complète-puis-navigue, échec = pas de navigation,
  exemple → href draft encodé, prefill sans envoi, prefill éditable) ;
  navigateur réel : tutoriel → CTA → atterrissage Réglages sans réouverture
  du dialog (flag restauré true par le flux) ; deep-link → textarea
  pré-remplie, zéro envoi. Suites 1 382 front vertes, ratchets tenus.

## Amendement cycle de vie — la carte résolue disparaît (2026-07-19)

Retour utilisateur : une fois l'action confirmée ou annulée, la carte restait
affichée indéfiniment avec son badge de résolution — bruit redondant, la
bulle de réponse (« OK, c'est annulé. ») étant déjà le feedback. Nouveau
contrat de fin de vie :

- `STREAM_DONE` **efface** une carte `submitting` (flux bouton) ou `resolved`
  (flux via_text). Les badges de résolution ne sont plus visibles que pendant
  le streaming du tour de reprise (transitoires, testés au niveau composant).
- Une carte `expired` **reste** affichée (son tour n'a produit aucun résultat,
  la note explique pourquoi) et s'efface au prochain envoi (`SEND_MESSAGE`).
- Le flux d'édition est préservé : la carte re-présentée (nouvel interrupt,
  `awaiting` last-wins) arrive avant le `done`, et la garde `awaiting`
  historique la protège.

Preuves : matrice reducer réécrite (18 tests, 3 nouveaux), 2 E2E hermétiques
alignés (disparition au done), preuve navigateur réelle (draft de test →
Annuler → carte disparue après la réponse).

## Amendement 2026-11-30 — une décision par interruption, l'erreur de transport ré-arme vraiment

Sémantique native, lot 7. Trois écarts entre ce contrat et le code, chacun prouvé
rouge avant correction :

- **Une seule décision part.** `submitHitlDecision` lisait l'état par `stateRef`,
  synchronisé après le commit : deux appels dans la même tâche (une touche
  maintenue, un double appui, une réponse vocale à côté d'un clic) envoyaient deux
  décisions, la seconde portant un autre `selected_index`. Un verrou par
  `message_id`, posé avant l'envoi et levé à sa fin, n'en laisse partir qu'une ;
  un envoi échoué reste réessayable.
- **L'erreur de transport ré-arme.** La phrase « erreur transport ré-arme » de la
  décision ne valait que pour l'erreur envoyée par le serveur (`STREAM_ERROR`) :
  une coupure réseau, une erreur HTTP ou un flux bloqué (`SSE_ERROR`) laissaient
  la carte `submitting`, boutons inertes, sans qu'une réponse tapée la résolve.
  Une seule règle sert désormais les deux (`hitlAfterFailure`), sauf un flux bloqué
  dont le tour continue côté serveur : l'interface le rejoint, et son `done` efface
  la carte (`SSE_ERROR.runCarriesOn`).
- **Le clavier survit à la carte.** Effacée à la fin du tour qu'une décision a
  ouvert, la carte partait avec l'option pressée et le focus retombait sur la
  page ; sa région passe désormais la main au contrôle qui suit sa place
  (`useHandOnLeave`, jamais un champ de saisie).

L'identité d'une option est l'index que le serveur lui a donné, quelle que soit sa
place à l'écran (déjà vrai, désormais éprouvé), et la carte parle les six langues
de l'interface. Une carte `expired` garde sa note : le clavier n'y trouve aucun
contrôle et reste sur la page.

Preuves : `useChat.test.ts` (décisions concurrentes, reprise après échec),
`chat-reducer.hitl-card.test.ts` (`SSE_ERROR`), `HitlActionCard.test.tsx`
(identité, passage du clavier), `HitlActionCard.languages.test.tsx` (six langues),
`e2e/smoke/chat-hitl-card.spec.ts` (double activation, échec puis reprise,
320 px, anglais).


## Amendement 2026-12-10 — « Modifier » n'est offert que là où le brouillon est modifiable

**Mesuré** (10/12/2026, en revue du lot « engagements du navigateur », ADR-059 amendement (k)).
Le modificateur (`hitl/draft_modifier.py`) ne sait changer que les champs que `CONTENT_FIELDS`
déclare, et 20 types de brouillon sur 36 n'en déclarent aucun : ils montrent ce qui existe
ailleurs — le formulaire d'une page (`browser_commitment`), les hôtes qu'un script demande
(`sandbox_egress`), un enregistrement à supprimer, un appel d'outil. Leur carte offrait
pourtant « Modifier » (P1-V2 émet `['confirm','edit','cancel']` pour tout brouillon), et une
modification demandée — par le bouton ou tapée à côté de la carte — dépensait un appel de
modèle dont la réponse était écartée faute de champ attendu, puis remontrait la même carte
sans un mot. La question de repli sans modèle (« Veux-tu confirmer, modifier ou annuler ? »)
faisait la même promesse.

**Décision.** Un prédicat, `draft_modifier.is_editable` (la lecture unique de `CONTENT_FIELDS`),
et trois lecteurs :

- `draft_available_actions` n'émet `edit` que pour un brouillon modifiable ; les cartes
  restaurées suivent (`with_available_actions`) ;
- `hitl_dispatch_node._answerable` répond à toute décision `edit` sur un brouillon non
  modifiable par un `clarify` qui le dit (`HitlMessages.get_draft_not_editable`, six langues) :
  aucun appel de modèle, la carte revient telle quelle, sous la borne d'itérations de la
  boucle. L'aide réécrit la décision avant la chaîne des branches : le point chaud
  `_handle_draft_critique` ne grossit pas ;
- la question de repli d'un tel brouillon est celle d'une confirmation (« Dois-je
  continuer ? »), sans promesse de modification.

Un type qui gagne un champ dans `CONTENT_FIELDS` redevient modifiable partout d'un coup.

**Conséquence visible.** Les types qui déclarent un champ gardent « Modifier » ; les autres ne
l'offrent plus. Rendre l'un d'eux réellement modifiable (un SMS, une routine, un message à un
pair) reste une décision de son domaine : une entrée dans `CONTENT_FIELDS`, et ce que son
exécuteur accepte.

**Preuves.** `test_draft_editability.py` (le prédicat est la déclaration du modificateur ; la
carte offre `edit` exactement là où le brouillon est modifiable, pour chaque type ; la question
de repli ne promet une modification que là où elle existe ; le message en six langues),
`test_hitl_dispatch_replay.py` (vrai nœud dans un mini-graphe : aucun appel au modificateur, la
carte revient intacte avec la phrase, la confirmation exécute ce qui était montré, la borne
d'itérations ferme la boucle). Mutants sur une copie du code : 10 sur 10.

## Amendement 2026-12-10 (b) — « Modifier » branché là où il a un sens

**Décision du propriétaire** (10/12/2026) : « Retirer "modifier" là où ça n'a pas de sens ;
implémenter "modifier" là où ça a un sens. » L'amendement précédent avait retiré le bouton
des vingt types qui ne déclaraient aucun champ ; huit d'entre eux montrent pourtant un
contenu qu'une personne veut corriger avant de confirmer.

**Ce qui se modifie désormais, et ce qui reste fixe.**

| Carte | Ce qu'une instruction change | Ce qui reste fixe |
|---|---|---|
| `sms` | le texte | les destinataires (lignes résolues) |
| `phone_call` | l'objectif de l'appel | le numéro et le correspondant |
| `scheduled_action` | le titre, l'instruction, l'horaire | le fuseau |
| `vacation_responder` (activation) | l'objet (Gmail), le texte, les dates | activer ou désactiver, la boîte |
| `email_filter` | les critères, archiver, marquer lu | le libellé |
| `document_append`, `document_replace` | le texte | le fichier, sa version |
| `spreadsheet_write` | les lignes | le fichier, la feuille, le mode, la plage |

Restent sans bouton : les six suppressions sans contenu modifiable, les deux cartes du
navigateur, les hôtes d'un script, l'appel d'outil MCP, les commandes d'exploitation — et le
message à un pair, dont l'outil envoie directement : plus aucune carte de ce type n'est
produite, l'historique se confirme ou s'annule.

**Règles.**

1. **Un contrat par type** (`services/hitl/draft_edit_rules.EDIT_CONTRACTS`), qui EST la
   déclaration (`CONTENT_FIELDS` le lit) : les champs, ce que le modèle est dit (une ligne de
   `prompts/v1/hitl_draft_edit_contexts.txt`), ce qu'il voit, et ce que sa réponse devient.
2. **Ce qu'un modèle a réécrit repasse par la validation de la création, sans réseau** : la
   borne d'un SMS et son filtre des secrets, la borne de l'objectif d'un appel, l'unique
   traduction d'un horaire dicté et les limites d'une routine, les dates d'une réponse
   automatique et ce que la boîte active sait tenir, ce qu'un filtre doit garder pour exister,
   la borne d'un texte, la forme et le plafond des lignes. Les morceaux purs que l'outil et la
   règle partagent vivent hors du paquet des outils (`agents/emails/mailbox_filters.py`,
   `mailbox_vacation.py`, `agents/drive/write_checks.py`) : ni copie, ni cycle.
3. **La borne dite au modèle est la borne appliquée, lue à la même constante** (ADR-184).
4. **L'horaire d'une routine se lit et se redit dans le vocabulaire de la dictée** (ADR-268) :
   `core/recurrence/dictation.parameters_from_recurrence`, inverse de l'unique traduction,
   montre l'horaire courant ; le jour de départ est toujours dit, pour qu'une modification ne
   déplace pas la phase d'« une semaine sur deux ».
5. **Une modification refusée est dite, la carte reste** (`DraftEditRefused` →
   `HitlMessages.get_draft_edit_refused`, six langues) : trop long avec la borne, texte qui
   ressemble à un secret, résultat que l'outil refuse. Avant, toute erreur annulait la carte.
6. **Une modification qui ne change rien est dite**, avec ce que la carte permet de changer
   (`get_draft_edit_changed_nothing`). Avant, la même carte revenait sans un mot.
7. **Une réponse de modèle coupée à son budget n'est jamais une réponse** (ADR-275), pour tous
   les types : elle était analysée telle quelle, ou prise entière comme corps d'un e-mail. Le
   secours « la réponse est le corps » reste celui des e-mails ; une réponse JSON qui n'est pas
   un objet ne fait plus tomber la modification.
8. **Une carte qui ne montre rien de modifiable n'offre pas « Modifier »**, même d'un type
   modifiable : une réponse automatique que l'on désactive (`is_editable(type, contenu)`).
9. **Un champ dérivé suit le champ modifié, et rien de périmé ne reste dans le brouillon** : la
   phrase d'horaire d'une routine et le résumé d'un filtre sont recalculés ; le créneau
   enregistré avec un appel (`date_window`, que seul lit le modèle de la question) est
   abandonné quand l'objectif est redit, sinon la question pouvait redire l'ancien jour à
   côté du nouveau. Relecture du 10/12 : les huit contenus comparés champ par champ à ce que
   leur outil écrit, c'était le seul champ qui restait.

**Complexité.** La branche « edit » sort de `_handle_draft_critique` (34 → 26) vers
`nodes/draft_edit.py` ; `_parse_modification_response` passe sous le seuil (18 → moins de 12).

**Des lignes que leur plage ne tient pas** (correction du 10/12 au soir, défaut de ce lot).
La règle « un rectangle tient ses valeurs ou les refuse ; une cellule nomme où elles
commencent » ne vivait que dans le client OneDrive (`onedrive_office._written_address`). Deux
conséquences : une carte de tableur MODIFIÉE pouvait montrer des lignes que l'écriture
refuserait ensuite (l'outil l'aurait refusée avant la carte) ; et sur Google, la même écriture
n'était refusée qu'après la confirmation, par l'API. La plage A1 a désormais UN lecteur pur
(`domains/connectors/sheet_ranges.py`) : le client OneDrive s'en sert pour son adresse Graph,
et la porte commune de l'outil et de la règle (`agents/drive/write_checks.checked_write`)
refuse avant toute lecture, pour les deux fournisseurs, des lignes qu'un rectangle ne tient
pas (`range_too_small`). Une modification qui les apporterait est refusée et dite, la carte
reste (`EditRefusal.RANGE_TOO_SMALL`, six langues). Ce que le lecteur ne sait pas lire (une
colonne, une plage nommée, un rectangle nommé depuis un autre coin que sa première cellule)
reste jugé par le fournisseur. La règle est publiée à ceux qui
produisent les valeurs (ADR-184) : la description de `a1_range` au planificateur, la ligne de
contexte au modèle qui réécrit la carte.

**Preuves** (10/12/2026). Tests écrits d'abord : règles par type
(`test_draft_edit_rules.py` : chaque refus, chaque borne lue à sa constante, la ligne dite au
modèle), modificateur (`test_draft_modifier_held_drafts.py` : la déclaration, ce que le
modèle voit, une réponse coupée, une réponse qui n'est pas un objet, un champ laissé à null),
nœud réel dans un mini-graphe (`test_draft_edit.py` : refus dit et carte gardée, la
confirmation exécute ce qui était montré, rien changé dit, panne qui annule encore), dictée
(`test_dictation_roundtrip.py` : aller-retour sur les dix-huit familles du corpus). Mutants
sur une copie du code : 36 sur 36. Vrai modèle du créneau de l'instance sur des brouillons
inventés des huit types (13 appels, 0,0024 EUR) : nouvelle heure d'un SMS, borne d'un SMS
respectée quand on lui demande trois fois plus, horaire d'une routine redit sans perdre son
jour de départ (« le lundi et le jeudi à 8 h », « une semaine sur deux », « le premier lundi
du mois »), date de fin retirée par une chaîne vide, critère ajouté à un filtre, ligne
ajoutée à un tableur. Les mêmes treize cas rejoués sur trois autres familles de modèles que
l'instance de dev a configurées (39 appels, 0,0424 EUR) : même verdict sur chacun des treize,
les quatre horaires redits donnent la même récurrence d'une famille à l'autre. Vrai tour sur
la pile de dev (compte de preuve) : carte de routine en
7,6 s, « plutôt à 8 h, et seulement le lundi et le jeudi » tapé à côté → même brouillon, carte
redite en 5,8 s ; une demande hors de ce que la carte change → « Je n'ai rien changé à cette
carte : ici, je peux modifier le titre, la planification ou l'instruction… » ; annulation,
rien de persisté.

## Amendement 2026-12-25 — une correction qui nomme un autre agenda est suivie, ou dite

**Vécu** (25/12/2026, question posée par e-mail, [ADR-427](ADR-427-LIA-Has-A-Mailbox-Of-Its-Own-A-Private-Line-With-One-Person.md) ;
la boucle est la même dans le chat). La carte d'un nouvel événement visait l'agenda par défaut des
réglages, partagé avec d'autres personnes. « Plutôt samedi, à la même heure, et dans mon agenda
principal au lieu de celui-là » a changé le jour et laissé l'événement où il était, sans un mot :
`calendar_id` fait partie de ce que le modificateur préserve, et rien ne disait qu'une demande
venait d'être écartée. La carte ne nommait pas non plus l'agenda : confirmer aurait montré
l'événement à des personnes qu'on venait justement d'écarter.

**Décision.**

1. **La carte dit où l'événement ira** : une ligne « Agenda », sur toutes les surfaces (une seule
   description, [ADR-289](ADR-289-Draft-Surfaces-Drawn-From-One-Description.md)).
2. **Le modèle ne fait que NOMMER un agenda** (`CALENDAR_ASKED_FIELD`, un champ de sa réponse qui
   n'en est pas un du brouillon) ; les adresses sont celles du serveur. Une seule fonction tranche,
   `agents/draft_destination.settle_calendar` : un agenda trouvé, et l'adresse, le nom affiché et la
   preuve de source changent ensemble (`draft_source.redirected_destination` : le même compte, un
   autre de ses agendas) ; aucun ou plusieurs, et l'événement reste où il était, une phrase
   au-dessus de la carte nommant ceux où il peut aller. Le reste de la correction s'applique.
3. **Les agendas se lisent une fois, à la préparation de la carte**
   (`calendar/draft_target.new_event_destination`). Coût (ADR-414) : une lecture de la liste des
   agendas par événement créé, quel que soit leur nombre (chez Apple aussi, les noms arrivent avec
   la liste). Avant : aucune si l'adresse était donnée, une le plus souvent, deux quand le nom des
   réglages n'était pas trouvé. Une correction n'appelle aucun fournisseur.
4. **Ils voyagent À CÔTÉ du brouillon** (`PendingDraftInfo.destinations`), jamais dans son
   contenu : le contenu est ce que couvre l'empreinte d'un accord (`effects/digest`), et la liste
   des agendas d'un compte ne part vers aucune surface (`published_entries`).
5. **Un agenda où personne ne peut écrire est refusé avant la carte**, au modèle, en anglais
   technique : inconnu, ambigu ou en lecture seule. Il était confirmé, puis refusé par le
   fournisseur.
6. **Un événement qui existe reste dans son agenda**, et la personne l'apprend
   (`HitlMessages.get_draft_calendar_stays`) : le changer d'agenda est un autre acte.
7. **Un lot approuvé d'avance ne se coupe pas en deux** : une modification n'y atteint que le
   premier brouillon et la liste montrée ne nomme aucun agenda ; le modèle ne reçoit donc aucun
   choix, et la demande est dite sans effet.
8. **Ce qui n'a pas été fait se dit une fois**, au-dessus de la carte qui revient (`edit_notice`),
   et la réponse suivante l'efface.

**Limites écrites.** Une autre LISTE de tâches demandée au brouillon d'une tâche est encore
ignorée sans un mot. Un agenda dont le nom compte plusieurs homonymes se désigne par son adresse.

**Preuves.** Tests écrits d'abord : la règle (`test_draft_destination.py`), l'agenda d'un nouvel
événement (`calendar/test_new_event_destination.py`), la carte (`drafts/test_event_draft_calendar.py`)
et le trajet entier, outil réel, nœud réel, point de reprise réel, jusqu'à l'appel du fournisseur
(`tools/test_event_calendar_correction.py`). Mutants en mémoire : 42 sur 42. Vrai tour sur la pile
de dev, par e-mail : « Plutôt à 11 h, et dans mon agenda principal au lieu de celui-là » → la carte
revient à 11 h, dans l'agenda principal ; « Non » → rien de créé.
