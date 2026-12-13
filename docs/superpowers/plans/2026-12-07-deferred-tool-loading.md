# Chargement différé des outils et plafond d'outils déclarés par modèle (2026-12-07)

Plan daté (exempté de la règle « anglais seulement »). Analyse, décisions, mesures, lots et journal
d'exécution du chantier demandé le 2026-12-07 :

> « déclarer pour chaque modèle s'il accepte le chargement différé, avec des groupes qui correspondent
> aux domaines de LIA. Les modèles qui ne l'acceptent pas retomberaient sur un nombre maximal d'outils
> déclaré. […] qualifier via les sites officiels tous les modèles aujourd'hui déclarés en base […]
> (gérer ce nouvel attribut dans les imports et exports Excel) ; faire les implémentations spécifiques
> pour chaque modèle ; si un modèle est en erreur sur chargement de tous les outils et n'a pas de
> chargement différé ou équivalent alors bloquer la possibilité de définir "échanges fréquents". »

## 1. Synthèse d'alignement

**Intention réelle.** Le mode « échanges fréquents » (ADR-308/311) lie TOUT le catalogue ReAct
(369 outils, 78 k à 125 k jetons selon le tokeniseur) pour que les tours suivants relisent le préfixe
en cache. Plusieurs modèles refusent ce volume : le tour échoue (ou, pire, revient vide sans erreur).
Le besoin : que le mode fréquent marche partout où c'est possible, et soit retiré là où ce ne l'est pas.

**Faits mesurés (pas supposés)** — détail en §4 :

1. Le refus n'est PAS un nombre d'outils mais un VOLUME (369 outils minuscules passent sur gpt-6-luna,
   369 réels non), sauf la famille gpt-4o (Chat Completions : 128 outils au plus, documenté).
2. Trois formes de refus chez OpenAI : HTTP 500, HTTP 400, et `status=incomplete`
   (`max_output_tokens`) SANS AUCUN JETON — LangChain ne lève rien : la boucle recevrait un message
   vide et le lirait comme une réponse coupée (ADR-275). Les trois disparaissent à 128 outils.
3. Le chargement différé existe chez OpenAI (`tool_search` + espaces de noms, `gpt-5.4` et
   suivants, API Responses) et chez Anthropic (outil de recherche BM25/regex + `defer_loading`,
   modèles Claude 4.5 et suivants). Chez Gemini il n'existe que sur l'« Interactions API » (aperçu,
   v1beta) — pas sur `generateContent`, le transport de LIA. DeepSeek, Qwen, Ollama : aucun.
4. Différé = même qualité que tout lier (12/12 sur le banc quand l'appel aboutit), 8 à 20 fois moins
   de jetons (gpt-5.6-luna 21 k au lieu de 176 k par tour ; claude-haiku-5-5 21 k au lieu de 412 k).
5. Défaut latent découvert : Gemini refuse 4 outils (rappels et routines LIA) dont le schéma porte un
   couple `nth_weekday` publié en `prefixItems` → tout tour ReAct Gemini qui sélectionne l'un d'eux
   échoue en 400 aujourd'hui, et le mode fréquent Gemini échoue à CHAQUE tour. Corrigé ici (lot 1).

**Périmètre retenu.**

- Deux capacités DÉCLARÉES par modèle dans `llm_models` : `supports_deferred_tools` (le fournisseur
  diffère le chargement des outils pour ce modèle sur l'API que LIA appelle) et `max_tools` (le plus
  d'outils que LIA peut lier d'emblée ; vide = aucun plafond connu). Éditables dans l'admin, dans le
  classeur Excel (import/export), portées par une migration de qualification et le seed.
- Une implémentation par MÉCANISME fournisseur (jamais par nom de modèle) : OpenAI (espaces de noms
  par domaine LIA + `tool_search` hébergé) et Anthropic (recherche BM25 + `defer_loading`, groupes
  annoncés dans le prompt et en tête des descriptions). Un fournisseur sans mécanisme ne peut pas
  porter le drapeau (chemin d'écriture refusé, interface désactivée).
- Groupes = domaines de LIA (`DOMAIN_REGISTRY`, leur description) ; un domaine qui déclare plusieurs
  unités de liaison (réglages : 203 outils, 44 unités) est découpé par unité (la recherche hébergée
  d'OpenAI charge un espace ENTIER ; la doc recommande moins de 10 fonctions par espace).
- Le mode fréquent n'est offert que si le modèle du poste `react_agent` diffère le chargement, ou
  n'a pas de plafond, ou un plafond au moins égal au catalogue de l'instance. Sinon : le rythme
  effectif est « ponctuel », le choix stocké est conservé (une bascule retire la capacité, jamais
  l'enregistrement — principe 7), l'API refuse d'écrire « fréquent », l'interface le désactive et
  dit pourquoi.
- Le plafond du modèle borne aussi la sélection par pertinence (mode ponctuel et chemin dégradé
  « sans classement » qui lie tout jusqu'à la borne d'instance) : min(borne d'instance, plafond).

**Hors périmètre (justifié).**

- Transport Gemini « Interactions API » (aperçu, autre API, autre forme d'historique) : non. Gemini
  mesuré accepte le catalogue entier une fois le schéma corrigé → mode fréquent possible sans différé.
- Boucles annexes (`mcp_react_agent`, `mcp_app_react_agent`, sous-agents) : elles lient l'ensemble d'UN
  serveur ou d'un agent (quelques dizaines d'outils), jamais le catalogue ; pas de mode fréquent.
  Limite connue : un serveur MCP plus large que le plafond d'un modèle échouerait comme aujourd'hui.
- Modèles actifs en base mais retirés chez leur fournisseur (404) : signalés, non désactivés
  (décision du propriétaire, procédure ADR-244).

## 2. Arbitrages majeurs

| # | Arbitrage | Pourquoi |
|---|---|---|
| A1 | Capacités en colonnes de `llm_models`, jamais importées des registres | Aucun registre vendorisé ne les porte ; la base fait foi (ADR-244), l'admin et le classeur les éditent |
| A2 | Un mécanisme par FOURNISSEUR, registre déclaré, complet au démarrage | Raisonner par mécanismes ; un drapeau sans mécanisme serait inerte en silence |
| A3 | Différé ⇒ toujours utilisé en mode fréquent pour ce modèle | Même qualité, 8-20× moins de jetons, préfixe stable (les deux docs : outils chargés ajoutés en FIN de contexte) |
| A4 | Le refus « tout le catalogue » se déclare par `max_tools` mesuré (128) | Seul seuil commun vérifié ; aucun plafond documenté côté API Responses |
| A5 | Disponibilité du mode fréquent : UNE porte (`effective_exchange_rhythm`) | Le profil, le tour et l'interface lisent déjà cette porte (gardée) |
| A6 | Espaces OpenAI préfixés `lia_` | `browser` est un nom réservé (400 mesuré) ; un préfixe évite toute collision future |
| A7 | Anthropic : variante BM25 + groupes annoncés | 12/12 contre 9/12 (BM25 seul) et 10/12 (regex) |
| A8 | Correction Gemini au point d'entrée Gemini (`prefixItems` → `items`) | Les schémas canoniques et le registre sémantique (ADR-335) restent intacts ; toute future paire est couverte |

Avertissement (choix de conception touché) : ADR-308 définissait le mode fréquent comme « chaque
outil LIÉ, dans l'ordre d'enregistrement ». Pour un modèle à chargement différé, chaque outil est
DÉCLARÉ (différé) et seuls ceux que le modèle cherche entrent dans le contexte. Ce qui change : le
coût et la charge de contexte (8-20× moins) ; ce qui est perdu : rien de mesuré (12/12 des deux côtés).

## 3. Cartographie des impacts et risques

| Zone | Impact | Risque | Mitigation |
|---|---|---|---|
| Base `llm_models` | 2 colonnes, CHECK `max_tools > 0` | Migration mal rejouée | `task db:migrate:replay-check`, garde migration ↔ seed |
| Seed `llm_pricing_seed.sql` | Bloc UPDATE des lignes insérées par l'exécution | Deux copies divergent | Garde de parité migration ↔ seed |
| Cache de capacités / `ModelProfile` | 2 champs | Lecture d'un profil absent | Valeurs par défaut permissives (comme aujourd'hui) |
| Admin modèles (API + écran) | 2 champs éditables, provenance `verified` | Drapeau posé sur un fournisseur sans mécanisme | Refus au chemin d'écriture + case désactivée |
| Classeur Excel | Version 6, 2 colonnes | Ancien fichier relu à tort | `SCHEMA_VERSION` refusé avant la colonne manquante |
| Rythme d'échange | Porte enrichie de la capacité du poste | Profil qui offre ce que l'API refuse | Même prédicat pour le profil, l'écriture et le tour |
| Sélecteur ReAct | Différé : pas de borne/fenêtre ; sinon plafond du modèle | Repli silencieux | Repli compté `reason=model`, journalisé |
| Liaison ReAct | Forme différée par fournisseur | Historique mal rejoué entre itérations/tours | Boucle complète mesurée sur 2 tours (OpenAI, Anthropic) |
| Prompt ReAct (Anthropic) | Section `ToolGroups` | Octets instables → cache cassé | Liste triée, stable par compte |
| Gemini | Schémas portables | Arguments rendus en liste au lieu de couple | Le validateur `RecurrenceSpec` accepte la liste (test) |
| Observabilité | Raison `model` du repli ; compteur de forme de liaison | Métrique invisible | Panneau tableau de bord (garde de couverture) |
| FAQ / docs | Rythme indisponible expliqué | Fonction invisible | FAQ 6 langues, ADR, cartes /maps 6 langues |

Risque observé hors chantier : en DEV, environ 1 appel sur 40 à corps de requête ~470 Ko se termine
par « Server disconnected without sending a response » (OpenAI et Anthropic, eager ou différé). En
PRODUCTION, une seule perte de connexion en 14 jours, et pas sur ReAct (Loki, lecture seule). Non
traité ici ; consigné.

## 4. Qualification mesurée (2026-12-07, dev, appels réels, sonde hors dépôt)

Question unique, catalogue ReAct entier (369 outils) lié comme le fait le nœud ReAct (LangChain,
flux). Échec ⇒ re-test avec 1 outil, puis avec 128 outils.

**Accepte les 369 outils** (plafond : aucun) : gpt-5, gpt-5.1, gpt-5.2, gpt-5.4, gpt-5.5,
gpt-5.6-luna, gpt-5.6-terra ; deepseek-flash, deepseek-v4-flash, deepseek-v4-pro ; qwen3.6-flash,
qwen3.6-plus, qwen3.7-flash, qwen3.7-plus, qwen3.7-max, qwen3.8-flash, qwen3.8-max, qwen4-35b-a3b,
qwen4-max ; gemini-2.5-flash, gemini-2.5-pro, gemini-3-flash-preview, gemini-3.1-pro-preview,
gemini-3.6-flash, gemini-3.8-flash, gemini-4-carbon, gemini-4-hydrogen, gemini-4-neon (Gemini : après
la correction du lot 1) ; claude-haiku-5-5 (eager, 183 k jetons).

**Refuse les 369, accepte 128** (plafond : 128) :

| Modèle | Refus à 369 |
|---|---|
| gpt-6-luna, gpt-6.1-sol, gpt-6.2-sol, gpt-5.6-sol, gpt-5.3-codex, o3, gpt-5-nano | HTTP 500 |
| gpt-5-mini | HTTP 500 puis perte de connexion |
| gpt-4.1-mini | perte de connexion (2/2) |
| gpt-6-sol, gpt-5.4-mini, gpt-6.1-terra, gpt-4.1, gpt-6-astra, gpt-6.2-astra | `incomplete` sans jeton |
| gpt-4o, gpt-4o-mini | HTTP 400 « maximum length 128 » (limite documentée Chat Completions) |

**Plus servis par leur fournisseur** (404 ou API refusée) — signalés : claude-3-5-haiku-20241022,
claude-3-5-sonnet-20241022, o1-mini, gpt-4o-search-preview, gpt-4o-mini-search-preview,
computer-use-preview, gpt-5-search-api (refusé par l'API Responses), qwen3-max, gemini-2.5-flash-lite,
gemini-4-argon.

**Chargement différé** (docs officielles lues le 2026-12-07) :

- OpenAI : « In the Responses API, only gpt-5.4 and later models support tool_search » →
  gpt-5.4, gpt-5.4-mini, gpt-5.5, gpt-5.6-luna/-sol/-terra, gpt-6-luna/-sol/-astra,
  gpt-6.1-sol/-terra, gpt-6.2-sol/-astra.
- Anthropic (tableau de compatibilité) : claude-fable-5/-5-1/-5-2, claude-opus-5-5/-5, claude-sonnet-5-5/-5,
  claude-haiku-5-5, claude-opus-4-8/-4-7/-4-6/-4-5, claude-sonnet-4-6/-4-5, claude-haiku-4-5.
  Pas les Claude 3.5.
- Gemini : aperçu Interactions API seulement (gemini-4-*, gemini-3.6/3.8-flash) → non utilisable
  sur `generateContent` → faux. DeepSeek, Qwen, Ollama, Perplexity : faux.

**Banc de recherche différée** (12 demandes en français, outil attendu appelé dans le tour) :

| Modèle : variante | Réussite | Jetons d'entrée moyens par tour |
|---|---|---|
| gpt-6-luna : espaces par domaine/unité | 11/12 (1 perte de connexion) | 17,7 k |
| gpt-5.6-luna : espaces | 12/12 | 21,2 k |
| gpt-5.6-luna : tout lié | 12/12 | 176,5 k |
| gpt-6.2-sol : espaces | 12/12 | 17,6 k |
| claude-haiku-5-5 : BM25 seul | 9/12 | 13,8 k |
| claude-haiku-5-5 : BM25 + groupes | 12/12 | 20,6 k |
| claude-haiku-5-5 : regex + groupes | 10/12 (1 perte de connexion) | 29,2 k |
| claude-haiku-5-5 : tout lié | 11/12 (1 perte de connexion) | 412,2 k |
| claude-sonnet-5-5 : BM25 + groupes | 11/12 (1 perte de connexion) | 15,4 k |

Coût cumulé de l'analyse : voir journal (§7).

## 5. Plan de test directeur

- Unitaires : capacité du poste (matrice différé × plafond × catalogue × modèle inconnu) ; porte du
  rythme (profil, tour, écriture refusée) ; sélecteur (différé sans borne ni fenêtre ; plafond du
  modèle ; repli `model` compté) ; constructeur de groupes (domaines, unités, MCP, agent sans domaine,
  noms sûrs, ordre stable) ; liaison OpenAI (espaces préfixés, `tool_search`, descriptions bornées) et
  Anthropic (outil de recherche non différé en tête, tous les autres différés, libellés) ; section
  `ToolGroups` ; normalisation Gemini (`prefixItems`) + conversion réelle `langchain-google-genai` des
  4 outils ; colonnes Excel (exhaustivité, aller-retour, version) ; service admin (refus du drapeau
  sans mécanisme, provenance) ; cache de capacités ; parité migration ↔ seed.
- Intégration : rejeu des migrations sur PostgreSQL réel.
- Front : réglage d'usage (fréquent désactivé + explication, accessibilité), formulaire modèle admin,
  parité i18n.
- Bout en bout réel (compte de preuve) : tours fréquents réels via `/chat/stream` sur un modèle
  OpenAI différé, un modèle Anthropic différé, un modèle sans différé et sans plafond (catalogue
  entier), un modèle plafonné (fréquent refusé, tour ponctuel) ; relecture du cache au 2e tour.

## 6. Lots

1. Gemini : schémas d'outils portables (`prefixItems`). Défaut indépendant, corrigé en premier.
2. Données : colonnes, migration (schéma + qualification), ORM, `ModelProfile`, cache, seed, gardes.
3. Admin : API (schémas, service, routeur, dépôt), refus du drapeau sans mécanisme, écran du modèle.
4. Classeur Excel : version 6, deux colonnes, libellés.
5. Capacité et porte du rythme : `core/tool_capacity`, catalogue publié au démarrage, profil,
   écriture refusée, réglage d'usage (front).
6. Liaison différée : mécanismes (infra), groupes (agents), sélecteur, nœud d'appel, section
   `ToolGroups`, métriques et panneau.
7. Preuve rejouable : script `tool_capacity_proof` + tâche, re-mesure des modèles restants.
8. Bout en bout réel, documentation (ADR, amendements, index, cartes 6 langues, CLAUDE.md, FAQ),
   portes complètes.

## 7. Journal

- 2026-12-07 : analyse et mesures (campagnes A, B0, B1).
- 2026-12-07 : lots 1 à 7 faits en TDD. Bout en bout réel (route `/chat/stream`, graphe entier,
  compte de preuve, échanges fréquents, trois cas dont un sur deux tours) : gpt-6-luna différé 3/3,
  claude-haiku-5-5 différé 3/3, deepseek-flash catalogue entier 3/3 (120K à 126K jetons relus du
  cache par appel), gpt-5-mini plafonné : fréquent retiré, tour ponctuel sans erreur (ses deux
  écarts sont des choix de lieu du modèle, les bons outils liés). Coût total des mesures payantes :
  environ 6,9 € (dont 0,12 € de bout en bout), budget accordé : 15 €.
- 2026-12-07 : lot 8. ADR-404, amendements datés d'ADR-244, ADR-308 et ADR-311 (fichiers et
  index), cartes vivantes en six langues, pointeur CLAUDE.md (+ AGENTS.md régénéré), documents
  techniques (`REACT_EXECUTION_MODE.md`, deux schémas de base), corpus d'aide, FAQ en six langues,
  compteurs publics réalignés (ADR, métriques, panneaux).
- 2026-12-07 : revue adversariale à froid de tous les lots, sept défauts trouvés et corrigés :
  1. complexité : `ReactToolSelector.select` montée à CC 19 (décomposée : `_resolve_rows`,
     `_bind`), `_build_update` de l'import passée de 20 à 22 (table `_CLEARED_WHEN_EMPTIED` +
     `_clearing_flags`, désormais sous 15), `LLMModelService.update` de 30 à 31
     (`_requested_changes`, 29) ; tests de caractérisation de l'import ajoutés d'abord ; base CC
     verrouillée de 226 à 225 ;
  2. la prévision des échanges fréquents ignorait le plafond de l'opérateur, que le tour applique :
     avec le défaut du code (100 outils) un modèle sans plafond propre restait « disponible » et
     chaque tour retombait sur la pertinence. Plafond effectif partagé (`_eager_ceiling`), test
     rouge puis vert ; textes rendus exacts dans tous les cas (« LIA ne peut pas lui donner tous
     ses outils d'un coup ») : réglages, FAQ, corpus, ADR ;
  3. affirmation fausse « un catalogue de compte ne peut être que plus petit » : les serveurs MCP
     personnels l'agrandissent. Corrigée (module, ADR) ; le tour garde son propre contrôle, compté ;
  4. accessibilité : l'explication d'indisponibilité héritait de l'opacité 60 % de la carte.
     Mesurée à l'image ensuite : opacité effective 1, titre 0,6, en clair, sombre et OLED, à 1280,
     390 et 320 px, sans débordement ;
  5. l'indication « Aucune limite » était coupée à 390 px (champ tactile à 16 px) : conteneur élargi ;
  6. un classeur déclarant le chargement différé sur un modèle sans mécanisme passait l'aperçu puis
     échouait à l'application : anomalie `deferred_tools_unsupported` au plan, règle unique
     `deferral_admissible` lue par le service et le plan (ADR-184). Au passage, l'union TypeScript
     des codes avait dérivé (`reasoning_level_unknown` absent, `creation_needs_template` produit par
     rien) : réalignée, garde de synchronisation ajouté et prouvé sur l'ancienne version ;
  7. allemand : « Werkzeuge » dans les réglages de la personne, « häufiger Austausch » (le libellé)
     dans les aides d'administration.
- Hors lot, corrigé parce qu'il bloquait les portes : formatage Black d'un test sémantique du
  06/12 ; trois tests important `selected_reference_sources` depuis l'ancien module (réexport
  implicite refusé par MyPy strict), pointés vers `reference_sites`.
- Portes, état au 2026-12-07 14 h 20 :
  - passées : suite backend complète avant la revue (70 918 réussis ; les 6 échecs étaient les
    4 gardes lisant l'index git, qui passent une fois les 17 fichiers neufs indexés, et le ratchet
    CC, corrigé) ; après la revue, tests ciblés de chaque correction (sélecteur et nœuds 1 536,
    domaine LLM et tabulaire 568, capacité, rythme et comptes 340, report sémantique 91) ; Black,
    Ruff et MyPy strict sur chaque fichier touché ; `lint:cc` (225), taille de fichier, hygiène
    (une seule tête Alembic), rejeu des migrations sur base vierge, `lint:frontend` et `tsc`
    non incrémental, parité i18n et intégrité des chaînes, audit documentaire en aperçu,
    surfaces de release, capture navigateur 15/15 ;
  - NON rejouées : la suite backend complète et `task test:frontend:coverage` après la revue,
    lancées en parallèle et arrêtées par Claude Code faute de mémoire système. À relancer une
    à une.
- 2026-12-07 14 h 30, demande du propriétaire : descriptif « Échanges fréquents » des réglages
  reformulé sans l'alourdir (« peut coûter un peu plus », outils « chargés à la demande si le
  modèle le permet »), six langues, regardé à l'image (disponible et indisponible, clair / sombre /
  OLED, 1280 / 390 / 320 px). La même affirmation reste sur la FAQ (réglages q20, chat q1), le
  corpus d'aide (`02_chat.md`, `03_settings.md`) et la carte « more » de l'accueil : alignement
  proposé, en attente d'accord ; le changelog et l'article de blog datés restent tels quels.
- 2026-12-07 14 h 30 → 15 h 30 : régression signalée par le propriétaire (« Un problème est
  survenu… » sur « Trouve un restaurant italien à mi-chemin… », la production sans le nouveau code
  répondant normalement). Cause racine prouvée dans les journaux du dev : Claude a rendu le
  `server_tool_use` d'une recherche dans une réponse qui appelait aussi un outil LIA, et son
  `tool_search_tool_result` en tête de la réponse finale ; au tour suivant, la porte de
  l'historique (`filter_conversational_messages`) écartait la première (elle porte des
  `tool_calls`) et gardait la seconde entière : 400 Anthropic à chaque appel, conversation bloquée.
  Première proposition (retirer le seul résultat orphelin) jugée insuffisante à la relecture, puis
  remplacée avec l'accord du propriétaire : la porte garde d'une réponse ce qu'elle a DIT (mots,
  raisonnement qui y mène), tout autre bloc est trafic d'exécution ; identité sinon ; une réponse
  sans mots sort de l'historique. Et `pause_turn` géré (verdict `is_turn_paused`, routeur, graphe,
  `loop_cut_reason`). TDD : 10 tests de porte, 4 tests à travers les vrais convertisseurs
  (Anthropic, OpenAI Responses, Gemini) qui échouent sur l'ancienne porte, 5 tests de pause, câblage
  du graphe. Preuve réelle (claude-haiku-5-5, moins de 2 centimes) : porte neutralisée → le 400
  exact ; porte active → réponse ; une paire complète sans outil de recherche est ACCEPTÉE
  (prédiction contraire infirmée) mais recharge l'outil (4 800 contre 3 259 jetons). Hors ligne :
  le convertisseur Gemini lève sur un bloc Claude, celui de Chat Completions le transmet brut.
  Suites ciblées : 5 452 réussis ; CC 225, cycles 22. ADR-404 amendement (b), index, CLAUDE.md
  (puce séparée, budget tenu), doc technique ReAct.
- 2026-12-07 15 h 30 → 16 h, revue honnête du correctif sur demande du propriétaire : les
  hypothèses restantes mesurées sur l'API réelle (quelques centimes). OpenAI (gpt-6-luna,
  gpt-6.2-sol, gpt-5.6-luna, identifiants réels) : toutes les formes rencontrées sont acceptées
  une fois filtrées, y compris un message gardé sans le raisonnement qui précédait la recherche
  (le risque « message sans son raisonnement requis » ne s'est pas matérialisé), à 545-564 jetons
  contre 3 161-3 478. Pause : substitut fidèle (vraie réponse coupée après `server_tool_use`,
  raisonnement actif) → le fournisseur exécute la recherche et finit ; le tour d'après, réponse en
  pause écartée et suite réduite à raisonnement + texte, est accepté. Lecteurs du fil audités :
  compaction et nœud de réponse en texte, `query_agent` hors graphe. Restent : une vraie pause
  (non provocable), le réducteur rognant dans un tour très long (classe antérieure), et les suites
  complètes back + front à rejouer une à une.
- Non traité, signalé : dix modèles actifs que leur vendeur ne sert plus (procédure de retrait
  d'ADR-244) ; en dev, environ un appel sur quarante à ~470 Ko de corps perd sa connexion (jamais
  en production sur ReAct) ; le choix du rythme n'est pas un `OptionCard` (groupe radio natif,
  antérieur à la règle du 24/11 ; migrer changerait sa sémantique).
