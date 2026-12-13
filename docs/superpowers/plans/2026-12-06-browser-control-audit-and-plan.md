# Contrôle du navigateur — audit, validation factuelle et plan de lots (06/12/2026)

Document de reprise : tout ce qu'une nouvelle session doit savoir pour continuer sans perte.
Rien n'a été codé dans le dépôt ; seul ce document y a été ajouté (non commité).

## 0. Reprendre ici

- **État** : audit complet, puis validation factuelle sur le moteur de production (Chromium Debian
  156 dans `lia-api-dev`) et sur 11 vrais sites. Pistes Playwright MCP et Playwright CLI étudiées et
  mesurées. Plan en 9 lots arrêté. **Aucun lot commencé.**
- **Décisions attendues du propriétaire** (détail et recommandations en §6) : Q1 (confirmation des
  engagements), Q2 (cookies : refuser par défaut), Q3 (conteneur dédié), Q4 (budget d'évaluation
  payante), Q5 (sites avec compte et CAPTCHA : « prise en main »), Q6 (envoi de fichiers de la
  personne). Les lots 0, 1, 2, 3, 4, 6 et 7 n'en dépendent pas (sauf Q2 pour le défaut du lot 3) :
  **le lot 0 peut démarrer dès le feu vert**.
- **Objectif du propriétaire** : l'agent fait de manière autonome des recherches ou des actions sur un
  site (navigation, saisie, composants), seul ou dans une demande complexe en plusieurs étapes.
- **Sondes réutilisables** (copie durable) : `C:\Users\jgouv\LIA-sauvegardes\2026-12-06_audit-navigateur\`
  (scripts + résultats JSONL + `LISEZMOI.txt`). Le dossier temporaire de la session d'origine peut
  avoir disparu.
- **Mémoire** : `project_browser_audit_2026_12_06.md` et `reference_playwright_browser_facts_2026_12_06.md`.
- **Directives du propriétaire appliquées** (à respecter dans l'exécution) :
  - jamais retirer au modèle du contexte qu'il lit pour économiser → différentiels, pas d'effacement
    d'historique (`feedback_never_trade_context_for_cost`) ;
  - juste milieu moyen, raisonner par mécanismes, jamais par modèle ;
  - avertir à chaque choix de conception touché (ADR-059 décisions 1 et 2, cookies, politique de
    mutation) ;
  - toute mesure payante : budget annoncé et validé avant ;
  - aucune action git ; tests dans Docker dev ; un défaut identifié se corrige dans le lot.

## 1. Périmètre et méthode

Fichiers audités (~4 200 lignes) : `apps/api/src/infrastructure/browser/` (`accessibility.py`,
`session.py`, `security.py`, `pool.py`, `coordination.py`, `errors.py`, `models.py`),
`domains/agents/tools/browser_tools.py`, `tools/react_runner*.py`, `prompts/v1/browser_agent_prompt.txt`,
`core/config/browser.py`, `core/constants.py` (BROWSER_*), `domains/agents/browser/catalogue_manifests.py`,
`graphs/browser_agent_builder.py`, `tools/browser_screenshot_store.py`, `api/browser_screenshot_card.py`,
`docs/technical/BROWSER_CONTROL.md`, `docs/architecture/ADR-059-Browser-Control.md`, tests associés,
`apps/web/src/components/chat/BrowserScreenshotOverlay.tsx`.

Sources externes : docstrings de Playwright 1.63.0 installé (source primaire), paquets npm officiels
`@playwright/mcp` 0.0.86 et `@playwright/cli` 0.1.25, code de `playwright-core@1.66.0-alpha-2026-11-18`.

Sondes : pages injectées (`set_content`), serveurs en boucle locale (127.0.0.1 « public »,
127.0.0.2 « interne »), puis 11 vrais sites ; toujours avec le code de LIA lui-même ; sur le Chromium
de l'hôte (chromium-1248) puis sur le Chromium Debian 156 de `lia-api-dev`.

## 2. Constats (avec preuve)

Gravité : P0 = action erronée ou faille ; P1 = fiabilité/sécurité importante ; P2 = efficacité ou
cohérence ; P3 = dette.

### Perception et ciblage

| ID | Grav. | Constat | Preuve |
|---|---|---|---|
| F1 | P0 | La ref est résolue par `get_by_role(rôle, nom).first` (sous-chaîne, casse ignorée) puis `page.locator(balise).first` | `accessibility.py:338-353` ; sonde : 3e « Ajouter au panier » → produit A ; « Sale » → « Wholesale prices » ; 2e champ sans libellé → 1er ; réel : 8 refs sur 68 (11,8 %, IC95 ≈ 6–22 %) |
| F2 | P0 | Refs positionnelles renumérotées à chaque action (ré-extraction) ; la « ref périmée » du prompt n'existe pas | `accessibility.py:317` |
| F3 | P0 | `compact_tree` retire banner/navigation/complementary/contentinfo dès la profondeur 1 et toute branche au-delà de `browser_accessibility_max_depth` (10) | `accessibility.py:202-207` ; réel : **1 à 33 éléments actionnables et 0 champ de saisie sur les 9 pages** ; aria : 89 à 1 347 actionnables, champs sur 7 pages sur 9 |
| F4 | P1 | Iframes invisibles | sonde ; `aria-ref` voit et clique dans l'iframe (`f1e2`) |
| F5 | P1 | `<select>` natif : `fill` échoue (« Element is not an <input>… »), clic sur l'option → délai dépassé ; le prompt prescrit `fill` sur `combobox` | sonde |
| F6 | P1 | Après clic/touche : attente de `domcontentloaded` déjà atteint → observation périmée | sonde SPA : 0,05 s, résultat absent ; attente liée à l'action : 1,2 s, résultat présent |
| F7 | P1→P2 | `networkidle` 10 s après chaque navigation (déconseillé par Playwright) | réel : 0,7–4,2 s (médiane 1,1 s) ; 10 s sur long-polling, balises, page 403 |
| F8 | P1 | Acceptation automatique des cookies par 26 sélecteurs à sous-chaîne, après chaque `navigate` | sonde : clique « Book now » sans bandeau ; réel : 6 bons, 1 faux (GitHub « Manage cookies »), 1 incertain (Allociné) |
| F9 | P1 | Tout nouvel onglet est fermé (`session.py:116-118`) ; le prompt (l. 100) promet l'inverse | lecture |
| F10 | P2 | `confirm()/alert()` rejetés en silence | sonde |
| F11 | P2 | `navigate` renvoie du texte sans refs ; sa docstring annonce l'arbre ; « Interactive elements: 0 » | `browser_tools.py:411-414` |
| F12 | P2 | Ni retour arrière ni dépliage ; « PageDown puis snapshot » n'atteint pas la partie tronquée | prompt l. 47, `accessibility.py:246` |
| F13 | P2 | `"[E12]"` ou `"e12"` refusés au lieu d'être normalisés | `_find_node_by_ref` |

### Sécurité

| ID | Grav. | Constat | Preuve |
|---|---|---|---|
| S1 | P0 | SSRF par redirection HTTP 3xx malgré `BROWSER_SSRF_ENFORCE=true` : `page.route` ET `context.route` ne voient que la 1re URL ; docstring SEC-032 fausse | doc Playwright + sonde (Debian) : `/secret` interne servi et lu. Les redirections meta/JS SONT déjà bloquées |
| S2 | P0 | 1re requête d'un popup hors `page.route` | doc + sonde : adresse interne atteinte |
| S3 | P1 | Rebinding DNS (Chromium re-résout), WebSockets non routés, service workers non bloqués | lecture + doc |
| S4 | P1 | `--no-sandbox` dans le conteneur qui détient les secrets (Playwright met déjà `chromium_sandbox=False` par défaut) | `pool.py:163`, ADR-059 |
| S5 | P1 | Politique `reversible` + raison « une soumission à un tiers exigerait son propre brouillon » (`catalogue.py:190-193`) alors que l'agent soumet des formulaires ; le prompt dit « structurellement interdit » pour mots de passe/cartes sans aucun code | lecture ; détecteur DOM validé (§3) |
| S6 | P2 | `accept_downloads` vaut true par défaut ; filtre « download dans l'URL » faux dans les deux sens | `security.py:222` |
| S7 | P2 | UA figée « Chrome/131 » vs moteur 156 (`sec-ch-ua` Chromium/156) ; script d'init : `navigator.webdriver` false → undefined | sonde |

### Coûts, latence

| ID | Grav. | Constat | Preuve |
|---|---|---|---|
| E1 | P1 | Chaque action renvoie l'instantané complet + le prompt impose un instantané de vérification | lecture |
| E2 | P1 | Budget du prompt écrit en dur (« 15 cycles », « cycle 12 ») ≠ réglage (50 pas = 24 tours) | prompt l. 55-56 ; ADR-184/284 |
| E3 | P2 | Pas de garde avant dépassement de fenêtre de contexte | `react_runner.py:481-491` |
| E4 | P2 | Deux extractions CDP par action | aria 25–33 ms vs 45–50 ms |
| E5 | P2 | Pillow sur la boucle d'événements (13 ms médiane, 23 ms p95 par action) ; capture attendue malgré « fire-and-forget » | `session.py:375-389`, `browser_tools.py:438` |

### Exploitation, dette

| ID | Grav. | Constat | Preuve |
|---|---|---|---|
| R1 | P1 | Verrou du pool tenu pendant Redis, `new_context`, navigation de reprise | `pool.py:235-328` ; sonde : autre utilisateur bloqué 3,47 s |
| R2 | P1 | Pas d'auto-guérison (`disconnected`, `crash`) | sonde : navigateur mort, pool « sain », 3/3 `TargetClosedError` |
| R3 | P1 | 1 session pour l'instance, gardée 300 s après la tâche → CAPACITY | sonde : 3 sessions inactives refusent la 4e |
| R4 | P2 | Un Chromium par worker (4 en prod), jamais arrêté | 480 Mo RSS au repos, 1,34 Go avec une page lourde (RSS cumulé) |
| R5 | P1 | Page gelée : `asyncio.wait_for(…, 5 s)` ne rend jamais la main (le `detach` CDP en `finally` attend un moteur de rendu gelé) → même le délai de l'étape (300–600 s) ne reprend pas la main | sonde : rien après 25 s ; `aria_snapshot(timeout=3 s)` échoue proprement en 3,0 s |
| R6 | P2 | Limite de navigations : « forced close » promis, refus perpétuel + horloge d'inactivité relancée | `config/browser.py:100-105` |
| R7 | P2 | Pas de `status="error"` structurel dans la boucle imbriquée (ADR-303) | `react_runner_admission.py` |
| R8 | P2 | PID 1 sans init en dev (`uvicorn`) ET en prod (`python -m src.serve` via `exec "$@"`, pas de `init:` en compose) → zombies Chromium | sonde : 2 zombies par fermeture |
| D1 | P2 | Seconde porte : nœud `browser_agent` (graphe générique) atteint par le repli hérité de l'orchestrateur, sans passe de clôture | `graph.py:550-559`, `task_orchestrator_node.py:255` |
| D2 | P3 | 5 manifestes de sous-outils jamais enregistrés | `catalogue_loader.py:259-265` |
| D3 | P3 | `BROWSER_SCREENSHOT_ENABLED` lu par personne ; commentaire `ENFORCE` « OFF » pour `True` ; doc 15/30/15000 vs 50/10/30000 | recherche |
| D4 | P3 | `alt` de repli anglais en dur | `BrowserScreenshotOverlay.tsx:54` |
| D5 | P2 | Aucun test avec un vrai navigateur | inventaire |

### Demandes en plusieurs étapes (vérifié le 06/12 vers 11 h, au regard de l'objectif)

Objectif rappelé par le propriétaire : l'agent doit pouvoir faire, de manière autonome, des
recherches ou des actions sur un site (navigation, saisie de champs, actions sur des composants),
seul ou au sein d'une demande complexe en plusieurs étapes.

| ID | Grav. | Constat | Preuve |
|---|---|---|---|
| M1 | P1 | Deux tâches navigateur d'un même tour lancées en parallèle (vague du pipeline, `asyncio.gather`) partagent la page unique de la session : les deux échouent. Le mode ReAct exécute l'outil seul (`react_execution._parallel_read`), mais le pipeline ignore `concurrency_safe` et `exclusive_scope` du manifeste | pool réel + Chromium Debian : `net::ERR_ABORTED` et « frame was detached » pour les deux tâches (sonde `v10_parallel_tasks.py`) |
| M2 | P1 | Le résultat d'une tâche navigateur n'alimente pas l'étape suivante : le manifeste annonce la sortie `content`, mais `structured_data` ne porte que `url`, `title`, `task` | vrai `ReferenceResolver` : `$steps.step_1.content` → `KeyError` (étape suivante en échec) |
| M3 | P1 | Transverse (tous les outils) : une référence insérée dans un texte et non résolue part telle quelle (`_format_resolved_value` journalise puis rend l'original) | « Résultat : $steps.step_1.content » reste littéral : un e-mail ou une note partirait avec le marqueur brut ; contraire à ADR-303 |

Ce qui est sain et à garder : isolation par conversation (`BrowserScope`), admission Redis atomique
et bien testée (`tests/integration/test_browser_pool_redis.py`), contenu externe enveloppé, passe de
clôture (ADR-083), vocabulaire de refus fermé, journaux sans PII, moteur Debian à jour à chaque build.

## 3. Validation factuelle (06/12 matin) — mesures et corrections

Trois affirmations du rapport de nuit étaient fausses ou exagérées et ont été corrigées :

1. **« −84 % de jetons »** : faux sur le réel. L'instantané Playwright complet pèse 6 k à 136 k jetons.
   Un format allégé budgété est indispensable (mesures §3.2).
2. **« networkidle = +10 s par page »** : 0,7–4,2 s en réel. Garder `networkidle` plafonné à 3 s après
   navigation ; l'attente liée à l'action ne sert qu'après une action.
3. **Cookies** : supprimer l'automatisme coûte un aller-retour LLM sur la plupart des sites ; la voie
   sûre ne couvre que 3 sites à bandeau sur 8 → hybride (voie sûre + modèle en relais).

Deux défauts nouveaux : R5 (page gelée) et R8 (zombies).

### 3.1 Corpus réel (11 sites, Chromium Debian, réglages exacts de LIA)

Decathlon et SNCF Connect : 403 (anti-bot). 9 pages chargées :

| Page | LIA : jetons / refs / champs | aria complet : jetons / refs / champs / iframes | refs LIA justes/fausses | networkidle | Diff après saisie (car.) / page | Clic cookies actuel |
|---|---|---|---|---|---|---|
| wikipedia Tour Eiffel | 134 / 5 / 0 | 135 636 / 4 120 / 2 / 0 | 3 / 1 | 0,6 s | 4 504 / 537 823 | aucun |
| lemonde.fr | 1 299 / 33 / 0 | 26 894 / 1 016 / 0 / 1 | 22 / 2 | 1,1 s | — | « Accepter » |
| leboncoin recherche | 620 / 2 / 0 | 23 405 / 871 / 2 / 0 | 1 / 1 | 2,1 s | 1 953 / 120 880 | « Accepter » |
| ikea recherche | 955 / 31 / 0 | 38 650 / 1 683 / 1 / 0 | 17 / 4 | 1,2 s | 369 / 150 033 | « Accepter » |
| service-public.fr | 617 / 15 / 0 | 6 319 / 310 / 1 / 0 | 8 / 0 | 1,1 s | 618 / 24 497 | « Accepter » |
| github playwright | 107 / 2 / 0 | 18 200 / 864 / 2 / 0 | 1 / 0 | 1,2 s | 326 / 73 212 | **« Manage cookies »** |
| allocine | 262 / 4 / 0 | 27 507 / 1 410 / 0 / 0 | 3 / 0 | 1,4 s | — | 1er bouton de consentement (incertain) |
| booking | 197 / 6 / 0 | 46 571 / 1 469 / 1 / 1 | 4 / 0 | 4,3 s | 0 / 155 739 | « Accepter » |
| nike recherche | 83 / 1 / 0 | 17 292 / 738 / 1 / 0 | 1 / 0 | 2,3 s | 6 505 / 66 003 | « Tout accepter » |

Bruit entre deux instantanés espacés de 3 s sans action : 0 ligne sur les 9 pages.

### 3.2 Représentations budgétées (jetons, 9 pages)

Aujourd'hui (texte de `navigate` + instantané) : médiane ≈ 3,3 k (texte 3 004, instantané 262).

| Page | aujourd'hui texte / instantané | complet | allégé + URL | allégé + URL + listes ≤ 12 | **allégé sans URL, listes ≤ 12** (refs, champs) |
|---|---|---|---|---|---|
| wikipedia | 31 672 / 134 | 135 636 | 98 003 | 79 735 | 53 156 (1 347, 2) |
| lemonde | 4 610 / 1 334 | 27 007 | 14 177 | 12 912 | 7 487 (186, 0) |
| leboncoin | 437 / 620 | 23 327 | 15 215 | 10 152 | 7 155 (242, 2) |
| ikea | 3 840 / 955 | 38 444 | 18 739 | 18 639 | 12 692 (266, 1) |
| service-public | 448 / 617 | 6 319 | 4 782 | 4 782 | 2 969 (89, 1) |
| github | 2 530 / 107 | 18 210 | 12 057 | 11 998 | 7 435 (232, 1) |
| allocine | 3 004 / 262 | 27 507 | 12 861 | 9 735 | 6 005 (205, 0) |
| booking | 3 394 / 197 | 47 312 | 18 003 | 16 568 | 10 598 (220, 1) |
| nike | 649 / 83 | 17 291 | 14 167 | 14 167 | 8 393 (320, 1) |

Format allégé = lignes actionnables + titres + repères (landmarks) + texte tronqué à 100 caractères
+ listes repliées au-delà de 12 éléments (« … N more items (expand with ref=…) ») ; URL à la demande.
Médiane 7,5 k (×2,3 vs aujourd'hui) — le prix de voir.

Effet sur une tâche, à trajectoire identique (médianes mesurées ; prompt 3 200, message IA 80) :

| Forme | aujourd'hui | proposé |
|---|---|---|
| 1 page, 4 actions | 81 430 jetons / 11 appels | 59 465 / 6 (−27 %) |
| 3 pages, 1 action chacune | 134 084 / 13 | 115 391 / 7 (−14 %) |
| 5 pages, 2 actions chacune | 505 010 / 31 | 409 940 / 16 (−19 %) |

Limite : aujourd'hui l'agent est presque aveugle, donc la « même trajectoire » est théorique ; le
coût par tâche RÉUSSIE exige Q4.

### 3.3 Attente après navigation (9 pages, 3 chargements chacune)

Attente liée aux requêtes (calme 300 ms, plafond 3 s) vs `networkidle` : gain 0,1–0,3 s en général,
≈ 1,1 s sur Booking ; mais instantané incomplet au plafond (Booking : 1 066 refs vs 1 459).
→ Navigation : `networkidle` plafonné à 3 s (réglage). Action : attente liée à l'action (§4).

### 3.4 Matrice de redirections (Chromium Debian, 3 modes : nu / intercepteur LIA / correctif)

Correctif = `context.route` + pour les `document` : `route.fetch(max_redirects=0)`, jugement du
`Location` (urljoin + verdict) AVANT `route.fulfill`. Résultat : **20 cas sur 20 identiques au
navigateur nu** (301, 302, 303, 307, 308, relative, `//`, absolue, chaîne de 3 et 12, cookie posé
pendant la redirection conservé, gzip, PDF, POST 307 conservé `a=1`, POST→303→GET) ;
redirection vers 127.0.0.2 : **bloquée, aucune requête interne** (nu et LIA actuel : page interne
lue) ; `data:`/`file:` déjà refusés par Chromium ; meta/JS vers l'interne déjà bloqués par LIA
actuel ; surcoût 13,3 → 16,9 ms par document ; plafond natif de 20 redirections conservé
(`ERR_TOO_MANY_REDIRECTS` en chaîne 19 et 25) → aucun compteur maison nécessaire.

### 3.5 Consentement « sûr » (conteneur par attributs, libellé exact, refus d'abord)

IKEA « continuer sans accepter » ✓ fermé ; Nike « tout refuser » ✓ fermé ; Booking « refuser » cliqué
mais un dialogue reste ; Le Monde, leboncoin, Allociné : pas de libellé exact (le dialogue reste
visible au modèle dans l'instantané aria) ; service-public, GitHub : aucun conteneur détecté ;
Wikipédia : rien cliqué. **3 sur 8, aucun faux clic.**

### 3.6 Détecteur d'engagements (DOM, avant l'action)

Recherche GET → permis ; contact POST (nom, e-mail, message) → ENGAGEMENT ; formulaire JS avec
téléphone → ENGAGEMENT ; vols GET sans donnée personnelle → permis ; Entrée dans un champ d'un
formulaire POST → ENGAGEMENT ; mot de passe, `autocomplete=cc-number` → REFUS ; bouton
« Commander » hors formulaire → **non détecté (limite écrite)**.
Règle : `secret` si `type=password` ou `autocomplete` ∈ cc-*/current-password/new-password/
one-time-code ; engagement si l'action soumet un formulaire (bouton submit, input submit/image, ou
Entrée dans un champ) ET (méthode POST OU champ rempli de type email/tel/password/textarea), sauf
repère de recherche (`role=search`).

## 4. Playwright MCP 0.0.86 et Playwright CLI 0.1.25

- Enveloppes Microsoft (Apache-2.0) de `playwright-core@1.66.0-alpha-2026-11-18` ; code dans
  `coreBundle.js` (`waitForCompletion` l. ~66306, `_build` l. ~68268, `browser_find` l. ~69125,
  `Tab.navigate` l. ~67315).
- **MCP** : 25 outils ; **5 438 jetons de schéma par appel** (LIA : 515 pour 5 outils).
  `navigate` → 62–138 jetons + instantané en FICHIER (lien, illisible pour LIA) ; `browser_snapshot`
  explicite sans budget : 20–136 706 jetons ; `browser_type` : 27–37 jetons, aucune observation ;
  `browser_find` : 16–1 268 jetons. Navigation = DCL + `load` (5 s), parfois avant rendu (Booking
  20 jetons, IKEA 4 k vs 38 k). README : « not a security boundary » ; listes d'origines sans effet
  sur les redirections ; `browser_evaluate` et `browser_run_code_unsafe` dans le noyau ; popups
  gardés en onglets listés ; dialogue = « modal state » décrit ; image Docker lancée avec `--init`.
- **CLI** : pour agents de développement avec shell et fichiers (sessions, `snapshot <ref>`,
  `--depth`, `find`) ; inadapté au sous-agent de LIA ; bon outil pour tester l'UI de LIA en dev.
- **Verdict** : ne pas adopter comme moteur ; **porter** (Apache-2.0, attribution) :
  `waitForCompletion` (attendre 500 ms ; si navigation déclenchée → `load` ≤ 10 s ; sinon réponses
  des requêtes lancées par l'action ≤ 5 s puis 500 ms), `browser_find`, `snapshot(target, depth)`,
  `type(slowly, submit)`, `fill_form`, `select_option`, `navigate_back`, `tabs`, `handle_dialog`,
  `wait_for(text, text_gone, time)`, en-tête de page (URL, titre, statut HTTP non 2xx, plantage),
  sections « dialogue en attente » et « onglets ouverts », paramètre `element` (description lisible)
  pour la carte de confirmation.
- Ce que LIA garde et que l'amont n'a pas : budget + format allégé en ligne, différentiel après
  action, garde de redirection saut par saut, détection des engagements, captures pour
  l'utilisateur, registres.

## 5. Arbitrages retenus

1. Perception : `page.aria_snapshot(mode="ai")` + `page.locator("aria-ref=…")` remplacent
   l'extraction CDP (**ADR-059 décision 2 amendée**).
2. Format allégé budgété sous le plafond actuel (`BROWSER_AX_TREE_MAX_TOKENS` = 30 000, inchangé :
   rien de retiré par rapport à aujourd'hui), coupure annoncée, dépliage par ref, `find`, lecture du
   texte intégral à la demande (ce que `navigate` donne aujourd'hui).
3. Coûts sans retirer de contexte : différentiel après action, une observation par page, plus
   d'instantané de vérification, budget publié depuis le réglage, clôture sur fenêtre de contexte.
   **Écarté** : effacer les anciens résultats d'outils (`ClearToolUsesEdit`).
4. Réseau : correctif saut par saut (§3.4), `service_workers="block"`, `route_web_socket`,
   téléchargements refusés ; durable : conteneur + proxy filtrant (lot 8).
5. Cookies : voie rapide sûre + modèle en relais, annoncé dans l'observation (**comportement
   documenté changé** : refus d'abord, ce que le prompt dit déjà).
6. Exploitation : verrou sans I/O, auto-guérison, éviction LRU au lieu de CAPACITY, arrêt du
   navigateur inactif, tout appel de page borné, `init: true`.
7. Nettoyage : seconde porte (ADR courte), manifestes et réglages morts, docs et commentaires faux.

## 6. Décisions du propriétaire (tranchées le 06/12 à 11 h 14)

**Q1 = (a)** une confirmation par engagement ; **Q2 = refuser par défaut** ; **Q3 = oui** (conteneur
dédié) ; **Q4 = oui** (évaluation payante après le lot 4, ≈ 7 M de jetons d'entrée) ; **Q5 = (b)**
« prise en main » (lot 9, ADR propre) ; **Q6 = refuser maintenant**, permettre plus tard avec Q1.
Exécution demandée : tous les lots, en TDD, inline, revue adversariale à froid à chaque fin de lot.

### Rappel des options (au regard de l'objectif)

- **Q1 — Engagements** (envoyer un formulaire, réserver, commander, transmettre des données
  personnelles). Options : (a) autonome jusqu'à l'engagement, une carte de confirmation par
  engagement (site, bouton visé, valeurs saisies), puis le plan continue ; (b) idem, mais la
  personne peut pré-autoriser explicitement dans sa demande ; (c) aucune confirmation.
  **Recommandé : (a) maintenant, (b) après Q4, jamais (c)** (une injection dans une page pourrait
  déclencher un acte irréversible au nom de la personne). Sinon, corriger au minimum la raison de
  la politique (`REASON_USER_VISIBLE_CONTROL`). Bloque le lot 5 seul.
- **Q2 — Bandeaux cookies** : refuser par défaut (ce que dit déjà le prompt) ou accepter.
  **Recommandé : refuser par défaut** ; le modèle n'accepte que si le site bloque le contenu et que
  la tâche l'exige.
- **Q3 — Conteneur dédié** (ADR-059 D7) : `playwright run-server` (même version que le client
  Python 1.63 ; le Python n'a pas `launch_server`) + `connect()`, sandbox Chromium actif, sortie par
  proxy filtrant, un navigateur au lieu de quatre (mémoire du Pi, parallélisme).
  **Recommandé : oui, après les lots 1 à 7.**
- **Q4 — Budget d'évaluation payante** : 10 à 20 tâches réelles représentatives de l'objectif
  (recherche + filtres + extraction ; formulaire avec date, liste et autocomplétion ; composants ;
  chaîne « naviguer puis agir » ; comparaison de sites en parallèle) × 2 familles de modèles,
  avant/après, ≈ 7 M de jetons d'entrée estimés (5–15 M). **Recommandé : oui, après le lot 4** :
  seule mesure du taux de réussite et du coût par tâche réussie.
- **Q5 — Sites nécessitant un compte, et CAPTCHA** : aujourd'hui impossibles, et le plan les laisse
  impossibles (plus grand écart restant avec l'objectif). Options : (a) hors périmètre, l'agent
  s'arrête et le dit ; (b) « prise en main » : la personne se connecte ou résout le CAPTCHA
  elle-même dans une vue en direct du navigateur de LIA (LIA ne voit jamais le mot de passe),
  session conservée chiffrée par personne et par site, révocable, purgée à la suppression du
  compte ; (c) LIA saisit des identifiants stockés. **Recommandé : (b) comme projet suivant (ADR
  propre, back + front + mobile), (a) d'ici là, jamais (c).**
- **Q6 — Envoi de fichiers de la personne** (champ « joindre un CV ») : (a) refuser ; (b) permettre
  depuis ses pièces jointes, comme un engagement (carte de Q1). **Recommandé : (a) maintenant, (b)
  avec Q1.**

Décidés par moi (le comment), annoncés : une page par tâche et parallélisme borné (M1) ; résultat
exploitable par les étapes suivantes (M2) ; référence non résolue = étape refusée (M3,
**transverse : touche l'orchestration de tous les outils**).

## 7. Lots (ordre : 0 → 1 → 2 → 3 → 4 → 6 → 7, puis 5 après Q1 et 8 après Q3)

Chaque lot : tests rouges sur le vrai chemin d'abord ; fin = `task lint`, suites ciblées, revue
adversariale à froid, démarrage vérifié de `lia-api-dev`.

### Lot 0 — Socle de preuve
- Harnais pytest avec un vrai Chromium (hermétique : `set_content`, serveurs 127.0.0.1/127.0.0.2,
  résolveur injectable) ; corpus de pages (copies enregistrées de vraies pages + pages construites) ;
  tests rouges F1–F13, S1–S2, S5–S7, R1–R8, M1–M3.
- Oracle de jetons (`count_tokens`) et de latence ; valeurs de référence = §3.
- Tâche Taskfile + étape `ci.yml` (ADR-151) + `task test:markers` ; image CI à décider
  (officielle `mcr.microsoft.com/playwright/python:v1.63.0-noble`, comme l'e2e utilise l'image Node).

### Lot 1 — Réseau (P0)
- `context.route` + `service_workers="block"` ; documents saut par saut (§3.4) ; contrôle de l'URL
  finale ; `route_web_socket` (refus des hôtes non publics) ; `accept_downloads=False` ; retrait du
  filtre « download » ; résolveur injectable.
- Docstrings et commentaires vrais (SEC-032, `BROWSER_SSRF_ENFORCE_DEFAULT`) ; métrique
  `browser_request_blocked_total{reason}` + panneau (tableau 20).

### Lot 2 — Perception
- `aria_snapshot(mode="ai")` + `aria-ref` ; format allégé (§3.2) sous le plafond actuel, coupure
  annoncée ; `browser_snapshot(target, depth)` ; `browser_find(text|regex, max_results)` ; lecture du
  texte intégral (page ou région) à la demande ; `navigate` renvoie l'instantané allégé + en-tête
  (URL, titre, statut HTTP non 2xx, plantage).
- Refs : normalisation (crochets, casse), format `(?:f\d+)?e\d+`, ref absente (`count()==0`) =
  refus immédiat.
- Suppression : `accessibility.py`, `BROWSER_INTERACTIVE_ROLES`/`BROWSER_CONTENT_ROLES`,
  `BROWSER_ACCESSIBILITY_MAX_DEPTH` (config, gabarits, 4 `.env` vivants — noms seulement).
- Amendement ADR-059 (décision 2).

### Lot 3 — Actions et attentes
- `waitForCompletion` porté après chaque action ; navigation : `networkidle` plafonné à 3 s (réglage).
- Outils : `type(slowly, submit)`, `fill_form`, `select_option`, `navigate_back`, `tabs` (popups
  gardés et listés après contrôle réseau), dialogues en « dialogue en attente » + `handle_dialog`,
  `wait_for(text, text_gone, time)`, `hover` (menus) et `drag` (curseurs, glisser-déposer).
- Une page (onglet) par tâche navigateur dans le contexte de la conversation (cookies partagés),
  parallélisme borné par un réglage (défaut 2, mémoire du Pi), au-delà file d'attente ;
  `exclusive_scope` du manifeste respecté par l'exécuteur du pipeline comme garde-fou (M1).
- Champs secrets refusés ; contrôle de recouvrement avant clic (refus typé nommant l'élément qui
  masque) ; consentement hybride (§3.5) annoncé ; UA dérivée de `browser.version` ; retrait du script
  d'init ; délais par défaut sur le contexte ; attribution Apache-2.0 du code porté.
- Chaque nouvel outil : décorateurs de métriques et de limite (lambdas de réglages).

### Lot 4 — Boucle et coûts
- Différentiel après action (base liée à l'identité de la boucle ; instantané complet à chaque
  nouveau document ou nouvelle boucle) ; une observation par page ; plus d'instantané de vérification.
- Prompt réécrit : contrats d'outils réels, format des refs, `{browser_tool_rounds}` et
  `{browser_consolidation_round}` depuis `tool_rounds_for(settings.browser_react_max_iterations)`,
  langue via `get_language_name`, page courante injectée.
- Clôture sur fenêtre de contexte (`ClosingMiddleware`) ; middleware `status="error"` via
  `explicit_success` ; captures : Pillow en `asyncio.to_thread`, tâche détachée possédée et numérotée ;
  sous-outils sans `registry_updates` inutiles.
- Demandes en plusieurs étapes : `browser_task_tool` porte son résultat sous la sortie annoncée
  (`content`), plus les URL et champs extraits ; garde « chaque sortie déclarée d'un manifeste existe
  dans les `structured_data` de l'outil » (peut révéler d'autres outils : annoncer) ; une référence
  insérée non résolue refuse l'étape au lieu de partir littérale (M3, transverse).

### Lot 5 — Engagements (après Q1)
- Détecteur DOM + verdict pur ; code de refus ; `DraftType` dédié + carte (`card_spec`, entrée de
  `summary_renderer`, assertion de démarrage) nourrie par `element` ; exécuteur qui revérifie
  l'empreinte du formulaire et de l'URL, réclame l'effet avant le clic, le clôt sur un résultat
  observé ; filet réseau : POST de document non confirmé refusé ; libellés d'effet (6 langues, back
  et front) et FAQ.
- Spike en tête de lot : un outil qui rend à la fois des données et un brouillon.

### Lot 6 — Exploitation
- Verrou du pool réservé à l'état local (I/O hors verrou) ; `browser.on("disconnected")` et
  `page.on("crash")` + relance temporisée ; éviction LRU des sessions inactives ; arrêt du navigateur
  après inactivité ; recyclage à la limite de navigations ; tout appel de page borné (le gel R5 ne
  bloque plus le tour) ; `init: true` sur les services API (dev, prod, démo) ; métriques + panneaux ;
  runbook.

### Lot 7 — Nettoyage et docs
- Seconde porte (nœud `browser_agent`, mapping `INTENTION_BROWSER*`) + ADR courte ; 5 manifestes
  morts (vérifier d'abord les clés i18n `browser.*` lues par le front) ; `BROWSER_SCREENSHOT_ENABLED`
  (gabarits + 4 `.env`) ; `alt` traduit (+ test en/fr) ; BROWSER_CONTROL.md ; index des ADR ; cartes
  (`task docs:maps`, 6 langues) ; FAQ (6 langues).

### Lot 8 — Isolement (après Q3)
- Conteneur `playwright run-server` 1.63 + `connect()` ; seccomp, sandbox actif, `--init` ; sortie
  via proxy filtrant (résolution et vérification à la connexion : rebinding DNS, WebSockets) ;
  mémoire mesurée sur le Pi (arm64) ; compose (dev, prod, démo), scripts de déploiement,
  `task test:deploy` ; amendement ADR-059 (D7).

## 8. Plan de test et cas limites

| Niveau | Contenu | Commande |
|---|---|---|
| Unitaire | normalisation des refs, budget/coupure, différentiel (même page / nouvelle page / nouvelle boucle), verdicts d'engagement et de secret, `Location` (relative, `//`, schémas), UA, verrou libre pendant l'I/O, éviction, placeholders | `task test:backend:unit:fast` |
| Navigateur réel hermétique | tous les F/S/R, popups, dialogues, iframes, SPA, onglet planté, navigateur tué, page gelée, téléchargements | nouvelle tâche + `ci.yml` |
| Redis | admission, propriété, éviction à deux acteurs | `task test:backend:integration` |
| Agents | runner + modèle scripté : différentiels, jetons, clôture sur fenêtre, `status="error"`, budget publié = appliqué | `task test:backend:agents` |
| Front / e2e | `alt` en/fr, parité i18n, carte du lot 5 (clavier, focus, téléphone) | `task test:frontend`, Playwright |
| Payant (Q4) | réussite et coût par tâche | budget validé |

Cas limites : noms dupliqués/partiels, champs sans libellé, DOM modifié entre deux observations,
élément supprimé, refs à préfixe de cadre, shadow DOM, `<select>` multiple, autocomplétion au
clavier, `pushState`, navigation lente sur clic, long-polling/WebSocket/balises, redirections (codes,
relatives, chaîne > 20, IP privée, `data:`), popups avec ou sans geste, `alert/confirm/prompt/
beforeunload`, bandeau en ligne/iframe/absent, page au-delà du budget, page vide, 403/CAPTCHA,
navigateur tué pendant une action, tour annulé, Redis indisponible, deux workers, formulaires GET/
POST/JS, Entrée dans un champ, champs secrets, page gelée.

## 9. Risques

| Risque | Mitigation | Lot |
|---|---|---|
| Instantanés lourds sur certaines pages | format allégé + plafond + dépliage + `find` | 2 |
| Changement de l'API aria à une montée de Playwright | tests de contrat (format, stabilité, sous-arbre) | 0, 2 |
| Chromium Debian ≠ Playwright | déjà mesuré en `lia-api-dev` (156) ; reste arm64 | 0, 8 |
| `route.fetch` casse un site | limité aux documents ; matrice §3.4 en test | 1 |
| Popups publicitaires adoptés | seulement l'onglet ouvert pendant une action de l'agent | 3 |
| Faux positifs/négatifs du détecteur | règle pure testée ; limite écrite ; consigne du prompt | 5 |
| Courses dans le pool | tests Redis à deux acteurs | 6 |
| Base de différentiel d'une autre boucle | base liée à la boucle | 4 |
| Qualité du nouveau prompt | Q4 | 4 |

## 10. Gains attendus (mesurés sauf mention)

- Justesse : 12 % des clics sur un autre élément → 0 par construction.
- Vision : 1–33 éléments, 0 champ → tous les champs, filtres, iframes, listes déroulantes.
- Action SPA : observation périmée → juste (~1,2 s).
- Sécurité : page interne lue après redirection → bloquée sans requête ; popups couverts ; 20/20
  sans écart de comportement.
- Pannes : tour bloqué sans fin → échec borné à 3 s ; crash permanent → relance ; blocage croisé
  3,5 s → ~0 ; refus de capacité → éviction ; zombies récoltés.
- Jetons par tâche : −14 à −27 % à trajectoire égale (calcul) ; par page ×2,3 ; appels LLM ÷2.
- Latence : dominée par les appels LLM (÷2) ; −0,1 à −1 s par navigation, −7 s sur connexions
  persistantes ; 13–23 ms de boucle libérés par action.
- Non prouvé sans Q4 : taux de réussite, coût par tâche réussie.

## 11. Effets de bord laissés par la session

- Dépôt : seul ce fichier ajouté (non commité).
- `lia-api-dev` : ~37 zombies Chromium de mes sondes (sans mémoire, partent au redémarrage du
  conteneur, non redémarré) ; `/tmp/lia_probes` supprimé.
- Réseau : 11 sites publics chargés (visiteur anonyme, rien soumis ; l'automatisme actuel de LIA y a
  cliqué des bandeaux cookies) ; npm : `@playwright/mcp` 0.0.86, `@playwright/cli` 0.1.25,
  `playwright[-core]` 1.66 alpha téléchargés dans le dossier temporaire ; serveur MCP lancé puis
  arrêté, aucun processus restant de ma part.

## 12. Notes d'environnement pour rejouer les sondes

- Git Bash : `export MSYS_NO_PATHCONV=1` avant `docker exec`/`docker cp` (sinon `/tmp/…` est réécrit).
- Conteneur : `docker exec lia-api-dev mkdir -p /tmp/lia_probes` ; `docker cp <sonde>.py
  lia-api-dev:/tmp/lia_probes/` ; `docker exec -w /app lia-api-dev python /tmp/lia_probes/<sonde>.py
  /app /usr/bin/chromium` (arguments selon la sonde, voir `LISEZMOI.txt`). `timeout N docker exec`
  ne tue que le client : nettoyer avec `pkill -f lia_probes/<nom>` puis `rm -rf /tmp/lia_probes`.
- Hôte : `apps/api/.venv/Scripts/python <sonde>.py D:/Developpement/LIA/apps/api
  C:/Users/jgouv/AppData/Local/ms-playwright/chromium-1248/chrome-win64/chrome.exe` (Playwright
  1.63 attend `chromium_headless_shell-1243`, absent : passer l'exécutable) ; `settings` s'importe
  hors conteneur en chargeant `apps/api/.env.test`.
- `route.fetch` ignore `--host-resolver-rules` : simuler public/interne avec 127.0.0.1/127.0.0.2.
- Playwright MCP : `npm install @playwright/mcp@0.0.86` dans un dossier vide ;
  `node node_modules/@playwright/mcp/cli.js --headless --isolated --port 8931 --executable-path
  <chrome> --output-dir out` ; client Python `mcp` 2.2.0 (`streamable_http_client`).

## 13. Sources

- Docstrings de `playwright` 1.63.0 (Python, installé) : `Page.route` (redirections, popups,
  service workers, cache), `wait_until="networkidle"` (déconseillé), `is_visible` (délai ignoré),
  `accept_downloads`, `chromium_sandbox`, `aria_snapshot(mode="ai")`.
- [Playwright MCP — introduction](https://playwright.dev/mcp/introduction),
  [instantanés](https://playwright.dev/mcp/snapshots),
  [Playwright CLI](https://playwright.dev/agent-cli/introduction),
  [README playwright-cli](https://raw.githubusercontent.com/microsoft/playwright-cli/main/README.md),
  [microsoft/playwright-mcp](https://github.com/mcp/microsoft/playwright-mcp),
  [@playwright/mcp](https://www.npmjs.com/package/@playwright/mcp),
  [@playwright/cli](https://www.npmjs.com/package/@playwright/cli).

## 14. Journal d'exécution

Lancer les suites sur vrai navigateur (Linux seulement : la boucle « selector » des tests sous
Windows ne peut pas démarrer le pilote de Playwright) :
`MSYS_NO_PATHCONV=1 docker exec -w /app lia-api-dev python -m pytest <fichiers> -m integration --no-cov -q -p no:cacheprovider`
(sous `tests/unit` uniquement : jamais `tests/integration` dans le conteneur, qui viderait la base de dev).

### Lot 0 — fait (06/12)
- `tests/helpers/browser_harness.py` : `CorpusServer` (127.0.0.1 public, 127.0.0.2 interne, routes
  `/redirect`, `/api/results`, `/slow`, `/longpoll`, `/beacon`, `/setcookie`, `/echo`, `/download`,
  `/gzip`, journal des requêtes par hôte), `FakeCoordination`, `start_real_pool` (verdicts de la
  table ; sera remplacé par le point d'injection du lot 1).
- Corpus `tests/fixtures/browser_corpus/` : `catalogue`, `forms`, `dialogs`, `popup-target`,
  `consent`, `no-banner`, `iframe` + `payment-frame`, `spa`, `frozen`, `busy-network`, `recorder.js`
  (consigne `window.__lia_events` : quel élément une action a réellement touché).
- Fixtures `corpus`, `coordination_stub`, `real_pool` (`tests/unit/infrastructure/browser/conftest.py`) ;
  `test_real_browser_harness.py` : 3 tests verts dans `lia-api-dev` (Chromium Debian 156).
- CI : tâche `setup:backend:browser` (Playwright + dépendances système sur Linux), étape du job
  d'intégration, branchée dans `task setup` ; `check_ci_parity` et `check_test_marker_coverage` verts.
- Ratchet : les 3 fichiers ajoutés à `TYPED_TESTS` (MyPy strict).
- Écart assumé au plan : les tests rouges de chaque défaut s'écrivent en tête du lot qui le corrige.

### Lot 1 — fait (06/12)
- Garde réseau sur le CONTEXTE (`ContextNetworkGuard`, `security.py`) : `context.route` +
  `route_web_socket`, installé avant toute page ; documents chargés saut par saut
  (`route.fetch(max_redirects=0)`, chaque `Location` jugé avant d'être suivi) ; `service_workers="block"`,
  `accept_downloads=False` ; adresse finale contrôlée après chaque action ; vérificateur de
  destination injectable (`BrowserSecurityPolicy(destination_check=…)`), l'ancien intercepteur par
  page et le filtre « download » dans l'URL supprimés.
- Revue à froid : 6 défauts trouvés et corrigés avant clôture — iframe refusée prise pour un refus de
  la page (puis refus « périmé » sur l'action suivante) → cadre PRINCIPAL seul ; `request.frame` qui
  lève sur la 1re requête d'une popup → refus simple ; page fermée pendant un chargement → ni échec du
  garde compté ni exception hors du gestionnaire ; WebSocket non jugeable en mode rapport → refusé ;
  redirection vers un schéma interdit en mode rapport → refusée ; `navigate` ne disait pas une
  redirection par script vers une adresse interne → chaque action commence par oublier les refus
  anciens et finit par le même contrôle (`_before_action` / `_after_action`).
- Règle « fichier » MESURÉE type par type sur Chromium 156 (sonde puis test) : familles texte, image,
  média affichées sauf la liste des types texte non pris en charge de Chromium et TIFF ; `+json`
  générique ; `+xml` NON générique (XHTML, RSS, Atom affichés ; SOAP, MathML enregistrés) ; PDF =
  fichier pour l'agent (visionneuse illisible). Piège rencontré : un `+` non encodé dans l'URL de la
  sonde devient une espace (type invalide → enregistré) ; le test de concordance l'a révélé.
- Preuves : `test_network_guard_real_browser.py` 13 tests (redirection interne refusée sans requête,
  chaîne publique avec cookies, 307 POST, popup interne, WebSocket interne, image interne, service
  worker, téléchargement, page « download » ouverte, clic bloqué dit, iframe interne sans refus de la
  page, redirection par script refusée, règle fichier = moteur sur 81 types) ; `test_security.py`
  55 tests unitaires (un par branche et par défaut de la revue ; 3 mutations tuées).
- Métrique `browser_requests_blocked_total{reason}` + panneau 45 du tableau 20 (`or on() vector(0)`,
  `noValue` 0) ; `DOWNLOAD_REFUSED` = « The address serves a file, not a page the browser can read ».
- Docs : amendement ADR-059 du 06/12, BROWSER_CONTROL.md, SECURITY.md, commentaires de
  `BROWSER_SSRF_*` (constants, config, 2 gabarits .env ; aucune clé ajoutée → 4 `.env` vivants
  inchangés).
- Vérifié : 130 unitaires (hôte) + 16 réels (conteneur) verts ; ruff, black, MyPy (src + tests
  stricts) ; gardes journaux, imports paresseux, except vides, taille, cycles, sous-chaînes de
  message, marqueurs, métriques, tableaux de bord ; `task lint:docs` vert.
- Hors lot, signalé : `test_cc_ratchet_guard` rouge (232 > 229) par 3 fonctions du chantier
  ontologie (`registry_value_bindings.registry_source_observations`, `plan_link_check._step_links`,
  `card_entities.assert_card_entities_complete`) ; `test_tracked_imports_resolve_guard` rouge tant
  que les fichiers nouveaux (dont `tests/helpers/browser_harness.py`) ne sont pas indexés par git.

### Lot 2 — fait (06/12)
- Perception par `page.aria_snapshot(mode="ai")` + locator `aria-ref=` (`infrastructure/browser/page_view.py`,
  `session.py`) : vue ALLÉGÉE portée de la sonde v6 (contrôles actionnables nommés ou non, titres, repères,
  contenus nommés, texte coupé à `BROWSER_VIEW_TEXT_CHARS`, listes ET options de `select` repliées au-delà de
  `BROWSER_VIEW_LIST_KEEP` derrière la ref qui les déplie), budget `BROWSER_AX_TREE_MAX_TOKENS` coupé à la ligne
  avec les lignes cachées ÉNONCÉES dans le résultat ; calcul hors boucle d'événements (`asyncio.to_thread`).
- MESURÉ avant de bâtir : chaque nouveau document prend un nouveau préfixe (`e` → `f1` → `f2`…) ; une ref d'une
  page quittée ne trouve rien (0) ou lève « Invalid frame » → refusée AVANT l'action (`MISSING_ELEMENT`, < 2 s) ;
  refs stables quand le DOM change et après un instantané partiel ; aucune ref avant le premier instantané.
- Outils : `navigate` rend la vue (+ statut HTTP non 2xx) ; `browser_snapshot_tool(target, depth)` déplie un
  élément entier (adresses, tous les éléments) ; NOUVEAUX `browser_find_tool` (littéral, insensible à la casse,
  extrait centré sur la correspondance, adresse des liens, ancre la plus proche pour un texte) et
  `browser_read_text_tool` (fenêtres annoncées de `text_window`) ; `MALFORMED_REF` ; refs `[E12]`/`ref=e12` lues.
- Bornes : tout appel de page borné (`_bounded` : count, title, touche ; `aria_snapshot`/`inner_text`/clic/saisie
  par leur délai ; étape cookies par `wait_for`) → page figée = échec de l'étape en temps borné (R5 prouvé).
- Supprimés : `accessibility.py`, `test_accessibility.py`, `BROWSER_ACCESSIBILITY_MAX_DEPTH` (config, 2 gabarits,
  `.env` et `.env.prod` ; absent des 2 fichiers démo), `BROWSER_CONTENT_ROLES`, `BrowserAction` (jamais lu).
- Revue à froid : 5 défauts corrigés avant clôture — métrique `browser_snapshot_tokens` restée sans producteur
  (désormais les jetons RÉELS de la vue, seaux jusqu'à 50k) ; `keyboard.press` non borné ; `find` qui coupait la
  ligne avant le mot trouvé ; adresse YAML citée (`"#offre-3"`) ; `_main_text` qui avalait l'expiration.
  + référence ADR-056 → ADR-059 dans `constants.py` ; bloc de configuration de BROWSER_CONTROL.md aligné sur
  les défauts du code (50/10/30000, constat D3 anticipé).
- Preuves : `test_perception_real_browser.py` 12 tests (F1 3e bouton identique, champ sans libellé, F4 iframe,
  F13, F2 ref périmée < 2 s, ref invalide, F12 liste repliée puis dépliée, find + clic, read_text, 404, R5) ;
  `test_page_view.py` 31 tests ; prompt aligné (garde de contrat d'outils verte) ; 165 unitaires + 28 réels verts.
- Docs : amendement ADR-059 (b) (décisions 2 et 5 remplacées), BROWSER_CONTROL.md (vue, outils, contrats).

### Lot 3 — EN COURS (06/12) : fait 3a, 3b, 3c, 3g ; reste 3d, 3e, 3f, 3h, docs
- 3a attentes : `infrastructure/browser/completion.py` (portage Apache-2.0 de `waitForCompletion`, attribution
  en tête) : pause `BROWSER_ACTION_SETTLE_MS` → navigation du cadre principal = `load` + réseau calme plafonné
  `BROWSER_NETWORKIDLE_WAIT_SECONDS` (aussi après `navigate`, remplace 10 s en dur) ; sinon requêtes lancées par
  l'action ≤ `BROWSER_ACTION_REQUESTS_WAIT_SECONDS` → pause. 3 réglages ajoutés (constants, config, 2 gabarits,
  `.env`, `.env.prod` ; les fichiers démo n'ont pas les réglages fins du navigateur). Délais par défaut posés sur
  le contexte (`set_default_timeout`, `set_default_navigation_timeout`).
- 3b consentement : `consent.py` — conteneur reconnu par ses attributs (ou modale dont le texte parle de
  cookies), libellé EXACT de refus (`BROWSER_CONSENT_REFUSAL_LABELS`, 6 langues), jamais d'acceptation (Q2) ;
  remplace `_dismiss_cookie_banner` (26 sélecteurs, « OK » cliquait « Book now ») ; prompt aligné.
- 3c dialogues : état « dialogue en attente » (`page.on("dialog")`), vue = le dialogue, toute autre action
  refusée `DIALOG_PENDING`, `browser_handle_dialog_tool(accept, prompt_text)`, `beforeunload` accepté ; MESURÉ :
  `click()` reste bloqué tant qu'un confirm est ouvert → l'action est mise en course avec l'ouverture du
  dialogue (`run_to_completion(interrupt=…)`, annulation attendue, celle de l'appelant jamais avalée).
- 3g identité : UA dérivée de `browser.version` (`engine_user_agent`, `BROWSER_USER_AGENT` vide = dérivé ; les
  4 fichiers mis à vide) ; script d'init retiré (`navigator.webdriver` vaut `false` comme un vrai Chrome).
- Preuves : `test_actions_real_browser.py` 10 tests verts dans `lia-api-dev`. NB : le conteneur de dev garde
  l'ancien `BROWSER_USER_AGENT` tant qu'il n'est pas recréé (défauts suffisants d'ici là).
- 3d onglets : un onglet ouvert PENDANT une action est adopté et devient courant une fois chargé ; ouvert entre
  deux actions (minuteur, publicité) = fermé ; MESURÉ : la 1re requête d'une popup n'a pas de cadre → le garde
  garde son refus « à naître » (`take_unborn_refusal`) → onglet fermé + `BLOCKED_URL` ; `browser_tabs_tool`
  (list/select/close), position de l'onglet dans chaque vue, `NO_TAB`.
- 3e formulaires : `fill(slowly, submit)` (frappe touche à touche pour l'autocomplétion, Entrée), `select_option`
  (libellé, casse ignorée ; `NOT_A_LIST`, `NO_SUCH_OPTION` dits AVANT l'action), `fill_form` (tout vérifié avant
  le 1er champ), champs secrets refusés (`SECRET_FIELD` : password, cc-*, current/new-password, one-time-code),
  élément recouvert refusé à l'instant (`COVERED`, `elementFromPoint` au centre après centrage).
- 3f mouvements : `go_back` (page vide initiale = pas d'historique → `NO_HISTORY`), `hover`, `drag`,
  `wait_for(text, text_gone, seconds)` borné par `BROWSER_PAGE_LOAD_TIMEOUT_SECONDS`, `waited_for_met` dit.
- Preuves : `test_actions_real_browser.py` 26 tests verts ; garde de contrat du prompt 17 tests ; tous les
  nouveaux outils portent `@track_tool_metrics` + `@rate_limit`.

### Lot 3 — fait (06/12)
- 3h M1 : ÉCART ASSUMÉ au plan (« une page par tâche, parallélisme 2 ») → une tâche à la fois par session :
  `exclusive_scope="browser_session"` sur le manifeste, une vague du pipeline garde UNE étape par portée (la
  suivante passe à la vague d'après, son délai ne compte que son exécution — `orchestration/step_scopes.py`),
  verrou de tâche de session pour les agents côte à côte. Raison : mémoire du Pi (un 2e onglet lourd), les deux
  tâches réussissent désormais tour à tour ; parallélisme réel = à mesurer avant d'y revenir.
- Revue à froid : faux positif « recouvert » sur une case stylée (boîte dessinée dans son propre libellé) →
  verdict `Cover.OWN_LABEL` = clic forcé (on sait où il tombe), aussi pour `fill_form` ; MESURÉ : Playwright
  refusait ce clic (« intercepts pointer events ») là où celui d'une personne coche la case.
- Découpage imposé par le plafond de 600 lignes logiques : `browser_tools.py` (813) → `browser_tools.py` (tâche,
  104) + `browser_page_tools.py` (15 outils, 469, cadre `run_page_tool`/`shown`) + `browser_tool_support.py`
  (227) ; `session.py` (602) → 567 + `form_fields.py` + `bounds.py` ; `parallel_executor.py` 1852 ≤ 1854
  (fonction morte `_detect_for_each_steps` retirée). Complexité : `browser_task_tool` 18 → 13 (page courante par
  `session.where()`, bornée), `find_matches` 15 → 13 ; avec `compact_tree` supprimée, −2 points chauds ≥ 15.
- Piège évité : un alias `type _Runtime = Annotated[..., InjectedToolArg]` (PEP 695) cache le marqueur à
  LangChain → `runtime` exposé au modèle ; alias par affectation simple (le garde de contrat l'a vu).
- Preuves : `test_actions_real_browser.py` 28 tests ; `test_step_scopes.py` (mutation tuée) ;
  `test_browser_error_privacy.py` couvre désormais les 15 outils de page ; 286 unitaires + 56 réels verts.
- Docs : amendement ADR-059 (c) (décision 6 remplacée), BROWSER_CONTROL.md (« How the agent acts »,
  composants, configuration), SECURITY.md (champs secrets refusés par le code, identité).

### Lot 4 — fait (06/12)
- M3 (transverse) : `condition_evaluator._format_resolved_value` avalait l'échec d'une référence INSÉRÉE et rendait
  le marqueur brut → désormais une référence à une étape RÉELLE du plan dont le champ manque fait échouer l'étape
  (`INVALID_INPUT`, comme une référence entière) ; un `$steps.x` qui ne nomme aucune étape reste le texte de la
  personne (scénario « literal_content_preserved » gardé, test existant `keeps_the_original` toujours vert).
  `test_embedded_references.py` ; 1 490 tests d'orchestration verts (seul rouge : `test_plan_link_check`, chantier
  ontologie, indépendant).
- M2 : `browser_task_tool` porte `content` (le texte brut de la réponse, sans balises) → `$steps.<id>.content` se
  résout ; `test_browser_task_output.py` exige chaque sortie déclarée du manifeste.
- 4c différentiel (E1) : après une action, l'agent lit les lignes changées (`+`/`-`) du document qu'il a vu
  entier (`view_memory.py`, `page_view.view_changes`) ; nouveau document (nouveau préfixe), nouvelle tâche ou
  changements > `BROWSER_VIEW_CHANGES_MAX_SHARE` → vue entière ; « rien n'a changé » dit. `ViewMemory` sortie de
  `session.py` (594 ≤ 600 lignes logiques).
- 4d prompt (E2) : rondes et ronde de consolidation tirées de `BROWSER_REACT_MAX_ITERATIONS`, langue de la réponse,
  page ouverte en donnée externe ; garde d'hygiène du cache : exemption motivée pour les deux nombres.
- 4e R7 (transverse, ADR-083) : un échec DÉCLARÉ arrivait « success » au modèle de TOUTE sous-boucle (navigateur,
  MCP, compétences, délégation). Relevé par appel (`tools/sub_loop_outcomes.py`, liste vivante dans un
  `ContextVar` : l'outil tourne dans une COPIE du contexte) lu par `explicit_success` ; outil simple enveloppé à la
  copie, enveloppes (`ReactToolWrapper`, MCP) inscrivent elles-mêmes → `status="error"`. Preuves par le vrai graphe
  (outil simple, enveloppé, MCP refus + exception), chacune ROUGE sans son correctif (mutation).
- 4e E3 : la boucle se clôt AVANT sa fenêtre : prompt (système + schémas, comptés une fois) + historique (cache par
  message du réducteur) + une ronde aussi grande que la plus grande ≤ `REACT_RUNNER_CONTEXT_CLOSING_FRACTION` (0,7 :
  réponse + tokenizer d'un fournisseur plus gourmand que tiktoken) de la fenêtre du créneau. Directive de clôture
  reformulée (« Your budget for this task is spent »). Mesuré : 30 000 jetons encodés en 3–5 ms (o200k) → sur la
  boucle, une fois par message.
- Revue à froid → budget de VUE borné par la fenêtre (ADR-286) : `min(BROWSER_AX_TREE_MAX_TOKENS, fenêtre ×
  REACT_TOOL_RESULT_WINDOW_FRACTION)` via `tool_result_token_budget` (la fonction de la boucle principale),
  posé par `session.begin_task` (remplace `forget_views`). Sans lui, une vue de 30 000 jetons remplissait une fenêtre
  de 32 K que la clôture ne pouvait sauver.
- 4f Pillow (vignette) dans un thread ; 4g les outils de page n'écrivent plus d'élément de registre.
- D2 AVANCÉ du lot 7 (cause racine d'une régression du lot 3 vue par les gardes de déclaration : les outils de page
  ayant quitté `browser_tools.py`, les 5 manifestes morts ne trouvaient plus d'outil enregistré) : manifestes
  supprimés, exemptions de 4 gardes retirées (`INTERNAL_DECLARATIONS`, `NOT_MOUNTED` vides, test de politique
  obsolète supprimé, inventaire sans exigence de primitive interne). Lot 5 vérifié : il repose sur un détecteur DOM et
  un `DraftType`, pas sur ces manifestes. Clés i18n `browser.{snapshot,click,fill,press_key}` orphelines → lot 7.
- Typage : 4 tests ajoutés à TYPED_TESTS (clôture, sortie et issue de la tâche, références insérées). PIÈGE : mypy
  segfault (rc 139) avec le `.mypy_cache` partagé → `--cache-dir` neuf = vert ; les 3 erreurs de la liste complète
  sont du chantier ontologie (`semantic/reference_bindings`).
- Preuves : 27 652 unitaires verts (seul rouge : dette sémantique Média périmée, chantier concurrent) ; 58 réels verts.
- Docs : ADR-083 (amendement 2026-12-06), ADR-303 (renvoi), ADR-059 (d), BROWSER_CONTROL.md, SUB_AGENTS.md.

### Q4 — évaluation payante faite (06/12)
- Banc `scripts/browser/measure_tasks.py` (`task browser:tasks:measure`) : 14 tâches réelles par la VRAIE porte
  (`browser_task_tool`, runner, outils de page, pool, garde réseau), oracle sur la réponse (vérité terrain sondée
  dans le conteneur), 2 familles (créneau configuré + famille économique), AVANT (arbre de `HEAD` lu par
  `git archive` dans `/tmp/head` du conteneur, UA d'origine) et APRÈS, 2 répétitions : 112 exécutions, 1,7 $,
  5,1 M jetons d'entrée (budget ≈ 7 M).
- Résultats (oracles finaux) : économique 19/28 → 27/28, 0,0039 → 0,0017 $/réussite, 1,48 → 1,05 M jetons ;
  créneau configuré 24/28 → 27/28, 0,0351 → 0,0261 $/réussite, 1,47 → 1,14 M jetons, 14,3 → 12,4 s.
- Défaut TROUVÉ par le banc : les exemples du prompt montraient l'appel d'outil EN TEXTE → 7 des 9 échecs
  « avant » de la famille économique = 1 appel, rien fait. Corrigé (exemples sans appel textuel, règle « un appel
  écrit n'est jamais exécuté ») + verrou d'action par session (appels côte à côte en série, test rouge sans).
- Oracles corrigés au fil de l'eau (rejugement des réponses stockées) : Formy (« Thanks for submitting » OU
  « successfully submitted », les deux seulement sur la page de remerciement), Oscars (le vainqueur ASSOCIÉ à la
  victoire, pas un film de la liste). Limite écrite : une icône sans nom accessible est invisible (Claude le dit,
  DeepSeek affirme le vainqueur de mémoire — non ancré).
- PIÈGE : la version `HEAD` rend sa réponse enveloppée (`external_content`) → rejuger sur l'extrait de 600 car.
  donne de faux échecs ; le jugement du banc (réponse entière) fait foi.

### Lot 7 — fait en partie (06/12)
- Seconde porte retirée (nœud `browser_agent`, constructeur, enregistrement au démarrage, `INTENTION_BROWSER*`,
  entrée du mapping de `build_generic_agent`) ; amendement ADR-371 ; `test_graph_build` refuse tout nœud d'agent.
  La route héritée (`create_orchestration_plan`/`get_next_agent_from_plan`) ne porte plus d'agent : décision à part.
- `BROWSER_SCREENSHOT_ENABLED` (lu par rien) retiré des 4 `.env` et de GETTING_STARTED ; texte alternatif de la
  capture traduit (6 langues, test en/fr) ; 6 clés i18n mortes retirées (`browser.{snapshot,click,fill,press_key}`,
  `browser.screenshot.{close,label}`) ; docs AGENTS.md, ARCHITECTURE_AGENT.md, BROWSER_CONTROL.md.
- RESTE : FAQ 6 langues et cartes vivantes, à la fin (comportement final des lots 5 et 9).

### Lot 6 — fait et prouvé (06/12)
- R3 : horodatage d'ACTIVITÉ dans le registre Redis (`active_ms`) — la maintenance d'un worker renouvelait tout,
  l'échéance ne disait rien de l'activité ; un registre plein cède l'enregistrement le plus anciennement actif
  au-delà de `BROWSER_SESSION_YIELD_AFTER_SECONDS`, localement idem ; bail de tâche (`pool.leased`, battement à
  grâce/3) ; bail perdu → `session.lost` → toute action refusée (`run_page_tool`), acquisition refusée pendant la
  tâche (`SESSION_MOVED`) au lieu d'une page neuve silencieuse.
- R2/R4 : navigateur mort → relancé à la demande (délai minimal `BROWSER_RELAUNCH_BACKOFF_SECONDS`, aussi pour un
  lancement raté) ; inutilisé → arrêté après `BROWSER_IDLE_SHUTDOWN_SECONDS` ; onglet planté → quitte les onglets.
- R6 : session usée recyclée ENTRE deux tâches, sur sa page ; R1 : navigation de reprise hors du verrou du pool,
  sous le verrou d'action ; R8 : `init: true` (dev, prod, démo) — effet à la recréation des conteneurs.
- Consentement extrait vers `consent.py` (place sous le plafond de `session.py`) ; compteur
  `browser_pool_events_total{event}` + panneau 79 du tableau 20 ; amendement ADR-059 (e) ; BROWSER_CONTROL.md.
- Preuves : 4 012 unitaires verts ; réel 64/65 — RESTE ROUGE `test_a_crashed_tab_leaves…` (`new_page` →
  TargetClosedError après `Page.crash` CDP) ET tests Redis non joués : le moteur Docker répond 500 depuis 17 h 15
  (VM dégradée, redémarrage = propriétaire). À rejouer avec une sonde avant de déclarer le lot prouvé.
- Docker relancé par le propriétaire (17 h 25) → vérifications faites : sonde — `Page.crash` CDP ne revient
  JAMAIS, l'onglet émet `crash`, le navigateur reste connecté, une nouvelle page s'ouvre : le rouge venait du TEST
  (envoi CDP sans borne, contexte fermé 5 min plus tard par le nettoyage) → borné à 2 s ; cycle de vie 7/7 réel.
- Tests Redis d'intégration (`test_browser_pool_redis.py`, hôte, base 15 + Testcontainers) : 29/29 avec
  avertissements en erreurs — ils étaient ROUGES depuis le lot 1 (faux `_Session` sans `guard`) et le lot 3
  (`version` d'un `AsyncMock`, masqué tant que l'UA valait le commentaire) ; contexte factice à méthodes
  synchrones (une aide `_context()`) ; contrat de maintenance mis à jour (elle arrête le navigateur inutilisé).
- DÉFAUT RÉEL trouvé par la suite complète : `BROWSER_USER_AGENT=   # commentaire` (lot 3) → compose passe le
  commentaire COMME VALEUR (UA du conteneur de dev = « # Empty… », séries « après » du banc incluses — sites de
  démo insensibles) ; commentaire déplacé au-dessus dans les 4 `.env` ; conteneur à RECRÉER.
- Comptes publiés réalignés (693 métriques, `task release:sync-counts`, `AGENTS.md` régénéré).

### Lot 5 — FAIT (06/12) : conception arrêtée (vérification de tête faite), écarts en fin d'entrée
- Voie `TOOL_CALL` (outil gardé `confirm` rejoué par `execute_tool_call_draft`) ÉCARTÉE : aucun moyen d'enregistrer un
  outil gardé SANS l'offrir au planificateur (`manifest_allows_mode` échoue ouvert sur un ensemble vide). Voie du plan :
  `DraftType.BROWSER_COMMITMENT` dédié, calqué sur `MAILBOX_DRAFT_SEND` (≈ 14 fichiers : `drafts/models`, `display`,
  `summary_renderer`, `preview_renderer`, `core/i18n_drafts`, `core/i18n_effects`, `effects/labels`,
  `expressivity/activity`, `services/draft_execution_result`, `draft_executor`, `draft_executor_registry` (politique de
  source), `hitl/draft_modifier`, `hitl/interactions/for_each_confirmation`, locales web).
- Vérification de tête (« un outil qui rend à la fois des données et un brouillon ») : précédent MCP — le wrapper garde
  les brouillons pour la FIN de la tâche (`drafts_of`, `PENDING_DRAFTS_KEY`), la tâche les remet par
  `tool_metadata={"requires_confirmation": True, "pending_drafts": [...]}` + ses éléments de registre ; le pipeline les
  présente un à un (ADR-288). Brouillon créé par `DraftService().create_draft(...)` (identifiant, élément de registre).
- Détecteur `infrastructure/browser/commitments.py` : faits JS sur l'élément visé (contrôle d'envoi d'un formulaire,
  ou Entrée dans un champ), verdict PUR (envoie ET non-recherche ET (POST OU champ personnel rempli)), empreinte (URL
  sans fragment, méthode, action, champs non secrets triés, libellé) revérifiée à l'exécution.
- Outils de page (click, press_key Entrée, fill submit, fill_form submit) : engagement → n'agit PAS, met en file sur la
  session (état de TÂCHE regroupé), rend une ligne technique au sous-agent ; la tâche publie les brouillons.
- Exécuteur : session de la même portée, URL + empreinte inchangées sinon « rien n'a été envoyé » ; réclamation par
  `in_turn_effect(tool_name="browser_commitment", policy="confirm")` (réclamation perdue = ne pas refaire) ; action ;
  page observée ; clôture sur le résultat explicite.
- Filet réseau : POST de document refusé sauf action blanchie (recherche) ou confirmée ; un POST refusé devient un
  engagement en attente (second détecteur).
- **Réalisé, écarts à la conception** :
  - Réclamation de l'effet par la PORTE des brouillons (`gated_executor`, posée à l'enregistrement), jamais par
    l'exécuteur lui-même (sinon deux lignes pour un effet) ; politique de source `INTERNAL` (la session est celle
    de la discussion ; `RECORD` exigeait un témoin de refus fournisseur qui n'a pas de sens ici).
  - Carte non modifiable (aucun `CONTENT_FIELDS`, comme `phone_call`, `sms`, `peer_message`) : une valeur changée
    sur la carte partirait sans que la page l'ait ; vérifié dans `draft_modifier`.
  - `fill_form` n'a pas de `submit` : rien à retenir. `session.fill(submit=)` supprimé (mort : l'outil fait
    remplir PUIS Entrée, retenue entre les deux).
  - Filet : `ERR_ABORTED` garde la page et le formulaire rempli (`blockedbyclient` dessine la page d'erreur) ;
    un saut de redirection n'est JAMAIS routé (Playwright route la 1re adresse d'une chaîne : le permis du saut
    307 retiré, le test 307 restait vert → code mort retiré) ; frontière multipart neutralisée (test rouge sans).
  - Prompt aligné (ADR-284) : tenter l'acte qui engage, il est retenu ; un champ secret reste refusé.
  - Revue à froid : « autonome JUSQU'À un engagement » tenu par le CODE — après une retenue, tout acte qui
    change la page est refusé (`COMMITMENT_PENDING`), la lecture reste ; les actes retenus quittent la session
    sous le verrou de tâche à sa fin ; un acte répété reste UNE carte ; chaque champ envoyé est une ligne de
    la carte (libellé de la page réduit à des mots, ponctuation du lecteur) ; fusions par la porte du registre.
  - Cliquet CC verrouillé à 226 (229 à HEAD : `route_from_planner`, `compact_tree` supprimé,
    `browser_task_tool` sous 15 par `_answered`). FAQ : q18, q21, carte d'accueil (6 langues), base de
    connaissances `06_external_services.md`, comptes dérivés réalignés (657 questions).
  - `session.py` 588 SLOC : capture d'écran → `screenshots.py`, texte principal → `page_text.py`.
  - Limite écrite (ADR-059 (g)) : un `fetch` hors formulaire, et un formulaire géré par script ni posté ni
    personnel, engagent sans être vus.
  - Preuves finales : `test_post_net_real_browser.py` (7 : retenue + page intacte, plus aucun acte après une
    retenue, envoi unique confirmé, valeur changée = rien, multipart quelle que soit sa frontière (ROUGE sans la
    neutralisation), formulaire invalide = aucun engagement, recherche postée), `test_commitment_execution_
    real_browser.py` (3), `test_commitments_real_browser.py` (6), `test_browser_commitment_holding.py` (6),
    caractérisation des cartes (libellé hostile réduit à des mots), gardes des brouillons, 80 tests navigateur
    réel verts. Le saut 307 n'atteint jamais la route (permis de saut retiré → test vert : code mort supprimé).

### Lot 8 — FAIT (06/12) : conception arrêtée sur mesures, réalisé, prouvé (sauf le Pi)
- Mesuré (Playwright 1.63, Chromium 156, conteneur de dev) : le client Python a `Browser.bind()` / `unbind()`
  (pas de `launchServer`) ; `bind(name, host, port)` rend `{"endpoint": "ws://hôte:port/<jeton 32 hex>"}` — le
  chemin est un jeton aléatoire, à PUBLIER à l'API ; deux clients `connect()` partagent un navigateur ; routes
  exécutées chez le client ; CDP passe par `connect()` ; cookies isolés par contexte ; fermer un client laisse le
  navigateur et l'autre client ; CHAQUE client voit TOUS les contextes (`browser.contexts`) — le pool ne les
  énumère jamais (vérifié), invariant à garder.
- Conception :
  - Service `browser` : l'IMAGE de l'API (même Playwright, même chromium Debian : versions égales par
    construction), commande `python -m src.infrastructure.browser.server` : lance Chromium (sandbox ACTIF,
    `--init`, seccomp mesuré), `bind` sur le réseau interne, écrit l'adresse (jeton compris) dans un volume tmpfs
    partagé avec l'API en lecture seule ; navigateur perdu = processus sorti = conteneur relancé.
  - Pool : `BROWSER_SERVER_ENDPOINT_FILE` renseigné → `connect()` (relance/attente existantes) ; vide →
    lancement local (tests réels, dev sans le service).
  - Sortie : Chromium avec `--proxy-server` vers `browser-egress` (Squid épinglé par empreinte, multi-arch) :
    tunnel CONNECT SANS interception TLS (Q5 : LIA ne voit jamais un mot de passe), destinations privées et
    métadonnées refusées APRÈS résolution (rebinding DNS), aucun cache ; réseau `lia-browser` interne (navigateur,
    proxy, API).
  - Mesures restantes : sandbox sous seccomp par défaut (Docker Desktop) ; mémoire arm64 (image arm64 en
    émulation ; la mesure sur le Pi = un déploiement, décision du propriétaire).
- Réalisé (écarts à la conception, chacun mesuré) :
  - Le service ne lit AUCUNE configuration de l'API : `Settings` exige ses secrets (`fernet_key`…), donc
    `server.py` lit ses propres variables (défauts dans `constants`), configure lui-même une journalisation JSON,
    et `src/infrastructure/browser/__init__.py` n'importe plus rien (ses ré-exports n'avaient aucun lecteur).
    Des 5 réglages prévus, l'API n'en garde qu'UN (`BROWSER_SERVER_ENDPOINT_FILE`).
  - Sandbox : profil seccomp de Playwright v1.63.0 versé à l'identique (sha256 cc3e61ca…) ; `cap_drop: ALL` le
    TUE (zygote) ; `SYS_CHROOT` seul suffit (mesuré en uid 65534, `no-new-privileges`) ; rendu sous
    seccomp-bpf. Retenu ensuite : l'utilisateur de l'image (`appuser`, uid 1000), propriétaire de
    `/run/lia-browser` (gardes `volume_mount_ownership`) — reprouvé de bout en bout dans la pile de dev.
  - Squid aligné sur la référence unique du dépôt (6.6 du démonstrateur, garde `one_reference`) :
    mêmes verdicts qu'en 7.2, 25 Mio au repos.
  - Squid 7.2 : `::ffff:0:0/96` refusait TOUT l'IPv4 public (forme IPv4-mappée interne) — retiré ; verdicts
    mesurés (public passe en tunnel, métadonnées / bouclage / nom Docker privé / CONNECT privé / `::ffff:` /
    port 25 refusés) ; 160 → 16 Mio avec `max_filedescriptors 4096`.
  - `route.fetch()` (le garde de l'API) part bien par le proxy du lancement (mesuré dans la pile de dev).
  - Démonstrateur : pas de service (son API ne joint que ses fournisseurs) ; le moteur local y reste.
  - Mémoire : service 247 Mio après une navigation, PERMANENTS (au repos les workers n'en tenaient plus) ;
    en usage un moteur au lieu de quatre. Mesure sur le Pi = premier déploiement (propriétaire).
  - Preuves : `test_browser_service_real_browser.py` (2), conteneur sans aucun secret (sandbox actif, connexion,
    arrêt propre, adresse retirée), pile de dev de bout en bout, `task test:deploy` 201 verts, compose dev+prod
    valides, `lint:docs:preview` 0.
  - À FAIRE par le propriétaire : recréer le conteneur API de dev (`docker compose up -d api browser
    browser-egress`) pour qu'il rejoigne `lia-browser` ; au premier déploiement, lire `browser_server_ready`
    (`sandbox: true`) sur le Pi.
  - Proposé, NON fait (élargissement) : alerte « moteur de navigation injoignable » (export à zéro de
    `browser_errors_total{error_type="launch_failed"}`, règle dev+prod, runbook).

### Lot 9 — NON COMMENCÉ : conception proposée, arbitrage du propriétaire requis
- Q5 (b) fixe le QUOI (vue en direct, LIA ne voit jamais le mot de passe, session chiffrée par personne et par
  site, révocable, purgée à la suppression du compte, ADR propre, back + front + mobile). Trois choix de
  conception restent au propriétaire (ils changent la sécurité et l'usage) :
  1. Transport de la vue : capture CDP (`Page.startScreencast`, images JPEG) + saisies CDP
     (`Input.dispatch*`) par WebSocket authentifié — aucun service de plus, tactile possible — RECOMMANDÉ ;
     ou VNC (Chromium « headful » sous Xvfb + noVNC) — fidèle, mais un serveur X et un relais de plus.
  2. « LIA ne voit jamais le mot de passe » : les frappes transitent forcément par le serveur de LIA (le
     navigateur est chez lui) ; la promesse tenable est « jamais journalisées, jamais stockées, jamais montrées
     à un modèle, la vue n'est jamais enregistrée » — à valider telle quelle.
  3. Portée d'une session conservée : chargée seulement quand une tâche cible CE site (site déclaré par
     l'URL de la tâche) — RECOMMANDÉ — ou dans chaque contexte (l'agent serait connecté partout).
- Ensuite : ADR, table chiffrée (`encrypt_data`) + migration + purge de compte + liste/révocation dans les
  réglages (6 langues), outil de demande de prise en main (pause de la tâche, carte dans le chat), vue mobile
  d'abord, FAQ, tests (unitaires, base réelle, navigateur réel, parcours e2e hermétique).

### Revue d'honnêteté (06/12 soir) — feu vert « go pour tout » : points 1 à 4
- **Point 1 FAIT — régression de sûreté du lot 5 corrigée.** Le prompt du lot 5 avait retiré « never click binding
  purchase buttons » : un bouton hors formulaire qui envoie par `fetch` était désormais CLIQUÉ. Correctif : l'acte
  ARMÉ — un contrôle hors formulaire dont les mots engagent (`COMMITMENT_WORDS`, 6 langues ; jamais « ajouter au
  panier », « paiement » seul, « appliquer », « supprimer ») ou un formulaire envoyé par son script (ni méthode ni
  adresse), non-recherche — voit retenu ce qu'il envoie à SON site par `fetch`/XHR (non-GET) ; armer ne retient
  rien (« Réserver » qui ouvre une fenêtre continue) ; l'envoi vers un autre site passe (audience, jeton de
  paiement). Trois genres d'engagement (`form`, `document`, `send`), chacun rejoué à sa façon. `Sec-Fetch-Site`
  invisible à la route (mesuré) → site lu de l'hôte (2 labels, 3 sous `co.uk`/`gouv.fr`). Prompt : passer par le
  contrôle de la page ; un acte engageant sans « Not performed » A EU LIEU, rapporté comme fait.
  Preuves : `Payer` retenu (ROUGE sans l'armement), rejoué une fois ; `Réserver` continue ; formulaire scripté
  retenu, recherche scriptée non ; vocabulaire joué dans Chromium (12 cas, bornes de mot, chinois) ;
  `test_post_net.py` (règle de site, envoi tiers qui passe).
- **Point 2 FAIT — la page attend la personne.** `BROWSER_COMMITMENT_HOLD_SECONDS` (1 800 s) : une session dont une
  carte attend n'est ni retirée ni cédée (`quiet_since`), la maintenance la renouvelle ACTIVE (aucun autre worker ne
  la prend), l'exécuteur la libère. Avant : au-delà de 5 min, rien ne partait. Démonstrateur : `BROWSER_ENABLED=false`
  dans ses 4 fichiers → aucune clé navigateur n'y a de lecteur (l'ADR disait à tort « moteur local »).
- `session.py` tenu sous 600 : remplissage d'un formulaire planifié → `form_fields.fill_planned`.
- **Point 3 — preuve de bout en bout et remesure (06/12 soir).**
  - Banc remesuré (tâche transactionnelle ajoutée : la commande httpbin doit être RETENUE, `held=1`). Il a
    trouvé un défaut : un pixel de suivi poste dans son iframe cachée sur chaque page d'un site, et le filet,
    imputant à l'acte le POST refusé de N'IMPORTE QUEL cadre, refusait la NAVIGATION elle-même. Corrigé :
    un POST de document ne répond de l'acte que s'il vient du cadre principal ou du cadre de l'élément de
    l'acte (`ContextNetworkGuard.begin_act`, nommé par la lecture de l'acte) ; ailleurs il est refusé EN
    SILENCE (rien ne part). Le trou voisin, trouvé rouge sur le corpus : un widget de réservation servi par
    un autre site dans une iframe payait sur SON site, laissé passer par l'armement au seul site de la page →
    l'armement couvre le site de la page ET celui du cadre de l'acte. Après correctif : économique 15/15,
    créneau configuré 14/15 (une coupure de connexion au fournisseur), modèle du créneau de ce matin 14/15
    (ma sonde a fermé le contexte du banc).
  - Vrai tour sur la pile de dev (compte de preuve `0a8fa329` ; `d7db1a08` est utilisé EN CE MOMENT par le
    chantier ontologie — ne pas y toucher), Pipeline ET ReAct : formulaire rempli, envoi retenu, carte,
    « confirmer » (clic, puis réponse TAPÉE), rejeu, « Formulaire envoyé » ; registre `browser_task_tool` et
    `draft:browser_commitment` réussis. Deux défauts trouvés et corrigés en route :
    1. la carte listait TOUTES les options radio et cases (« Small : small, Medium : medium… ») cochées ou
       non : désormais une option compte cochée, nommée par son groupe (légende du `fieldset`), valant son
       libellé ; une liste vaut le texte de l'option choisie ; le nom d'un libellé ignore les contrôles qu'il
       enveloppe. Carte réelle : « Pizza Size : Medium, Pizza Toppings : Bacon ».
    2. HORS CHANTIER, préexistant : le classifieur HITL envoyait un message système SEUL ; un fournisseur qui
       exige un message utilisateur répond 400 → toute réponse TAPÉE à une question échouait sur ce créneau
       en dev. Corrigé par la porte ADR-309 (`single_call_messages`), classifieur ajouté au garde des appels
       uniques (dont il était exclu à tort).
  - Observation non corrigée (hors chantier) : le validateur sémantique prend une adresse `@example.com`
    tapée par la personne pour une donnée fictive et pose une question.
- **Constat majeur (06/12 soir) — continuité entre workers.** La production tourne avec 4 workers
  (`WEB_CONCURRENCY=4`). Une confirmation est une NOUVELLE requête, servie par un worker quelconque : 3 fois
  sur 4 il ne tient pas la page, revendique la session (Redis) et ouvre un contexte NEUF à la même adresse —
  formulaire vide → « la page a changé », rien ne part (sûr mais cassé). Mesuré sur le service partagé du
  lot 8 : un second client VOIT le contexte et la page du premier, peut le retrouver par une marque, et les
  interceptions de deux clients s'enchaînent ; après `unroute_all` du premier seul le second intercepte ; un
  contexte SURVIT à la déconnexion de son créateur (fuite après un crash de worker) ; un client inactif ne
  ferme pas une boîte de dialogue qu'un autre retient. Et une session dont le contexte a été fermé de
  l'extérieur n'était jamais recyclée. → À FAIRE avant le lot 9 (qui en dépend) : adoption du contexte par
  passation (l'ancien propriétaire se détache sans fermer, le nouveau s'attache), ramassage des orphelins,
  recyclage d'un contexte mort.
- **Continuité entre workers FAITE (ADR-059 amendement (i), `infrastructure/browser/handover.py`).** Chaque
  contexte porte la marque de sa portée (cookie sur `lia.invalid`) et chaque enregistrement l'identité du pool
  (`worker_id`). Le worker qui reprend une session demande au détenteur de la lâcher (message `browser_handoff`
  sur le canal entre workers, registre de `kind` ajouté à `cache/invalidation.py`), attend sa parole ≤ 3 s, puis
  ADOPTE le contexte marqué (page, formulaire, connexion intacts) ; le détenteur se DÉTACHE sans fermer. Contexte
  orphelin (aucun enregistrement vivant) fermé par la maintenance ; contexte fermé sous la session → recyclé.
  Mesuré en route : Playwright 1.63 donne l'interception WebSocket d'un contexte à UNE connexion jusqu'à sa fin
  (« Another client is already routing WebSockets », `unroute_all` ne la retire pas) → le détenteur vivant garde
  les WebSockets (même politique), le preneur les reprend à chaque acquisition et maintenance. Preuves : 5 tests à
  deux pools sur un vrai service (carte confirmée sur l'autre worker envoyée UNE fois sur la page retenue ; témoin
  rouge sans adoption ; orphelin fermé ; contexte mort rouvert ; WebSocket interne refusé avant et après reprise),
  canal (4 tests), suites rapides 6 710 vertes, ~110 tests navigateur réel verts. Tailles : `session.py` 599,
  `pool.py` 588 (les méthodes de passation vivent dans `handover.PoolHandover`).
- **Lot 9 — prise en main (ADR-403), 07/12 nuit : construit, prouvé en tests, preuve réelle À FAIRE.**
  Options du propriétaire (« go pour tout ») : capture CDP + WebSocket authentifié ; promesse « jamais
  journalisé, conservé ni montré à un modèle, vue jamais enregistrée » ; connexion conservée chargée seulement
  quand la tâche va sur CE site. Moteur `infrastructure/browser/takeover.py` (`LiveView`, images JPEG accusées
  à la prise, commandes validées côté serveur, filet POST laissé à la personne `give_wheel`, dialogues relayés,
  onglet de connexion suivi, cookies d'un site sans la marque) ; domaine `domains/agents/browser/`
  (`takeover.py` demande Redis + ticket 1 min à usage unique + carte par `card_delivery`, `takeover_live.py`
  relais, `takeover_router.py`, `site_sessions.py` + modèle + migration `e7b3c9d1f5a2`) ; outil
  `browser_request_takeover_tool` (refusé en exécution automatique) ; prompt ; réglages
  `BROWSER_TAKEOVER_ENABLED/SECONDS`, `BROWSER_SITE_SESSION_DAYS` (4 `.env`) ; drapeaux publiés
  `browser_enabled`, `browser_takeover_enabled`. Web : carte « Prendre la main », vue en direct plein écran sur
  téléphone, « J'ai fini » pré-remplit « C'est fait sur …, tu peux continuer » (la reprise est un tour, pas une
  carte : un exécuteur de brouillon ne relance pas de tâche), section « Sites où LIA reste connectée », 6 langues,
  FAQ q22. Constat en route : la suppression de compte est LOGIQUE → aucune cascade → purge explicite ajoutée.
  Preuves : 10 tests moteur + 4 relais sur vrai Chromium, 17 unitaires, 5 intégration PostgreSQL, 27 vitest ;
  gardes (contrats d'outils de page, purge, CC 226 — `_replay` décomposé) verts ; ADR-403 + index + cartes
  vivantes 6 langues + compteurs (`release:sync-counts`) + AGENTS.md.
- **Lot 9 — FAIT et prouvé de bout en bout (07/12 nuit).** Preuve réelle sur la pile de dev (compte `0a8fa329`) :
  herokuapp, carte, ticket, 67 images, connexion par la personne → `/secure`, « rester connecté » (une ligne),
  « continue » = nouveau tour qui lit « You logged into a secure area! », réglages listés puis oubliés (204).
  Revue à froid et regard À L'IMAGE (téléphone 390 × 844, ordinateur) : défauts trouvés et corrigés —
  1. **Passation** : une session détachée qu'une tâche tient encore restait utilisée → marquée `lost`, gardée
     connue du pool tant qu'elle est tenue (la tâche reçoit `SESSION_MOVED`, pas de ping-pong) ; la vue en
     direct se termine (« lost ») ; l'arrêt de l'ancien détenteur OUBLIE une session perdue, ne la ferme jamais.
  2. **Page minuscule sur téléphone** (bureau réduit au tiers, champs de 8 px) → commande `fit` : la page est
     mise en page pour le cadre de la personne (bornes `BROWSER_TAKEOVER_VIEWPORT_*`), rendue à sa taille
     ensuite ; le cadre est mesuré par `ResizeObserver` (ref d'état : le portail du dialogue monte APRÈS).
  3. **Bulle « Dicter » sur le champ** = sortie vers un modèle de transcription → champ hors assistant de
     sélection (`data-selection-assist="off"`), sans correction, majuscule ni orthographe (altèrent un mot de
     passe). Preuve par la vraie capture de l'assistant, témoin servi une fois l'exclusion retirée.
  4. **Onglet ouvert par la personne FERMÉ par la session** (pris pour une publicité : l'agent n'agissait pas)
     → adopté quand la personne conduit, montré, la vue revient à la page restante s'il se ferme, l'agent
     repart de la page vue en dernier ; verrou unique de bascule (course réelle trouvée par un test rouge :
     un onglet montré APRÈS la fin de la vue = session CDP orpheline).
  5. **Réponse qui inventait une option** (« ou autorise-moi à tenter le mot de passe autrement ») → directive
     `response_directive_handed_over` émise par la porte d'honnêteté de la réponse, seulement si le tour a mis
     une carte en file (lue sous le runtime de l'autorité du tour). Rejouée : la réponse renvoie à la carte.
  6. **Carte qui proposait encore la main après « Annuler »** → l'issue remonte à la carte (`onEnded`) ; un
     ticket refusé (404, demande close) se lit « Cette page ne t'attend plus » (texte unifié 6 langues).
  7. Divers : message WebSocket binaire ou JSON invalide refusé sans couper la vue ; journal
     `browser_session_retired` émis à tort à chaque maintenance pour une session GARDÉE (ma restructuration)
     → remis sur la libération ; drapeau `browser_takeover_enabled` publié sans lecteur retiré, `browser_enabled`
     lu par UNE porte (`lib/browser/availability.ts`) ; section classée personnelle côté serveur ; compteur FAQ.
  Incidents de méthode : un heredoc a écrit un OCTET NUL dans un test (gardes de skips rouges) → réparé, tout
  fichier modifié contrôlé ; CC 227 signalé par la session lia-fb (`LiveView.run` à 15 avec `fit`) → table
  de commandes, CC 226. Contrôles finaux (code final, fichiers indexés) : suite rapide backend complète
  69 891 vertes, 0 échec (21 sauts listés) ; 135 tests navigateur réel ; moteur + relais 24/24 deux fois ;
  vitest des dossiers touchés 12 754 ; `tsc` non incrémental, eslint, 4 cliquets web ; mypy strict sur
  5 160 fichiers ; `lint:i18n`, `lint:docs`, cycles, CC 226. `task lint` rouge sur UN fichier hors chantier
  (`semantic/test_registry_relation_integrity.py`, chantier ontologie, que `black` reformaterait).
  Observation NON corrigée (choix à faire) : « Actions effectuées » cite le texte de la tâche du navigateur,
  y compris un identifiant que la demande ou le planificateur y a écrit (ici le mot de passe PUBLIC de la page
  de démonstration).
- **Revue d'honnêteté n° 2 (07/12) — trois réserves levées, feu vert du propriétaire.**
  1. **Continuité entre workers prouvée entre PROCESSUS** : deux instances d'API de 4 workers chacune (le
     `WEB_CONCURRENCY` de prod) sur un Redis et un service navigateur, chaque requête envoyée à l'instance
     voulue. Engagement : carte retenue sur A, confirmée sur B → A lâche la page 74 ms après la demande de B,
     la commande part UNE fois ; contexte fermé par le ménage après la réinitialisation. Prise en main : tour
     sur A, vue en direct sur B (146 ms), « continue » de nouveau sur A qui lit la zone sécurisée. Le mot de
     passe tapé par la personne : 0 occurrence dans les journaux de B, même en DEBUG (9 en DEBUG chez A : le
     texte de la TÂCHE écrit par le planificateur, journaux de requête du SDK — ADR-317 l'admet).
  2. **Mesure Google/Microsoft → défaut réel du filtre trouvé et corrigé (accord du propriétaire).** Le
     navigateur de l'agent n'ouvrait ni `google.com` ni la connexion Google (0,2 s sans filtre) : la redirection
     rendue par interception laisse le saut suivant sans réponse sur les sites de Google ; et seul le PREMIER
     saut d'une chaîne était jugé (corpus : public → public → interne ATTEINT ; le proxy de sortie fermait la
     brèche en prod). Correction (ADR-059 amendement (j)) : une redirection jugée revient comme un document qui
     se remplace (`location.replace`, cookies gardés, URL en littéral JSON `<` échappé, seulement http/https) :
     chaque saut est une NOUVELLE navigation, jugée. 307/308 d'un POST inchangés. Un faux échec en route : le
     banc lisait `Cookie` avec la casse (en-tête minuscule de `route.fetch`) → banc corrigé, ajout inutile au
     filtre RETIRÉ. Après correction, par le chemin du produit : Google s'ouvre en 2,4 s, l'adresse tapée par
     la personne reçoit « Impossible de trouver ce compte » (réponse ordinaire, aucun refus d'automatisation),
     Microsoft « Nous n'avons pas pu trouver de compte » ; `webdriver=false`, UA Chrome ordinaire. Étape du mot
     de passe non mesurée (aucun compte réel).
  3. Parcours Playwright hermétique de la prise en main (`e2e/smoke/chat-browser-takeover.spec.ts`, image
     `fixtures/media/takeover-frame.jpg`) : 5 cas (main prise puis « continue » pré-rempli, Annuler, ticket
     refusé, clavier + retour du focus + axe, téléphone), 5/5 puis 10/10 (répétés) contre un build de
     PRODUCTION (`.next-e2e` dans `lia-web-dev`, serveur 3100, image Playwright 1.64 sur son réseau) ; build,
     serveur et entrées `tsconfig.json` retirés ensuite. Suite navigateur réel complète sur le nouveau
     filtre : 141/141.
  Incidents de méthode : un heredoc a encore converti `\\u003c` (assertion devenue vide, corrigée par `sed`) ;
  l'outil Edit décode aussi `\uXXXX` dans ses chaînes → code de production vérifié octet par octet (correct).
