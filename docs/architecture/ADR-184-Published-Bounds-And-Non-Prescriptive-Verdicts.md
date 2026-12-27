# ADR-184 : Une borne appliquée doit être publiée, et un verdict de validation ne vaut pas échec

**Statut**: ✅ IMPLEMENTED (2026-07-31)
**Contexte**: `smart_planner_prompt.txt`, `smart_catalogue_service.py`, `plan_blockers.py`, `validator.py`
**Supersede**: complète ADR-182 (couche d'honnêteté) sur son angle mort

---

## Contexte — « donne mes 3 derniers emails reçus » échoue une fois sur deux

Mesuré en production le 2026-07-31 sur douze requêtes consécutives du même
utilisateur (v1.27.3 déployée, images `lia-api:local` du même jour) :

| requête | `max_results` demandé | verdict | résultat |
|---|---|---|---|
| « mes 2 derniers emails » (×3) | 2 | valide | correct |
| « mes **3** derniers emails » (×3 sur 4) | **20** | **invalide** | **« je n'ai pas pu »** |
| « mes 4 derniers emails » (×3) | 4 | valide | correct |
| « mes 5 derniers emails » | 5 | valide | correct |

Le tour qui échoue (requête `83c98053`) est intégralement traçable :
`get_emails_query_success total_results=10`, `registry_execution_complete
current_turn_items=10`, `response_node_registry_mode_enabled
registry_items_count=10` — **les dix emails étaient dans le contexte du modèle
rédacteur** — et la réponse persistée dit :

> « Alors, mauvaise nouvelle : je n'ai pas pu récupérer tes 3 derniers emails
> reçus. La récupération des emails a été bloquée par une limite imposée sur
> cette fonctionnalité […] Vérifie les paramètres du connecteur email dans les
> réglages. »

Le connecteur était sain. Le diagnostic était inventé — exactement le défaut
qu'ADR-182 avait éliminé, reproduit à l'identique dans l'autre sens.

## Les trois couches qui ne s'accordaient pas

**1. Le prompt ordonnait un nombre.** `smart_planner_prompt.txt` portait
« set max_results = 20–50 » en dur, avec pour exemple littéral « the 3 most
important emails » — d'où la corrélation mesurée avec la cardinalité 3 : la
requête s'apparie au few-shot, la règle se déclenche, le modèle écrit 20.

**2. Le catalogue cachait la borne.** `_manifest_to_dict` ne publiait la
description d'un paramètre que s'il était `required`, sémantique, `pattern`é ou
ID-like. `max_results` n'est aucun des quatre, et la contrainte `maximum`
n'était transmise dans aucun cas. Vérifié au runtime sur l'image de production :

```
ce que le planner reçoit : {"name": "max_results", "type": "integer", "required": false}
ce que le manifeste déclare : maximum=10  (settings.emails_tool_default_max_results)
```

Le modèle obéissait à la seule instruction qu'il avait, contre une borne qu'il
n'avait aucun moyen de connaître. **Une borne appliquée mais non publiée n'est
pas un contrat, c'est un piège.**

**3. Le verdict était consultatif à l'exécution, prescriptif à la réponse.**
`route_from_planner` ne lit jamais `is_valid` : le plan rejeté part au
`task_orchestrator` inchangé, l'outil écrête lui-même (`get_emails_limit_capped
20 → 10`) et réussit. Le verdict ne bloque rien — mais depuis v1.27.3
`summarize_plan_blockers` en déduisait « bloqué » pour la seule raison que
`is_valid` valait `False`, et la directive `response_directive_plan_blocked`
ordonnait au modèle d'annoncer un échec. Le commentaire du code portait
l'hypothèse fausse : *« the turn ran on anyway »*, les outils « retournent
vide ». Vrai du cas fondateur (scopes OAuth manquants), faux d'une contrainte
écrêtable.

Périmètre : 5 domaines sur 8 plafonnés sous la cible du prompt en production
(emails, contacts, drive, places, tasks à 10 ; calendar à 25 passait, ce qui
explique que « mes 3 prochains rendez-vous » ne déclenchait rien), et ~30 sites
`add_error` dans le validateur pouvant chacun produire la même fausse réponse.

## Décision

**Trois correctifs, chacun à sa racine, aucun ne suffisant seul.**

### D1a — le catalogue publie ce que le validateur applique

`_manifest_to_dict` ajoute `min` / `max` sur tout paramètre déclarant une
contrainte numérique, dans la forme compacte déjà utilisée pour `pattern`.
Deux clés par paramètre borné : le coût en tokens est marginal, l'asymétrie
disparaît. Les valeurs non numériques (contrainte mal seedée) ne sont pas
publiées.

### D1b — le prompt cesse de porter un nombre

« 20–50 » est remplacé par `{semantic_broad_batch}`, **le setting qui existait
déjà** (`planner_semantic_broad_batch`, défaut 25) et que l'autocorrect du
semantic-leak utilisait de son côté. Une seule source de vérité au lieu de deux
nombres pouvant diverger. Le prompt subordonne explicitement la cible à la
borne publiée : *« NEVER exceed the `max` […] those are hard limits enforced
before execution, not suggestions »*.

### D1c — l'écrêtage est déterministe, pas espéré

Un prompt correct reste une instruction à un modèle non déterministe.
`services/planner/parameter_bounds.py` ramène tout paramètre hors bornes dans
ses bornes au moment où `_build_plan` construit l'étape — même doctrine que
l'auto-correction `for_each_max` déjà présente au même endroit : *corriger ce
qui est mécaniquement corrigible, le logger, et ne jamais perdre un tour pour
ça*. Le plan dit alors ce que l'outil ferait de toute façon, et le verdict ne
porte plus un défaut déjà réparé.

Ne sont **pas** écrêtés, parce que les réparer inventerait une intention :
`pattern`, `enum`, `min_length`/`max_length`, les types incorrects, les
références `$steps`, les templates Jinja, les booléens (`isinstance(True, int)`
est vrai en Python), et les bornes incohérentes (`minimum > maximum`, défaut de
seeding). Le validateur doit continuer à les voir.

Défaut de la même famille corrigé au passage, **armé en production** (`PLANNER_
SEMANTIC_LEAK_MODE=autocorrect`) : l'autocorrect du semantic-leak écrivait
`max_results = broad_batch` sans consulter le manifeste — le validateur aurait
donc lui-même produit la `CONSTRAINT_VIOLATION` qu'il rapporte. Il passe par le
même écrêtage.

### D2 — un verdict ne devient un échec qu'à défaut d'exécution

`summarize_plan_blockers` prend désormais l'ensemble des outils qui ont
réellement produit. Une capacité qui a tourné n'est jamais déclarée bloquée ;
un blocage de niveau plan (`tool_name=None`) est tu dès que quoi que ce soit a
produit. La source est `execution_plan.steps` × `completed_steps` — le seul
enregistrement de ce que le tour a fait (les expansions FOR_EACH sont agrégées
par l'exécuteur sous le `step_id` d'origine, la correspondance reste totale).

Un pas de trois cas, tous épinglés par des tests :

| verdict | exécution | directive |
|---|---|---|
| invalide | l'outil a produit | **aucune** (le défaut du jour) |
| invalide | l'outil a échoué | émise (cas fondateur ADR-182) |
| invalide | l'outil n'a pas tourné | émise (cas fondateur ADR-182) |

Le défaut par défaut est « émettre » : un état absent ou revenu déformé d'un
aller-retour msgpack (reprise HITL, tour ReAct) rend un ensemble vide et
restaure exactement le comportement antérieur. Jamais l'inverse.

Enfin la directive traite le tour partiel : une capacité bloquée pendant qu'une
autre produit ne doit plus être annoncée comme un échec total — *« a partial
result announced as a total failure is itself a false diagnosis »*.

## Conséquences

- Une contrainte de manifeste n'est plus applicable sans être publiée : le
  producteur du plan et son juge lisent la même source, qui est le
  paramétrage (`settings.*_tool_default_max_results`).
- `CONSTRAINT_VIOLATION` de type borne devient structurellement impossible sur
  un paramètre déclaré — l'écrêtage précède la validation.
- Le contrat du validateur est explicite : son verdict classe, il ne prononce
  pas d'échec. Ce qui prononce l'échec, c'est l'absence de résultat.
- Métrique `planner_parameter_bounds_corrections_total{bound}` : un débit
  soutenu signale une instruction de prompt qui a débordé une borne configurée.

## Alternatives écartées

- **Faire bloquer le validateur** (rendre `is_valid` prescriptif à
  l'exécution) : régression majeure et immédiate — les plans invalides du jour
  réussissaient (dix emails livrés) ; les bloquer aurait transformé une réponse
  fausse en absence de réponse.
- **Une sévérité « réparable » dans `ValidationResult`** : catégorise le défaut
  au lieu de le supprimer, et impose quand même la réparation.
- **Relever les caps à 20–50 pour suivre le prompt** : déplace le nombre en dur
  d'un fichier à l'autre, ne dit rien pour `weather` (max 5) ou `health`
  (max 14), et laisse le planner aveugle.
- **Ne corriger que D2** : la réponse cesse de mentir, mais l'utilisateur
  continue de recevoir 10 emails quand il en demande 3, et chaque tour reste
  compté comme un plan rejeté dans le dashboard 07.
- **Ne corriger que D1** : supprime le déclencheur mesuré, laisse intacte la
  classe — n'importe lequel des ~30 sites `add_error` reproduit la fausse
  réponse dès qu'un plan invalide s'exécute avec succès.
- **Publier toutes les contraintes au catalogue** (`min_length`, `enum`…) :
  coût en tokens sur chaque outil pour des contraintes que le planner ne peut
  pas exploiter aussi directement ; à reconsidérer si un défaut le motive.

## Vérification

- 15 230 tests unitaires verts, mypy strict (1038 modules), ruff, black.
- 79 tests ciblés : bornes du catalogue, écrêtage (types, degradation,
  non-mutation, bornes incohérentes), `executed_tool_names`, filtrage des
  blockers, directive de bout en bout, prompt paramétré.
- Preuve runtime dans le conteneur (`lia-api-dev`, source montée) : entrée de
  catalogue `{"name":"max_results",…,"max":10}`, écrêtage 20/25/50 → 10, et la
  chaîne complète — verdict invalide + étape ayant produit → directive vide ;
  verdict invalide + rien produit → directive émise.
- La garde `test_prompt_cache_hygiene` a été honorée : `semantic_broad_batch`
  est déclaré dans `ALLOWED_BEFORE_MARKER` au même titre que `max_actions`
  (valeur invariante par déploiement, ne fragmente pas le préfixe caché).

## Amendement 2026-10-13 — un scope Google ne juge que le fournisseur qu'il décrit (RC1.1)

**Constat.** Les outils multi-fournisseurs du catalogue (e-mail, agenda,
contacts, tâches) déclarent les scopes de leur implémentation GOOGLE. Le
validateur de plan et le contournement par skill les comparaient aux scopes
accordés par le compte, quel que soit son fournisseur : chaque étape e-mail,
contacts ou agenda d'un compte Outlook ou iCloud était jugée `UNAUTHORIZED`
(16 fois en sept jours sur un compte de production, relevé le 2026-10-07), et
un skill retirait ces étapes de son plan. Le verdict atteignait la réponse en
« capacité non connectée », à propos d'une boîte qui venait de répondre dans le
même tour.

**Décision.**

- **Le fournisseur d'une étape est lu là où il se décide.** Une CLASSE
  d'outil qui sert une catégorie fonctionnelle (`functional_category`) tourne
  sur le connecteur ACTIF de cette catégorie (`provider_resolver`).
  `agents/tools/connector_requirements.py` dérive nom d'outil → catégorie en
  parcourant les classes concrètes de `ConnectorTool` : aucune table tenue à la
  main, rien d'inscrit dans un constructeur (les outils de libellés sont
  construits par appel). Une garde exige que chaque manifeste à scopes soit
  nommé par une classe, ou déclaré propre à Google avec sa raison
  (`set_vacation_responder_tool`) : une classe dont le nom manquerait son
  manifeste remettrait le contrôle en silence.
- **Un seul prédicat, `ungranted_scopes`**, lu par le validateur et par le
  contournement par skill. Aucun scope n'est dû quand un autre fournisseur que
  Google sert la catégorie. Le contrôle demeure pour un outil lié à Google
  (libellés, filtres, Drive) et pour une catégorie sans aucun fournisseur
  actif : « connectez-en un » est alors la réponse honnête (le cas du
  2026-07-30).
- **Les connecteurs actifs sont ceux de la REQUÊTE**
  (`core.context.active_connector_types_ctx`). `AgentService` le pose à côté
  de la directive, depuis les lignes qui accordent les scopes du tour : un
  connecteur iCloud n'accorde aucun scope mais sert sa catégorie. Hors
  requête, rien n'est affirmé, et l'exécution, qui résout le fournisseur, est
  l'autorité : la règle de cet ADR, un verdict ne vaut pas échec, appliquée au
  cas où le verdict ne sait pas contre quoi il juge.

**Non traité, dit.** RC1.2 (`plan_blockers` garde le verdict d'une étape qui
a tourné puis échoué) et RC2.1 (le catalogue propose aux comptes sans Gmail
les outils liés à Gmail) restent ouverts ; RC1.1 en était le déclencheur le
plus fréquent. Traités le 2026-10-14 (amendement suivant).

**Preuves.** `tests/unit/domains/agents/tools/test_connector_requirements.py`
(le prédicat et la garde de complétude),
`tests/unit/domains/agents/orchestration/test_validator_provider_scopes.py`,
`tests/unit/domains/agents/services/test_skill_bypass_strategy.py::TestAStepAnotherProviderServes`,
`test_conversation_orchestrator.py` (un connecteur iCloud sans scope est nommé).

## Amendement 2026-10-14 — une capacité qui a tourné n'est jamais « bloquée », et une capacité que rien ne sert n'est pas proposée (RC1.2, RC2.1)

**Constats** (production 2026-10-07, compte Outlook).

- **RC1.2.** `plan_blockers.executed_tool_names` ne comptait une étape comme
  exécutée que si elle n'avait PAS échoué. La réponse à un e-mail avait échoué
  sur sa propre référence, et son verdict `UNAUTHORIZED` restait un
  « blocage ». La directive « plan bloqué », marquée autoritaire, disait « non
  connectée ». Dans le même temps, la directive d'échecs, qui portait l'échec
  réel, interdisait de le dire. Deux canaux pour un seul fait.
- **RC2.1.** Le catalogue proposait les outils liés à Gmail (réglages,
  filtres, libellés) et à Drive à un compte qui n'avait ni l'un ni l'autre. La
  sélection a retenu `get_gmail_settings_tool` pour une question de courrier,
  et le tour a échoué alors que la boîte Outlook venait de répondre.

**Décision.**

- **Un fait, un canal** (`attempted_tool_names`).
  - Une étape compte dès que l'orchestrateur a rangé une issue pour elle, sous
    son id ou sous celui d'un élément FOR_EACH. Peu importe que cette issue
    soit des données, une réponse vide ou un échec typé.
  - Le verdict ne parle plus que pour ce qui n'a jamais tourné. L'échec d'une
    étape tentée passe par la seule directive d'échecs (ADR-303).
  - Le cas du 2026-08-17 (relais refusé) y reste dit : cette directive lit
    `success=False`.
- **« Aucun connecteur actif » devient un code typé, que la directive d'échecs
  explique.**
  - `ToolErrorCode.CONNECTOR_NOT_ACTIVATED` remplace les chaînes libres
    `connector_not_activated` et `category_not_activated`. L'exécuteur les
    dégradait en `UNKNOWN` avant qu'elles n'atteignent la directive. Les
    quatre exécuteurs de brouillons qui renvoyaient encore la première le
    portent aussi, et c'est la carte d'exécution qui le dit (ADR-303,
    amendement 2026-10-14).
  - La directive dit qu'aucun connecteur du compte de la personne ne sert
    cette capacité : le dire une fois, et indiquer que les réglages des
    connecteurs le corrigent. Cela ne dit rien des données d'autrui.
  - Sa règle 2 (« ne jamais dire non connecté ») nomme cette seule exception.
  - La réponse juste du 2026-07-30 et du 2026-10-07 à 18:13 (« aucun service
    de courrier n'est connecté ») survit donc sans la directive « bloqué ».
- **Le code voyage dans les deux modes.** En ReAct, le corps du message
  d'outil est la prose de l'outil. Le code d'un échec déclaré voyage donc À
  CÔTÉ, sur `ToolMessage.response_metadata` : aucun adaptateur ne l'envoie au
  fournisseur, et le checkpoint le conserve. La directive le lit. Avant, tout
  échec ReAct y arrivait en `UNKNOWN`.
- **Rien ne propose un outil qui ne peut pas tourner** (la règle d'ADR-249,
  appliquée aux connecteurs).
  - Un outil lié à UN fournisseur (sans catégorie, sur un connecteur que la
    personne doit connecter) n'est proposé qu'à un compte dont un connecteur
    ACTIF de ce type le ferait tourner (`unconnected_tool_names`).
  - La liste est dérivée des classes, comme pour RC1.1.
    `PROVIDER_BOUND_WITHOUT_A_CLASS` déclare le seul outil sans classe, la
    réponse automatique de Gmail, sous la même garde.
  - Un outil de catégorie reste proposé : son « connectez un fournisseur » est
    la réponse honnête.
  - Un connecteur sans clé, ou à clé de plateforme, appartient à l'instance
    (ADR-307) et n'est jamais masqué.
  - Deux lecteurs : le catalogue du tour (`AgentService`, où lisent le
    routeur, le planificateur, ReAct et l'initiative), et la voix
    (`available_live_tools(user_id=…)`, lu par l'appel sortant, le rappel du
    fournisseur, la mise en place et la porte d'outils du Live direct).
  - Hors requête, rien n'est masqué.
  - Une ligne héritée `GMAIL` ne sert pas ces outils : leurs identifiants sont
    lus par type exact.

**Mesuré** (base de dev, 2026-10-14, sans appel de modèle).

- Compte Gmail, Google entièrement connecté : 311 outils proposés sur 311.
- Compte Outlook, Outlook et agenda en erreur, contacts et tâches actifs : 297
  outils proposés sur 311. L'ensemble masqué compte 17 outils liés à Gmail et
  à Drive : 14 ont une entrée au catalogue, d'où les 14 retirés ; les 3
  autres (`delete_file_direct_tool`, `delete_file_tool`,
  `delete_label_direct_tool`) n'en ont pas.
- La directive d'échecs passe d'environ 487 à 546 jetons pour un échec. Le
  plafond anti-emballement de son test passe de 500 à 600, la mesure écrite
  dans le test.

**Non traité, dit.** Les outils à clé personnelle (Brave, Perplexity,
OpenWeatherMap) et Hue sont construits à l'appel, avec leur nom. Ils restent
proposés sans leur connecteur ; leur échec est désormais typé
`CONNECTOR_NOT_ACTIVATED`, que la directive explique.

**Preuves.** `tests/unit/domains/agents/services/test_plan_blockers.py`,
`tests/unit/domains/agents/nodes/test_response_plan_blocked_directive.py`
(rejeux b148e908, 18:13 et 2ecc670c),
`tests/unit/domains/agents/tools/test_connector_not_activated_code.py`,
`tests/unit/domains/agents/tools/test_connector_requirements.py::TestATurnIsOfferedWhatItsConnectorsServe`,
`tests/unit/domains/agents/telephony/test_live_tools.py`,
`test_live_tools_router.py`, `tests/unit/domains/live/test_direct_mode.py`,
`tests/unit/domains/telephony/test_call_me_tool.py`.

## Amendement 2026-11-15 — une source que rien ne sert est dite au planificateur

**Constat** (qualification du mode automatique, [ADR-390](ADR-390-The-Automatic-Mode-Chooses-The-Engine-Per-Request.md),
compte de preuve dont les connecteurs Tâches et Agenda sont en erreur). Pour « quel jour
dois-je rapporter les livres à la médiathèque » et « quand dois-je m'occuper de la
voiture », l'analyse proposait le domaine des rappels à côté des tâches. Le
planificateur a pourtant planifié les tâches seules, sur tous les tirages pour la
première demande. Cet appel ne pouvait répondre que « aucun service n'est connecté »,
alors que le rappel tenait la réponse. Le planificateur ne pouvait pas le savoir : un
outil de catégorie reste proposé sans connecteur, et rien ne disait qu'il ne contient
rien.

**Décision.**

- L'outil de catégorie **reste proposé**. Quand la personne demande cette source, sa
  réponse « connectez un fournisseur » est la bonne (amendement du 2026-10-14).
- Le catalogue du tour dit, une fois, ce qu'il sait de la source : un outil dont la
  catégorie n'est servie par aucun connecteur actif du compte est proposé en **copie**
  portant cette catégorie (`ToolManifest.unserved_category`, posé par
  `services/turn_catalogue`). Le manifeste du registre, commun à tous les comptes,
  n'est jamais annoté.
- L'entrée du planificateur le publie (`connected: false`, `UNSERVED_SOURCE_KEY`), et
  son prompt dit ce que cela signifie : planifier cette source quand la demande la
  nomme, une autre source listée quand ce qui est demandé peut s'y trouver. Le modèle
  décide ; aucun domaine n'est câblé.
- On ne le dit que quand c'est certain (`unserved_categories`). Rien n'est dit hors
  requête, ni pour une catégorie qu'un membre sans clé peut servir comme défaut de
  l'instance (ADR-307). Une ligne héritée sert sa catégorie, comme la lit le résolveur.

**Mesuré.** Sur le compte de preuve, « quelles sont mes tâches ? » et « mes
rendez-vous de demain » appellent toujours leur outil et répondent honnêtement
qu'aucun service n'est connecté. L'effet sur E06 et E14 est dans la qualification
d'ADR-390.

**Preuves.** `tests/unit/domains/agents/tools/test_connector_requirements.py::TestASourceNobodyServesIsSaid`,
`tests/unit/domains/agents/services/test_turn_catalogue.py`,
`tests/unit/domains/agents/services/catalogue/test_catalogue_unserved_source.py`.

## Amendement 2026-11-06 — une borne se publie aussi à la personne, et ne refuse jamais une lecture

**Constat** (production 2026-11-06). L'extracteur écrit une mémoire de 495
caractères. Une personne y ajoute quelques mots dans ses réglages : cinq enregistrements répondent 422 (`content:string_too_long`), et
l'écran ne dit que « Erreur lors de la mise à jour ». La chronologie montre le coût
de ce silence : un désépinglage tenté à l'aveugle, une raison que rien n'avait donnée.

- **Le formulaire** n'affichait ni limite ni motif.
- **Le prompt d'extraction** ne disait rien de la borne, et `ExtractedMemory.content`
  était le seul écrivain à ne pas l'appliquer : il acceptait 700 caractères, ou une
  chaîne vide sur un `update`.
- **Les journaux** ne disaient rien : un 422 est répondu avant tout gestionnaire, et
  `request_completed` reste sous le niveau de production. Seul
  `validation_errors_total` portait le fait.
- **`MemoryResponse` héritait de la borne d'écriture.** Une seule ligne de 501
  caractères levait à la projection, donc un 500 sur la liste entière et sur l'export.

**Décision.**

- **Le producteur d'une valeur peut être une personne.** Ce qu'un validateur refuse,
  le formulaire qui remplit le champ le lit. `MemoryListResponse.limits` publie les
  bornes, et `MemoryFormFields` compte, nomme le dépassement et retient l'envoi.
- **Compter comme le validateur.** Pydantic compte des points de code, `String.length`
  des unités UTF-16 : un compteur qui diffère refuse à tort, et un compte est exact ou
  n'existe pas (ADR-185).
- **Le prompt lit la borne qu'on lui applique** par placeholder, et `ExtractedMemory`
  l'applique à son tour. Un fait trop long est refusé et dit
  (`memory_item_validation_failed`) : le couper le déformerait, et rien ne le
  répare sans inventer.
- **Une borne d'écriture ne refuse jamais une lecture.** `MemoryResponse` déclare de
  nouveau `content` sans ses bornes dans `MemoryStored`, que lisent aussi les aperçus
  de l'assistant : ce que la base contient se montre et se corrige. Baisser
  `MEMORY_CONTENT_MAX_CHARS` laisse des lignes plus longues derrière soi, et elles
  restent lisibles.
- **Seul un texte qui serait stocké peut refuser une action** : un `delete` ne lit que
  son id, et un `update` au contenu vide garde son texte. Celui-ci écrivait un
  successeur vide.
- **Un refus laisse une ligne** : `request_validation_failed` dit le type d'erreur et le
  nombre d'erreurs, jamais la valeur. Le champ n'est nommé que si le code a écrit ce
  nom : à un niveau sous sa source, jamais pour un `extra_forbidden` ni pour un nombre
  (la position d'un JSON mal formé, un index). Le reste sort en `<withheld>`, car `loc`
  porte aussi ce qu'un client a tapé (ADR-317). La règle tient parce que tout corps de
  requête est un modèle (`test_every_request_body_holds_declared_names`). Depuis le
  2026-11-07, `validation_errors_total` lit les mêmes noms : il prenait la feuille de
  `loc` telle quelle, et un libellé reste une série toute la rétention. Le formulaire
  dit de même un refus qu'il n'a pas pu prévoir (`memories.text_refused`).

**Preuves.** `tests/unit/domains/memories/test_text_bounds.py`,
`tests/unit/test_request_validation_log.py`,
`tests/integration/test_memory_management_update.py`,
`apps/web/src/lib/memories/__tests__/text-bounds.test.ts`,
`apps/web/e2e/smoke/settings-memory-bounds.spec.ts`.

## Amendement 2026-11-25 — chaque borne d'une réponse de modèle est dite, tolérée ou hors d'atteinte

**Constat** (production 2026-11-24). La consigne privée d'une fiche du Quartier des
langues était bornée à 1 200 caractères dans le seul schéma JSON ; le modèle en a
écrit de 1 724 à 1 904 et cinq fiches payées ont été refusées entières. Le `maxLength`
d'un schéma n'est pas lu par tous les modèles : une borne que le modèle ne lit pas
est une borne qu'il ne peut pas tenir.

**Décision.** `apps/api/tests/unit/test_model_output_bounds_guard.py` trouve chaque
schéma de réponse (le `response_schema` des prompts d'entraînement, chaque appel de la
porte des réponses structurées et de `ask_slot` dont le schéma est un nom, et les
modules qui transmettent un schéma, déclarés) et exige pour chaque borne une
déclaration : **dite** (le prompt rend `{paramètre}` et un `.format` lui passe la
constante ou le réglage égal à la borne), **dite plus serrée** (une valeur calculée,
avec sa raison), **tolérée** (une partie hors borne quitte la réponse ou est coupée,
jamais la réponse) ou **hors d'atteinte** (avec la raison). Une borne sans
déclaration, une déclaration périmée ou un appel de porte non déclaré font échouer la
garde, prouvée sur un schéma de démonstration. Elle ne garde aucune dette différée :
les treize bornes des discussions proactives, écrites en dur dans leurs schémas, sont
devenues des constantes de contrat `DISCUSSION_*` (jamais des réglages), lues par le
schéma et passées aux trois prompts par `discussion_llm._system_prompt`, avec le délai
d'un report trouvé en route. Les noms des paramètres sont lus dans tous les prompts :
chaque sens a le sien.

**Réparation mécanique** (décision du propriétaire, 2026-11-25). Un texte obligatoire
de l'entraînement au plus 25 % au-delà de sa borne garde ses phrases entières sous la
borne (`training/tolerant.prose_within`, journal `training_answer_parts_cut`, longueurs
seulement) ; au-delà, ou sans fin de phrase qui garde au moins la moitié, le refus
reste. Le schéma publié ne change pas.

## Amendement 2026-12-13 — une liste fermée se publie avec le sens de chaque valeur

Production, 13/12 à 02:07 : « 3 films à l'affiche au cinéma » ; le planificateur écrit
`list_cinema_films_tool(view='now_showing')`, le validateur voit `CONSTRAINT_VIOLATION`,
le plan s'exécute (D2 : un verdict n'est pas un échec), l'outil refuse en 6 ms. Le §2
avait publié les bornes, puis l'enum ; la description d'un paramètre optionnel restait
coupée : le planificateur lisait `view`, son type et ses six codes, sans les mots qui
disent qu'« à l'affiche » s'écrit `all`, et recopiait la prose de l'outil. Rejoué sur les
vrais nœuds routeur et planificateur, avec les créneaux de la production et l'horloge
figée : 19 plans sur 20 refusés sans la description, aucun avec. Rejoué sur le code livré
(mêmes nœuds, mêmes créneaux, 20 plans) : 20 `view='all'`, aucun refus du validateur.

**Décision.**

- Le planificateur lit **chaque** description de paramètre (`_compact_parameter`) :
  +6,2 % de jetons sur le catalogue natif complet (131 865 → 140 005), qu'aucun appel
  ne lit en entier puisque le catalogue est filtré par domaine.
- L'initiative lit chaque liste fermée d'au plus `CLOSED_LIST_NAMEABLE_MAX` valeurs,
  avec ses valeurs et sa description entière (`_parameter_line`) : elle n'en montrait
  que 3 sur 58 ; +2 237 jetons si l'on rendait tout le catalogue éligible, borne haute.
- Une liste fermée nomme chacune de ses valeurs dans sa description ; au-delà de
  `CLOSED_LIST_NAMEABLE_MAX` valeurs, un vocabulaire d'identifiants (pays, langues) dit
  quel code il porte. Garde `test_closed_list_meanings.py`, sur tout le catalogue
  natif. La liste fermée d'un paramètre se lit en un seul endroit :
  `registry/closed_lists.closed_values`.
- Le garde tient le NOM, la revue le SENS. Quatre vocabulaires nommaient leurs codes
  sans les définir et ont reçu le leur, chacun à une source unique lue par le manifeste
  ET le schéma `@tool` : les vues Stream (`media/stream_models.STREAM_VIEW_MEANINGS`,
  lu aussi par le prompt de recherche en langage courant), les colonnes du tableau de
  travail (`workboard/constants.TICKET_STATUS_MEANINGS`), les familles de mémoire
  (`MEMORY_CATEGORY_MEANINGS`), le statut `waiting` du journal d'activité. Les formats
  de document se nomment par leur extension.

**Ce qui ne change pas.** Un plan rejeté s'exécute toujours (D2). Mesuré : une seule
erreur structurelle de plan en sept jours de production, celle-ci ; un filet de
re-planification n'est pas justifié par la fréquence.

## Amendement 2026-12-25 — les règles de boucle ne demandent que ce qu'un plan peut tenir

**Le constat.** Les règles `for_each` du validateur (`orchestration/for_each_rules.py`)
réclamaient des plans impossibles, et chacune finissait en plans refusés puis en question à la
personne. « Tous » y était comparé à une copie de sa constante restée sur une ancienne valeur :
depuis la v1.27.7, toute boucle sur « tous mes… » se voyait demander un plafond que le schéma
refuse. Un nombre au-delà de la borne du schéma était réclamé tel quel. Plusieurs appels d'un même
outil après la même étape passaient pour une boucle écrite à la main, même quand ils lisaient la
même donnée (le PDF et le tableur d'un seul jeu), et la correction devinait la collection à
parcourir d'après le nom de l'étape. Une boucle dont aucune étape ne renvoie la liste, elle,
passait.

**Décision.**

- « Tous » a UNE valeur (`core.constants.CARDINALITY_ALL`) et ne demande aucun plafond ; un nombre
  demandé n'exige jamais plus que `settings.for_each_max_hard_limit`.
- Une boucle est refusée quand elle ne peut pas tourner (aucune AUTRE étape du plan ne renvoie ce
  qu'elle nomme) ou quand ses paramètres lisent toujours le même élément.
- Des appels répétés ne sont une itération que si chacun lit un élément différent de la même
  collection, ou si ce sont les mêmes appels.
- Une correction ne nomme que des collections que le plan produit vraiment
  (`plan_predicates.iterable_collections_of_step`, lue dans les manifestes) ; ses mots sont du texte
  de prompt (`semantic_validator_lines`, lus par `validator_lines`).
- `test_for_each_rules_are_satisfiable.py` juge une correction à ce qu'elle doit produire :
  appliquée, le plan est accepté.

## Amendment 2026-12-26 — the ReAct loop reads the manifest's bounds in the schema it binds

**Measured** in production on 2026-12-26: three `drive_list_limit_capped` warnings, all three in
ReAct turns. The planner reads a tool's manifest, which states its real cap, and its plans are
clamped to it. The ReAct loop binds the callable's schema, never the manifest
([ADR-286](ADR-286-Tool-Result-Projected-Per-Item-Under-A-Token-Budget.md)): the bound reached it
only as words of a docstring, written once and left behind. `get_files_tool` said « max 50 »
where the tool caps at `drive_tool_default_max_results`, and the loop asked for exactly 50, three
times.

**Decision.**

- **One door publishes the manifest's bounds in the schema the loop binds**
  (`registry/bound_projection.native_bound_schema`, applied by `ReactToolWrapper.tool_call_schema`):
  every `minimum`, `maximum`, `min_length` and `max_length` a parameter's manifest declares, under
  its JSON Schema keyword for the parameter's type, inside the non-null branch of an optional
  parameter or beside a local `$ref`. A bound the callable already states wins; an MCP tool is
  left as its server describes it.
- **A tool's words state no bound of their own**: the three docstrings that gave a maximum
  (Drive, contacts, places) now say that the published maximum is also the default.
- **A repaired value is no defect** (the rule « what is mechanically repairable is repaired »):
  the clamps of ten tools (`*_limit_capped`, `get_emails_batch_capped`), the planner's repairs
  (`planner_parameters_repaired`), a parameter the tool never declared and the input admission
  leaves out (`tool_hallucinated_params_stripped`), and a source no offered tool serves
  (`catalogue_source_gaps`, amendment 2026-11-15) log at INFO. Each repair is still logged and
  counted.

**Guard.** `tests/unit/domains/agents/registry/test_bounds_reach_the_loop_guard.py`: every bound
every manifest declares is in the loop's schema, and a number a tool's words give as a
parameter's maximum or minimum is the manifest's. Unit cases in `test_bound_projection.py`.
