# ADR-256 — Un budget qui ne compte que la moitié du travail

**Statut** : Accepté — 2026-09-02
**Amendé par** : [ADR-323](ADR-323-Declared-Language-Complete-Tables-English-For-The-Model.md) (2026-09-25 — ce que seul le modèle lit est en anglais technique ou dans un prompt versionné, descriptions d'outils et de paramètres comprises ; les 68 appels de messages d'outils encore traduits par `_()` restent une question ouverte, mesurée avant d'être tranchée)
**Portée** : `domains/agents/nodes/react_nodes.py`, `domains/agents/nodes/react_history.py` (nouveau), `domains/agents/utils/react_budget.py`, `domains/agents/orchestration/step_timeouts.py`, `domains/agents/registry/catalogue.py`, `domains/agents/services/react_tool_selector.py`, `domains/agents/tools/tool_resolution.py`, `infrastructure/observability/metrics_react.py`, `components/debug/components/shared/BudgetBar.tsx` (nouveau)
**Voisins** : [ADR-170](ADR-170-React-Compute-Budget-And-Loop-Guard.md) (le budget de calcul et le frein anti-répétition), [ADR-083](ADR-083-Sub-Agent-Delegation-React.md) (le sous-agent devenu un outil), [ADR-248](ADR-248-React-Memory-Parity-And-Progress-Earned-Budget.md) (le budget gagné par la production), [ADR-085](ADR-085-Draft-Display-Registry.md) (l'assert de complétude au boot), [ADR-148](ADR-148-Health-Daily-Rollup.md) (une métrique que personne ne voit), [ADR-255](ADR-255-MCP-Tool-Declaration-Conformance.md) (une seule autorité sur ce qu'un serveur déclare)

## Le défaut, mesuré

Trois défauts indépendants, une seule cause commune : **une décision juste a
cessé de l'être quand son contexte a changé, et rien ne l'a signalé.**

| Fait | Valeur |
|---|---|
| Nœuds ReAct qui débitent le budget de calcul | **1 sur 4** (`react_call_model_node`) |
| Outils bornés par `asyncio.wait_for` en mode pipeline | **tous** (30 s à 300 s selon la famille) |
| Outils bornés en mode ReAct | **aucun** |
| Budget de calcul ReAct | 300 s — que le travail délégué ne peut pas atteindre |
| Borne haute d'un tour ReAct, constantes réelles | **~30 h** |
| Outils résolus possibles vs plafond ReAct | **896 vs 100** (89 % coupés) |
| Trace laissée par ce plafonnement | un `warning`, **aucun compteur** |
| Trace laissée par un appel d'outil inconnu | **aucune** |
| Manifestes retombant sur le défaut « lecture seule » | **17 sur 96** |
| Dont des outils qui écrivent réellement | **4** |

Aucun de ces trois défauts n'a produit d'incident connu. Ils sont réunis ici
parce qu'ils partagent la même forme : **une garde existe, mais elle ne couvre
plus ce qu'elle croit couvrir.**

## A — Le budget ne compte que le raisonnement

### Ce qui a été décidé, et pourquoi c'était juste

ADR-170 a corrigé un défaut réel : `time.time() - react_start_time` facturait à
la boucle le temps qu'un humain passait à approuver une action. La correction
est élégante — `react_elapsed_seconds` est débité **par le nœud, de sa propre
durée**, et `interrupt()` lève, donc un nœud interrompu ne débite rien. Le temps
d'attente humaine est **structurellement** exclu, sans horodatage à maintenir.

Le 2026-07-27, ce nœud était le seul à consommer du temps qui vaille la peine
d'être compté.

### Ce qui a changé depuis

- **ADR-083 Phase 2** a fait du sous-agent une boucle ReAct **exposée comme un
  outil** — 20 itérations LLM derrière un `tool_call`. La même ADR note que le
  plafond de dépense (`SubAgentTokenGuard`, `subagent_max_token_budget=50000`)
  *« was never wired »*, et que le budget journalier Redis a été **supprimé**
  avec la voie persistante. Aucun des deux n'a été remplacé.
- **ADR-249** a ajouté l'exécution de code en bac à sable.
- Le mode itératif MCP et l'agent navigateur ouvrent chacun leur propre boucle,
  respectivement 50 et 50 itérations.

Le nœud qui n'exécute que des outils est donc devenu celui qui dépense le plus,
et c'est précisément celui qui ne débite rien.

### Les quatre conséquences, vérifiées

1. **Le budget ne peut pas se déclencher sur du travail délégué.** Un tour dont
   le modèle a raisonné 10 s et dont les outils ont tourné trois heures rend
   `react_exit_reason() is None` : la boucle continue.
2. **Le même outil est borné en pipeline et non borné en ReAct.**
   `compute_step_timeout` — la politique par famille, complète et testée — n'a
   qu'un seul appelant, `parallel_executor.py`. `react_nodes.py` ne contient
   aucun `asyncio.wait_for`.
3. **Rien ne se conserve du parent vers l'enfant.** Chaque boucle imbriquée
   reçoit une constante indépendante, jamais une part de ce qui reste.
4. **La mesure affirme le contraire de ce qu'elle mesure.** La durée envoyée à
   Prometheus est `_loop_compute_seconds`, donc le seul temps du modèle. Le
   panneau `20-react-browser` s'intitule « Duration P95 » et se décrit
   « ReAct agent **total execution** duration ». Le panneau `26-product-value`
   compare « Pipeline vs ReAct p95 » : le pipeline compte ses outils, le ReAct
   non — **la comparaison favorise le ReAct par construction**.

Deux contre-hypothèses ont été testées et **écartées** :

- Le frein anti-répétition d'ADR-170 ne borne rien ici : il compare des
  empreintes d'appels **identiques**, et deux délégations aux instructions
  différentes ne se ressemblent jamais.
- Les timeouts de transport par slot LLM ne bornent pas non plus : 20 itérations
  × 60 s = 20 minutes pour **une** délégation.

### Décision A

1. **Le ReAct lit la politique de timeout que le pipeline applique déjà.**
   `compute_step_timeout` gagne un second appelant, pas un second corps. Un
   dépassement devient un `ToolMessage` récupérable — le modèle apprend que
   l'outil a expiré et peut faire autrement — jamais une exception qui tue le
   nœud. C'est le traitement que le pipeline applique déjà à ses étapes.

   **Notre borne n'est jamais la plus stricte de la chaîne.** Un appel MCP
   direct était sur le plancher générique de 30 s alors que la couche MCP
   applique déjà le sien : `mcp_tool_timeout_seconds` pour un serveur admin, et
   pour un serveur utilisateur le `timeout_seconds` que son propriétaire a
   choisi (5 à 120 s). Couper à 30 s aurait placé une seconde autorité, plus
   stricte, au-dessus d'un réglage utilisateur — et coupé un appel que la
   couche du dessous acceptait encore. Ces outils forment donc leur propre
   famille, dimensionnée sur cette borne. Le pipeline en bénéficie au passage :
   il les coupait déjà trop tôt.

   **Le message dit QUELLE borne a sauté.** Un outil peut lever un timeout qui
   lui appartient — un `wait_for` interne, un appel MCP atteignant sa borne par
   serveur — bien avant la nôtre. Annoncer « arrêté après 300 s » là où le tour
   n'a duré que 10 s énonce un nombre que l'exécution n'a jamais atteint : le
   diagnostic inventé qu'ADR-182 a supprimé. L'écoulé décide, avec une marge
   (`TIMEOUT_ATTRIBUTION_MARGIN`) parce que le `wait_for` se réveille un cheveu
   en retard. La formulation vit avec ses deux sœurs — `abandoned_call_message`
   et `repeated_call_message` — dans le même module : trois messages de même
   nature, une seule doctrine (message technique anglais, le modèle reformule).

2. **Deux compteurs, deux seuils, une seule condition d'arrêt.**
   `react_elapsed_seconds` continue de ne compter que le raisonnement : son
   seuil ne bouge pas, donc **aucun tour qui aboutit aujourd'hui ne peut être
   coupé demain**. Le temps délégué s'accumule dans une clé distincte,
   `react_tool_seconds`, avec son propre seuil. `react_exit_reason` reste
   l'unique prédicat (ADR-248) et gagne une troisième réponse, `tool_budget`.

   Additionner les deux dans un seul compteur a été écarté : une seule
   délégation à sa borne pipeline (300 s) consommerait **100 %** du budget de
   raisonnement, et couperait des tours qui se terminent aujourd'hui.

3. **La doctrine d'ADR-170 est préservée gratuitement.** Le temps d'attente
   humaine reste exclu pour la raison d'origine : un nœud interrompu ne retourne
   pas, donc il ne débite ni l'un ni l'autre compteur.

4. **Les descriptions des deux panneaux disent ce qu'elles mesurent.** La série
   `react_agent_duration_seconds` n'est pas modifiée — rompre une série
   historique pour corriger une phrase serait payer trop cher. Le temps outil
   est déjà mesuré par `agent_tool_duration_seconds` (le décorateur
   `@track_tool_metrics` est actif quel que soit le mode) : un panneau le
   rapproche, et les descriptions cessent de promettre un total.

## B — Ce que le plafond d'outils coupe, personne ne le voit

96 outils natifs, et jusqu'à 20 serveurs MCP de 40 outils : **896** outils
résolus possibles pour un plafond de **100**. Le sélecteur trie bien — les
outils des domaines détectés survivent en priorité — mais il n'émet qu'un
`logger.warning`.

Et quand un `tool_call` ne trouve pas son outil, la branche correspondante
ajoute un `ToolMessage` et fait `continue`. **Ni log, ni compteur.** Un modèle
qui invente un nom d'outil, ou qui rejoue depuis l'historique un outil que le
plafond vient de retirer, est aujourd'hui structurellement invisible.

Un point est en revanche correct et le reste : le `continue` précède
l'incrément de `productive_calls`, donc **un appel inconnu ne peut pas acheter
d'extension de budget** (ADR-248).

### Décision B

Deux compteurs, et un log là où il n'y en avait pas :

- `react_tool_selector_capped_total` — le plafond a mordu ;
  `react_tools_resolved` (histogramme) montre la distribution **avant** qu'il
  morde, ce qu'un compteur d'événement ne dira jamais.
- `react_unknown_tool_calls_total{reason}`, `reason` valant `not_selected`
  (l'outil existe au catalogue mais n'était pas lié à ce tour — le plafond ou
  le filtrage l'a écarté) ou `unknown` (aucun outil de ce nom n'existe : le
  modèle l'a inventé). **Le nom de l'outil ne devient jamais un label** : il
  vient d'un modèle, sa cardinalité n'est pas bornée. Il part dans le log.

Les deux valeurs de `reason` ne demandent pas le même correctif — l'une dit que
le plafond est trop bas, l'autre que le catalogue est mal présenté. Les
confondre en un compteur unique aurait rendu la métrique inutile.

## C — Une catégorie devinée là où elle devait être déclarée

`infer_tool_category` déduit la catégorie d'un outil des conventions de nommage
(`get_*` → search, `create_*` → create…) et, quand aucune ne s'applique, retourne
`"readonly"  # Default (safe)`.

Ce défaut est sûr pour la donnée et faux pour la classification. Mesuré :
**17 manifestes sur 96** l'atteignent, et quatre d'entre eux écrivent —
`write_spreadsheet_tool`, `append_document_text_tool`,
`set_vacation_responder_tool`, `activate_skill_tool`. Tous sont donc
`initiative_eligible` (la phase d'initiative est censée être en lecture seule)
et `tool_is_mutation() is False` (ils échappent au filet qui reroute un plan
non convergé vers une clarification HITL).

**Aucune écriture non confirmée n'en découle** : ces trois premiers passent par
un brouillon HITL, et leurs manifestes le déclarent. Le défaut est de
classification, pas de sûreté des données.

Ce qui le rend structurel, c'est qu'il **récidive**. `plan_predicates.py`
documente déjà trois victimes de la même classe — `cancel_reminder_tool`,
`edit_image`, `generate_image` — corrigées une par une, sans que rien n'empêche
la quatrième.

### Décision C

**Deviner d'après une convention est légitime ; inventer une intention ne l'est
pas.** La distinction est celle d'ADR-184 : ce qui est mécaniquement réparable
est réparé, ce qui ne peut pas l'être sans inventer reste une erreur.

- Une fonction rend la différence lisible : elle retourne la catégorie quand une
  convention s'applique, et `None` quand aucune ne s'applique.
  `infer_tool_category` garde son contrat public — elle retombe sur `"readonly"`
  comme avant, pour les outils tiers dont nous ne maîtrisons pas les noms.
- **`assert_tool_category_completeness()` refuse de démarrer** quand un manifeste
  du catalogue natif n'a ni catégorie déclarée, ni convention applicable —
  exactement le patron de `assert_trust_registry_completeness` (ADR-085) : appelé
  depuis `run_failfast_validations` **et** depuis un test, donc la CI l'attrape
  avant le boot.
- Les 17 manifestes déclarent leur catégorie. Treize déclarent la valeur qu'ils
  avaient déjà : **aucun changement de comportement**. Quatre déclarent la
  vérité, et entrent de ce fait dans le filet anti-mutation et sortent de
  l'initiative — ce qui est le correctif.

La garde ne s'applique **qu'au catalogue natif**. Un serveur MCP tiers nomme ses
outils comme il veut ; c'est ADR-255 qui traite sa déclaration, et le repli
`readonly` y reste le bon comportement puisqu'une annotation ne peut que
resserrer.

## Conséquences

**Positives**

- Un outil qui ne rend pas la main est borné en ReAct comme il l'est en
  pipeline, avec la même politique, lue au même endroit.
- Un tour ne peut plus dépenser un temps délégué non borné sans qu'aucun
  prédicat ne le voie.
- Le plafonnement du catalogue et les appels d'outils inconnus deviennent des
  séries observables, donc calibrables.
- Un outil natif ne peut plus être classé « lecture seule » par omission.

**Négatives / limites assumées**

- Un outil légitimement plus lent que la borne de sa famille sera coupé en
  ReAct comme il l'est déjà en pipeline. Les bornes sont dans `Settings`, et
  `agent_tool_duration_seconds` permet de les calibrer sur des mesures.
- **La borne temporelle est lue un nœud après avoir été chargée.**
  `react_tool_seconds` est débité par `react_execute_tools` et
  `react_exit_reason` est appliqué au routage qui suit `react_call_model` : un
  appel au modèle sépare donc le dépassement de l'arrêt. C'est délibéré et
  c'est le comportement du frein anti-répétition, dont le commentaire dit
  pourquoi — couper l'arête depuis `execute_tools` sauterait `react_finalize`,
  dont le nœud de réponse lit le contrat. Cet appel n'est d'ailleurs pas perdu :
  il donne au modèle une chance de répondre avec ce qu'il a déjà.
- Les quatre outils reclassés déclencheront davantage de clarifications HITL sur
  des plans non convergés. C'est l'effet recherché, et c'est un changement de
  comportement visible.
- `react_tool_seconds` est une clé d'état supplémentaire : un checkpoint
  antérieur reprend à zéro (migration additive), donc un tour repris n'est
  jamais coupé par un état qu'il n'a pas eu — même propriété qu'ADR-170.
- **Le temps dépensé avant une interruption HITL n'est pas facturé.** Le nœud
  interrompu ne retourne pas, donc son cumul part avec le reste de son travail
  partiel ; à la reprise, les appels sont rejoués et comptés une fois. Le budget
  sous-estime donc un tour interrompu — fail-open de quelques secondes, jamais
  fail-closed, exactement l'arbitrage d'ADR-170 sur le budget de raisonnement.
  `react_tool_executions_before_interrupt_total` mesure déjà ce rejeu.
- La borne temporelle du ReAct reste appliquée **entre** deux appels, jamais au
  milieu d'un appel LLM déjà parti. C'est la limite que le pipeline a aussi.

## Amendement 2026-09-11 — le compteur ne repartait jamais de zéro

**Mesuré en production.** `react_tool_seconds` est débité en `précédent + dépensé`
et restitué par le point de reprise à chaque tour ; la remise à zéro de début de
tour vit dans `router_node_v3`, dans une liste de clés tenue à la main et écrite
avant cet ADR — qui ne le nommait pas. Sur une conversation, le cumul est passé
de 77 s (05/09) à 913,8 s (11/09 06:31) en six jours d'usage ordinaire, chaque
tour ne dépensant que 5 à 60 s ; à partir de là, **chaque tour ReAct du fil
s'arrêtait à l'itération 1** (`reason=tool_budget`), le modèle ayant bien émis
`create_reminder_tool` + `create_event_tool`, tous deux abandonnés par
`react_finalize_node`. Trois relances, trois « ko », aucune erreur nulle part —
et `uncharged_wall_seconds`, calculé comme `mur − (raisonnement + outils)`, était
écrasé à 0. `react_productive_iterations` (ADR-248) portait le même oubli dans
l'autre sens : le budget adaptatif d'ADR-238 était gonflé jusqu'au plafond dès
les premiers tours. Une routine (un fil par action pour toute sa vie) et un
ticket du tableau de travail (un fil par ticket) atteignaient le même mur, plus
lentement — les fils `scheduled_*` montaient d'un jour sur l'autre dans Loki.

**Décision.** Ce qu'un tour ReAct commence avec est **déclaré une fois**,
`react_turn_reset()` dans `utils/react_budget.py`, à côté de l'arithmétique qui
le lit ; le routeur déplie la déclaration au lieu de recopier des clés. Un garde
(`test_react_turn_reset_guard.py`) lit par AST chaque `state.get("react_…")` de
`react_exit_reason`, `react_iteration_budget` et des deux lecteurs de
`react_finalize_node`, et refuse toute clé absente de la déclaration — sauf
`REACT_TURN_KEYS_OWNED_BY_SETUP`, dont la valeur de départ est **calculée** par
`react_setup_node` (l'allocation d'ADR-238), et dont le garde vérifie que le
nœud l'écrit réellement. Les cas du test du routeur sont désormais dérivés de la
déclaration. Aucune migration : le premier tour après déploiement écrit `0.0`
dans chaque fil, conversations, routines et tickets compris. Le mode pipeline
n'était pas concerné : ses bornes sont des `wait_for` à l'horloge murale, rien
n'y est additionné dans l'état, et ses deux compteurs d'itérations étaient déjà
dans la remise à zéro.

## Amendement 2026-11-30 — un outil qui agit dit le genre de son acte

La décision C a fermé la catégorie *devinée* ; elle laissait ouverte la catégorie
*déclarée fausse*. Mesuré le 30/11 sur le catalogue natif livré : parmi les commandes
d'application (ADR-339), bâties sur un même modèle et toutes en brouillon, **47 outils
qui suppriment, créent, modifient ou envoient déclaraient `system`**, alors que leurs
voisines déclaraient l'acte (`delete_*` : 12 contre 11 ; `update_*` : 30 contre 8).
Rangées parmi les lectures par `READ_ONLY_CATEGORIES`, elles échappaient au filet qui
reroute un plan non convergé vers une clarification, au seuil d'approbation des
mutations en série (`scope_detector`) et aux preuves de résultat (une suppression
préparée y était filée comme une lecture). Aucune écriture non confirmée n'en découlait :
la barrière d'effet lit la politique, pas la catégorie.

**Décision.**

- Les 47 déclarent la catégorie de leur acte (15 suppressions, 7 créations, 23
  modifications, 2 envois), selon la convention de leurs voisines. Les cinq commandes
  SMS, produites par un générateur commun, la tiennent d'une table par opération ; les
  trois modèles de compte rendu, de leur appel de fabrique.
- `assert_mutation_policy_completeness` refuse désormais de démarrer quand un outil natif
  **agit** (politique de `ACTING_POLICIES`) sous une catégorie qui n'est pas de
  `MUTATING_CATEGORIES`, sauf s'il figure dans `ACTING_WITHOUT_MUTATING_CATEGORY` avec la
  raison pour laquelle il ne change aucune donnée de la personne : téléchargements,
  exports et test de connexion (11), contexte propre à LIA (`set_current_item`,
  `activate_skill_tool`), et les deux exceptions de la décision C que le validateur doit
  laisser passer (`run_python_tool`, `claude_server_act_tool` — `claude_server_task_tool`
  jusqu'à l'ADR-408). Un test refuse une
  entrée périmée.
- Les portes ne changent pas : `tool_is_mutation`, `is_read_only_tool` et
  `is_pure_read_tool` gardent leur sens ; ce sont les déclarations qui deviennent vraies.
  Une variante qui aurait tranché « agit-il ? » par la politique a été écartée : elle
  renversait les deux exceptions ci-dessus et lisait comme des actes les lectures d'un
  serveur MCP dont la personne a demandé la confirmation.

**Conséquences, voulues.** Un plan invalide qui contient l'une de ces commandes demande
une clarification au lieu de s'exécuter ; une série de suppressions franchit le seuil
d'approbation des mutations ; un plan d'une seule commande est validé comme une mutation
(et non plus comme « intention de mutation sans outil de mutation ») ; un plan bien formé
qui s'achève par l'une d'elles n'appelle plus le validateur. La carte de confirmation,
l'exclusion de l'initiative et le texte du catalogue envoyé au planificateur sont
inchangés. Tenu par `test_mutation_policy.py` (`TestAnActSaysWhatKindOfActItIs` et le
catalogue réel, rouge avant le reclassement sur exactement les 47).

## Amendement 2026-11-30 (b) — le catalogue du planificateur lit la catégorie déclarée

Les deux stratégies du catalogue du planificateur (normale et panique) ne lisaient pas la
catégorie du registre : elles la devinaient sur des fragments du nom
(`SmartCatalogueService._get_tool_category`). Mesuré sur les 343 outils du catalogue natif
par défaut : la devinette contredisait la déclaration sur **102 sièges, dont 80 outils qui
agissent** rangés parmi les utilitaires (`share_file_tool`, `organize_emails_tool`,
`move_task_tool`…). Un tour non scoré ne les plaçait jamais en tête pour leur intention,
et la règle « pour chaque élément », qui garde une mutation sous le seuil de score, ne
les gardait pas. `rename_task_list_tool` passait pour une recherche (« list »),
`set_lia_sms_sender_block_tool` pour un envoi (« sender »).

**Décision.**

1. **Une porte.** `services/catalogue/categories.py::selection_category` assied un outil
   natif selon `get_tool_category`, traduit dans le vocabulaire des sièges (`readonly` →
   `search`, `system` → `utility`). L'heuristique est supprimée, et un test AST refuse tout
   appel à `infer_tool_category*` hors du registre. La règle « pour chaque élément » lit
   `MUTATING_CATEGORIES` au lieu d'en tenir une copie. Mesuré sur le catalogue complet
   (362 outils, tous drapeaux allumés), elle couvrait 113 outils et en couvre 196 ; **aucun
   n'en sort**. Les outils qui agissent et restent hors de la règle sont exactement les 15
   de `ACTING_WITHOUT_MUTATING_CATEGORY`.
2. **Les déclarations que cette porte rend décisives disent vrai.**
   - Vingt lectures (dix-neuf `get_lia_*` et `search_lia_peer_directory_tool`) déclaraient
     `system`, la catégorie des outils de contexte ; elles déclarent `readonly`, comme les
     41 autres `get_lia_*`. Trois d'entre elles (les
     réunions) déclarent désormais `initiative_eligible=False`, que `system` leur donnait
     implicitement : la phase d'initiative n'est pas élargie.
   - `send_email_to_me_tool` et `send_peer_message_tool` déclaraient `create` ; ils
     déclarent `send`. La preuve d'un résultat demandé compare l'opération nommée par
     l'analyseur à la catégorie déclarée. Un e-mail à soi-même ou un message relayé,
     pourtant partis, se lisaient donc comme un résultat **manquant**.
3. **La garde de démarrage refuse une déclaration que le nom contredit.**
   `assert_tool_category_completeness` refuse un outil natif dont la catégorie déclarée
   contredit la convention de son nom. Deux lectures de données s'accordent quel que soit
   leur nom (`DATA_READ_CATEGORIES`). Le test « tous les drapeaux allumés » a trouvé
   `send_peer_message_tool`, absent du catalogue par défaut. Sa liste de drapeaux en
   omettait six, si bien que les sept outils Média n'avaient jamais été vus par une garde
   du catalogue complet. Un test AST exige désormais que la liste couvre chaque drapeau
   lu par le paquet du registre.
4. **Aucun changement pour MCP.** Un outil tiers garde le siège que son nom lui a toujours
   donné : la lecture historique, figée comme oracle de test sur toutes les paires de
   mots qu'elle connaît. Est tiers ce que reconnaît une seule porte, `is_third_party_tool`
   : l'origine que pose chaque constructeur MCP, ou le préfixe `mcp_` (un alias
   d'administrateur peut perdre le préfixe ; un appel de constructeur peut omettre
   l'origine).
   - Les gardes de démarrage lisent la même porte, et les outils tiers y sont exemptés
     explicitement, quel que soit l'ordre de démarrage. La garde des politiques ne les
     reconnaissait qu'au préfixe.
   - Que les sièges lisent la mutation déclarée par un serveur (aujourd'hui, un
     `cancel_subscription` déclaré destructeur reste un utilitaire) est une décision
     distincte, laissée ouverte.

**Conséquences mesurées.** Sur le corpus de l'amendement 2026-11-30 de l'ADR-293
(35 demandes, avec et sans scores) :

- les menus normaux et les menus de panique scorés sont identiques ;
- trois menus de panique non scorés échangent deux outils de contexte
  (`get_context_list` et `list_active_domains` cèdent à `resolve_reference` et
  `set_current_item` ; les outils de contexte, tous `system`, sont désormais départagés
  par l'ordre d'enregistrement), pour +103 jetons ;
- aucun outil terminal ni prérequis ne manque.

L'avatar montre une lecture pour les vingt lectures, une communication pour les deux
envois. `AgentRegistry.export_for_prompt_filtered`, qui filtre encore par catégorie, n'a
aucun appelant en production et n'est pas touché.

**Tenu par** `test_category_door.py`, `test_tool_category_completeness.py`
(`TestADeclarationNeverContradictsItsName`, la complétude des drapeaux et le démarrage
tous drapeaux allumés), `test_mutation_policy.py` (un outil MCP aliasé reste tiers),
`test_closure_wiring.py` (`TestTheForEachRuleReadsTheDeclaredCategory`) et
`test_requested_outcomes.py` (l'e-mail à soi-même).

## Amendement 2026-11-30 (c) — le natif déclare, le MCP annonce une mutation

Cet amendement remplace les deux dépendances au nom conservées par (b) :
l'inférence des catégories natives manquantes et la priorité du nom d'un outil
MCP sur sa mutation déclarée. Il ne change aucune catégorie native effective.

**Lot C.** Les 362 outils natifs du catalogue tous drapeaux allumés déclarent
désormais leur catégorie : les 78 omissions mesurées ont reçu exactement leur
valeur effective (73 mots-clés dans 23 fichiers et cinq opérations SMS dans une
table typée). Les instantanés avant/après, registre installé globalement,
comparent sept champs par outil : nom, catégorie effective, place au catalogue,
lecture, initiative, mutation et activité expressive. **Aucune différence.**

La garde de démarrage refuse tout natif non déclaré, même nommé `get_*`. La
règle « déclaration contredite par le nom » disparaît. Son remplacement lit
la politique : `read` exige une catégorie de `DATA_READ_CATEGORIES`, sauf
`system` sur les outils de contexte de `SYSTEM_TOOL_NAMES`. La règle du lot B
reste son miroir côté acte. Un seul refus rassemble toutes les omissions et
incohérences. `infer_tool_category_or_none` reste réservé aux tiers reconnus
par `is_third_party_tool`, préfixe `mcp_` ou `mcp_origin` : les alias restent tiers.

**Lot D.** `selection_category` assied une mutation MCP par la catégorie que
`declared_tool_category` a produite depuis les annotations du serveur : `delete`
ou `update`, jamais une lecture. `_declared_mutation_flag` consulte d'abord
`available_manifest`, donc le catalogue du tour et ses outils personnels, puis
le registre global si le tour ne fournit pas de déclaration. Ce repli conserve
le filet existant ; classifier un outil ne l'offre ni ne l'autorise à s'exécuter.
Sans déclaration de mutation exploitable, place et verdict historiques restent
inchangés : **la décision 2b reste ouverte**, une annonce de lecture n'étant pas
une preuve de lecture.

La mesure synthétique porte sur **96 cas** : administrateur/personnel,
préfixe/alias, six opérations et quatre états d'annotation. **40 places** passent
à l'acte déclaré ; **12 verdicts personnels** passent de non-mutation à mutation,
aucun dans l'autre sens. Les 48 cas sans annotation de mutation exploitable
restent identiques ; huit cas annotés occupaient déjà la place déclarée. La
liste exacte est conservée dans `lot-d-differences.json` du dossier de preuves
`output/native-semantic-implementation-20261129/`. Le rejeu des **35 demandes**
de `lot6-selection-probe.py` est identique à `lot6-selection-final.json`, listes
et coûts compris, en mode normal et panique, avec ou sans scores.

**Preuves et limites.** Le journal détaille le rouge avant code, le vert et la
revue à froid de chaque lot. Retirer une déclaration native fait échouer le
démarrage tous drapeaux allumés ; supprimer la règle de lecture produit 23
échecs ; supprimer la consultation du tour produit cinq échecs ; rétablir la
priorité du nom MCP produit quatre échecs. Les sources sont restaurées après
chaque contre-épreuve. La revue est une seconde passe de l'implémenteur, pas
une qualification indépendante ; aucun modèle ni serveur tiers n'a été appelé.

Les descriptions des 78 outils ont été lues, leurs noms conservés pour décision
du propriétaire : notamment `remove_labels_tool` retire des associations,
les deux suppressions de courriel mettent à la corbeille et les deux envois SMS
passent le relais à l'iPhone. Un **envoi déclaré comme création** n'a plus de
garde générique fondée sur son nom ; `send_email_to_me_tool` et
`send_peer_message_tool` sont épinglés explicitement par test.

## Alternatives écartées

- **Additionner le temps outil dans `react_elapsed_seconds`.** Mesuré : une
  seule délégation à sa borne pipeline consomme 100 % du budget de raisonnement.
  Des tours qui aboutissent aujourd'hui seraient coupés.
- **Réécrire `react_agent_duration_seconds` pour inclure le temps outil.** Rend
  la métrique honnête au prix d'une rupture de série historique, alors que
  corriger la description du panneau et rapprocher `agent_tool_duration_seconds`
  donne la même information sans rien casser.
- **Un budget en tokens ou en euros par tour.** Plus proche du coût réel, mais
  les plafonds d'usage existants (`UsageLimitService`) sont un contrôle
  d'**admission** vérifié avant le tour ; en faire un contrôle d'exécution est
  une décision de produit distincte, pas la correction d'une garde qui a cessé
  de couvrir.
- **Rendre `tool_category` obligatoire sur les 96 manifestes.** 75 d'entre eux
  suivent une convention de nommage fiable et testée ; exiger une déclaration
  redondante ajoute du bruit sans ajouter de garantie, et l'assert ne dirait
  plus rien de ce qui compte.
- **Un label `tool_name` sur le compteur d'outils inconnus.** Le nom vient d'un
  modèle : cardinalité non bornée, la série exploserait.
- **Imposer la borne de la famille MCP contre un `timeout_seconds` demandé par
  le planificateur.** Un timeout explicitement demandé est une intention, pas
  un défaut ; et le pipeline l'honorait déjà ainsi. Ce que corrige ADR-256 est
  le PLANCHER que nous appliquons faute de demande — en mode ReAct, où aucune
  demande n'existe, la borne de la famille s'applique toujours.

## Références

- Code : `utils/react_budget.py` (fusionné avec le module ADR-238 du même nom —
  le budget initial et le budget effectif sont la même question posée deux
  fois), `nodes/react_nodes.py`, `nodes/react_history.py` (extrait pour rendre
  sa place au fichier), `orchestration/step_timeouts.py::compute_step_timeout`,
  `registry/catalogue.py::assert_tool_category_completeness`,
  `tools/tool_resolution.py::classify_unresolved_tool_call`,
  `services/react_tool_selector.py`
- Interface : `components/debug/components/shared/BudgetBar.tsx` — une seule
  barre d'allocation pour les deux budgets, là où deux copies du même balisage
  avaient déjà divergé (la seconde était arrivée sans la ligne d'avertissement
  de la première)
- Métriques : `react_tool_selector_capped_total`, `react_tools_resolved`,
  `react_unknown_tool_calls_total`, `agent_tool_duration_seconds` (existante)
- Tableaux : `20-react-browser.json`, `26-product-value.json`

## Amendment 2026-11-30 (d) — truthful effects and unknown third-party operations

The owner approved the three remaining decisions after lots C/D, with existing MCP
authorizations preserved. `remove_labels_tool` is `update`: it changes message-label
associations and never deletes the label. Tool identifiers stay stable. Mail trash wording
guarantees no provider-independent recovery period. SMS tools promise an iPhone handoff,
not delivery; intraday weather states its interval and location states its source and age.

Communication tests compare independent requested sends to canonical results, including
failure, unknown success and pending drafts. Both previously misclassified direct senders
remain covered. No name-based guard or second production list of senders is introduced.

Decision **2b is closed**: `registry.catalogue.tool_effect` distinguishes native reads,
declared writes and unknown effects. Unknown MCP effects retain mutation admission
safeguards, but `tool_has_known_write` cannot accuse them of contradicting a read intent.
Names may still rank catalogue seats; they grant neither read trust nor authority.
MCP tools, including aliases and tools approved in advance, cannot enter initiative or
automatic pure-read source discovery. Explicitly planned schema-compatible chains remain
available. Outcome evidence never invents an MCP operation from an alias.

Authority follows ADR-368's amendment below: confirmation by default, existing valid
choices and scopes honored. The default becomes prudent; no stored setting is rewritten.
The implementation journal records fresh verification and its limits.
