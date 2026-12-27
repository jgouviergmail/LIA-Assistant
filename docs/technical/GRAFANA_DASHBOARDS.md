# Grafana Dashboards (LIA)

**Document de reference technique - Observabilite Production avec Grafana**

> **Version 6.0** | 2026-12-04 | 35 dashboards, 1008 panels (rows excluded)

---

## Table des matieres

1. [Vue d'ensemble](#vue-densemble)
2. [Stack Observabilite](#stack-observabilite)
3. [Catalogue des Dashboards](#catalogue-des-dashboards)
4. [Details par Dashboard](#details-par-dashboard)
5. [Variables et Datasources](#variables-et-datasources)
6. [Troubleshooting](#troubleshooting)
7. [Maintenance](#maintenance)
8. [Ressources](#ressources)

---

## Vue d'ensemble

### Objectifs

Les **35 dashboards Grafana** fournissent une observabilite complete pour :

1. **Monitoring production** : Sante applicative, SLOs, performance HTTP, ressources infrastructure
2. **Agent debugging** : Pipeline d'orchestration LangGraph, router, planner, outils, HITL
3. **Cost tracking** : Tokens LLM, couts EUR, suivi par utilisateur
4. **Securite et OAuth** : Connecteurs Google, MCP, flux OAuth
5. **Incident response** : Logs + traces correles, recherche par run_id/user_id
6. **Analytics utilisateur** : Engagement, geolocalisation, patterns d'utilisation
7. **Vue produit** : Valeur utilisateur (North Star E1/E2), activation, retention, cout par resultat utile (dashboard 26, ADR-178)

### Chiffres cles

| Indicateur | Valeur |
|------------|--------|
| Dashboards | dans l'en-tête |
| Panels total | dans l'en-tête (rows excluded) |
| Recording rules | 57 (au 2026-12-03 ; `promtool check rules` fait foi) |
| Schema version | 38 (Grafana 12.4) |
| graphTooltip | 1 (shared crosshair) sur tous les dashboards |
| Navigation | Tag `lia` sur tous les dashboards |
| Conventions | Tenues par `scripts/observability/dashboard_lint.py` (voir « Conventions », plus bas) : 0 ecart sur les dashboards et sur les regles chargees |
| Couverture metriques | Mesuree, jamais estimee : `python scripts/audit/measure_metric_coverage.py` (dashboard, recording rule ou alerte comptent comme couverture). Le reste est un **ratchet shrink-only** — `apps/api/tests/unit/metric_coverage_baseline.json`, garde `test_metric_coverage_ratchet_guard.py` : une metrique qui n'atteint aucun panel doit y figurer explicitement, et en sort des qu'elle est cablee (`task ratchet:metrics`). |

---

## Stack Observabilite

### Architecture

```
FastAPI /metrics (port 9091 HTTP) --> Prometheus --> Grafana
Structlog JSON --> Alloy --> Loki --> Grafana
OpenTelemetry OTLP --> Tempo --> Grafana
```

**Sources de metriques** :

| Source | Port | Role |
|--------|------|------|
| FastAPI `/metrics` | 9091 (HTTP dedie) | Metriques applicatives (agents, LLM, HITL, etc.) |
| cAdvisor | 8080 | Metriques conteneurs Docker (CPU/memoire/reseau) — huit familles gardees par la liste `keep` de `prometheus.yml` (ADR-333, amendement du 2026-10-12 : 7 137 series publiees en production, huit lues), et cAdvisor ne calcule que celles-la (`--docker_only`, `--store_container_labels=false`, familles disque/blkio/percpu/perf desactivees) |
| postgres_exporter | 9187 | Metriques PostgreSQL (pool, requetes) — trois familles gardees (`pg_up`, `pg_settings_max_connections`, `pg_stat_database_numbackends`) sur 3 590 series publiees |
| redis_exporter | 9121 | Metriques Redis (memoire, commandes) |
| node_exporter | 9100 | Metriques systeme hote (disque, CPU, RAM) |
| Loki, Alloy, Tempo, Grafana | 3100, 12345, 3200, 3000 | La pile elle-meme : `up`, plus les seules series que lisent l'alerte `LogsNotDelivered` et la ligne « Observability pipeline » du 16 (listes `keep` de `prometheus.yml` ; leurs `/metrics` complets pesaient ~9 000 series) |

> **Important** : Prometheus scrape le port 9091 (HTTP-only), pas le port 8000 (HTTPS principal de l'API). Cela evite les problemes de certificats SSL lors du scraping.

**Datasources Grafana** :

| Datasource | UID | Type | Dashboards |
|------------|-----|------|------------|
| Prometheus | `prometheus` | Metriques + recording rules | Tous |
| Loki | `loki` | Logs structures | 06, 07, 17 |
| Tempo | `tempo` | Traces distribuees | 06 |
| Alertmanager | `alertmanager` | Alertes en cours, silences, recepteurs | pages Alerting de Grafana |

### Les signaux se renvoient les uns aux autres

| Depuis | Vers | Mecanisme |
|---|---|---|
| une ligne de log de l'API | sa trace | champ derive Loki sur `"trace_id": "…"` (les lignes sont du JSON : l'ancien motif `trace_id=` ne trouvait rien, 0 ligne sur 200 mesure le 2026-10-03) |
| une trace | ses lignes de log | requete `{service="api"} \|= "<trace id>"`, ±5 min autour du span |
| une trace | le debit et la latence de ses operations | span metrics `traces_spanmetrics_*` filtrees sur `service` |
| un point de latence (06) | la trace dont il vient | exemplars de Tempo (label `traceID`), stockes par Prometheus sous `--enable-feature=exemplar-storage` — sans ce drapeau Prometheus les acceptait et les jetait (19 045 en un jour) |

Dans le fichier de provisioning, un `$` litteral s'ecrit `$$` (sinon `$__tags` etait remplace par une variable d'environnement vide).

**Les labels Loki** : `job` et `service` nomment le service compose (`{job="api"}` = les lignes de l'API seules ; avant le 2026-10-03, `job="api"` etait pose sur toutes les lignes de tous les conteneurs), `container` le conteneur, `project` le projet compose (le masquage du contenu des URL s'applique a toute ligne `{project="lia"}` sauf DEBUG), `level` le niveau des lignes structlog.

**Cache de resultats Loki** : 64 Mo en memoire (`query_range` de `loki-config.yml`) — un tableau sur 7 jours rafraichi toutes les 5 minutes ne recalcule que le morceau qui a bouge (mesure : 169 morceaux sur 169 servis par le cache au second passage).

### Retention et fenetre interrogeable

| Source | Retention | Ou c'est configure |
|--------|-----------|--------------------|
| Loki (logs) | **168 h (7 jours)** | `infrastructure/observability/loki/loki-config.yml` (`limits_config.retention_period`, `compactor.retention_enabled`, `table_manager.retention_period`) |
| Prometheus (metriques) | **7 j** ou **2 Go** en production (15 j / 10 Go en dev), la premiere limite atteinte | drapeaux `--storage.tsdb.retention.time` / `.size` du service `prometheus` de `docker-compose.prod.yml` (et `.dev.yml`) |
| Tempo (traces) | **168 h (7 jours)** | `compactor.compaction.block_retention` de `infrastructure/observability/tempo/tempo.yml` |

> **PIEGE — un zero hors retention ne veut pas dire « aucun evenement ».** Une
> requete Loki portant sur une fenetre plus ancienne que 7 jours renvoie
> `status: success` avec **zero serie** : strictement indistinguable d'une
> periode sans incident. Vecu le 2026-08-29 : une requete sur une fenetre
> vieille de 5 semaines a renvoye 0 partout, y compris sur une periode ou 40
> timeouts avaient ete mesures — d'ou une conclusion erronee « Loki est en
> panne » (il etait sain). **Toujours inclure une periode de controle dont on
> sait qu'elle contient des evenements** ; si elle rend 0 elle aussi, c'est la
> requete ou la fenetre qui est en cause, pas la production.
>
> Ordre de grandeur mesure le 2026-08-29 : 7 jours de logs = **26,5 Mo** sur le
> volume `lia_loki_data` (161 Go libres sur l'hote). Allonger la retention est
> donc gratuit en disque — mais c'est une decision de **conservation de donnees
> personnelles** (les logs portent des identifiants et des contenus), pas un
> simple reglage technique : elle se tranche avec le proprietaire, pas en
> passant.

### Fichiers de configuration

| Fichier | Contenu |
|---------|---------|
| `infrastructure/observability/prometheus/prometheus.yml` | Configuration scrape Prometheus |
| `infrastructure/observability/prometheus/recording_rules.yml` | Les recording rules |
| `infrastructure/observability/grafana/dashboards/*.json` | Un fichier JSON par dashboard (catalogue ci-dessous) |
| `infrastructure/observability/grafana/provisioning/` | Provisioning datasources et dashboards ; `plugins/` et `alerting/` ne provisionnent rien mais doivent exister, car Grafana lit ces repertoires a chaque demarrage (absent : une ERROR ; un fichier sans suffixe `.yaml`/`.yml`/`.json` : un WARNING) |

---

## Catalogue des Dashboards

Une ligne par fichier de `infrastructure/observability/grafana/dashboards/`. La derniere colonne est la `description` que porte le dashboard lui-meme (en anglais, comme tout texte d'un dashboard) : elle se lit aussi dans Grafana, sous le titre. Le nombre de panels n'est plus repete par dashboard — il derivait a chaque ajout ; le total est dans l'en-tete, tenu par `task release:check`. `task lint:observability` refuse un dashboard absent de ce tableau.

| # | Dashboard | UID | Tags | Ce a quoi il repond |
|---|-----------|-----|------|----------------------|
| 01 | Application Overview | `01-app-overview` | lia, overview, health | The entry point: is everything up, is an alert firing, how is the API answering, what did the models cost today. Every figure links to the dashboard that explains it through the « LIA dashboards » menu. |
| 02 | SLO Tracking | `02-slo-tracking` | lia, slo, reliability | Service-level objectives of the API, the agents, the model calls and the database, each computed over the window chosen at the top. Production keeps seven days of metrics: a longer window would silently read seven. |
| 03 | Infrastructure & Resources | `03-infra-resources` | lia, infra, docker | The machine and what runs on it: the host (CPU, memory, disk, network), each container, PostgreSQL as the API uses it, and Redis. Read it when something is slow for no reason the application explains. |
| 04 | HTTP & API Performance | `04-http-api` | lia, http, api, latency | The API seen from its HTTP edge: traffic, latency, errors, and the guards in front of it (rate limiting, scan bans). Filter by endpoint and method at the top. |
| 05 | LLM Tokens & Cost | `05-llm-tokens-cost` | lia, llm, tokens, cost | What the models cost and consume: spend and tokens by model and by node, the prompt cache, embeddings, the accounting's own completeness. Spend per person is not here: it is exact in the application's usage screens, read from the database. |
| 06 | Logs, Traces & Correlations | `06-logs-traces` | lia, logs, traces, debug | Logs and traces of the API, and each signal beside the metric it explains. Opens on four hours: logs and traces are kept seven days, and a week of lines is not read at a glance. |
| 07 | Agent Orchestration Pipeline | `07-agents-pipeline` | lia, agents, langgraph, orchestration | A chat turn step by step: the router's decision, the plan, each node, each tool, the stream to the browser, and what the pipeline says of its own failures. |
| 08 | HITL Human-in-the-Loop | `08-hitl` | lia, hitl, approval | Every question the assistant asks before acting: how many, how they are classified, how people answer, how long the question takes to reach them. |
| 09 | Conversations & Users | `09-conversations-users` | lia, conversations, users, engagement | Who uses the assistant and how a conversation goes: accounts, conversations, where people stop, attachments, registrations, account security. |
| 10 | OAuth, Connectors & MCP | `10-oauth-connectors-mcp` | lia, oauth, connectors, mcp | Everything the assistant reaches outside itself: OAuth sign-in and connector grants, the provider APIs, MCP servers, mail, the Tools section, the media guides. |
| 11 | Voice & WebSocket | `11-voice-websocket` | lia, voice, tts, stt, websocket | The voice the assistant speaks with and hears: speech synthesis, the spoken comment, dictation, and the audio WebSocket. |
| 12 | Channels / Telegram | `12-channels` | lia, channels, telegram | The external messaging channels (Telegram): messages in and out, account bindings and their security, channel features. Empty while CHANNELS_ENABLED is off. |
| 13 | Proactive & Heartbeat | `13-proactive-heartbeat` | lia, proactive, heartbeat | What the assistant does on its own: heartbeat ticks and what they decide, notifications and their cost, push wakes, anticipated moments, learned habits, proactive discussions. |
| 14 | Data Registry & Checkpoints | `14-registry-checkpoints` | lia, registry, checkpoints | What a turn carries and keeps: the data registry of a conversation, LangGraph's checkpoints in PostgreSQL, drafts. |
| 15 | LangGraph Framework Deep Dive | `15-langgraph-deep` | lia, langgraph, framework | LangGraph from the inside: graph and sub-graph runs, state size, the latency of each stage of a turn, plan execution, safeguards. The Langfuse row stays empty while LANGFUSE_ENABLED is off. |
| 16 | Recording Rules & Alerts Health | `16-meta-health` | lia, meta, operational | The health of what watches: recording rules, alerts, validation and security counters, the tool registry, self-diagnosis, and the log and trace pipeline itself. |
| 17 | User Analytics & Geolocation | `17-user-analytics-geo` | lia, users, analytics, geolocation | Where requests come from and when the assistant is used: countries (from the IP, DB-IP Lite), hours and days of activity, tools and agents, cost and quality of a conversation. |
| 18 | RAG Spaces / Knowledge Documents | `18-rag-spaces` | lia, rag, spaces, embeddings | The knowledge spaces: uploads, document processing, retrieval, embedding spend, reindexing, the Drive and Gmail sources. Empty while RAG_SPACES_ENABLED is off. |
| 19 | Sub-agents & Skills | `19-subagents-skills` | lia, subagents, skills | Delegated work: the ReAct sub-agents (spawns, duration, tokens, how each run ended), the skills, their runner and their sandboxed commands, and the operations runs the Claude CLI makes on a host. |
| 20 | ReAct Agent & Browser | `20-react-browser` | lia, react, browser, agents | The ReAct engine and what runs beside it: iterations and tools of the loop, budgets, recovery passes, the cross-turn cache, the headless browser, the Python sandbox and its network. |
| 21 | Health Metrics | `21-health-metrics` | lia, health-metrics | Health samples a phone sends (heart rate, steps): what arrives, what is refused, how long an ingestion takes, and the tokens that authorise it. |
| 22 | Compaction | `22-compaction` | lia, compaction | Context compaction: how often it runs, how it falls back, how long it takes, and the tokens it saves against those it spends. |
| 23 | Journals & User Model | `23-journals-user-model` | lia, journals, user-model | The journals and the portrait built from them: extraction, entries by theme, consolidation between levels, the portrait's age and its injections into prompts. |
| 24 | Telephony | `24-telephony` | lia, telephony, calls | Calls the assistant places and receives (telephony): calls by final status, their duration, the recovery sweeps, ignored webhooks, Live delegation on the phone. |
| 25 | Today Briefing | `25-briefing` | lia, briefing | The Today briefing: how long a build takes cold and warm, the outcome of each section, the model calls behind the greeting and the synthesis, the progressive loading. |
| 26 | Product Value, Activation & Retention | `26-product-value` | lia, product, value, growth, outcomes | The product cockpit (ADR-178): how many people get a useful result, at what cost, and whether they come back. Technical causes are in the other dashboards. |
| 27 | Meetings | `27-meetings` | lia, meetings, minutes | Meetings and their minutes (ADR-258, ADR-259): recordings by status, the duration of each processing stage, the transcription engine used, minutes rendered and reformatted. |
| 28 | Effect Ledger & Registers | `28-effect-ledger` | lia, effects, adr-263 | The three registers of what the assistant did (ADR-263): effects claimed and how they closed, consultations, turns — and the health of the registers themselves, down to the sealing of the chain. |
| 29 | Workboard | `29-workboard` | lia, workboard, adr-276 | The ticket board (ADR-276): what the assistant does with the tickets it holds, what the board says in the chat, what the hidden transcripts of its runs weigh, and what the « done when… » contract verifies. |
| 30 | Live | `30-live` | lia, live, voice | The Live voice mode (ADR-299, ADR-300, ADR-301): sessions and how they end, the single-use credentials, standby and wake, the delegated and direct lookups, what LIA writes on the person's ElevenLabs agent. |
| 31 | Radio | `31-radio` | lia, radio, voice | The personal radio (ADR-324): sessions and why they end, segments by format and outcome, production time, the newsroom's ticks and what it reads. |
| 32 | World arcade | `32-world-arcade` | lia, world | The arcade tables of LIA's World (ADR-365): game commands and their refusals, the computer's move, and the integrity of the authority. No person or game appears in a label. |
| 33 | News | `33-news` | lia, news | The newsroom of the News section: what collection fetches and how long it takes, how long a reading plan waits to be admitted, and the model calls and euros still reserved. |
| 34 | Phone ingestion (SMS) | `34-phone-ingestion-sms` | lia, ingestion, sms | The delivery queue of the phone ingestion (ADR-357): what happened to each notification of an archived SMS, and whether the sweep that sends them still completes. |
| 35 | Security & Accounts | `35-security-accounts` | lia, security, auth, accounts | Who gets in and what is refused at the door: passwords and registrations, the second factor, sessions, account exports, and the hardening of requests. The alerts PasswordResetAbuse, RegistrationBurst and TurnstileUnavailable read the first row. |

---

## Lecture par tiers (audience)

Le catalogue ci-dessus est ordonne par numero ; celui-ci l'est par **qui ouvre
quoi**. Les deux vues portent sur les memes 35 dashboards — elles vivent dans ce
document, et non dans un second fichier, parce que la version enveloppe qui les
separait a derive quatre fois du catalogue qu'elle resumait (elle annoncait
encore 25 dashboards apres l'ajout du 26).

| Tier | Audience | Dashboards | Objectif |
|------|----------|------------|----------|
| 1 — Vue d'ensemble | Tous | 01, 02 | Sante globale, SLOs, budget d'erreurs |
| 2 — Plateforme | Ops / Dev | 03, 04, 05, 06 | Infra, HTTP, couts LLM, logs/traces |
| 3 — Fonctionnalites | Feature Dev | 07-13, 18-25, 27, 29-34 | Agents, HITL, conversations, OAuth/MCP, voix, canaux, proactif, RAG, sub-agents, ReAct/browser, sante, compaction, journaux, telephonie, briefing, reunions, tableau de tickets, mode Live, radio, News, ingestion telephone |
| 4 — Avance | SRE | 14, 15, 16, 28, 35 | Registry/checkpoints, LangGraph deep (latence par etage TTFT), sante des recording rules et du registre d'outils, registres de transparence et scellement, securite des comptes |
| 5 — Analytics / Produit | Product | 17, 26 | Engagement et geolocalisation ; cockpit produit ADR-178 (North Star, activation, retention) |

Points d'entree recommandes : **01 - Application Overview** en cas d'incident
(puis navigation par le tag `lia`), **02 - SLO Tracking** pour le suivi de
fiabilite, **05 - LLM Tokens & Cost** pour les couts.

---

## Details par Dashboard

### 01 - Application Overview

Dashboard d'accueil. Fournit une vue synthetique de la sante de l'application : taux de requetes, erreurs, latence p95, etat du pipeline agent (router, planner, outils), resume infra (CPU, memoire, DB, Redis) et resume des couts LLM du jour. Point d'entree pour identifier rapidement un probleme avant d'aller dans un dashboard specialise.

### 02 - SLO Tracking

Suivi des Service Level Objectives sur 4 axes : API (disponibilite, budget d'erreur, latence), agents (taux de succes, duree d'un tour), appels aux modeles (taux de succes et latence par modele) et base de donnees / produit. Chaque objectif est calcule sur la **fenetre choisie en haut** (`$slo_window` : 24 h ou 7 jours — la production conserve 7 jours de metriques, une fenetre plus longue en lirait 7 sans le dire).

> **Disponibilite ponderee par le trafic (2026-12-03)** : `1 - sum_over_time(http_requests:errors:rate5m[W]) / sum_over_time(http_requests:rate5m[W])`. Deux series lues sur la fenetre, au lieu de chaque serie de requete ; une moyenne de ratios cinq minutes donnait le meme poids a une minute creuse qu'a une heure pleine. La regle `api:slo:error_budget:remaining_30d` est retiree : elle relisait trente jours de toutes les series de requete toutes les trente secondes, sur une instance qui en garde sept, et le selecteur de fenetre ne pilotait aucune requete.

### 03 - Infrastructure & Resources

Metriques systeme de la machine, quelle qu'elle soit : charge CPU hote, memoire, espace disque (node_exporter), metriques conteneurs Docker (cAdvisor), pool de connexions PostgreSQL, taille et memoire Redis. Essentiel pour le capacity planning.

> **Un usage se lit contre la limite configuree (2026-12-26)** : une instance change de machine et de `*_CPU_LIMIT` / `*_MEMORY_LIMIT`, un seuil en megaoctets ou en coeurs ne la suit pas. Trois panneaux de la ligne « Container Resources » donnent le CPU et la memoire de chaque conteneur en % de sa limite, et la part des periodes ou l'ordonnanceur l'a fait attendre (`container_cpu_cfs_throttled_periods_total` : plus de quelques % durables avec des fils libres sur l'hote = limite trop basse). La charge se lit contre le nombre de fils, l'echange contre son total, Redis contre la limite de son conteneur, le tas d'un worker contre sa part egale de la limite de l'API. Le debit reseau vient du groupe racine de cAdvisor : node-exporter tourne dans un reseau de conteneur et n'y voyait que sa propre carte. Le tableau 20 lit de meme le tas des workers en % de la limite, et le 01 les connexions contre la capacite de TOUS les workers.

> **Memoire par worker API (ADR-283)** : dans la ligne « Container Resources », deux panneaux lisent ce que chaque processus worker tient — `lia_worker_memory_bytes{kind="anon"}` (le tas, une serie par worker vivant, lue par le worker dans son propre `/proc/self/status`) et `voice_stt_recognizers_loaded` (les modeles whisper residents, ~0,8 Go chacun). cAdvisor ne voit que le conteneur ; c'est ici qu'on lit QUEL worker a charge quoi. L'alerte `ApiWorkerMemoryHigh` porte sur la premiere.

### 04 - HTTP & API Performance

Trafic HTTP detaille : requetes/s par endpoint, distribution latence (p50/p95/p99), taux d'erreur par code HTTP, metriques de rate limiting. Complement du dashboard 01 pour le diagnostic precis des problemes de performance API.

> **Labels `endpoint` bornes (v1.21.1)** : les labels des metriques HTTP (`http_requests_total`, `http_request_duration_seconds`) utilisent desormais le **template de route** matche (`/api/v1/journals/{entry_id}`) et non plus le chemin brut avec UUID ; les requetes non routees (404, scans de bots) sont regroupees sous `unmatched`, et la gauge `http_requests_in_progress`, etiquetee avant le routage, prend le template que le routage choisira (la regle et les expressions de FastAPI, `unmatched` sinon) : son ancien repli `{id}` laissait passer les noms (`/relations/{name}`) et chaque chemin de scan (revue du lot 9, 2026-10-02). Cardinalite bornee par construction. **Toute requete Grafana qui filtrait sur des chemins exacts contenant des identifiants doit etre adaptee aux templates.**

> **Bannissements anti-scan (ADR-353)** : trois panneaux en fin de tableau lisent les nouveaux bannissements par raison (`http_scan_bans_total{reason}`), les requêtes refusées pendant un bannissement (`http_scan_blocked_total`) et les gardes HTTP qui laissent passer faute de Redis (`http_scan_degraded_total{operation}`, `http_rate_limit_degraded_total`) — une panne du cache se voit, elle ne bloque personne.

### 05 - LLM Tokens & Cost

Dashboard le plus riche en panels avec le 07. Headlines de couts (jour, mois, projection), ventilation par modele et par node, consommation tokens (prompt, completion, cached), metriques d'efficacite (cout par requete, tokens par seconde). Section Loki pour le suivi par utilisateur. Performance des appels API LLM (latence, erreurs par provider). Cache LLM (hits/misses, erreurs, migrations de format) et economies estimees (`llm_cache_cost_saved_total`), fallbacks du cache pricing. Metriques de cout cumulees sur la duree de vie. La section compaction historique a ete deplacee vers le dashboard 22. Derniere ligne, la **completude comptable** des familles payees par la plateforme : `google_api_calls_unaccounted_total` (appels Google Maps Platform faits sans `TrackingContext` ambiant — attendu 0, `or vector(0)`, alerte `GoogleApiCallsUnaccounted`), le pendant cote Maps de `LLMCallsWithoutUsage`. Une ligne dediee suit la reecriture optionnelle des prompts d'image (ADR-315) : prompts ameliores sur 24 h et issues par heure (`image_prompt_enhancement_total{outcome}` — toute issue autre que `enhanced` envoie le prompt d'origine). La rangee « Prompt-cache writes by lifetime (ADR-362) » suit les ecritures au cache de prompt par duree (`llm_cache_write_tokens_total{lifetime}` : `short`, la duree par defaut du fournisseur, `extended`, l'heure de Claude), les reponses en flux qui ecrivent sans dire leur duree (`llm_cache_write_breakdown_missing_total` — attendu 0, alerte `LLMCacheWriteLifetimeUnreported`) et la reflexion des tours precedents gardee ou retiree par modele et par raison (`llm_prior_turn_thinking_blocks_total`).

**Datasources** : Prometheus + Loki (pour les logs de suivi utilisateur).

### 06 - Logs, Traces & Correlations

Observabilite unifiee. Volume de logs par niveau, recherche par `run_id` ou `user_id`, vue traces distribuees via Tempo, correlation metrique-vers-log et trace-vers-log. Section jobs background (scheduler). Aides a la recherche (templates LogQL et TraceQL).

Les traces : la duree des spans serveur de l'API (P50/P95/P99) et leur volume par route lisent les **span metrics** que le metrics generator de Tempo ecrit dans Prometheus (`traces_spanmetrics_latency_bucket`, `traces_spanmetrics_calls_total`) — toute plage, sans la limite de 3 h par requete des metriques TraceQL, que l'instance calcule depuis le 2026-12-26 pour Traces Drilldown (processeur `local-blocks`) ; le tableau liste les 100 dernieres traces serveur de l'API (TraceQL `{ resource.service.name = "lia-api" && kind = server }`). Les trois panels d'avant interrogeaient des spans `router*`/`response*` que rien n'emet et une syntaxe que Tempo refuse (2026-10-03). Une requete HTTP est UN span serveur : l'API n'emet plus de span par message ASGI (`http send`, un par morceau de flux SSE, 88 % de ses spans), et Grafana ne se trace plus lui-meme (59 % de tout ce que Tempo stockait).

**Datasources** : Prometheus + Loki + Tempo.

### 07 - Agent Orchestration Pipeline

Coeur du monitoring agent. Sections pour chaque etape du pipeline : router (decisions, confiance, latence), planner (plans crees, retries, validation, succes), orchestrateur (vagues d'execution, parallellisme), execution des nodes agent (duree, statut, erreurs), execution des outils (taux succes, latence par outil), contexte et etat (taille state, checkpoints), SSE streaming (TTFT, tokens/s, erreurs). Deux sections repliees completent le perimetre : background runs ADR-117 (producteurs detaches, statuts terminaux, resolution de contexte) et couche semantique ADR-120/121 (blocages du garde de parametres, expansion par evidence, fuites de termes semantiques detectees/autocorrigees, clarifications du validateur).

Two more collapsed rows close the pipeline's account of what it did. **Pipeline Step Failures** (ADR-346, which replaced the retired « Adaptive Replanner » row): the failed steps of executed plans over the range, as a total and by typed code (`pipeline_step_failures_total{error_code}` — a FOR_EACH item counted, its aggregate never, failures BEFORE the tool call included, `unclassified` for a free-form code). **Tool results reaching the answer** (ADR-347): failure verdicts corrected at the connector chokepoint, as a total and by tool (`tool_failure_verdict_corrected_total{tool_name}` — expected 0, every increment a formatter defect), and the pipeline data blocks the response did not read whole, by tool and reason (`pipeline_tool_data_truncated_total{tool_name, reason}` — `cut` or `dropped`, both stated to the model). The two totals read `or vector(0)`; the two ADR-347 bars keep only the tools above zero (`> 0`), so an empty bar is the expected state. The semantic row also counts the chained values refused for their meaning (ADR-335 amendment 2026-12-06), by door (`semantic_link_refusals_total{door}`): `pre_execution`, a plan the check rejected and the planner re-planned before it ran, and `runtime`, a step the guard refused at execution — expected 0, alert `SemanticLinkRefusedAtExecution`. Both series are exported at zero from boot.

### 08 - HITL Human-in-the-Loop

Monitoring des questions posees avant d'agir. Le total des interruptions lit `registry_hitl_interrupts_total` et la repartition des reponses `hitl_classification_method_total{decision}` : les compteurs `hitl_interrupts_total`, `hitl_resolutions_total`, `hitl_wait_duration_seconds` et `hitl_resumption_*` que ces panels lisaient n'avaient aucun ecrivain dans le code (2026-12-03), ils sont supprimes avec leurs panels. Qualite de classification (taux d'approbation, confiance), comportement utilisateur (temps de reponse, timeouts), analyse des editions de parametres et des rejets, metriques de reprise apres interruption HITL.

### 09 - Conversations & Users

Activite utilisateurs (sessions actives, repartition horaire), cycle de vie des conversations (creation, duree, longueur en messages), analyse de l'abandon (ou et quand les utilisateurs quittent), succes des agents par domaine et indicateurs de qualite. Section repliee : attachments en profondeur (duree upload par content_type, suppressions cleanup) et inscriptions par provider/statut. Une ligne dediee couvre les connexions entre comptes : messages relayes et evenements de cycle de vie par heure, et images partagees par issue (`peers_image_shares_total{outcome}`, ADR-316).

### 10 - OAuth, Connectors & MCP

Flux OAuth complet (initiations, callbacks, succes/echec, types d'erreurs), performance OAuth (latence d'echange de tokens, rafraichissement), sante des connecteurs Google (contacts, calendar, drive, gmail, tasks), metriques des serveurs MCP (admin et per-user : connexions, appels d'outils, erreurs). Sections repliees : OAuth en profondeur (erreurs de callback, durees initiate/activation, cycle de vie des verrous de refresh, verification par cle API) et formes de requetes contacts/email (types de requetes, resultats par requete). Les dernieres lignes suivent les condenses e-mail (ADR-287), le partage par e-mail (ADR-321), le catalogue MCP personnel, la section Outils (ADR-369) et ce que LIA y fait (`tool_assists_total`, `tool_assist_duration_seconds`, ADR-372).

### 11 - Voice & WebSocket

TTS : requetes et latence p95 par voix, taux et types d'erreurs, et les sessions WebSocket Fish Audio repondues en HTTP (`voice_tts_transport_fallbacks_total{provider, reason}`, ADR-345 : un echec en transit ou un silence, jamais un quota ni un refus), et les replis de la voix par raison (`voice_fallback_total{reason}`, dont `timeout` : la voix d'un tour qui a depasse son attente, redite par le chemin direct). Spoken comment: tokens of its model call by type, read from the shared `llm_tokens_consumed_total{node_name="voice_comment"}` like every model call (the dedicated `voice_comment_tokens_total` no longer exists), generation duration p95 and sentences per comment. Streaming audio : debit, qualite. STT : transcriptions via Sherpa-onnx Whisper (duree, precision). WebSocket : connexions actives, tickets d'authentification, latence.

### 12 - Channels / Telegram

Flux de messages Telegram (entrants/sortants, types), bindings utilisateur-canal (OTP, etat), securite (rate limiting, tentatives invalides), fonctionnalites canal (voix, HITL clavier, formatage).

### 13 - Proactive & Heartbeat

Taches proactives (selections, generations, envois), notifications heartbeat (volume, cout LLM de la decision + redaction), eligibilite (fenetres horaires, quotas, cooldowns, dedup), feedback utilisateur. Sections repliees : presence en lecture et reveils push (ADR-214/261) ; moments anticipes (ADR-281) ; **ce que le job nocturne des habitudes a appris** (ADR-214 c) — utilisateurs profiles, duree p95 du job, fenetres rejetees par raison, lignes miroir et besoins recurrents synchronises par action (`user_habits_synced_total`, `recurring_habits_synced_total`), blocs ambiants, ticks ecartes et echappees du rythme par balayage et par raison (`heartbeat_ticks_deferred_total{task_type, reason}`, `heartbeat_rhythm_escapes_total{task_type, reason}`), propositions d'habitudes par type et par transition, affichage sous une réponse du chat compris (`habit_proposals_total{kind, transition}`, `transition=shown_in_chat`, ADR-375) et actes refusés à l'acceptation, par type et par raison (`habit_proposal_action_failures_total{kind, reason}`) — tous avec `or vector(0)`, un compteur qui n'a jamais tire n'expose aucune serie. Les reveils push MIS EN FILE (`push_wakes_enqueued_total{provider}`) sont traces a cote de ceux SERVIS (`push_wakes_total`) : des reveils en file et aucun servi sur la fenetre `ALERT_CORE_PUSH_WAKE_STALL_WINDOW` declenchent l'alerte noyau `PushWakeSweepStalled` (ADR-304, runbook dedie). Un panneau compte les passages des **discussions proactives** par issue sur 24 h (ADR-358) ; la derniere section dit ce qu'occupent leurs **tables d'execution** — passages, ouvertures, envois, reservations et compartiments de budget, qui ne partent qu'avec le compte — en octets (`proactive_discussion_table_bytes`) et en lignes (`proactive_discussion_table_rows`, estimation du planificateur, comptage exact a defaut) : aucune retention n'est livree, elle se decide sur ce chiffre (AC-034). La section **Accounts lived in by a model** (ADR-430) montre, pour les comptes habités par un modèle, leurs séances par fin et par motif de réveil (`resident_sessions_total{trigger, end}`), leurs gestes et la ligne qui y a répondu (`resident_gestures_total{gesture, outcome}`), les réveils qu'un plafond retient, la durée d'une séance et le retard d'un réveil. Le plus grand nombre de séances échouées d'affilée (`resident_failures_in_a_row`) est lu dans leurs lignes, jamais sur une fenêtre de temps : le repos double à chaque échec, la fenêtre se viderait alors que le compte échoue encore. L'alerte `ResidentSessionsFailing` le lit (runbook dédié).

### 14 - Data Registry & Checkpoints

Data registry (items a la derniere mise a jour, expirations), checkpoints LangGraph (duree sauvegarde et chargement, taille payload, frequence) — les panneaux d'une recherche hybride de souvenirs, supprimee, sont retires (AC-006), et ceux du cache de l'index BM25 des espaces RAG avec cet index le 2026-12-21 (ADR-242). Section repliee : sante du repository de conversations (erreurs par version, cache de resolution d'id).

### 15 - LangGraph Framework Deep Dive

Metriques bas niveau LangGraph : execution de graphe (duree totale, nombre de noeuds traverses), gestion d'etat (taille, serialisation), latence par etage du tour de chat (`langgraph_stage_duration_seconds`, l'instrument du chantier TTFT — voir LATENCY_PLAN), erreurs de graphe. La section Langfuse est repliee et marquee : elle reste vide tant que `LANGFUSE_ENABLED=false`.

### 16 - Recording Rules & Alerts Health

Dashboard meta/operationnel. Sante des recording rules Prometheus (evaluation, erreurs, duree), validation de la configuration et securite de la stack d'observabilite, integrite du registre d'outils (`tool_module_import_failures_total` : toute valeur > 0 signifie qu'une famille entiere d'outils manque silencieusement du registre). (L'alerting Prometheus est reactive depuis ADR-119 — le noyau d'alertes actives se consulte dans Prometheus `/alerts`, Alertmanager et les pages Alerting de Grafana, voir README_ALERTING.md.)

Derniere ligne, **Observability pipeline** : les composants de la pile sont-ils joignables (`up`), les lignes expediees par Alloy et recues par Loki, les lignes perdues (abandonnees par Alloy, refusees par Loki — ce que lit l'alerte `LogsNotDelivered`), les spans recus et refuses par Tempo et, a cote, ceux que l'API a exportes ou perdus (ce que lit l'alerte `TracesNotDelivered`), ses span metrics et exemplars ecrits dans Prometheus, les series et exemplars de Prometheus, les flux Loki en memoire (la cardinalite qui avait fait tomber Loki en aout 2026). Un composant injoignable 10 minutes declenche `ObservabilityScrapeTargetMissing`.

### 17 - User Analytics & Geo

Vue geographique via Geomap (DB-IP Lite City, compteur `http_requests_by_country_total`). Engagement utilisateur (sessions, frequence, retention). Patterns d'activite (heures, jours). Usage par outil et par agent. Qualite et cout des conversations. Logs geo detailles via Loki.

**Datasources** : Prometheus + Loki (pour les logs geo).

---

### 18 - RAG Spaces / Knowledge Documents

Vue d'ensemble des espaces de connaissances RAG : espaces actifs, documents traites, taux de succes, requetes de retrieval, tokens embedding. Pipeline de traitement documents (rate, duree percentiles, distribution chunks, tailles uploads). Performance retrieval (rate, latence percentiles, chunks retournes, raisons de skip). Couts embedding (tokens par operation, distribution statuts documents). Section reindexation (historique runs, succes/echecs). Section repliee : recuperation de jobs par le reaper (`rag_jobs_recovered_total`). Le flux Drive pousse draine par pages bornees en nombre et en temps : `rag_drive_push_drains_total{end}` dit comment finit chaque drainage (`drained` complet, `truncated` coupe et remis en file, `held` quand un arbre a refuse sa fenetre : le jeton reste et la fenetre est rejouee, `rebased` apres des coupes repetees — ADR-304).

**Datasources** : Prometheus.

### 19 - Sub-agents & Skills

Executions de sous-agents ReAct via `ReactSubAgentRunner` (ADR-083) : spawns par agent et mode, duree (p50/p95/p99), tokens entrants/sortants, sous-agents actifs, erreurs par type. Vision de la delegation de taches aux agents parametres. How every sub-loop run ended (`subagent_outcomes_total{agent_name, outcome}` — `answered`, `closed_on_budget`, `truncated`, `empty`, `error`, ADR-083 amendment 2026-10-13), with a « Closed on budget (24h) » stat: runs whose budget ended the research and whose closing pass wrote the answer without tools, from what the loop had gathered — a rising count says the budget is too tight for the delegated tasks, or that tools keep failing. Row « Operations runs — the Claude CLI on a host » (ADR-408): the runs closed by kind and state (`lia_devops_runs_closed_total`), what waits — open runs and closed ones whose outcome reached nobody (`lia_devops_runs_open`, `lia_devops_runs_untold`) —, the age of the oldest open run (`lia_devops_oldest_open_run_seconds`) and the time since the recovery pass last completed a round (`lia_devops_recovery_last_pass_timestamp_seconds`). The three figures that wait are set from the journal's rows by the scheduler's leader; the alerts `DevOpsRunOutcomeUntold`, `DevOpsRunStuckOpen` and `DevOpsRecoveryStalled` read the same series.

### 20 - ReAct Agent & Browser

Mode d'execution ReAct : iterations par tour, appels d'outils, interruptions HITL tool-level, erreurs. Sessions navigateur headless (actions, navigation, tokens des snapshots). The overview's memory stat is « API Workers RSS (MiB) »: the sum of the live API workers' resident memory (`lia_worker_memory_bytes`, sampled from `/proc`, ADR-283) — it replaced « Browser Memory (MB) », whose `browser_memory_bytes` is gone; it excludes the Chromium child processes and is not a browser memory cap. **Passes de reprise par issue** (`react_recovery_turns_total{outcome}` : `resolved`, `partial`, `still_unresolved`, `cut` — ADR-310) et **replis du cache inter-tours** (`react_cross_turn_cache_fallback_total{reason}` : `cap`, `window` — ADR-308), tous deux avec `or vector(0)`.

### 21 - Health Metrics

Ingestion des echantillons sante (Apple Health) : volume par type, echecs d'authentification, rejets de validation, variations significatives detectees. Section repliee : doublons de batch ignores a l'ingestion.

### 22 - Compaction

Compaction de contexte v2. Ligne de sante en tete : compactions 24h, fallbacks truncation (rouge si > 0), erreurs, writer unavailable (rouge si > 0). Strategie mix, duree end-to-end et par chunk, timeouts par chunk et globaux, raisons de skip, tokens economises vs tokens consommes par la compaction. Dernier panneau : les tours que la fenetre du modele a refuses et ce qu'est devenue leur relance compactee unique (`compaction_overflow_replays_total{outcome}` : `replayed`, `replay_overflowed`, `refused_*` ; `or vector(0)`, zero attendu).

### 23 - Journals & User Model

Feature journaux : extraction (volume, duree, erreurs), actions sur les entrees par action/theme/source, signaux d'evidence, consolidation (distribution par niveau, promotions/demotions, dedup), age des entrees jamais injectees, portrait utilisateur (age, feedback, duree de compilation, injections dans les prompts).

### 24 - Telephony

Appels sortants agentiques : appels par statut terminal, duree des appels (plafonnee par la duree maximale de l'agent sur le portail ElevenLabs), reapers de recuperation T1 (notifications et syntheses de retour re-dispatchees apres crash), webhooks post-appel ignores par le filtre HMAC/foreign.

### 25 - Today Briefing

Page d'accueil Today Briefing (BRIEFING_DOMAIN) : duree de build par etat de cache (cold = LLM-bound, warm = quasi instantane), statuts de build par section (agenda, mails, meteo...), volume par section, invocations LLM (greeting / synthese) par issue, refreshes utilisateur (le rafraichissement d'une carte compte en `single`). Le chargement progressif (spec 2026-10-21 §5.8) a sa propre rangee : duree p95 et volume de chaque etape d'un chargement (`initial`, `section`, `text`, `refresh`, `briefing_act_step_duration_seconds`) ; la duree de build ne couvre plus que le refresh complet et les clients des routes de bundle.

### 26 - Product Value, Activation & Retention

Cockpit produit (ADR-178, spec `docs/superpowers/specs/2026-07-29-product-dashboard-program.md`). Repond a « combien d'utilisateurs obtiennent un resultat utile, a quel cout, reviennent-ils ? » sans dupliquer les dashboards techniques (liens de drill-down). 11 rows : scorecard executive (12 stats), North Star E1/E2, funnel d'activation, qualite agentique, HITL et brouillons, engagement/retention, connecteurs, routines/proactivite, recherche/mobile/performance percue, couts EUR, qualite des donnees. Trois etats de panel : **LIVE Prometheus** (series existantes : succes technique E3, feedback negatif, HITL, DAU/WAU avec caveat conversationnel, connecteurs, proactivite, TTFT, couts EUR DB-backed), **PRE-WIRED** (requetes posees sur les series `product_*` du pipeline outcomes — compteur + gauges DB-backed alimentees par le rollup horaire, `PRODUCT_ANALYTICS_ENABLED`), **LIVE PostgreSQL** (panels 3/5/18/27/31/32 : mediane de profondeur, first-pass proxy, signup->premiere valeur (ACT-03), cohortes hebdomadaires et sante des routines en SQL exact sur les vues en lecture seule). La North Star n'est jamais calculee depuis les compteurs Prometheus (etats E1/E2 mutables) : les gauges transportent des agregats SQL exacts.

La telemetrie client (Phase 4) alimente les familles `product_client_events_total` (funnel anonyme borne : landing, inscription, demo, PWA), `product_search_total` (recherche des reglages) et `product_web_vital_seconds`/`_ratio` (LCP/CLS) via `POST /api/v1/product/events` — endpoint a auth optionnelle, rate-limite par IP, schema borne par enums, emetteur frontend inerte sans `NEXT_PUBLIC_PRODUCT_TELEMETRY`. Le meme canal porte les **reponses refusees** (`kind: refusal`, session requise) : une requete reussie dont la page n'a pas pu lire la reponse. Elles alimentent `product_answer_refusals_total`, compteur sans etiquette (le premier refus est ainsi compte), lu par l'alerte `WebAnswerRefused` ; la route (gabarit du serveur, jamais le chemin envoye) et le code du probleme sont sur la ligne de log `web_answer_refused`.

**Datasources** : Prometheus + `postgres-product-readonly` (role `grafana_product_reader`, SELECT sur les 7 vues produit uniquement, `statement_timeout` 10s — cree par `task db:create-grafana-reader`). Alertes produit : la fraicheur (`ProductAggregatesStale`) est dans `alerts-core.yml` depuis le 2026-10-23 ; les trois alertes de comportement de `alerts-product.yml` restent NON montees, re-decidees au plus tard le 2026-12-15 sur une mesure de la production (ADR-178, amendement du 2026-10-23).

### 27 - Meetings

Enregistrement de reunion et compte rendu structure (ADR-258, ADR-259) : reunions par statut, duree de chaque etape du traitement (normalisation, transcription, synthese, indexation), moteur de transcription reellement utilise et ses issues, comptes rendus rendus, regeneres et reformates.

**Datasource** : Prometheus.

### 28 - Effect Ledger & Registers

Les trois registres de transparence (ADR-263, ADR-270) : effets reclames, clos et abandonnes par politique de mutation, consultations par domaine et par surface, lignes filees hors tour, lacunes du registre lui-meme — un panneau qui doit rester vide —, retard de scellement de la chaine de hachage et croissance des registres (`lia_ledger_rows`, `lia_ledger_bytes`).

**Datasource** : Prometheus.

### 29 - Workboard

Le tableau de tickets (ADR-276) : ce que LIA fait des tickets qu'elle tient (aboutis, rendus a la personne, echecs, runs ecartes faute de quota ou parce que la conversation est occupee), duree et issues de chaque run, notifications du tableau dans le chat et celles qui n'ont pas ete delivrees, rejeux d'une action approuvee, et le poids des transcriptions cachees que les runs laissent.

**Datasource** : Prometheus.

### 30 - Live

Le mode Live (ADR-299, ADR-300, ADR-301) : sessions terminees par issue, sessions actives, cles frappees et frappes refusees, duree des sessions (p50/p95), echanges purement vocaux archives, prolongations, echantillons de voix, echanges d'offre WebRTC, consultations des sessions directes et relais de leurs mots a la fin.

**Datasource** : Prometheus.

### 31 - Radio

La radio personnelle (ADR-324), en trois lignes. **Sessions** : departs qui ont pris leur place et departs refuses par code (`radio_session_starts_total{outcome}` — `radio_instance_full`, `radio_no_voice`, `radio_voice_unavailable`), fins de session par raison (`radio_sessions_ended_total{reason}` : un worker qui s'arrete ne termine rien), boucles cassees par un defaut (`radio_loop_failures_total`, attendu 0). **Production** : segments par issue et par format (`radio_segments_total{format, outcome}` — `produced`, `nothing_to_say`, les refus du redacteur et du verificateur, `voice_failed`, `mix_failed`, `error`) et duree de production d'un segment diffuse (p50/p95, `radio_segment_production_seconds`) : un p95 tres au-dessus des reglages `RADIO_STAGE_*` veut dire qu'un auditeur attend. Prises de dialogue par issue (`radio_dialogue_takes_total{outcome}` — `voiced`, `unplaced`, `failed`, ADR-345) : une prise que le flux horodate n'a pas su placer, ou qui a echoue, est redite ligne par ligne. Livraison que la voix n'a pas pu rendre, par dimension (`radio_delivery_unrendered_total{dimension}` — `energy`, `pace`, `tone`, `reaction`, ADR-324 decision 45) : un compteur regulier nomme ce que le moteur configure ne sait pas faire (Edge n'a pas de ton, OpenAI qu'une vitesse, ElevenLabs pas de rythme), pas une panne ; une reaction n'est proposee qu'a une voix qui la joue. **Redaction** : tics par issue (`completed`, `cut`, `failed`, `off`), age du dernier tic mene a son terme (`radio_newsroom_last_run_timestamp_seconds`, que lit l'alerte noyau `RadioNewsroomStalled`), flux lus ou en echec, sujets classes et purges, textes integraux, recherches de sites par issue, repertoires audio orphelins balayes (attendu 0). Tous les compteurs lisent `or vector(0)` : un compteur qui n'a jamais tire n'expose aucune serie.

**Datasource** : Prometheus.

### 32 - World arcade

Les bornes d'arcade du Monde de LIA (ADR-365), sans identite de personne ni de partie dans les etiquettes. **Commandes** : commandes de jeu par jeu et par issue (`world_game_commands_total{game, outcome}` — acceptees, et chaque refus nomme : debit, conflit, mauvais tour, coup illegal, table pleine, suspendue, hors de portee). **Ordinateur** : duree de preparation du coup (p95, `world_game_compute_seconds`, a comparer a `WORLD_ARCADE_BOT_SECONDS`), enfants explores par la recherche bornee (p95, `world_game_compute_nodes`) et replis vers un coup legal peu couteux par raison (`world_game_compute_fallback_total{reason}`) : un repli frequent veut dire que la recherche manque de temps, pas qu'un coup illegal est joue. **Autorite** : echecs d'integrite par zone (`world_authority_integrity_failures_total{area}`, attendu 0) — un etat produit par une transition que le lecteur strict refuse n'est jamais publie et ferme la connexion en 1011. Les compteurs rares lisent `or vector(0)` : un compteur qui n'a jamais tire n'expose aucune serie.

**Datasource** : Prometheus.

### 33 - News

La redaction de la section News : issues des lectures de flux, duree d'une collecte, attente d'admission d'un plan de lecture, appels modele encore ouverts par etat et euros reserves non regles. (Ancien `lia-news`, renumerote le 2026-12-03.)

**Datasource** : Prometheus.

### 34 - Phone ingestion (SMS)

La file d'envoi de l'ingestion téléphone (ADR-357) : issues de livraison validées par destination (`ingestion_delivery_outcomes_total{destination, outcome}`) et secondes écoulées depuis le dernier balayage mené à son terme (`time() - max(ingestion_delivery_sweep_timestamp_seconds)`). Un âge qui grandit sans retomber dit que les notifications de SMS ne partent plus, avant qu'une personne ne s'en aperçoive.

**Datasource** : Prometheus.

### 35 - Security & Accounts

Qui entre et ce qui est refuse a la porte : demandes et usages de reinitialisation de mot de passe, inscriptions, controle anti-robot (les series que lisent `PasswordResetAbuse`, `RegistrationBurst` et `TurnstileUnavailable`), second facteur (TOTP, passkeys), sessions revoquees, avis de nouvelle connexion, exports de compte, corps de requete refuses, motifs d'injection de prompt vus par surface, bannissements anti-scan. Cree le 2026-12-03 : huit de ces compteurs n'etaient lus par aucun panel.

**Datasource** : Prometheus.

---

## Variables et Datasources

### Variables de template

Tous les dashboards declarent au minimum :

| Variable | Type | Description | Dashboards |
|----------|------|-------------|------------|
| `$datasource` | Datasource (Prometheus) | Source de metriques principale, masquee (une seule source existe) | Tous |
| `$datasource_loki` | Datasource (Loki) | Source de logs, declaree seulement la ou un panel la lit | 06, 07, 17 |
| `$datasource_tempo` | Datasource (Tempo) | Source de traces | 06 |

Des variables supplementaires sont definies par dashboard selon le besoin (filtres endpoint, node_name, model, user_id, etc.).

### UIDs des datasources

Les fichiers JSON des dashboards referencent les datasources par UID :

```json
{
  "datasource": {
    "type": "prometheus",
    "uid": "prometheus"
  }
}
```

UIDs attendus : `prometheus`, `loki`, `tempo`. Ils doivent correspondre aux UIDs configures dans le provisioning Grafana.

---

## Troubleshooting

### Probleme 1 : Panel affiche "NO DATA"

**Etape 1 - Verifier que la metrique existe** :
```bash
curl http://localhost:9091/metrics | grep <nom_metrique>
```

> Note : le endpoint metrics est sur le port 9091 (HTTP), pas 8000 (HTTPS).

**Etape 2 - Verifier le scraping Prometheus** :

Ouvrir `http://localhost:9090/targets`. Tous les targets doivent etre `UP` avec un dernier scrape recent (< 30s).

**Etape 3 - Tester la requete dans Prometheus** :

Ouvrir `http://localhost:9090/graph` et executer la requete PromQL du panel. Si aucun resultat, la metrique n'est pas generee cote application.

**Etape 4 - Verifier les labels** :

Les causes frequentes de "NO DATA" avec une metrique qui existe :
- Label inexistant dans la requete (ex: `{currency="USD"}` alors que la metrique utilise `{currency="EUR"}`)
- Metrique renommee sans mise a jour du dashboard
- `sum by (label)` sur un label qui n'existe pas

Inspecter les labels reels :
```bash
curl http://localhost:9091/metrics | grep <nom_metrique> | head -5
```

### Probleme 2 : "Data source not found"

Verifier que les datasources sont provisionnes avec les bons UIDs (`prometheus`, `loki`, `tempo`). Dans les parametres du dashboard, verifier que les variables `$datasource`, `$datasource_loki`, `$datasource_tempo` sont correctement definies et pointent vers les bons types.

### Probleme 3 : Panels cAdvisor sans donnees

Verifier que le conteneur cAdvisor est en cours d'execution et que le filtre de nom de conteneur correspond. Les dashboards utilisent le pattern `lia.*` pour matcher les conteneurs du projet :
```promql
container_cpu_usage_seconds_total{name=~"lia.*"}
```

Un panneau ajoute sur une famille que la liste `keep` du job `cadvisor` (ou `postgresql`) ne garde pas affiche « No data » pour toujours : la liste ne garde que ce que les tableaux et les regles lisent (ADR-333, amendement du 2026-10-12). Ajouter la famille a la liste de `prometheus.yml` ; `test_pipeline_keep_lists_guard` refuse la construction tant que le panneau lit une serie que son job laisse tomber.

Verifier les noms reels des conteneurs :
```bash
docker ps --format "{{.Names}}"
```

### Probleme 4 : Panels Loki sans donnees (dashboards 05, 06, 17)

Verifier que :
1. Le collecteur (Grafana Alloy, service `promtail`) est en cours d'execution et collecte les logs de l'API
2. La datasource Loki est accessible dans Grafana (`http://localhost:3001` > Configuration > Data Sources)
3. Le job label correspond : `{job="api"}`

### Probleme 5 : Panels Tempo sans donnees (dashboard 06)

Verifier que :
1. L'export OTLP est configure dans l'API (variable d'environnement `OTEL_EXPORTER_OTLP_ENDPOINT`)
2. Tempo est en cours d'execution et accessible
3. La datasource Tempo est configuree dans Grafana avec l'UID `tempo`
4. Pour les panels de duree et de volume : le metrics generator de Tempo ecrit bien dans Prometheus (`traces_spanmetrics_calls_total` doit exister ; `remote_write` vers `prometheus:9090` dans `tempo.yml`)
5. Pour Traces Drilldown et toute requete `| rate()` : `localblocks processor not found` veut dire que le processeur `local-blocks` manque dans `overrides.defaults.metrics_generator.processors` de `tempo.yml`, ou que Tempo n'a pas redemarre depuis ; une plage de plus de 3 h est refusee par Tempo (`query_frontend.metrics.max_duration`)

### Probleme 6 : Geomap sans donnees (dashboard 17)

Le panel Geomap utilise le compteur `http_requests_by_country_total` alimente par la base DB-IP Lite City. Verifier que :
1. La base GeoIP est presente et accessible par l'API
2. Le middleware de geolocalisation est actif
3. Des requetes HTTP ont ete effectuees (la metrique se remplit avec le trafic reel)

---

## Maintenance

### Emplacement des fichiers

Les dashboards sont provisionnes depuis les fichiers JSON de `infrastructure/observability/grafana/dashboards/`, un par dashboard, nommes `<uid>.json` (catalogue ci-dessus).

### Ajouter un panel

1. **Definir la metrique** dans `apps/api/src/infrastructure/observability/metrics_*.py` et l'**ecrire** dans le code applicatif (une metrique declaree que rien n'ecrit est refusee).
2. **Ajouter le panel** a la fin de sa rangee, dans le JSON du dashboard : son `type`, son `title`, sa `description`, son unite, ses `targets`, et `gridPos` avec seulement `w` et `h`.
3. **`task dashboards:fix`** : l'identifiant, la position, les references de source, le mode de requete et la forme du fichier sont ecrits par la machine ; ce que seule une personne peut reparer est liste.
4. **`task lint:observability`** doit passer.
5. **`task dashboards:reload`** (developpement) : Grafana charge ses dashboards a son demarrage et quand on le lui demande. La relecture toutes les 10 s que declare son provider n'a pas repris un fichier modifie sur la pile de developpement (mesure 2026-12-04, deux fois, 45 s chacune) : demander, ne pas attendre. En production, verifier apres un deploiement qu'un dashboard modifie porte bien sa nouvelle date (`Dashboard settings` → `JSON Model`, ou relancer le conteneur Grafana).

### Ajouter un dashboard

Creer `<numero>-<slug>.json` (le numero suivant, sans trou) avec `uid` = nom du fichier, `title` = `<numero> - <Titre>`, le tag `lia` en premier, une `description` qui dit a quelle question il repond, et une premiere rangee. `task dashboards:fix` ecrit le reste du squelette. L'ajouter au tableau du catalogue.

### Conventions (tenues par le code)

`scripts/observability/dashboard_lint.py` est la norme, sous forme de controle et de reparation ; `apps/api/tests/unit/test_grafana_dashboard_lint_guard.py` epingle chaque regle sur un dashboard qui la viole, et `task lint:observability` (donc la CI) refuse un ecart. Le 2026-12-03, chaque requete de chaque panel repondait sans erreur et 24 panels lisaient pourtant une metrique que rien n'ecrivait, 19 requetes ne pouvaient pas rendre ce que disait leur titre, 75 courbes lisaient cinq minutes sur dix a trente, 6 dashboards portaient des identifiants en double : rien de cela n'est une erreur de syntaxe.

**Ce que la machine ecrit** (`task dashboards:fix`, jamais a la main) :

| Sujet | Forme canonique |
|---|---|
| Squelette | plage `now-7d` et rafraichissement `5m` (06 : `now-4h` / `30s`), le lien commun « LIA dashboards », `graphTooltip: 1`, fuseau du navigateur, annotations « API restarts » (active) et « Firing alerts » (a activer) |
| Sources | `{"type": "prometheus", "uid": "${datasource}"}` sur le panel ET sur chaque cible ; une variable de source n'est declaree que si un panel la lit |
| Identifiants et positions | identifiants uniques ; panels ranges dans l'ordre ou ils sont dessines et tasses (ce que fait la grille de Grafana), donc aucun chevauchement possible |
| Mode de requete | une courbe lit une requete `range` ; un chiffre seul (stat sans mini-courbe, jauge, barres, camembert, tableau) lit une requete `instant` : il affichait sinon la derniere valeur non nulle de la semaine comme une valeur courante |
| Zero de repli | `A or on() vector(0)` : le zero n'apparait que si `A` ne rend rien. `A or vector(0)` l'ajoutait toujours, en serie sans nom, a cote d'un resultat etiquete |
| Zero de repli hors legende | sur une courbe dont la legende nomme une etiquette, le zero de repli (sans etiquette, donc dessine « Value ») reste trace et sort de la legende et de l'infobulle (`custom.hideFrom`) |
| Quantile | jamais de zero de repli derriere un `histogram_quantile` : « p95 = 0 s » la ou rien n'a ete observe est une duree que personne n'a mesuree |
| Chiffre seul sans valeur | `noValue` vaut `0` pour un compte d'evenements (toute serie lue par `increase()` / `rate()`), `n/a` pour un ratio ou un quantile, celui-ci dans la couleur du texte : sans cela « No data » s'ecrit aussi gros que le chiffre, et en rouge la ou plus haut est mieux. Un compte lu par `increase()` s'affiche sans decimale (deux evenements se lisaient 2.03) |
| Marques de redemarrage | l'annotation « API restarts » est tracee en couleur attenuee : elle explique un trou, elle ne doit pas couvrir la serie |
| Fichier | cles triees, deux espaces, LF, une ligne finale ; ecrit a cote puis deplace d'un seul geste, pour que Grafana ne lise jamais une moitie de dashboard |

**Ce qu'une personne repare** (un constat par ecart) :

| Code | Regle |
|---|---|
| `unknown-label-matcher`, `-grouping`, `-legend` | un selecteur, un `by (...)` ou une legende ne nomme que des etiquettes que la serie porte (lues dans la declaration de la metrique, dans la regle, dans ce que le scrape ajoute) |
| `vector-matching` | les deux cotes d'une operation portent les memes etiquettes, sinon rien ne s'apparie et le resultat est vide |
| `raw-counter`, `rate-on-gauge`, `quantile-without-le` | un compteur se lit par `rate()` / `increase()`, jamais une jauge ; `histogram_quantile` garde `le` |
| `window` | sur une courbe : `[$__rate_interval]` (chaque echantillon lu une fois) ou une fenetre d'une heure et plus ; une regle calculee sur moins d'une heure se lit par `max_over_time` / `avg_over_time` sur le pas ; un chiffre seul nomme son horizon (fenetre fixe dans le titre, `$__range`, ou une variable) |
| `no-writer` | la metrique lue a un ecrivain dans le code |
| `age` | `time() - horodatage` filtre le zero (`horodatage > 0`) : une jauge vaut zero entre sa declaration et sa premiere ecriture, et l'age affiche etait alors celui de l'epoque (« 56 ans ») |
| `catalogue` | chaque dashboard est liste dans le catalogue de ce document, et le catalogue ne liste rien qui n'existe plus |
| `variable` | une variable est declaree, lue, et comparee par `=~` si elle prend plusieurs valeurs |
| `description`, `language`, `identity` | chaque panel dit ce qu'il lit et ce que veut dire un panel vide, est en anglais ; `uid` = `<numero>-<slug>` = nom du fichier |
| `unit` | chaque panel porte une unite ; une unite de date (`dateTime…`) lit des millisecondes (`* 1000`) ; une unite « par seconde » ne se pose ni sur un `increase()` ni sur un debit multiplie par 60, 3600 ou 86400 |
| `layout` | chaque panel est dans une rangee, sans chevauchement, sous un titre unique dans son dashboard ; une rangee tient au moins un panel |

Les memes regles de lecture s'appliquent aux **regles Prometheus chargees** : un panel qui lit une regle herite de ses defauts sans en montrer aucun.

Quatre conventions restent a la main :

1. **Une courbe d'evenements rares porte le zero de repli** (`... or on() vector(0)`) : sans lui, une semaine sans evenement dessine une boite « No data ». Un debit coeur n'en porte pas : son absence doit rester visible.
2. **Un quantile Loki est groupe** : sans `by (...)`, `quantile_over_time` rend une serie par ligne de log. `by (node_name)`, ou `by ()` pour un quantile global.
3. **Un evenement rare se compte par intervalle** dans les panels recents : `increase(x[$__rate_interval])`, en barres, unite `short`.
4. **Une regle dont le jeu d'etiquettes change prend un NOUVEAU nom** : sous l'ancien, ses series passees restent a cote des nouvelles pendant toute la retention (mesure 2026-12-04 : le P95 « tous endpoints » dessinait encore une soixantaine de lignes « P95 », celles de l'ancienne regle par endpoint).

**Une jauge qui compte des lignes est posee depuis les lignes** : deplacee par `inc()` / `dec()` seulement, elle repart de zero avec chaque worker et passe sous zero a la suppression d'une ligne plus ancienne (les cinq compteurs d'espaces, de documents et de sources RAG le 2026-12-03 : « 0 espace » apres chaque deploiement ; ils n'ont plus qu'un ecrivain, la lecture periodique de la base, et sont declares `mostrecent`, mode ou `inc()` et `dec()` levent). Seul le travail en cours se compte ainsi, declare dans `IN_FLIGHT_GAUGES` (`scripts/audit/measure_metric_coverage.py`, garde `test_metric_producer_guard.py`).

### Conventions de nommage des metriques

Suivre les bonnes pratiques Prometheus :

| Type | Suffixe | Exemple |
|------|---------|---------|
| Counter | `_total` | `http_requests_total` |
| Gauge | aucun | `db_connection_pool_size` |
| Histogram | `_seconds`, `_bytes` | `http_request_duration_seconds` |

**Labels** :
- Noms significatifs : `model`, `node_name`, `status`, `endpoint`
- Eviter la haute cardinalite (pas de `user_id` brut, utiliser `user_id_hash` si necessaire)
- Maximum ~10 labels par metrique

### Recording rules

Les recording rules sont definies dans `infrastructure/observability/prometheus/recording_rules.yml`. Elles pre-calculent les requetes couteuses (taux, percentiles, aggregations) pour accelerer le rendu des dashboards. Le dashboard 16 (Meta Health) surveille la sante de ces rules.

Convention : les rules de taux d'erreur dont le numerateur peut ne matcher aucune serie (aucun 5xx, aucune erreur DB...) utilisent `or vector(0)` (ou `or <selecteur vivant> * 0` pour preserver les labels) afin de rendre 0 au lieu d'un resultat vide.

### Versionning et rollback

Les dashboards sont versionnes dans git. Pour annuler une modification :
```bash
git checkout HEAD -- infrastructure/observability/grafana/dashboards/<fichier>.json
docker compose restart grafana
```

---

## Ressources

### Documentation interne

- `docs/technical/OBSERVABILITY_AGENTS.md` : 110+ metriques Prometheus detaillees
- `docs/technical/METRICS_REFERENCE.md` : Catalogue complet de toutes les metriques
- `docs/technical/LANGFUSE.md` : Observabilite LLM complementaire (Langfuse UI)

### Code source

**Dashboards** : `infrastructure/observability/grafana/dashboards/*.json` (un par dashboard)

**Metriques** :
- `apps/api/src/infrastructure/observability/metrics_agents.py`
- `apps/api/src/infrastructure/observability/metrics_langgraph.py`
- `apps/api/src/infrastructure/observability/metrics_database.py`
- `apps/api/src/core/middleware.py`

**Recording rules** : `infrastructure/observability/prometheus/recording_rules.yml`

### References externes

- [Prometheus Best Practices](https://prometheus.io/docs/practices/)
- [PromQL](https://prometheus.io/docs/prometheus/latest/querying/basics/)
- [Grafana Dashboard Best Practices](https://grafana.com/docs/grafana/latest/dashboards/build-dashboards/best-practices/)
- [Grafana Provisioning](https://grafana.com/docs/grafana/latest/administration/provisioning/)
- [LogQL (Loki)](https://grafana.com/docs/loki/latest/query/)
- [TraceQL (Tempo)](https://grafana.com/docs/tempo/latest/traceql/)

---

**Version** : 6.0
**Date** : 2026-12-03
**Auteur** : Equipe LIA
**Statut** : Production (35 dashboards ; panels comptés dans l'en-tête)
