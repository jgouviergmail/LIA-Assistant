# Chantier ReAct — audit du 12/12/2026 et plan des lots (document de passation)

Document de passation pour la session qui reprend ce chantier (autre compte). Il se suffit à
lui-même : état, règles du propriétaire, constats prouvés et mesurés, conception de chaque
lot, procédures de mesure, sources, code de la sonde. Les fichiers complets de l'audit
(rapport, scripts, notes de recherche) existent aussi hors dépôt, sur le même poste :
`C:\Users\jgouv\LIA-sauvegardes\2026-12-12_audit-mode-react\` (voir § 0.4).

Légende des preuves : **[prouvé]** rejoué sur le vrai code ; **[mesuré prod]** /
**[mesuré dev]** agrégats en lecture seule ; **[code]** lu dans le dépôt ; **[recherche]**
sources datées et code des projets tiers lu à des commits nommés (§ 7) ; **[déduit]**
raisonnement non mesuré. Toutes les mesures datent du 12/12/2026 ; le code cité est celui de
l'arbre de travail de ce jour.

---

## 0. Lire d'abord

### 0.1 État au 12/12/2026

- Demande du propriétaire : audit du mode ReAct (prompt, domaines et outils, paramètres,
  algorithmes, conception, implémentation) contre l'état de l'art et les versions installées
  de LangGraph/LangChain. L'audit est FAIT ; ses conclusions sont ci-dessous.
- **Aucun lot n'est lancé.** Rien n'a été modifié dans le code (une sonde de test a été créée
  temporairement puis supprimée ; son code est en annexe A).
- Le propriétaire a annoncé que le chantier se fera dans une autre session : ce document est
  le point d'entrée. Avant de coder, revérifier que les constats tiennent toujours sur l'arbre
  du jour (rejouer la sonde de l'annexe A, relire les fonctions citées) : d'autres sessions
  travaillent dans le même arbre de travail.

### 0.2 Règles du propriétaire qui s'appliquent à ce chantier

Issues de `CLAUDE.md` et de ses retours répétés ; elles priment sur toute habitude.

1. **Aucune action git** (ni `add`, ni `commit`, ni `push`) : le propriétaire indexe et
   commite. On travaille dans l'arbre de travail de `main`, qui contient de nombreux chantiers
   non commités d'autres sessions : ne toucher qu'aux fichiers du lot, et lister à la fin les
   fichiers NEUFS à indexer.
2. **Le QUOI se propose, le COMMENT se décide.** Avant chaque lot qui change un comportement :
   analyse d'impact, choix de conception touchés (ADR concerné, ce qui change, ce qui est
   perdu), puis feu vert. Sur un périmètre validé, décider seul l'exécution et le dire en une
   phrase.
3. **Mesurer avant de proposer.** Lire les réglages EFFECTIFS (conteneur, `.env`), jamais une
   valeur par défaut du code comme un fait de prod. Séparer mesuré et déduit dans tout compte
   rendu. Toute règle qui classe des cas réels se joue d'abord sur une dizaine de cas réels, en
   cherchant la paire adverse (deux cas de même forme et de sens opposé).
4. **Jamais retirer au modèle du contexte, de l'historique ou des outils pour économiser.**
   Un correctif de coût doit être neutre ou positif pour ce que le modèle voit ; on corrige la
   cause.
5. **Raisonner par mécanismes, jamais par fournisseur ni par modèle.** Les modèles sont en base
   (`llm_config_overrides`), le propriétaire les change en cours de session ; relire la base
   avant toute phrase sur un modèle. Un nom de modèle n'apparaît que comme preuve datée. Une
   limite propre à un fournisseur se traite pour tous les créneaux.
6. **Juste milieu moyen** : une règle valable pour tous les mécanismes, jamais un optimum par
   modèle ; « sans regret » (gain ≥ 0 partout) d'un côté, « compromis » sous un drapeau
   d'opérateur de l'autre.
7. **Dépenses** : toute mesure payante annonce son coût et attend l'accord ; mesurer plusieurs
   familles et conclure sur la moyenne. La **production** se mesure en lecture seule forcée,
   agrégats seulement, **avec l'accord du propriétaire** ; aucun contenu sans accord.
8. **Doctrine du prompt ReAct** : toute formulation nouvelle se mesure au banc contre la
   précédente (`task react:recovery:measure -- --baseline-prompt <fichier>`). Les prompts vivent
   dans `apps/api/src/domains/agents/prompts/v1/`, exemples en anglais, aucun nombre réglable
   écrit en prose (placeholder lu des réglages), un prompt ne promet que ce que le code
   applique (ADR-284). `load_prompt` est en cache : redémarrer l'API de dev pour servir un
   prompt modifié.
9. **TDD sur le vrai chemin** (vrai nœud, vrai routage, vrai graphe LangGraph ; le banc
   `apps/api/tests/unit/domains/agents/nodes/react_execution_harness.py` le permet), puis
   propriétés/mutations pour les invariants.
10. **Fin de chaque lot** : revue adversariale à froid EXHAUSTIVE (chaque fichier du diff et
    chaque ligne : code, tests, docs), `task lint`, `task test:backend:unit:fast` (suite
    COMPLÈTE : des gardes transverses n'y tournent que là), `task test:backend:agents`
    (**jamais lancé par le hook de pré-commit**, seulement par la CI), puis `task ci:fast` ;
    preuve runtime dans Docker dev (conteneur redémarré, démarrage sain).
11. **Un nouveau réglage** : champ dans le module de configuration, défaut dans
    `core/constants.py`, clés dans `.env.example`, `.env.prod.example` (et les modèles démo
    concernés) ET dans les 4 `.env` vivants (les sauvegarder avant) ; garde
    `test_env_template_parity_guard.py`.
12. **Un nouvel accumulateur ReAct dans l'état** : clé déclarée dans `MessagesState`, remise à
    zéro par `react_turn_reset()` (`apps/api/src/domains/agents/utils/react_budget.py`), sinon
    il s'additionne sur toute la vie du fil (incident de prod du 11/09) ; garde
    `test_react_turn_reset_guard.py`.
13. **Documentation** : ADR amendé (ou nouvel ADR + `docs/architecture/ADR_INDEX.md` + entrée
    des cartes vivantes dans les 6 langues puis `task docs:maps`),
    `docs/technical/REACT_EXECUTION_MODE.md`, `CLAUDE.md` par ajout minimal (2-4 lignes + renvoi à
    l'ADR, puis `task docs:sync-agents`), FAQ dans les 6 langues si l'utilisateur voit le
    changement.
14. **Estimer à son propre rythme** (lots en heures), seulement après avoir mesuré.
15. **Sous-agents de recherche** : écrire dans le brief « lecture seule, aucune requête
    d'écriture vers un service externe ». Le 12/12 un sous-agent a envoyé par erreur un POST de
    commentaire sur une issue GitHub publique (rejeté 422, rien créé).

### 0.3 Décisions attendues du propriétaire

1. **Ordre des lots.** Recommandé : 1 → 2 → 3 → 4 → 5 → 6 → 7, les petits intercalés (§ 5).
2. **Mode automatique, en attendant le lot 1** (ou 6) : router vers le Pipeline les demandes à
   plusieurs actes, que le Pipeline sait enchaîner (file ADR-288, reprise des étapes en
   attente) ? Choix produit.
3. **Valeur du limiteur de `fetch_web_page`** (lot 1) une fois la rafale réelle mesurée.
4. **Accord pour lire le contenu de 5 à 10 tours de prod** à lacune de couverture (lot 2),
   afin de qualifier les obligations extraites par l'analyseur.
5. **Budgets des bancs payants** : ≈ 0,5 $ (lot 2), ≈ 1 $ (lot 3), ≈ 1 $ (lot 5), ≈ 0,3 $
   (lot 6), ≈ 1-2 $ (lot 7), ≈ 0,3 $ (C9) ; parcours e2e dev ≈ 0,1 $ par lot.
6. **Lot 6 touche un choix de conception** (la boucle exécuterait elle-même les brouillons
   confirmés) : ADR-288, ADR-263, ADR-070 à amender ; à présenter comme tel.
7. Information (pas une décision de code) : les 3 comptes actifs de prod ont choisi le rythme
   « occasionnel » ; sur un modèle qui diffère, le « fréquent » ne lie plus tout le catalogue
   (§ C2). Le choix reste celui de la personne (ADR-311).

### 0.4 Ressources

- Dans le dépôt : ce document ; le code cité (chemins depuis la racine) ; les ADR-070, 248,
  256, 286, 288, 293, 308, 309, 310, 311, 336, 337, 404 ; `docs/technical/REACT_EXECUTION_MODE.md`.
- Hors dépôt, même poste (`C:\Users\jgouv\LIA-sauvegardes\2026-12-12_audit-mode-react\`) :
  `AUDIT-mode-ReAct-2026-12-12.md` (le rapport, dont ce document reprend tout l'essentiel),
  `mesures\` (SQL et scripts Loki/Prometheus, dev et prod), `preuves\sonde_deux_brouillons.py`,
  `research_notes\Meilleures pratiques agents ReAct 2026\` (4 notes de veille, ~350 Ko),
  `reports\Meilleures pratiques agents ReAct 2026.md` (synthèse de l'état de l'art, 105 Ko).
- Harnais de mesure de prod en lecture seule :
  `C:\Users\jgouv\LIA-sauvegardes\2026-12-09_veille-nod-rakazo-hermes\mesures\run_remote.py`
  (modes `sql`, `api`, `host` ; coordonnées SSH lues dans `scripts/deploy/deploy.local.ps1`,
  jamais affichées).

---

## 1. Verdict de l'audit

**Solide, à préserver.** Sur l'honnêteté et la robustesse, la boucle est au niveau ou
au-dessus des implémentations de référence lues : un seul prédicat d'arrêt nommé, appels
abandonnés fermés par construction, sortie coupée jamais servie, projection des résultats par
item sous budget de jetons avec coupe annoncée, garde de répétition « refuser puis arrêter »,
budget gagné par la production (aucune référence ne le fait), mise en page du prompt déclarée
par mécanisme de cache, chargement différé des outils déclaré par modèle. Aucun nom d'outil
halluciné, aucun budget épuisé, aucune sortie tronquée en 7 jours (dev et prod).

**Trois défauts majeurs** :
1. **Un seul acte confirmable par tour ReAct ; une seconde écriture du même message est
   perdue en silence** [prouvé].
2. **Exposition des outils en prod** [mesuré prod] : ~104 outils (~50 000 jetons) liés à chaque
   appel dont 85 % de « couverture », ~350 outils inatteignables, chargement différé jamais
   utilisé (couplé au seul rythme fréquent), premier appel relu en cache à 10-24 %.
3. **Passe de reprise sans rendement en prod** [mesuré prod] : 0 résolue sur 23 ; 11 passes sur
   27 viennent d'une requête où le propre limiteur de LIA a refusé `fetch_web_page` (10/min,
   constante) ; après une lacune observée, la réponse de la boucle est écartée 17 fois sur 18.

Ensuite : parallélisme effectif limité à 9 outils ; aucun signal de budget au modèle ; sortie
par itération élevée ; 29 % des réponses de boucle écartées ; préparation séquentielle ;
correctifs de reprise publiés depuis les versions épinglées ; documentation périmée.

---

## 2. Chiffres de référence (12/12/2026)

| Indicateur | Dev | Prod |
|---|---|---|
| Tours ReAct demandés par une personne (60 j) | 1 021 (3 comptes) | 591 (4 comptes) + 586 planifiés |
| Durée d'un tour ReAct, médiane / p90 | 16,5 s / 46,5 s | **31,0 s / 93,6 s** |
| (Pipeline, pour comparaison) | 10,4 s / 21,7 s | 22,0 s / 35,9 s |
| Appels du modèle de boucle par tour (7 j), médiane / p90 / max | 4 / 8 / 34 | 4 / 12 / 19 |
| Temps modèle de la boucle par tour, médiane / p90 / max | 20 s / 42 s / 80 s | 21 s / **123 s** / 213 s |
| Temps dans les outils par tour, médiane / p90 / max | 10 s / 48 s / 170 s | 4 s / 86 s / 489 s |
| Rythme des tours (7 j) | fréquent 111, occasionnel 21 | **occasionnel 90, fréquent 2** |
| Outils liés par tour, médiane (max) | 373 (489) | **104** (449) |
| Jetons de schémas d'outils par appel, médiane / p90 | 32 K / 140 K | **50 K / 87 K** |
| Outils écartés par pertinence (rythme occasionnel), médiane | 283 (21 tours) | **351** |
| Premier appel du tour : part relue en cache | 79 % | **21 %** |
| Appels suivants : part relue en cache | 97 % | 92-93 % |
| Sortie par appel de boucle, moyenne (1er / 2e / suivants) | 227 / 333 / 560 jetons | 458 / 717 / **1 472** jetons |
| Latence par appel de boucle, médiane (1er / suivants) | 2,3 s / 3,3 s | 3,1 s / 5,1 s |
| Nœud de réponse dans un tour ReAct, médiane / p90 | 2,8 s / 8,1 s | **7,4 s / 12,5 s** |
| Itérations à outils émettant ≥ 2 appels | 33 % | **54 %** |
| Passes de reprise / tours finalisés (7 j) | 56 / 111 | 27 / 78 |
| Issue des passes (7 j) : résolue / partielle / non résolue | 2 / 6 / 17 | **0 / 2 / 21** |
| Réponse de la boucle écartée (message final vide) | 15 % | **29-31 %** |
| Répartition du coût d'un tour ReAct | boucle 54 %, réponse 12 %, initiative 10 % | boucle 39 %, sous-boucles MCP 16 %, initiative 13 %, réponse 9 % |
| Initiative après la boucle : agit / évalue (7 j) | — | 19 / 49 (39 %) |

Réglages effectifs, identiques en dev et en prod (`.env.prod`) : `REACT_ITERATIONS_BASE=50`,
`REACT_ITERATIONS_PER_EXTRA_DOMAIN=20`, `REACT_ITERATIONS_PROGRESS_EXTENSION=50`,
`REACT_AGENT_MAX_ITERATIONS=200`, `REACT_AGENT_TIMEOUT_SECONDS=300`,
`REACT_TOOL_BUDGET_SECONDS=900`, `REACT_AGENT_MAX_TOOLS=500`, `REACT_TOOL_SEMANTIC_TOP_K=40`,
`REACT_CROSS_TURN_CACHE_ENABLED=true` (défaut des comptes qui n'ont pas choisi),
`REACT_RECOVERY_PASSES_MAX=1`, `REACT_TOOL_RESULT_MAX_TOKENS=25000` ; initiative ReAct active.
Créneau ReAct de prod le 12/12 : un modèle qui diffère le chargement des outils
(`llm_models.supports_deferred_tools = true`), fenêtre de 1 M jetons.

---

## 3. À préserver (au niveau ou au-dessus de l'état de l'art)

| Mécanisme | Où | Comparaison [recherche] |
|---|---|---|
| Prédicat d'arrêt unique et nommé, raison transmise à la réponse | `apps/api/src/domains/agents/utils/react_budget.py:253-290` | Références : compteur seul (OpenAI Agents SDK `max_turns` → exception ; OpenHands → statut `ERROR` ; smolagents → dernier appel sans outils) |
| Appels abandonnés fermés par un `ToolMessage` d'erreur | `apps/api/src/domains/agents/nodes/react_nodes.py:577-615` | Même invariant que `ToolCallLimitMiddleware` de langchain 1.3.15 |
| Résultat projeté par item sous budget de jetons, coupe annoncée | `apps/api/src/domains/agents/tools/react_tool_wrapper.py`, ADR-286 | Codex : 10 000 jetons, coupe tête/queue ; deepagents : déport en fichier au-delà de 20 000 |
| Garde de répétition (4e appel identique refusé, 5e termine) | `apps/api/src/domains/agents/nodes/react_call_execution.py:163-182` | « Avertir puis arrêter » d'OpenHands SDK, Gemini CLI, Cline (seuils 3-6) |
| Budget gagné par la production (ADR-248) | `react_budget.py:225-250` | Aucune implémentation lue n'étend son plafond selon le progrès |
| Contexte du tour après la question, forme déclarée par fournisseur | `apps/api/src/domains/agents/nodes/react_turn_layout.py` | Claude Agent SDK `exclude_dynamic_sections` (même idée) |
| Chargement différé déclaré par modèle, groupes = domaines | ADR-404, `apps/api/src/infrastructure/llm/tool_deferral.py` | Recherche d'outils native des fournisseurs, noyau de 3-5 outils toujours chargés |
| Raisonnement rendu au modèle entre appels | ADR-362, correctif DeepSeek | τ-bench Retail 73,9 → 78,2 % en rendant le raisonnement |
| Vérification au point d'arrêt (ADR-310, ADR-336) | `nodes/react_recovery.py`, `nodes/react_observed_gaps.py` | Tendance 2026 ; mais rendement à corriger (C3) |
| Lectures en segments point-contrôlés avant une confirmation (ADR-337) | `apps/api/src/domains/agents/nodes/react_execution.py` | Équivalent fonctionnel des écritures conservées des tâches sœurs de LangGraph |

---

## 4. Constats C1 à C15

### C1 — Un seul acte confirmable par tour ; une seconde écriture du même message est perdue en silence — HAUTE

Un brouillon (courriel, événement…) termine la boucle : `final_message` vide, routage vers la
confirmation, puis initiative et réponse. Les autres appels du même message du modèle ne sont
jamais exécutés, ni mis en file, ni signalés. Et la boucle ne reprenant pas après une
confirmation, un acte qui dépend d'un autre (créer puis envoyer le lien) est impossible dans un
tour ReAct. Les actes dispensés (ADR-418) suivent le même chemin (réglés par
`nodes/draft_standing.py` dans le nœud de confirmation, après la boucle).

- [prouvé] Sonde de l'annexe A sur le vrai nœud, le vrai routage et un vrai graphe :
  `attempted=['a']`, `pending_draft=draft-a`, `queue=[]`, `pending_calls=['w2']`,
  `answered=['w1']`, `final_message=''`.
- [code] `apps/api/src/domains/agents/nodes/react_call_execution.py:433-481` (`_draft_update` :
  fin de boucle au premier brouillon) ; `apps/api/src/domains/agents/nodes/react_execution.py:91-102`
  (`_segment` : un appel non sûr s'exécute seul) ; `apps/api/src/domains/agents/nodes/routing.py:1070-1075`
  (le brouillon est testé AVANT les appels restants) ; `apps/api/src/domains/agents/graph.py:654-664`
  (après confirmation, seule la reprise d'un parcours ADR-059 (k) revient dans la boucle ; le
  Pipeline reprend ses étapes en attente — spec D7) ;
  `apps/api/src/domains/agents/orchestration/tool_data_projection.py:251-282` (la réponse ne
  reçoit jamais « un appel qui n'a pas tourné ») ;
  `apps/api/src/domains/agents/services/engine_resolution.py:88-89` (en mode automatique, toute
  intention d'acte va à la boucle).
- [mesuré prod] fréquence non mesurable sans lire de contenu ; 9 fins de boucle par brouillon
  sur ≈ 7 jours.
- [recherche] `HumanInTheLoopMiddleware` (langchain 1.3.15, `langchain/agents/middleware/human_in_the_loop.py`
  L399-487) : une interruption pour tous les appels concernés, approuver / modifier / refuser /
  répondre, puis la boucle CONTINUE (un refus devient un `ToolMessage` d'erreur, « Do not retry
  this tool call unless the user explicitly requests it »).
- Pistes : lot 1 (rien ne se perd), lot 6 (la boucle continue après confirmation).

### C2 — Exposition des outils en prod : 104 liés, 350 inatteignables, différé jamais utilisé — HAUTE

[mesuré prod, 7 j] 90 tours sur 92 en occasionnel ; les 3 comptes actifs ont choisi
« occasionnel ». Catalogue d'un tour : médiane 449, jusqu'à 687 outils (MCP compris). La
sélection en lie 104 : 14 des domaines détectés, **88 de couverture** (les 2 outils les mieux
classés de chaque famille non détectée, `CATALOGUE_DOMAIN_COVERAGE_TOP_N = 2`,
`apps/api/src/core/constants.py:8850`), 2 de la queue sémantique ; ~50 000 jetons de schémas
par appel ; 351 outils écartés, inatteignables tout le tour (la liste est figée à la
préparation, et le prompt dit au modèle que cette liste fait autorité).

[code] `deferred_tool_loading` (`apps/api/src/domains/agents/nodes/react_turn_layout.py:108-122`)
n'est vrai qu'en rythme fréquent : en occasionnel, le différé ne sert jamais, même avec un
modèle qui le permet. La couverture est triée par rang (`apps/api/src/domains/agents/services/react_tool_selector.py:692`),
donc l'ordre des outils change à chaque tour.

[mesuré prod] Premier appel d'un tour, même à moins de 5 minutes du précédent : 10 % relus en
cache sur la famille à points d'arrêt (et ~61 000 jetons réécrits en cache à chaque tour), 24 %
sur la famille à cache de préfixe automatique.

[recherche] RAG-MCP : 43,13 % de bonne sélection avec récupération contre 13,62 % avec tout le
catalogue ; LongFuncEval : pertes de 7 à 85 % quand le nombre d'outils croît ; seuils de
documentation des fournisseurs : 20 à 50 outils ; recherche d'outils native chez les trois
fournisseurs avec un noyau toujours chargé. ADR-404 l'a mesuré chez LIA : même succès (12/12)
avec 8 à 20 fois moins de jetons d'entrée, premier appel à 5-17 K jetons.

Dépendance : les 14 outils prioritaires viennent des domaines que l'analyseur détecte ; la
couverture est l'assurance contre une détection manquée, dont la précision n'est pas mesurée de
bout en bout (le domaine `setting` n'avait été détecté sur aucun de 117 tours le 12/10).

Pistes : lot 3 (différé aussi en occasionnel, ordre canonique), lot 7 (recherche d'outils côté
LIA pour les fournisseurs sans différé).

### C3 — Passe de reprise sans rendement ; le propre limiteur de LIA la déclenche — HAUTE

[mesuré prod, 7 j] 27 passes pour 78 tours finalisés ; issues : 0 résolue, 2 partielles, 21 non
résolues (Prometheus `react_recovery_turns_total{outcome}`). Causes passe par passe : 11 dans
une requête où le limiteur de LIA a refusé `fetch_web_page_tool` (9 des 18 passes à lacune
observée, 2 des 9 à lacune seulement déclarée) ; 7 d'une lacune de couverture sans échec d'outil
journalisé ; 2 d'un autre échec ; 7 d'une lacune déclarée sans refus du limiteur. Après une
lacune observée, la réponse de la boucle est écartée 17 fois sur 18 (déclarée seulement : 2 sur 9).
Dev, 7 j : 2 résolues, 6 partielles, 17 non résolues.

[code] Un échec de lecture démarrée suffit à créer une lacune, quel que soit son code
(`apps/api/src/domains/agents/nodes/react_observed_gaps.py:69-93`) ; la passe se déclenche sur
toute lacune déclarée ou observée (`apps/api/src/domains/agents/nodes/react_recovery.py:133-162`).
Le limiteur de `fetch_web_page_tool` est de 10 appels par minute et par personne
(`apps/api/src/domains/agents/tools/web_fetch_tools.py:463-467`,
`apps/api/src/core/constants.py:721-722`) : une CONSTANTE, contre la règle « @rate_limit
settings-driven via lambda » et le principe d'ADR-254 (notre propre frein n'est jamais la cause
d'un échec). [mesuré prod] Attribution vérifiée : l'événement `rate_limit_exceeded` du limiteur
compte exactement 17 refus de `fetch_web_page_tool` en 7 jours ; aucun site n'a répondu 429
(`web_fetch_failed` : 403 ×4, 404 ×2, 500 ×1). Attention : `fetch_web_page_tool` convertit AUSSI un
429 distant en `RATE_LIMIT_EXCEEDED` (`web_fetch_tools.py:627`, `http_status_to_error_code`) ;
seul l'événement du limiteur départage.

[recherche] Les agents jugent une source défaillante inutile 97-100 % du temps sans s'arrêter ;
une règle de harnais « conclure après 5 résultats inutiles » aide tous les modèles testés ; une
terminaison adossée aux preuves fait tomber les arrêts prématurés non étayés de 40/66 à 0/66.

Pistes : lot 1 (limiteur en réglage), lot 2 (lacune observée seulement si utile, constats
transmis).

### C4 — Parallélisme effectif réservé à 9 outils — MOYENNE

[code] Seule la suite de tête de lectures `concurrency_safe` s'exécute en parallèle (au plus 4,
`react_execution.py:43,80-102`) ; tout autre appel s'exécute seul, dans son propre passage de
nœud et son point de contrôle. Neuf manifestes déclarés sûrs (`get_events_tool`,
`get_files_tool`, `get_emails_tool`, analyse de boîte, `list_mailbox_drafts_tool`,
`get_contacts_tool`, `get_route_tool`, `get_current_weather_tool`, `get_weather_forecast_tool`)
sur un catalogue natif d'environ 369 outils. [mesuré prod] 54 % des itérations à outils émettent
au moins 2 appels. [recherche] `create_agent` lance un `Send` par appel (une tâche par appel dans
le même super-pas, écritures des tâches sœurs conservées) ; parallélisme : jusqu'à 3,7× de
latence (LLMCompiler). Piste : lot 4.

### C5 — Aucun signal de budget restant ; budgets très larges — MOYENNE

[code] Aucun texte « budget restant » dans les nœuds ni les prompts. [mesuré prod] Temps modèle
p90 123 s, max 213 s ; outils max 489 s ; itérations p90 12. Plafond d'itérations et budgets de
temps jamais atteints en 7 jours (dev et prod) : rien ne borne un tour avant 300 s de modèle. La
garde de répétition ne voit que des appels IDENTIQUES. [recherche] Codex insère des rappels de
budget restant, Goose `<turn-budget>N/M used</turn-budget>` passé la moitié, Anthropic « task
budgets » ; BATS (COLM 2026) : plus de budget n'aide pas sans conscience du budget ; une règle
imposée par le harnais a un effet plus net qu'une consigne de prompt. Piste : lot 5.

### C6 — Sortie par itération : carnet `<thought>` en plus du raisonnement natif — MOYENNE, À MESURER

[code] Le prompt impose un carnet `<thought>` GOAL/EVIDENCE/GAPS/NEXT_OP à chaque itération
(`apps/api/src/domains/agents/prompts/v1/react_agent_prompt.txt:73-77`). [mesuré prod] Sortie
moyenne 458, 717 puis 1 472 jetons par appel ; latence médiane 3,1 à 5,1 s, p90 jusqu'à 14 s.
[déduit] Sur un créneau qui raisonne nativement, le carnet double une partie du raisonnement ;
part non mesurée. [recherche] L'outil « think » a été remplacé par le raisonnement étendu
(15/12/2025) ; le carnet garde la valeur d'une récitation de l'objectif. Piste : lot 5 (A/B).

### C7 — 29 % des réponses de boucle écartées ; la synthèse repart des lectures brutes — MOYENNE, À ÉVALUER

[mesuré prod] 22 messages finals vides sur 76 (Prometheus), 24 sur 78 (Loki). [code] Sur une
lacune de couverture, `proven_final_content` vide la réponse (`react_observed_gaps.py:61-66`,
appelé `react_nodes.py:686`) ; la réponse reçoit alors les lectures (`react_turn_tool_data`) mais
plus les constats de la boucle (déductions, recoupements, hypothèses). [déduit] Cause probable
des 17 sur 18 ; autre cause possible à vérifier : un message final réduit à son `<thought>`.
[recherche] Un superviseur qui réécrit la réponse d'un sous-agent était la principale source
d'erreurs ; la transmettre mot pour mot (avec deux autres correctifs) : près de +50 %. Piste :
lot 2.

### C8 — Préparation séquentielle — FAIBLE À MOYENNE

[mesuré prod] `react_setup` : médiane 0,93 s, p90 1,99 s. [code] Onze constructeurs attendus l'un
après l'autre (`apps/api/src/domains/agents/nodes/react_context.py:577-625`) ; ceux relus ouvrent
leur propre session (`get_db_context()`). Piste : `asyncio.gather` après vérification de chaque
constructeur (modèle : `apps/api/src/domains/briefing/fetchers.py`).

### C9 — Hygiène du prompt — FAIBLE

- Exemple (`react_agent_prompt.txt:110-135`) aux outils inexistants (`calendar_get_events`,
  `contacts_search`, `places_search`, `directions_get_route`) ; les vrais : `get_events_tool`,
  `get_contacts_tool`, `get_places_tool`, `get_route_tool`.
- `<ContentQualification>` et `<MailReplyState>` (`:12-44`) toujours présents, alors que
  `<ApplicationSettings>` et `<Computation>` sont conditionnels (ADR-284) ; arbitrage avec le cache.
- Exemple français dans une directive anglaise (`react_truncation_directive.txt:7`).
- « Do NOT skip step 4 … mandatory » et « READ-AGGRESSIVE BIAS » : à confronter au banc.

### C10 — Pas de garde de contexte dans un tour — FAIBLE (robustesse)

Chaque résultat est borné (min(25 000 jetons, 25 % de la fenêtre)), mais rien ne masque les vieux
résultats d'un long tour ; sans risque avec 1 M de fenêtre, réel sur une petite fenêtre (local).
[recherche] Le masquage des vieilles observations égale le résumé par LLM pour environ la moitié
du coût ; le faire PAR LOTS, jamais à chaque itération (chaque retouche réécrit le préfixe en
cache).

### C11 — Verrou exclusif sur `users` à chaque appel de boucle — FAIBLE

`SELECT … FOR UPDATE` sur la ligne de la personne par le bloc d'efficacité
(`apps/api/src/domains/agents/services/efficacy_runtime.py:157-177`,
`apps/api/src/domains/psyche/repository.py:113-116`), délai 0,75 s ; zéro indisponibilité en 7 j.

### C12 — Documentation périmée — FAIBLE

`docs/technical/REACT_EXECUTION_MODE.md` : réglage inexistant `REACT_PROGRESS_EXTENSION_MAX_ITERATIONS`
(l. 319, 707) ; défauts 15 itérations / 120 s (l. 583-584, 692-693) contre 90 / 300 dans le code et
200 / 300 dans les modèles d'environnement ; « hard timeout for entire execution » alors que c'est
le temps MODÈLE ; « redirected to Chat Completions » (l. 580) alors que l'adaptateur utilise l'API
Responses native.

### C13 — Délégations opaques aux sous-boucles MCP — À MESURER

[mesuré prod, 60 j] `mcp_react_agent` : 15,6 % du coût des tours ReAct, ~60 s par tour concerné
(31 tours). [code] La porte de délégation (`_task`) d'un serveur itératif reste liée à côté de ses
outils individuels. [recherche] Une sous-boucle coûte ~15× les jetons d'un échange ; gain mesuré
jusqu'à +80,8 % sur tâches parallélisables, jusqu'à −70 % sur tâches séquentielles. Piste :
mesurer par serveur la part de tours qui passent par la porte et leur issue (lecture seule).

### C14 — Deux moteurs ReAct — INFORMATION

Boucle principale en nœuds maison (ADR-070) ; sous-boucles (navigateur, MCP itératif,
sous-agents, compétences) sur `create_agent` de langchain 1.3.15 avec intergiciels LIA
(`apps/api/src/domains/agents/tools/react_runner.py`). Pas de migration recommandée ; les
ALGORITHMES des intergiciels se copient (lot 6, C10).

### C15 — Versions installées : correctifs publiés depuis — MOYENNE, À QUALIFIER

[recherche] Corrigés après les versions épinglées (langgraph 1.2.14, langchain-anthropic 1.5.6,
langchain-google-genai 4.3.4, langgraph-checkpoint-postgres 3.1.3) :
langgraph 1.2.16 (16/10/2026 : `update` d'un `Command(resume=…, update=…)` appliqué deux fois,
reprise invalide qui stoppait les tâches parallèles, sous-graphe qui relançait des tâches
terminées) ; 1.2.20 (05/11 : un id par `interrupt()` d'une même tâche) ; langchain 1.5.3 exige
langgraph ≥ 1.2.16 ; genai 4.3.6-4.3.7 (texte et raisonnement d'un message à appels conservés,
signature factice acceptée) ; anthropic 1.7.5 (appels invalides rejoués) ; checkpoint-postgres
3.2.0/3.2.1 (`prune`, plus de verrou interne avec un pool). Dernières versions au 12/12 :
langgraph 1.3.3, langchain 1.6.0, langchain-core 1.9.4 (identifiants de messages `lc_…` par
défaut, signal de fin de flux exigé, délais de flux de 120 s).

[code] LIA n'a qu'une interruption par exécution de nœud (évite les défauts d'interruptions
parallèles), mais sa reprise HITL utilise `Command(resume=…, update={messages:
[person_message(…)]})` avec `durability="async"`
(`apps/api/src/domains/agents/services/orchestration/service.py:849` et `:1031-1034`), forme
concernée par la double application ; le message ajouté n'a pas d'identifiant explicite.
[déduit, non reproduit] duplication possible du message de la personne à la reprise : à prouver
par un test avant toute conclusion. Ouverts toutes versions : #9676 (`durability="exit"`, LIA
est en `async`), #10077 (reprise périmée après crash sur PostgreSQL), #6726 (annulation →
appels orphelins ; LIA a sa réparation de début de tour).


### C16 — La réponse tait un résultat demandé en échec quand un autre a réussi — À ÉVALUER (13/12)

[mesuré dev, banc 2b] « Quelle heure est-il à Tokyo, et que dit la page …/status/403 ? » : la
réponse donne l'heure et ne dit rien de la page, avec ou sans la réponse de la boucle. Son prompt
contenait pourtant le verdict `failed` de la page (`RequestedResultEvidence`), l'échec typé
`FORBIDDEN` et la règle 4 du bloc d'honnêteté (« dire ce qui a réussi ET ce qui a échoué »).
Défaut de respect d'une directive présente, commun aux deux moteurs (le prompt de réponse est
partagé) ; à mesurer sur les créneaux de réponse avant toute modification du prompt. Laissé au
propriétaire.
---

## 5. Lots : conception détaillée

| Ordre | Lot | Constats | Taille | Mesure payante |
|---|---|---|---|---|
| 1 | Rien ne se perd + limiteur web en réglage + doc | C1 cran 1, C3 piste 1, C12 | 4-6 h | aucune (e2e ≈ 0,1 $) |
| 2 | Reprise utile + constats transmis | C3 piste 2, C7 | 5-7 h | ≈ 0,5 $ |
| 3 | Différé aussi en occasionnel + ordre canonique | C2 | 5-8 h | ≈ 1 $ |
| 4 | Parallélisme | C4 | 3-5 h | aucune |
| 5 | Règle « N résultats inutiles », note de budget, A/B du carnet | C5, C6 | 5-7 h | ≈ 1 $ |
| 6 | La boucle continue après confirmation | C1 cran 2 | 8-12 h | ≈ 0,3 $ |
| 7 | Recherche d'outils côté LIA (fournisseurs sans différé) | C2 piste 3 | 8-10 h | ≈ 1-2 $ |
| — | Petits : C8 (2-3 h), C9 avec banc (2-3 h, ≈ 0,3 $), C10 (3-4 h), mesure C13 (~1 h), C15 (2-4 h) | | | |

### Lot 1 — Rien ne se perd ; limiteur web en réglage ; documentation

**1a. Les autres appels d'un message à brouillon (C1 cran 1).**
- Test rouge d'abord : promouvoir la sonde de l'annexe A en test
  (`apps/api/tests/unit/domains/agents/nodes/test_react_drafts_of_one_request.py`, par exemple).
  Attendu : `attempted == ['a', 'b']`, `pending_draft_critique.draft_id == 'draft-a'`,
  `pending_drafts_queue` = `[draft-b]`, `pending_calls == []`, `answered == ['w1', 'w2']`. Cas
  voisins : écriture puis lecture dans le même message (la lecture tourne) ; écriture puis budget
  épuisé entre deux segments (le brouillon reste, les appels restants reçoivent un `ToolMessage`
  « non exécuté ») ; un appel qui demande (ADR-059 (k)) inchangé ; reprise sur un autre graphe
  (checkpointer en mémoire).
- `route_from_react_execute_tools` (`routing.py:1049-1092`) : tant que `pending_calls(state)[1]`
  n'est pas vide, revenir à `react_execute_tools` même si `pending_draft_critique` est posé ;
  aller à la confirmation quand le message est épuisé ; si `react_exit_reason` coupe alors qu'un
  brouillon attend, fermer les appels restants (même corps que `_abandoned_tool_outputs`,
  `react_nodes.py:577-615`) et aller à la CONFIRMATION, pas à `react_finalize` (qui perdrait le
  brouillon).
- `_draft_update` (`react_call_execution.py:433-481`) : accumuler au lieu d'écraser — si un
  `pending_draft_critique` du même message existe déjà, ajouter les nouveaux brouillons à
  `pending_drafts_queue` ; `pending_drafts_grouped` reste faux (ADR-288 : plusieurs appels ReAct
  ne forment jamais un lot) ; ne pas remettre `confirmed_drafts` à vide entre deux segments d'un
  même message. Vérifier l'accumulation des `ToolMessage` (la clé `messages` de cette mise à jour
  remplace celle du segment).
- Vérifier la file côté confirmation : `apps/api/src/domains/agents/nodes/draft_sequence.py`
  (une carte à la fois, `settle` à la dernière réponse).
- Docs : amendement ADR-288 (les brouillons de plusieurs appels d'un même message rejoignent la
  file ; la main passe à la confirmation quand le message est épuisé), note ADR-337,
  `REACT_EXECUTION_MODE.md` § « HITL in ReAct ».
- Preuve : parcours dev « crée l'événement X et écris à Y » en ReAct, sur un compte de preuve
  (jamais celui du propriétaire), coût annoncé.

**1b. Limiteur de `fetch_web_page_tool` en réglage (C3 piste 1).**
- `web_fetch_tools.py:463-467` : `max_calls=lambda: settings.web_fetch_rate_limit_calls`,
  `window_seconds=lambda: settings.web_fetch_rate_limit_window_seconds` (motif de
  `apps/api/src/domains/agents/tools/brave_tools.py:293-294`) ; champs dans
  `apps/api/src/core/config/agents.py` près de `web_fetch_timeout_seconds` ; défauts = les
  constantes `WEB_FETCH_RATE_LIMIT_*` ; `.env*` (règle 11).
- Valeur à proposer au propriétaire APRÈS mesure de la rafale réelle (Loki prod :
  `web_fetch_success` et `rate_limit_exceeded` par `request_id` et par minute) ; ADR-254 :
  dimensionner pour la rafale, pas pour le volume.
- Le refus du limiteur porte `retry_after` dans ses métadonnées
  (`apps/api/src/domains/agents/utils/rate_limiting.py:269-278`) : utilisé au lot 2.

**1c. Documentation (C12).** Corriger `REACT_EXECUTION_MODE.md` (l. 319, 580, 583-584, 692-707) en
pointant vers les réglages au lieu de recopier des valeurs (« Never restate a value the code
owns »).

### Lot 2 — Reprise utile ; constats de la boucle transmis

**2a. Une lacune observée ne déclenche une passe que si un échelon peut encore apporter (C3 piste 2).**
- `ReadObservation` (`apps/api/src/domains/agents/utils/react_execution_contracts.py`) gagne le code
  d'erreur structurel (valeur sérialisable, compatible checkpoint), renseigné à la lecture du
  résultat (`read_evidence`, `apps/api/src/domains/agents/nodes/react_read_reuse.py:130-148`, et
  `_book_read`, `react_execution.py:152-181`).
- `observed_gaps` (`react_observed_gaps.py:69-93`) : un échec de lecture ne crée une lacune que si
  son code laisse une chance dans le tour, décidé sur la taxonomie `ToolErrorCode`
  (`apps/api/src/domains/agents/tools/common.py`), jamais sur un texte (ADR-303). Candidats exclus :
  `RATE_LIMIT_EXCEEDED` (dont le `retry_after` dépasse le reste du budget), `FORBIDDEN`,
  `NOT_FOUND`, `UNAUTHORIZED`, `CONNECTOR_NOT_ACTIVATED`, `PERMISSION_DENIED`,
  `CAPABILITY_DISABLED`. `INVALID_INPUT` reste une lacune (l'échelon 1 corrige les paramètres).
  Les lacunes de couverture et les lacunes déclarées gardent leur passe (gain mesuré par le banc
  ADR-310 : 58/63 faits obtenus contre 50/63).
- Cas réels à jouer AVANT de conclure (paires adverses) : page refusée alors qu'une recherche web
  liée n'a pas été essayée (le modèle doit pouvoir le déclarer) ; page limitée mais fait obtenu
  ailleurs (pas de passe) ; agenda déconnecté (pas de passe, la réponse dit pourquoi) ;
  paramètre invalide (passe gardée).
- Lacunes de COUVERTURE (7 passes sur 27 sans échec d'outil) : ne pas toucher au prédicat avant
  d'avoir examiné, avec l'accord du propriétaire, 5 à 10 tours de prod (obligation extraite par
  l'analyseur contre ce que la boucle a fait) ; ADR-336 : une obligation mal comprise ne peut pas
  être certifiée.
- Banc : `task react:recovery:measure` avec un scénario de lecture refusée par le limiteur.

**2b. Transmettre les constats de la boucle avec le verdict de couverture (C7).**
- D'abord vérifier sur quelques points de contrôle de dev la 2e cause possible des réponses
  vides (message final réduit à son `<thought>`).
- `react_finalize_node` (`react_nodes.py:686`) : ne plus vider la réponse sur une lacune de
  couverture ; la garder, avec le verdict (déjà dans `react_agent_result["requested_outcomes"]`
  par `requested_final_report`). `react_handover`
  (`apps/api/src/domains/agents/orchestration/tool_data_projection.py:224-248`) : réponse ET lectures
  quand une lacune existe. Vérifier que la réponse lit et dit le verdict (lecteur de
  `requested_outcomes` dans `apps/api/src/domains/agents/nodes/response_node.py`).
- Banc : fidélité de la réponse aux constats de la boucle, mesurée par FAITS PLANTÉS (un juge
  global note 97-99 % de « bonnes » réponses quand le rappel des faits tombe à 58 %).
- Docs : amendement ADR-336 (et ADR-310 pour 2a).

### Lot 3 — Différé aussi en rythme occasionnel ; ordre canonique

- `deferred_tool_loading` (`react_turn_layout.py:108-122`) : un modèle qui diffère diffère aussi en
  occasionnel, avec la forme qu'ADR-404 a mesurée (tous les outils déclarés, groupes = domaines,
  recherche du fournisseur ; `apps/api/src/infrastructure/llm/tool_deferral.py` diffère TOUT, il
  n'existe pas de forme mixte). Le reste du rythme occasionnel (contexte en tête, fenêtre qui
  glisse) ne change pas.
- À vérifier : `with_tool_groups` et `bind_turn_tools`
  (`apps/api/src/domains/agents/nodes/react_tool_binding.py:118-167`), forme `deferred` de
  `ReactToolSelector._bind` (`react_tool_selector.py:326-361`), compteur
  `react_tool_binding_total{shape}`, corps de requête d'environ 470 Ko (ADR-404 : environ 1 appel
  sur 40 coupé « Server disconnected » en dev, toutes formes).
- Ordre canonique pour les fournisseurs sans différé : après `_apply_cap`, trier les outils
  gardés par ordre d'enregistrement. [déduit] Gain limité aux fournisseurs dont le cache
  automatique commence par les outils ; nul là où le prompt système (qui porte le contexte en
  occasionnel) précède les outils. Mesurer avant de garder.
- Forme mixte (domaines détectés chargés d'emblée, le reste différé) : demande un mécanisme mixte
  dans `tool_deferral.py` ; seulement si la mesure montre un coût de recherche.
- Mesure : `apps/api/scripts/llm/tool_capacity_proof.py`, corpus de sélection
  (`apps/api/scripts/react/selection_corpus.json`, `task react:selection:measure`), tours e2e dev ;
  en prod après déploiement : jetons et part relue en cache du premier appel,
  `react_tool_binding_total{shape}`.
- Docs : amendements ADR-404 (le différé ne dépend plus du rythme), ADR-311 (ce que change le
  rythme), ADR-293 ; textes des réglages d'usage dans les 6 langues et FAQ s'ils décrivent
  l'occasionnel comme une sélection par pertinence.

### Lot 4 — Parallélisme

- Lister les lectures pures (`is_pure_read_tool`) non déclarées `concurrency_safe` ; pour chacune,
  vérifier qu'elle ne partage ni session de base (règle : jamais une `AsyncSession` entre tâches
  concurrentes), ni client à état, et ses quotas fournisseur ; déclarer ce qui est sûr.
- `MAX_PARALLEL_READS` (`react_execution.py:43`) en réglage.
- Mesure : chevauchements dans `agent_treatments` (requête annexe B), durée des itérations
  multi-appels, nombre de points de contrôle par tour.

### Lot 5 — Règle « N résultats inutiles », note de budget, A/B du carnet

- Règle imposée par le CODE : après N résultats consécutifs non productifs (prédicat existant
  `is_productive_result`, `apps/api/src/domains/agents/nodes/react_result_reading.py`), le tour
  converge. Deux formes à mesurer : directive transitoire montrée et jamais écrite (mécanique de
  `nodes/react_shown.py`, comme la directive de reprise) ou dernier appel sans outils (modèle :
  `apps/api/src/domains/agents/tools/react_runner_closing.py`). Compteur dans l'état → règle 12.
- Note de budget transitoire en FIN de messages (préfixe en cache intact) quand le temps modèle
  ou outils franchit un seuil (réglages).
- A/B du carnet `<thought>` : complet / réduit (GOAL + NEXT_OP) / absent quand le profil du créneau
  raisonne, sur 3 familles ; faits obtenus, jetons de sortie, latence (`--baseline-prompt`).

### Lot 6 — La boucle continue après une confirmation (choix de conception, à présenter)

- Modèle existant : `apps/api/src/domains/agents/nodes/react_call_resume.py` (ADR-059 (k)) — après
  la réponse de la personne, retour au nœud d'outils ; décision exécutée une fois par la porte
  commune (`execute_decided_draft`, `apps/api/src/domains/agents/nodes/draft_decision.py`) ; le
  résultat REMPLACE la réponse du premier passage sous le même identifiant de message (un appel
  d'outil a une seule réponse) ; un refus devient un avis (`call_resume.stopped_notice`) ; puis la
  boucle reprend.
- Étendre ce chemin aux brouillons ordinaires d'un tour ReAct : `route_from_hitl_dispatch` revient
  à `react_execute_tools`, puis `react_call_model`. Le nœud de réponse ne doit plus exécuter ces
  brouillons (une seule porte : `apps/api/src/domains/agents/services/draft_executor.py:170`,
  registre d'effets ADR-263). La passe de reprise reste en lecture seule (`_recovery_guard`).
- Cas adverses : acte refusé (le dire, ne pas le retenter) ; acte modifié (le résultat porte la
  version modifiée) ; dispense permanente (ADR-418) ; routine sans personne pour répondre.
- Docs : amendements ADR-288, ADR-263, ADR-070 ; `REACT_EXECUTION_MODE.md`.

### Lot 7 — Recherche d'outils côté LIA pour les fournisseurs sans différé

- Un méta-outil `search_tools` adossé au classement sémantique existant (vecteurs par outil,
  `rank_tools`) ajoute à `react_tool_names` les outils trouvés pour l'appel suivant (la liaison est
  déjà refaite à chaque appel, `react_nodes.py:375-381`) ; les sièges de couverture peuvent alors
  diminuer. Modèles : langgraph-bigtool, recherche côté client documentée par Anthropic.
- Ajouter un outil en cours de tour casse le cache une fois ; adapter la règle « CAPABILITY
  TRUTH » du prompt (les outils non listés se trouvent par la recherche).
- Banc sur 3 familles : complétude de l'ensemble trouvé, faits obtenus, jetons.

### Petits

- **C8** : `asyncio.gather` des constructeurs de `react_context.build_setup_blocks`, chacun sur sa
  propre session ; mesurer `react_setup_complete.duration_ms`.
- **C9** : noms réels ou abstraits dans l'exemple ; sections courrier conditionnelles ou non
  (arbitrage cache) ; exemple anglais dans `react_truncation_directive.txt` ; banc pour la
  doctrine CROSS-CHECK.
- **C10** : masquer par lots les vieux résultats d'un tour au-delà d'une part de la fenêtre du
  créneau, sur une copie (l'état garde tout).
- **C13** : mesure par serveur MCP (lecture seule).
- **C15** : test de reprise HITL sur la version épinglée (duplication du message ?), puis montée
  de version par la veille de dépendances (`task deps:watch`, `task deps:refresh`, ADR-331) avec
  la suite agents, un test de reprise et le banc de la boucle ; relire les tests qui supposent
  `id is None`.

---

## 6. Mesurer : procédures et pièges

**Dev (lecture seule, sans accord préalable)** :
`MSYS_NO_PATHCONV=1 docker exec -i -e PGOPTIONS="-c default_transaction_read_only=on -c statement_timeout=120000" lia-postgres-dev sh -c 'psql -X -q -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1 -f -' < requete.sql`
(une vue temporaire est refusée en lecture seule : utiliser des CTE). Loki et Prometheus de dev
depuis le conteneur API : `docker exec -i lia-api-dev python - < script.py` vers
`http://lia-loki-dev:3100` et `http://lia-prometheus-dev:9090`.

**Prod (lecture seule ET accord du propriétaire)** : `run_remote.py sql <fichier.sql>` et
`run_remote.py api <script.py>` (scripts Python passés par stdin dans `lia-api-prod`, Loki
`http://lia-loki-prod:3100`, Prometheus `http://lia-prometheus-prod:9090`, libellé
`container="lia-api-prod"`, fenêtres de 2 h pour Loki). Si le classifieur de permissions refuse le
SSH, ne pas contourner : demander au propriétaire.

**Pièges vérifiés le 12/12** :
- `token_usage_logs.prompt_tokens` = entrée NON relue en cache ; part en cache =
  `cached_tokens / (prompt_tokens + cached_tokens)`.
- Prometheus de prod ne couvre qu'environ 7 jours.
- `RATE_LIMIT_EXCEEDED` vient du limiteur d'un outil OU d'un 429 distant : départager par
  l'événement `rate_limit_exceeded` (limiteur, champ `tool_name`) contre `web_fetch_failed`.
- `react_iteration` en fin de tour = nombre d'appels du modèle de boucle (passes comprises).
- Événements Loki utiles : `react_setup_complete` (`exchange_rhythm`, `tool_count`,
  `bound_tool_tokens`, `deferred_tools`, `duration_ms`), `react_tool_selector_complete`,
  `react_tool_selector_relevance` (`priority_count`, `coverage_count`, `tail_count`,
  `dropped_by_relevance`), `react_call_model_complete` (`tool_calls`), `react_finalize_complete`
  (`total_iterations`, `compute_seconds`, `tool_seconds`, `has_final_content`),
  `react_recovery_pass_started` (`declared_count`, `observed_count`), `tool_returned_failure`
  (`tool_name`, `error_code`), `rate_limit_exceeded`, `initiative_decision` (`should_act`).
- Compteurs Prometheus : `react_recovery_turns_total{outcome}`, `react_tool_binding_total{shape}`,
  `react_agent_executions_total{status}`, `react_unknown_tool_calls_total{reason}`,
  `react_repeated_calls_total{verdict}`, `react_cross_turn_cache_fallback_total{reason}`.
- Ne jamais afficher une ligne d'un `.env` vivant (noms et états seulement) ; ne sortir que des
  comptes, durées et identifiants techniques.

Requêtes de référence : annexe B.

---

## 7. Sources (état de l'art, vérifiées le 12/12/2026)

| Mécanisme | Effet publié | Nature | Source |
|---|---|---|---|
| Règle d'arrêt imposée par le harnais | succès accru pour tous les modèles face à une source défaillante | mesuré, réplication préenregistrée | arXiv 2610.06191 (05/10/2026) |
| Certificat de terminaison adossé à la trace | prématurés non étayés 40/66 → 0/66 ; achèvements dangereux 0/288 contre 252/288 pour un critique LLM | mesuré | arXiv 2608.23623 (22/08/2026) |
| Budget rendu visible | meilleures courbes de mise à l'échelle | mesuré | arXiv 2511.17006 (BATS, COLM 2026) |
| Raisonnement conservé entre appels | τ² 87 contre 64 ; τ-bench Retail 73,9 → 78,2 % | mesures de fournisseurs | minimax.io (03/11/2025) ; guide GPT-5 d'OpenAI (08/2025) |
| Masquage des vieilles observations | jeu égal avec le résumé LLM, ≈ −50 % de coût | mesuré, n = 500 | arXiv 2508.21433 (29/08/2025) |
| Compaction par LLM | très destructrice | mesuré | arXiv 2611.25673 ; arXiv 2609.32961 |
| Cache de préfixe | −41 à −80 % de coût, −13 à −31 % de premier jeton | mesuré | arXiv 2601.06007 (09/01/2026) |
| Récupération d'outils | 13,62 → 43,13 % de bonne sélection | mesuré | arXiv 2505.03275 (RAG-MCP) |
| Complétude de l'ensemble d'outils récupéré | 21/21 contre 2/39 | mesuré | arXiv 2610.41905 (30/10/2026) |
| Recherche d'outils native | 49 → 74 % ; −85 % de jetons de définitions | mesure de fournisseur | anthropic.com/engineering/advanced-tool-use (24/11/2025) |
| Code-mode | −70 à −90 % de jetons ; précision ≥ JSON pour 11 modèles sur 14 | mesuré | arXiv 2611.19123 ; arXiv 2608.06370 |
| Descriptions d'outils | +8,8 à +11,6 points ; enrichissement systématique : 16,67 % de régressions | mesuré | arXiv 2602.18914 ; arXiv 2602.14878 |
| Sous-agents | +80,8 % décomposable, −70 % séquentiel ; ~15× les jetons | mesuré | arXiv 2512.08296 ; Anthropic, système de recherche multi-agents |
| Réponse transmise mot pour mot | près de +50 % (avec deux autres correctifs) | mesure d'éditeur | blog LangChain, « Benchmarking multi-agent architectures » (10/06/2025) |
| Question en cas d'ambiguïté | jusqu'à +74 % | mesuré | arXiv 2502.13069 |
| Parallélisme (LLMCompiler) | jusqu'à 3,7× de latence, 6,7× de coût | mesuré | LLMCompiler (2023-2024) |
| Évaluation d'agents | état final, pass^k, faits plantés, 20-50 tâches tirées d'échecs réels | pratique de fournisseur | anthropic.com/engineering/demystifying-evals-for-ai-agents (09/01/2026) |

Code lu dans les projets de référence (commits du 10-12/12/2026) : Codex CLI `rust-v0.177.3`
(budget de déploiement et rappels, compaction, plafond des résultats d'outils) ; OpenAI Agents
SDK v0.27.0 (`max_turns`, `run_internal/`, recherche d'outils) ; OpenHands software-agent-sdk
v1.68.0 (détection de blocage, condenseur) ; deepagents 0.7.49 (résumé, déport en fichiers,
sous-agents) ; Goose v1.63.0 (`<turn-budget>`, gestionnaire d'extensions) ; Gemini CLI (détection
de boucle) ; langgraph-bigtool `cb428478` ; Claude Agent SDK v0.2.192 ; et le code INSTALLÉ de
langchain 1.3.15 (`langchain/agents/factory.py`, `langchain/agents/middleware/*`), langgraph 1.2.14,
langgraph-prebuilt 1.1.0 (`langgraph/prebuilt/tool_node.py`). Le détail (lignes, citations,
limites) est dans les notes de recherche hors dépôt (§ 0.4).

---

## Annexe A — Sonde des deux brouillons (à promouvoir en test au lot 1)

Résultat du 12/12/2026 sur l'arbre de travail :
`PROBE|attempted= ['a'] |pending_draft= draft-a |queue= [] |pending_calls= ['w2'] |answered= ['w1'] |final_message= ''`.
Pour la rejouer telle quelle : copier le code dans
`apps/api/tests/unit/domains/agents/nodes/` (fichier temporaire), lancer
`.venv\Scripts\pytest.exe <fichier> -s -q --no-cov -p no:cacheprovider` depuis `apps/api`, puis
supprimer le fichier.

```python
"""Two independent writes in ONE ReAct iteration (audit probe, 2026-12-12)."""

from __future__ import annotations

import pytest
from langchain_core.messages import ToolMessage

from src.domains.agents.nodes.react_execution import pending_calls
from src.domains.agents.tools.output import UnifiedToolOutput
from tests.unit.domains.agents.nodes.react_execution_harness import execution_graph, state_result
from tests.unit.domains.agents.nodes.test_react_checkpointed_execution import (  # noqa: F401
    _call,
    _context,
    _register,
    _state,
    contracts,
    no_services,
)

pytestmark = pytest.mark.unit


def _stager(label: str, attempted: list[str]):
    async def stage(query: str = "x") -> UnifiedToolOutput:
        attempted.append(label)
        return UnifiedToolOutput.action_success(
            message=f"Draft {label} prepared",
            structured_data={"draft_id": f"draft-{label}"},
            metadata={
                "requires_confirmation": True,
                "draft_id": f"draft-{label}",
                "draft_type": "contact",
            },
        )

    return stage


async def test_probe_two_independent_writes_in_one_iteration(contracts) -> None:  # noqa: F811
    attempted: list[str] = []
    write_a = _register(_stager("a", attempted), mutation=True, safe=False, ttl=None)
    write_b = _register(_stager("b", attempted), mutation=True, safe=False, ttl=None)
    contracts.extend([write_a, write_b])
    state = _state(_call(write_a, "w1", "A"), _call(write_b, "w2", "B"))
    out = state_result(await execution_graph().ainvoke(state, context=_context()))
    pending_draft = out.get("pending_draft_critique") or {}
    queue = out.get("pending_drafts_queue") or []
    answered = [m.tool_call_id for m in out["messages"] if isinstance(m, ToolMessage)]
    print(
        "\nPROBE|attempted=", attempted,
        "|pending_draft=", pending_draft.get("draft_id"),
        "|queue=", [d.get("draft_id") for d in queue],
        "|pending_calls=", [c["id"] for c in pending_calls(out)[1]],
        "|answered=", answered,
        "|final_message=", repr((out.get("react_agent_result") or {}).get("final_message")),
    )
```

---

## Annexe B — Requêtes de référence (PostgreSQL, lecture seule)

Durées des tours par moteur (60 jours) :

```sql
SELECT execution_mode, count(*) AS n,
 percentile_disc(0.5) WITHIN GROUP (ORDER BY duration_ms) AS p50_ms,
 percentile_disc(0.9) WITHIN GROUP (ORDER BY duration_ms) AS p90_ms
FROM agent_decisions WHERE started_at > now() - interval '60 days' AND source = 'user'
GROUP BY 1;
```

Appels de la boucle par position dans le tour (jetons, cache, latence) :

```sql
WITH rr AS (SELECT run_id FROM agent_decisions
            WHERE execution_mode = 'react' AND source = 'user' AND started_at > now() - interval '60 days'),
c AS (SELECT t.*, row_number() OVER (PARTITION BY t.run_id ORDER BY t.created_at) AS pos
      FROM token_usage_logs t JOIN rr ON rr.run_id = t.run_id WHERE t.llm_type = 'react_agent')
SELECT CASE WHEN pos = 1 THEN '1st' WHEN pos = 2 THEN '2nd' ELSE '3rd+' END AS position, count(*) AS calls,
 round(avg(prompt_tokens + cached_tokens)) AS avg_input,
 round(100.0 * sum(cached_tokens) / nullif(sum(prompt_tokens + cached_tokens), 0), 1) AS pct_cached,
 round(avg(completion_tokens)) AS avg_completion,
 percentile_disc(0.5) WITHIN GROUP (ORDER BY latency_ms) AS p50_lat_ms
FROM c GROUP BY 1 ORDER BY 1;
```

Cache du premier appel selon l'écart avec le tour ReAct précédent de la même personne :

```sql
WITH rr AS (SELECT run_id, user_id, started_at,
                   lag(started_at) OVER (PARTITION BY user_id ORDER BY started_at) AS prev_at
            FROM agent_decisions WHERE execution_mode = 'react' AND source = 'user'
              AND started_at > now() - interval '60 days'),
c AS (SELECT t.*, rr.started_at, rr.prev_at, row_number() OVER (PARTITION BY t.run_id ORDER BY t.created_at) AS pos
      FROM token_usage_logs t JOIN rr ON rr.run_id = t.run_id WHERE t.llm_type = 'react_agent')
SELECT provider,
  CASE WHEN prev_at IS NULL THEN 'first ever' WHEN started_at - prev_at < interval '5 min' THEN 'a <5min'
       WHEN started_at - prev_at < interval '1 hour' THEN 'b 5-60min'
       WHEN started_at - prev_at < interval '24 hours' THEN 'c 1-24h' ELSE 'd >24h' END AS gap,
  count(*) AS first_calls,
  round(100.0 * sum(cached_tokens) / nullif(sum(prompt_tokens + cached_tokens), 0), 1) AS pct_cached,
  round(avg(coalesce(cache_write_tokens, 0))) AS avg_cache_write
FROM c WHERE pos = 1 GROUP BY 1, 2 ORDER BY 1, 2;
```

Échecs d'outils des tours ReAct et exécutions qui se chevauchent (parallélisme effectif) :

```sql
WITH rr AS (SELECT run_id FROM agent_decisions
            WHERE execution_mode = 'react' AND source = 'user' AND started_at > now() - interval '60 days')
SELECT tool_name, count(*) AS calls, sum((outcome = 'failed')::int) AS failed
FROM agent_treatments t JOIN rr USING (run_id) GROUP BY 1 ORDER BY failed DESC LIMIT 30;

WITH rr AS (SELECT run_id FROM agent_decisions
            WHERE execution_mode = 'react' AND source = 'user' AND started_at > now() - interval '60 days'),
iv AS (SELECT t.run_id, t.id, t.occurred_at - make_interval(secs => t.duration_ms / 1000.0) AS s, t.occurred_at AS e
       FROM agent_treatments t JOIN rr USING (run_id) WHERE t.duration_ms > 50)
SELECT count(DISTINCT a.run_id) AS runs_with_overlap, count(*) AS overlapping_pairs
FROM iv a JOIN iv b ON a.run_id = b.run_id AND a.id < b.id AND a.s < b.e AND b.s < a.e;
```

Rythme choisi par les comptes et capacité du modèle du créneau ReAct :

```sql
SELECT coalesce(exchange_rhythm::text, '(never chose)') AS rhythm, count(*) FROM users WHERE is_active GROUP BY 1;
SELECT o.llm_type, o.provider, m.supports_deferred_tools, m.max_tools, m.max_input_tokens
FROM llm_config_overrides o
LEFT JOIN llm_models m ON m.model_name = o.model AND m.provider::text = o.provider::text
WHERE o.llm_type IN ('react_agent', 'response', 'initiative');
```

Les scripts Loki et Prometheus complets (agrégation des événements, croisement passes × échecs
par `request_id`, attribution au limiteur, rendement de l'initiative) sont dans le dossier
`mesures\` hors dépôt (§ 0.4).
