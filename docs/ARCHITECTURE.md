# Architecture LIA

> Architecture complète du système multi-agents avec LangGraph, observabilité enterprise et sécurité GDPR
> **Version**: 7.0 (v6.5 + réalignement complet 2026-07 : Voice catalogue-driven ADR-081/082, Sub-Agents one-shot ADR-083, HITL replay-safe ADR-092/106, hardening sécurité ADR-093–099, Background Runs ADR-117, Alerting ADR-119, couche sémantique ADR-090/120/121, décompositions ADR-122/123/125, découplage auth/users ADR-126 — voir la section « Fonctionnalités v6.4 → v7.0 ») - 2026-07-11

## Contrats transverses des données consultées

Le [diagnostic d'exécution](technical/DEBUG_PANEL_ARCHITECTURE.md) est une observation
facultative à transport séparé. Sa visibilité possède les requêtes, minuteries et
copies diagnostiques ; ses baux expirables bornent l'arrêt distribué. Les producteurs
offrent leurs faits sans attente, sans nouvel appel modèle et sans écriture métier.
Le panneau relit explicitement les registres et la facture existants ; les contextes,
quotas, confirmations et le transport du chat conservent leurs propres contrats.

[News](technical/NEWS.md) collecte hors du graphe, conserve des révisions immuables et prépare des traductions par compte. Le flux, le lecteur, le dashboard et les outils de l'assistant lisent les mêmes projections passives. Les opérations payantes passent par des revendications PostgreSQL et la comptabilité native ; les textes et les reçus financiers ont des cycles de rétention distincts ([ADR-402](architecture/ADR-402-News-Owned-Evidence-And-Durable-Paid-Work.md)).

La qualification d'une source intervient après son autorisation et sa mise en
forme. Les mêmes annotations typées admises alimentent les cartes et la réponse
de l'assistante ; le doute laisse la source lisible sans inventer de badge.
Les décisions natives JEV restent séparées de l'exécution et de ses permissions,
avec des caches bornés par propriétaire, preuve et politique, et la comptabilité
réelle du fournisseur. Voir [la qualification email/agenda](technical/EMAIL_EVENT_CLASSIFICATION.md).

Les [copies de capacités entre pairs](technical/PEER_CAPABILITY_TRANSFERS.md)
s'appuient sur les installateurs natifs et des reçus durables : propriété du
destinataire, installation désactivée, bail et clôture sous fencing, aucun
transfert des identifiants configurés. Les tables et les règles d'effacement
sont décrites dans [le schéma](technical/DATABASE_SCHEMA.md).

Les présentations restent dérivées des faits : recherche des comptes rendus
côté serveur avant pagination ([réunions](technical/MEETINGS.md)), cartes HTML
déterministes et carte Position avant les lieux dans tous les formats, puis
activation interactive facturée au clic ([cartes HTML](technical/HTML_CARDS.md)).
Ces flux réutilisent les contrats de sources et de contexte existants sans
ajouter de clé d'état LangGraph pour une simple annotation ou un widget.

## Attendre moins, et le dire

Les sélections de texte partagent un fournisseur d'interface unique, monté sous
l'authentification. Les réponses locales et les propositions de formulaires passent
par [la porte des aides IA](technical/TOOL_ASSISTS.md), hors graphe, avec les mêmes
plafonds de dépense et registres. L'identité du compte et la navigation bornent
leur état temporaire. Les [préférences d'affichage](technical/DISPLAY_PREFERENCES.md)
conservent l'intention automatique séparée du thème effectivement rendu.

Le catalogue d'un serveur MCP personnel est un instantané rangé sur la ligne du
compte : chaque worker le sert, même juste après un redémarrage, pendant qu'un
seul le revalide en arrière-plan sous une revendication à jeton propriétaire.
Les serveurs qu'il faut interroger de nouveau sont préparés en parallèle sous un
plafond ; un serveur lent est nommé dans une notice, un serveur laissé de côté
termine sa préparation pour le message suivant, et un appel vérifie la
déclaration sur laquelle il s'appuie avant d'être envoyé. Voir
[ADR-366](architecture/ADR-366-Personal-MCP-Catalogue-Snapshot-Served-While-Revalidated-Verified-At-Use.md).

L'accueil se remplit carte par carte sous un même acte signé : ce que le cache
sert s'affiche d'emblée, chaque carte lente arrive par sa propre requête, et le
bonjour comme la synthèse s'écrivent une fois toutes les cartes arrivées. Voir
[ADR-271](architecture/ADR-271-One-Page-Load-One-Act-Of-Reading.md) et
[le domaine briefing](technical/BRIEFING_DOMAIN.md).

Une génération dont l'issue est inconnue n'est jamais relancée, et une requête
de connecteur n'est renvoyée que si elle ne peut pas répéter un acte : une
création d'événement porte l'idempotence propre au fournisseur. Voir
[ADR-221](architecture/ADR-221-Timeout-Par-Emplacement-Applique.md).

## Monde partagé et fonctions privées

Le [monde LIA](technical/WORLD_PROTOTYPE.md) propose une autre entrée dans
l'application authentifiée : le navigateur dessine le campus isométrique,
Redis arbitre l'admission, la file d'attente et les déplacements, et les panneaux
natifs conservent les permissions, les quotas et les approbations de la personne.
Le domaine `world` ne passe pas par LangGraph pour animer ou déplacer les acteurs.
La perte de Redis suspend cette autorité ; aucun monde local de secours ne peut
accepter des commandes concurrentes.

Les tickets à usage unique sont liés au cookie de session, puis transmis dans
la première trame WebSocket. Les projections partagées ne contiennent que les
identités consenties et les mouvements publics : la maison, la météo et les
activités personnelles restent privées. Les pairs acceptés et non bloqués voient
seulement un statut de connexion grossier, y compris la présence dans la maison.
Les échanges humains écrits restent distincts de la mémoire de l'assistante ;
leurs corps sont éphémères dans Redis et leurs tentatives facturables ont des
clôtures durables sans contenu dans PostgreSQL. Une traduction exige un accord
explicite, utilise le créneau natif dédié et conserve les limites de dépense.
Voir [ADR-365](architecture/ADR-365-Private-Native-LIA-In-An-Authoritative-Isometric-World.md).

L'installateur offre ce monde sur choix de l'exploitant, sans service Compose ni
clé supplémentaires. Le plafond `WORLD_ENABLED` et l'interrupteur administrateur
restent deux conditions distinctes. La voix directe entre personnes demeure une
proposition ; les preuves navigateur ne qualifient ni le matériel physique ni la
fidélité linguistique du fournisseur.

## La personne agit à la main

La section « Outils » ouvre le courrier, l'agenda, les tâches, les contacts, les
fichiers (Google Drive ou OneDrive) et les lampes Hue de la personne sans aucun modèle sur le chemin :
un contexte borné REST (`domains/workbench/`), une porte qui ouvre le client de
l'outil sans garder de session pendant que le fournisseur répond, une couture qui
transforme chaque échec en un refus stable par son type et son statut, et un
descripteur de ce que chaque fournisseur accepte et borne, seul offert par la
page. Ce qu'un client gagne pour l'atelier, les outils de l'assistant le gagnent
dans le même lot ; rien de ce que la personne fait à la main n'entre dans un
registre. Voir
[ADR-369](architecture/ADR-369-Workbench-The-Persons-Own-Door-To-Their-Services.md)
et [l'atelier](technical/WORKBENCH.md). Ce qu'un clic demande à LIA depuis ces écrans passe par une
autre porte, un contexte borné à part : un appel, une proposition, rien d'écrit chez le fournisseur
([ADR-372](architecture/ADR-372-What-LIA-Does-From-The-Tools-A-Click-A-Call-A-Proposal.md), [TOOL_ASSISTS](technical/TOOL_ASSISTS.md)).

## Ateliers et espaces privés

Cinq espaces vivent à côté de la conversation, chacun dans un contexte borné qui ne passe
pas par le graphe LangGraph : leurs appels de modèle partent de créneaux natifs, sont
réservés avant l'envoi et comptés dans les deux plafonds de dépense
([ADR-272](architecture/ADR-272-Every-Platform-Paid-Token-Answers-To-Both-Ceilings.md)),
et chaque capacité s'éteint sans effacer ce qui a été gardé
([ADR-280](architecture/ADR-280-Complete-Capability-Control.md)).

- **Rédaction** (`domains/writing/`) : le contenu est chiffré et versionné ; une proposition
  de LIA porte sur la révision qu'elle a lue et ne s'écrit qu'à l'acceptation, lue en
  modifications suivies ; l'édition Word passe par le moteur natif auto-hébergé
  ([ADR-398](architecture/ADR-398-Writing-Proposals-Need-Revision-Authority.md),
  [WRITING_WORKSPACE](technical/WRITING_WORKSPACE.md)).
- **Média** (`domains/media/`) : un programme TV lu à des sources XMLTV déclarées par pays et
  stocké par génération (un rafraîchissement raté garde la dernière bonne), le cinéma lu chez
  TMDB, Stream pour les films et séries avec offres régionales datées, une liste personnelle
  typée commune et une alerte « film de ma liste » revendiquée une fois par journée TV.
  L'admission Stream est partagée entre workers ; chaque geste IA possède un reçu PostgreSQL
  durable, relu sans réexécution après perte du cache ou résultat incertain
  ([ADR-401](architecture/ADR-401-Media-Reads-Declared-Sources-And-Tells-A-Kept-Film-Once-A-TV-Day.md),
  [MEDIA](technical/MEDIA.md)).
- **Théâtre et Quartier des langues** (`domains/training/`, `domains/language_learning/`) : une
  séance n'est pas une discussion et ne nourrit ni mémoire ni journal ; le carnet planifie ses
  révisions par FSRS sans modèle ; la voix passe par la clé Live de la personne, sur un agent de
  répétition vide ([ADR-396](architecture/ADR-396-Private-Practice-The-Theatre-And-The-Language-Quarter.md),
  [THEATRE](technical/THEATRE.md), [LANGUAGE_QUARTER](technical/LANGUAGE_QUARTER.md)).
- **Concentration** (`domains/focus/`) : des intervalles déterministes, sans modèle ni exécution
  de conversation, partagés entre pairs connectés sans rien révéler du travail de chacun
  ([ADR-392](architecture/ADR-392-Focus-Keeps-Time-Private-And-Execution-Owned.md),
  [FOCUS](technical/FOCUS.md)).

Deux balayages hors tour complètent ces espaces : l'analyse de la boîte de réception juge
chaque mail une seule fois (un tri, puis un brief sur deux créneaux dédiés) et tout écran lit
ce jugement ([ADR-399](architecture/ADR-399-The-Inbox-Analysis-Judges-Each-Mail-Once.md)) ;
les alertes météo évaluent les seuils de la personne sans aucun modèle
([ADR-397](architecture/ADR-397-Weather-Alerts-Are-Deterministic-Claimed-And-Bounded.md)).

## Le fil, les surfaces et les appareils

- **Le fil** (`domains/feed/`) est un domaine en lecture seule, sans modèle ni tâche planifiée :
  une MISE À JOUR lit les fournisseurs et inscrit des clés d'occurrence (`feed_entries`), un
  AFFICHAGE relit les enregistrements de LIA et ne montre que les clés inscrites ; rien n'est
  copié, un effacement s'en va aussitôt. Une source par type, dans un registre complet au
  démarrage ; la page s'ouvre sur la dernière lecture gardée par le navigateur
  ([ADR-422](architecture/ADR-422-The-Feed-An-Update-Registers-A-Display-Reads-Again.md),
  [FEED](technical/FEED.md)).
- **Chaque domaine d'agent est décidé sur chaque surface** : une table
  (`domains/shared/domain_surfaces.py`) dit ce que la voix en fait et quelle clé de chaque surface
  qui raconte (briefing, fil, radio, heartbeat, discussions, routines) le dit, ou pourquoi aucune ;
  le démarrage refuse un domaine sans sa ligne
  ([ADR-423](architecture/ADR-423-Every-Agent-Domain-Is-Decided-On-Every-Surface.md)).
- **Un appareil ouvre la session Live directe de la personne** par une clé à lui (Audio Direct,
  porte `/assistant/live`), sur le choix Live du compte ; l'audio va de l'appareil au fournisseur,
  jamais par LIA, et une seule session vocale tourne à la fois. Le micrologiciel du compagnon
  ESP32-S3 vit dans `devices/companion/`
  ([ADR-424](architecture/ADR-424-Audio-Direct-A-Device-Key-Opens-The-Persons-Live-Direct-Session.md),
  [COMPANION_FIRMWARE](technical/COMPANION_FIRMWARE.md)).
- **Un compagnon peut être un vrai modèle 3D** lu par le même rig : ce qui montre une image est
  une interface (`rig/writer.ts`), une image WebGL par image de l'horloge partagée
  ([ADR-425](architecture/ADR-425-A-Companion-Can-Be-A-Real-3D-Model-Read-From-The-Same-Rig.md),
  [COMPANION_3D](technical/COMPANION_3D.md)).

## 📋 Table des Matières

- [Vue d'Ensemble](#-vue-densemble)
- [Principes Architecturaux](#-principes-architecturaux)
- [Architecture Globale](#-architecture-globale)
- [Architecture Backend](#-architecture-backend)
- [Architecture Frontend](#-architecture-frontend)
- [Architecture Multi-Agents](#-architecture-multi-agents)
- [INTELLIPLANNER](#-intelliplanner---orchestration-avancée)
- [Gestion de l'État](#-gestion-de-létat)
- [Sécurité & Authentification](#-sécurité--authentification)
- [Observabilité](#-observabilité)
- [Patterns & Best Practices](#-patterns--best-practices)
- [Scalabilité & Performance](#-scalabilité--performance)
- [Infrastructure Avancée](#-infrastructure-avancée)
  - [Background Jobs & Scheduler](#background-jobs--scheduler-apscheduler)
  - [Reminder Notifications](#reminder-notification-job-adr-051)
- [Fonctionnalités v6.0](#-fonctionnalités-v60)
  - [Skills System](#skills-system)
  - [Voice Mode](#voice-mode)
  - [Interest Learning](#interest-learning-system)
  - [OAuth Health Check](#oauth-health-check)
  - [Hybrid Memory Search](#hybrid-memory-search)
- [Fonctionnalités v6.1](#-fonctionnalités-v61)
  - [Google API Tracking](#google-api-tracking)
  - [Consumption Exports](#consumption-exports)
- [Fonctionnalités v6.2 (evolution)](#-fonctionnalités-v62-evolution)
  - [Web Fetch Tool](#web-fetch-tool-evolution-f1)
  - [MCP Per-User](#mcp-per-user-evolution-f2)
  - [Admin MCP Per-Server Routing](#admin-mcp-per-server-routing-evolution-f25)
  - [Multi-Channel Telegram](#multi-channel-telegram-evolution-f3)
  - [Heartbeat Autonome](#heartbeat-autonome-evolution-f5)
- [Fonctionnalités v6.3](#-fonctionnalités-v63)
  - [Sub-Agents](#sub-agents--délégation-éphémère-f6--adr-083)
  - [Browser Control](#browser-control--web-automation-f7)
  - [Personal Journals](#personal-journals--carnets-de-bord-stratifiés-f8)
- [Fonctionnalités v6.4 → v7.0](#-fonctionnalités-v64--v70-2026-05--2026-07)
- [Références](#-références)

---

## 🎯 Vue d'Ensemble

LIA est une **plateforme d'assistant conversationnel entreprise** construite sur une architecture micro-services modulaire avec orchestration multi-agents via LangGraph.

### Caractéristiques Principales

- **Monorepo** : Backend Python + Frontend Next.js avec workspaces PNPM
- **Domain-Driven Design (DDD)** : 20+ bounded contexts isolés
- **Architecture Async-First** : FastAPI async, SQLAlchemy async, asyncio natif
- **Stateless Backend** : State centralisé (PostgreSQL checkpoints + Redis sessions)
- **Event-Driven** : SSE streaming pour communication temps-réel
- **Multi-Provider LLM** : Abstraction via Factory pattern (7 providers supportés)
- **Enterprise-Grade Observability** : Prometheus, Grafana, Loki, Tempo, Langfuse

### Métriques Projet

Ordres de grandeur mesurés le 2026-11-14 (`git ls-files`) ; les valeurs exactes que le code possède — métriques, ADR, versions — sont tenues par `task release:check` dans le README et la landing, pas ici.

| Métrique | Valeur |
|----------|--------|
| **Lignes de Code** | 1 200 000+ hors tests (Python, TypeScript, CSS — mesure du README) |
| **Modules Python** | 4 200+ (`apps/api/src`) |
| **Fichiers TypeScript** | 2 100+ hors tests (`apps/web/src`) |
| **Tests** | 4 200+ fichiers pytest, 1 500+ fichiers vitest |
| **Métriques Prometheus** | 670+ |
| **Dashboards Grafana** | 33 |
| **Routes d'API** | 800+ |
| **LLM Providers** | 7 (catalogue en base, ADR-244) |
| **Domaines d'outils** | 20+ (deux agents compilés, ADR-371) |
| **Tools** | 340 exposés au catalogue |
| **Fichiers Prompts** | 220+ (`prompts/v1/`) |
| **Langues i18n** | 6 |

---

## 🏛️ Principes Architecturaux

### 1. Domain-Driven Design (DDD)

Chaque domaine est un **bounded context** isolé avec :
- Ses propres modèles (SQLAlchemy)
- Son repository (CRUD)
- Son service layer (business logic)
- Ses schemas Pydantic (API contracts)

**23 domaines principaux** (sur les bounded contexts fonctionnels que compte
`apps/api/src/domains/`, hors `shared/`, dont le compte est dans
`apps/web/src/data/maps/facts.json` — la liste ci-dessous est une sélection
des plus structurants, pas un inventaire) :
1. **agents** - Orchestration LangGraph, outils groupés par domaine dans les manifestes, deux agents compilés (ADR-371) (cœur du système)
2. **auth** - Authentification et autorisation
3. **users** - Gestion utilisateurs
4. **connectors** - Intégrations externes (Google, Apple iCloud, Microsoft 365, Philips Hue)
5. **conversations** - Persistence conversations (checkpoints)
6. **chat** - Routing messages et SSE streaming
7. **llm** - Pricing et cost tracking LLM ; **push_relay** (ADR-246) — relais de réveil sans état des coques iOS : la poignée EST le jeton scellé, aucune table, deux endpoints
8. **google_api** - Google Maps Platform tracking, pricing, and consumption exports (v6.1, user export v1.9.1)
9. **personalities** - Personnalités assistant (ton, style réponses)
10. **voice** - Synthèse vocale TTS (Edge / OpenAI / ElevenLabs / Gemini / Fish Audio, catalogue-driven ADR-081, une porte et une allocation par compte ADR-345) et STT (Whisper local, ou le moteur distant du créneau `voice_transcription` — ElevenLabs Scribe, OpenAI ou Fish Audio, ADR-080, ADR-345)
11. **memories** - Mémoire long-terme sémantique (pgvector + BM25)
12. **interests** - Interest Learning System (extraction automatique)
13. **system_settings** - Configuration système et préférences globales
14. **scheduled_actions** - Actions planifiées récurrentes (moteur `core/recurrence`)
15. **user_mcp** - Serveurs MCP utilisateur (CRUD per-user, Model Context Protocol, auto-génération de description LLM)
16. **plugins** - Client Agent Plugins (standard ouvert agent-plugins.org, ADR-225) : import de paquets portables regroupant skills + serveurs MCP, rapport par composant, désinstallation groupée
16. **channels** - Canaux de messagerie externes (Telegram) avec OTP linking, HITL inline keyboards, voice STT
17. **rag_spaces** - Espaces de connaissances RAG : user spaces (upload, embedding Gemini, recherche sémantique + bonus lexical BM25, injection Response Node) et system spaces (FAQ built-in, App Identity, lazy-loaded au démarrage)
18. **sub_agents** - Sous-agents persistants spécialisés (F6) : délégation, templates, token guard-rails, pipeline simplifié
19. **journals** - Carnets de bord personnels (Personal Journals) : extraction post-conversation, consolidation périodique, injection sémantique
20. **peers** - Connexions entre utilisateurs de l'instance (ADR-180) : découverte opt-in par nom exact, cycle de vie demande/acceptation/blocage silencieux, relais de messages assistant-à-assistant (draft HITL, coût imputé à l'émetteur), partages lecture seule par connexion (calendrier, tâches) avec journal d'accès — moteur de livraison dans `infrastructure/scheduler/` (frontière F009)
21. **feature_switches** - Capacités de plateforme administrables (ADR-217) : registre déclaratif des capacités non connecteur (`PlatformCapability`), deux bornes composées (déploiement ∧ opérateur, la plus petite gagne) et trois modes d'application déclarés — `agents` (exclusion du catalogue offert au planificateur), `route_enforced` (dépendance de routeur, code stable), `service_enforced` (point d'étranglement interne, pour les capacités sans route). Deux gardes de démarrage recalculent la déclaration contre le catalogue et les routeurs réels
22. **live** - Le mode Live vocal (ADR-299, ADR-300) : une session parole à parole sur la clé de la personne (Gemini Live, GPT-Live, ElevenLabs Agents — catégorie de connecteur `live`, additive), la voix déléguant chaque demande au moteur du chat par une fonction déclarée, une session par compte, la carte de clôture aux chiffres exacts, une session directe qui tient les outils de lecture derrière une porte unique, la facture du fournisseur montrée et jamais enregistrée
23. **voice_sessions** - Ce que les deux lignes vocales partagent (ADR-301) : `VoiceSession` à clé neutre au porteur, la transcription (échanges délégués marqués en entier), la projection vocale épinglée par un corpus partagé avec le navigateur, les requêtes de résumé et le bloc de délégation de chaque mandat — une politique par MODE (Live / Live direct), une clôture pour le téléphone et le navigateur (`infrastructure/scheduler/voice_session_closing.py`), qui apprend de chaque chose dite dans la session (`infrastructure/scheduler/voice_learning.py`)

### 2. Async-First

**Tout est asynchrone** pour maximiser la concurrence :
```python
# FastAPI routes
@router.post("/chat")
async def process_message(...):
    async with uow:  # Async context manager
        result = await service.process_message(...)
    return result

# SQLAlchemy queries
async with AsyncSession() as session:
    users = await session.execute(select(User))

# LangGraph nodes
async def router_node(state: MessagesState) -> dict:
    response = await llm.ainvoke(messages)
    return {"routing_history": [response]}
```

### Restitution vocale et disposition flottante

Le [domaine avatar](technical/SPEAKING_AVATAR.md) ajoute un visage optionnel à
la voix existante, avec une seule sortie audible. L’API possède la connexion
Simli : ticket à usage unique, jeton chiffré, relais de signalisation et de PCM,
présence validée et fermeture de la génération exacte avant libération du bail
Redis. Le média WebRTC retourné relie le fournisseur au navigateur. Une file PCM
bornée suit la lecture réelle des longues réponses Live ; une interruption ne
rejoue jamais un préfixe déjà potentiellement entendu. Le bouton d’arrêt et son
résultat restent accessibles hors de la frontière d’erreur du chat. L’intégration
reste expérimentale, sous [ADR-334](architecture/ADR-334-Personal-Speaking-Avatar-And-One-Audible-Output.md).

Avatar, compagnon animé et raccourcis partagent une géométrie flottante dans
`apps/web/src/hooks/floating-layout.ts` et `apps/web/src/lib/floating-position.ts`.
Les mesures sont mises en cache puis renouvelées sur événement de viewport ou
redimensionnement. Le clavier, le zoom et la rotation corrigent la position
affichée sans réécrire la préférence de la personne ; seuls ses déplacements
explicites la changent. Sur téléphone, rien d’autre ne place le compagnon : ni
évitement des commandes, ni réduction automatique en point — la personne le
déplace ou le réduit elle-même ([ADR-240](architecture/ADR-240-expressive-eyes-widget.md),
amendement 2026-10-17). Ce contrat s’applique au navigateur comme à la PWA.

### 3. Separation of Concerns

**Layered Architecture** :
```
Presentation Layer (API Routes)
    ↓
Service Layer (Business Logic)
    ↓
Repository Layer (Data Access)
    ↓
Infrastructure Layer (Database, Cache, LLM)
```

### 4. Immutability & Functional Patterns

- State updates via **reducers** (LangGraph)
- No in-place mutations
- Pure functions où possible
- Type hints exhaustifs (Pydantic models)

### 5. Observability as Code

- Métriques Prometheus embarquées dans le code
- Logs structurés (structlog) avec contexte
- Distributed tracing avec trace_id propagation
- PII filtering automatique

---

## 🏗️ Architecture Globale

### Diagramme de Déploiement

```
┌────────────────────────────────────────────────────────────────────┐
│                          USERS (Browsers)                           │
└────────────────────────────┬───────────────────────────────────────┘
                             │ HTTPS
                             │
┌────────────────────────────┴───────────────────────────────────────┐
│               Cloudflare Tunnel (cloudflared)                       │
│      entrée publique unique — ports loopback-bound (ADR-093)        │
└────────────────────┬───────────────────────┬───────────────────────┘
                     │                       │
        ┌────────────┴──────────┐   ┌───────┴────────────┐
        │  Frontend (Next.js)   │   │  Backend (FastAPI) │
        │  - SSR Pages          │   │  - REST API        │
        │  - Static Assets      │   │  - SSE Streaming   │
        │  - Client State       │   │  - WebSocket (voix)│
        └───────────────────────┘   └──────┬─────────────┘
                                           │
        ┌──────────────────────────────────┼──────────────┐
        │                                  │              │
┌───────┴─────────┐  ┌──────────────┴─────┴───┐  ┌──────┴────────┐
│  PostgreSQL 16  │  │      Redis 7.4          │  │ External APIs │
│  - User data    │  │  - Sessions (BFF)       │  │ - OpenAI      │
│  - Conversations│  │  - Cache (tools)        │  │ - Anthropic   │
│  - Checkpoints  │  │  - Locks (OAuth)        │  │ - Google APIs │
│  - LLM Pricing  │  │  - Rate limiting        │  │ - Langfuse    │
└─────────────────┘  └────────────────────────┘  └───────────────┘
        │                                                │
        │                                                │
┌───────┴────────────────────────────────────────────────┴──────────┐
│                  Observability Stack                               │
│  ┌──────────────┐  ┌──────────┐  ┌──────┐  ┌────────────────┐   │
│  │  Prometheus  │  │ Grafana  │  │ Loki │  │ Tempo (Traces) │   │
│  │  (Metrics)   │  │(Dashboards│  │(Logs)│  │  (Distributed) │   │
│  └──────────────┘  └──────────┘  └──────┘  └────────────────┘   │
└──────────────────────────────────────────────────────────────────┘
```

### Flow de Requête Typique

```mermaid
sequenceDiagram
    participant U as User Browser
    participant F as Frontend (Next.js)
    participant B as Backend (FastAPI)
    participant LG as LangGraph
    participant LLM as LLM Provider
    participant DB as PostgreSQL
    participant R as Redis
    participant P as Prometheus

    U->>F: User message
    F->>B: POST /api/v1/agents/chat/stream (SSE)
    B->>R: Validate session
    R-->>B: Session valid
    B->>DB: Load checkpoint
    DB-->>B: Last state
    B->>LG: Invoke graph (astream)

    loop Agent Execution
        LG->>LLM: Router decision
        LLM-->>LG: Response
        LG->>P: Record metrics
        LG->>B: SSE event (partial)
        B->>F: Stream chunk
        F->>U: Update UI
    end

    LG->>DB: Save checkpoint
    LG-->>B: Final state
    B->>F: SSE complete
    F->>U: Display result
```

> **Note (ADR-117)** : avec `BACKGROUND_RUNS_ENABLED=true`, la génération est exécutée par un producteur détaché qui publie chaque chunk dans un Redis Stream par run ; l'endpoint SSE n'est qu'un abonné. La génération survit ainsi aux déconnexions client, se réattache en live au retour et peut être annulée cross-worker. Voir [BACKGROUND_RUNS.md](technical/BACKGROUND_RUNS.md).

---

## 🔧 Architecture Backend

### Structure Projet

```
apps/api/src/
├── main.py                      # Application entry point (FastAPI app)
├── api/                         # HTTP layer
│   └── v1/
│       ├── routes.py            # Main router with all sub-routers
│       └── dependencies.py      # FastAPI dependencies
│
├── core/                        # Core infrastructure
│   ├── config/                  # ⭐ Modular configuration (ADR-009)
│   │   ├── __init__.py          #    Settings (multiple inheritance composition)
│   │   ├── security.py          #    SecuritySettings (OAuth, JWT, cookies)
│   │   ├── database.py          #    DatabaseSettings (PostgreSQL, Redis)
│   │   ├── observability.py     #    ObservabilitySettings (OTEL, Prometheus)
│   │   ├── llm.py               #    LLMSettings (LLM defaults; provider keys live in the database)
│   │   ├── agents.py            #    AgentsSettings (SSE, HITL, Router)
│   │   ├── connectors.py        #    ConnectorsSettings (Google APIs, rate limiting)
│   │   └── advanced.py          #    AdvancedSettings (pricing, i18n, features)
│   ├── bootstrap.py             # Initialization functions (testable)
│   ├── constants.py             # Application constants
│   ├── exceptions.py            # Custom exceptions
│   ├── repository.py            # BaseRepository[T] generic
│   ├── unit_of_work.py          # UnitOfWork pattern
│   └── oauth/                   # OAuth 2.1 implementation
│       ├── flow_handler.py      # PKCE flow
│       ├── providers/
│       │   ├── google.py        # Google OAuth provider
│       │   └── microsoft.py     # Microsoft Entra ID OAuth provider
│       └── exceptions.py
│
├── domains/                     # Domain layer (DDD)
│   ├── agents/                  # ⭐ Multi-agent system (primary domain)
│   │   ├── models.py            # SQLAlchemy models (if any)
│   │   ├── domain_schemas.py   # Domain-specific schemas
│   │   ├── api/                 # API layer for agents
│   │   │   ├── router.py
│   │   │   ├── schemas.py       # Request/Response DTOs
│   │   │   └── service.py       # Service layer
│   │   ├── graph.py             # LangGraph StateGraph builder
│   │   ├── nodes/               # LangGraph node functions (Architecture v3)
│   │   │   ├── router_node_v3.py   # Query analysis + routing
│   │   │   ├── planner_node_v3.py  # Smart planning with filtered catalogue
│   │   │   ├── approval_gate_node.py
│   │   │   ├── task_orchestrator_node.py
│   │   │   ├── response_node.py
│   │   │   ├── semantic_validator_node.py
│   │   │   └── decorators.py    # @node_with_metrics
│   │   ├── orchestration/       # Plan execution (v2.0)
│   │   │   ├── parallel_executor.py  # Main: asyncio.gather execution
│   │   │   ├── plan_schemas.py       # ExecutionPlan, ExecutionStep
│   │   │   ├── dependency_graph.py   # Wave calculation
│   │   │   ├── validator.py          # Plan validation
│   │   │   ├── condition_evaluator.py
│   │   │   ├── step_failure_metrics.py  # Failed steps counted by typed code
│   │   │   └── query_engine/         # Query execution
│   │   ├── registry/            # Agent & Tool registry
│   │   │   ├── agent_registry.py
│   │   │   ├── catalogue.py
│   │   │   ├── catalogue_loader.py
│   │   │   └── domain_taxonomy.py
│   │   ├── context/             # Tool context management
│   │   │   ├── manager.py       # ToolContextManager
│   │   │   ├── resolver.py      # Reference resolver
│   │   │   └── catalogue_manifests.py
│   │   ├── services/            # Domain services
│   │   │   ├── hitl/            # Human-in-the-Loop
│   │   │   │   ├── question_generator.py
│   │   │   │   ├── validator.py
│   │   │   │   └── resumption_strategies.py
│   │   │   ├── approval/        # Approval strategies
│   │   │   │   ├── evaluator.py
│   │   │   │   └── strategies.py
│   │   │   ├── catalogue/       # Tool catalogue filtering
│   │   │   │   ├── closure.py   # Required-handle closure (ADR-183)
│   │   │   │   └── strategies/  # normal_filtering, panic_filtering
│   │   │   ├── streaming/
│   │   │   │   └── service.py
│   │   │   └── orchestration/
│   │   │       └── service.py
│   │   ├── tools/               # LangChain tools
│   │   │   ├── base.py          # ConnectorTool abstract
│   │   │   ├── decorators.py    # @connector_tool
│   │   │   ├── google_contacts_tools.py
│   │   │   └── schemas.py
│   │   ├── prompts/             # Versioned prompts (consolidated to v1)
│   │   │   ├── prompt_loader.py # LRU cached loader
│   │   │   └── v1/              # Le Literal PromptName en tient la liste
│   │   └── utils/               # Domain utilities
│   │       ├── hitl_store.py
│   │       ├── message_windowing.py
│   │       ├── message_filters.py
│   │       ├── token_utils.py
│   │       └── state_cleanup.py
│   │
│   ├── auth/                    # Authentication domain
│   │   ├── models.py            # User model
│   │   ├── repository.py
│   │   ├── service.py
│   │   ├── router.py
│   │   └── schemas.py
│   │
│   ├── users/                   # User management
│   ├── connectors/              # OAuth connectors (Google, Apple, Microsoft 365, Philips Hue)
│   ├── conversations/           # Conversation persistence
│   ├── chat/                    # Chat routing
│   ├── llm/                     # LLM pricing
│   ├── attachments/             # File attachments & vision analysis (evolution F4)
│   ├── bookmarks/               # Kept answers — a copy, not a pointer (ADR-282)
│   ├── plugins/                 # Agent Plugins client (agent-plugins.org, ADR-225) — portable packages
│   ├── skills/                  # Skills system (agentskills.io) — SKILL.md files, cache, LLM activation
│   ├── ingestion/               # Phone ingestion: write-only tokens, replay receipts, per-destination outbox (ADR-357)
│   ├── sms/                     # Personal SMS archive: encrypted, assistant consent apart, sender identities (ADR-357)
│   ├── proactive_discussions/   # Discussions LIA opens: policy, longitudinal context, reserved budgets (ADR-358/359/360)
│   └── user_mcp/                # Per-user MCP server management (CRUD, DDD, LLM description)
│
└── infrastructure/              # Cross-cutting infrastructure
    ├── cache/                   # Redis abstractions
    │   ├── redis.py             # Redis client
    │   ├── session_store.py     # SessionStore (BFF)
    │   └── invalidation.py      # Cross-worker cache invalidation via Redis Pub/Sub (ADR-063)
    ├── rate_limiting/           # ⭐ Distributed rate limiting (Phase 2.4)
    │   ├── redis_limiter.py     #    RedisRateLimiter (sliding window, Lua scripts)
    │   └── http_scan.py         #    Scan bans shared by every worker (ADR-353)
    ├── llm/                     # LLM infrastructure
    │   ├── factory.py           # LLM factory with multi-provider
    │   ├── providers/
    │   │   └── adapter.py       # ProviderAdapter (temperature filtering)
    │   ├── instrumentation.py   # Langfuse callbacks
    │   ├── invoke_helpers.py    # Node metadata enrichment
    │   └── structured_output.py # Multi-provider structured output
    ├── observability/           # Observability
    │   ├── callbacks.py         # MetricsCallbackHandler
    │   ├── metrics_agents.py    # Prometheus metrics
    │   ├── pii_filter.py        # GDPR PII filtering
    │   └── token_extractor.py   # Token extraction
    ├── external/                # External API clients
    │   └── currency_api.py
    ├── scheduler/               # Background jobs (APScheduler)
    │   ├── currency_sync.py      # Currency rates sync (daily)
    │   ├── reminder_notification.py # Reminder processing (@every 1min)
    │   └── scheduled_action_executor.py # Scheduled actions (@every 60s)
    └── mcp/                     # MCP (Model Context Protocol) integration
        ├── client_manager.py    # Admin + per-user MCP client lifecycle
        ├── auth.py              # MCP server authentication
        ├── oauth_flow.py        # OAuth 2.1 flow for MCP servers
        ├── tool_adapter.py      # MCP tool → LangChain tool adaptation
        ├── user_tool_adapter.py # Per-user MCP tool binding
        ├── user_pool.py         # Connection pool (per-user sessions): memory, snapshot or network
        ├── user_preparation.py  # Parallel preparation of a turn's personal servers under a ceiling
        ├── catalogue_snapshot.py     # A personal server's catalogue kept on the account's row (ADR-366)
        ├── catalogue_revalidation.py # Background revalidation under an owner-token claim
        ├── pool_catalogue.py    # A pool entry's catalogue: warm, hydrated or discovered
        ├── declaration_check.py # The declaration a call relies on, verified at use
        ├── reference_content.py # read_me fetched at real use, once per server
        ├── user_context.py      # ContextVar[UserMCPToolsContext]
        ├── security.py          # MCP transport security
        ├── registration.py      # Server discovery & registration
        └── schemas.py           # MCP-specific Pydantic schemas
```

### Patterns Clés

#### 1. Repository Pattern

```python
# apps/api/src/core/repository.py
class BaseRepository(Generic[ModelType]):
    """Generic repository for type-safe CRUD operations."""

    def __init__(self, model: Type[ModelType], session: AsyncSession):
        self.model = model
        self.session = session

    async def get_by_id(self, id: UUID) -> ModelType | None:
        result = await self.session.execute(
            select(self.model).where(self.model.id == id)
        )
        return result.scalars().first()

    async def create(self, obj: ModelType) -> ModelType:
        self.session.add(obj)
        await self.session.flush()
        await self.session.refresh(obj)
        return obj

# Usage in domain
class UserRepository(BaseRepository[User]):
    async def get_by_email(self, email: str) -> User | None:
        result = await self.session.execute(
            select(User).where(User.email == email)
        )
        return result.scalars().first()
```

#### 2. Unit of Work Pattern

```python
# apps/api/src/core/unit_of_work.py
class UnitOfWork:
    """Transaction boundary for repositories."""

    def __init__(self, session_factory: async_sessionmaker):
        self.session_factory = session_factory

    async def __aenter__(self):
        self.session = self.session_factory()

        # Initialize all repositories
        self.users = UserRepository(User, self.session)
        self.connectors = ConnectorRepository(Connector, self.session)
        # ...

        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        if exc_type:
            await self.session.rollback()
        else:
            await self.session.commit()
        await self.session.close()

# Usage
async with UnitOfWork(session_factory) as uow:
    user = await uow.users.get_by_id(user_id)
    user.name = "Updated"
    # Auto-commit on exit
```

#### 3. Service Layer Pattern

```python
# Domain service encapsulates business logic
class AgentService:
    def __init__(
        self,
        uow: UnitOfWork,
        graph: CompiledStateGraph,
        checkpointer: AsyncPostgresSaver,
    ):
        self.uow = uow
        self.graph = graph
        self.checkpointer = checkpointer

    async def process_message(
        self,
        conversation_id: UUID,
        user_message: str,
        user_id: UUID,
    ) -> AsyncGenerator[ServerSentEvent, None]:
        """
        Business logic for processing a user message.
        Orchestrates: graph invocation, checkpoint loading, streaming.
        """
        # Load conversation
        async with self.uow:
            conversation = await self.uow.conversations.get_by_id(conversation_id)

        # Create config with thread_id for checkpoint loading
        config = RunnableConfig(
            configurable={"thread_id": str(conversation_id)}
        )

        # Stream graph execution
        async for event in self.graph.astream(input_state, config=config):
            yield ServerSentEvent(data=json.dumps(event))
```

---

## ⚙️ Configuration & Infrastructure

### Configuration Modulaire (ADR-009)

**Problème résolu** : Le fichier monolithique `config.py` (1782 lignes) était devenu difficile à maintenir, tester et naviguer.

**Solution** : Split en modules thématiques via multiple inheritance pattern (9 au découpage ; **64** mesurés le 2026-11-28, une classe de réglages chacun).

#### Structure

```
src/core/config/
├── __init__.py           # Settings class (composition via multiple inheritance)
├── security.py           # SecuritySettings (OAuth, JWT, session cookies)
├── database.py           # DatabaseSettings (PostgreSQL, Redis, pool config)
├── observability.py      # ObservabilitySettings (OTEL, Prometheus, Langfuse)
├── llm.py                # LLMSettings (LLM defaults; provider keys live in the database)
├── agents.py             # AgentsSettings (SSE, HITL, Router, Planner, Memory)
├── connectors.py         # ConnectorsSettings (Google APIs, rate limiting)
├── voice.py              # VoiceSettings (Edge TTS, voice comments)
├── usage_limits.py       # UsageLimitsSettings (per-user quotas + instance daily budget, ADR-216)
├── demo.py               # DemoSettings (demonstrator mode: signup ceiling, purge, capabilities)
└── advanced.py           # AdvancedSettings (pricing, i18n, feature flags)
# (extract — the package composes 64 domain settings modules into one Settings class)
```

#### Multiple Inheritance Composition

```python
# src/core/config/__init__.py
from .security import SecuritySettings
from .database import DatabaseSettings
# ... autres imports

class Settings(
    SecuritySettings,
    DatabaseSettings,
    ObservabilitySettings,
    LLMSettings,
    AgentsSettings,
    ConnectorsSettings,
    VoiceSettings,
    UsageLimitsSettings,
    AdvancedSettings,
    BaseSettings  # Pydantic base (MUST be last for MRO)
):
    """
    Unified settings via multiple inheritance.
    Each mixin provides domain-specific configuration.
    """
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False
    )
```

**Usage (rétrocompatible 100%)** :

```python
# Import inchangé
from src.core.config import settings

# Accès direct à tous les fields (identique)
settings.database_url
settings.redis_url
settings.router_confidence_high
```

**Bénéfices** :
- ✅ **Maintenabilité** : 9×~200 lignes au découpage vs 1782 lignes (aujourd'hui 64 modules, le plus gros `agents.py` à 3 566 lignes — voir [GUIDE_CONFIG_ARCHITECTURE](guides/GUIDE_CONFIG_ARCHITECTURE.md))
- ✅ **Testabilité** : Tests unitaires par module
- ✅ **Performance IDE** : Autocomplétion 3× plus rapide
- ✅ **SRP respecté** : 1 module = 1 préoccupation
- ✅ **Rétrocompatibilité** : 0 breaking change

**Voir** : [ADR-009](./architecture/ADR-009-Config-Module-Split.md)

#### Priority Chain (v1.9.4)

All configurable values follow a strict three-level priority chain:

**APPLICATION (admin UI / DB) > .ENV (settings) > CONSTANT (fallback only)**

- **Application-level** — Values set by administrators via the admin UI or stored in the database take highest priority.
- **Environment variables** — `.env` file values override constants but are overridden by application-level settings.
- **Constants** (`src/core/constants.py`) — Hardcoded defaults used as fallbacks only. They feed Pydantic `Field(default=...)` in config modules and SQLAlchemy column defaults, but are never read directly by runtime code.

All runtime code accesses values through `settings.field_name`, ensuring that admin and `.env` overrides are always respected. Constants are reserved for: default values in config fields, database column defaults, and structural identifiers (node names, state keys, Redis prefixes, scheduler job IDs).

---

### Rate Limiting Distribué (Phase 2.4)

**Implémentation** : Redis-based rate limiter avec sliding window algorithm.

#### Architecture

```python
# src/infrastructure/rate_limiting/redis_limiter.py
class RedisRateLimiter:
    """
    Distributed rate limiter using Redis + Lua scripts.

    Features:
    - Sliding window algorithm (precise rate limiting)
    - Atomic operations (Lua scripts, no race conditions)
    - Horizontal scaling (works across multiple instances)
    - Configurable limits per key
    """

    async def acquire(
        self,
        key: str,
        max_calls: int,
        window_seconds: int
    ) -> bool:
        """
        Acquire rate limit token.
        Returns True if allowed, False if rate limit exceeded.
        """
        lua_script = """
        local key = KEYS[1]
        local now = tonumber(ARGV[1])
        local window = tonumber(ARGV[2])
        local max_calls = tonumber(ARGV[3])

        -- Remove expired entries
        redis.call('ZREMRANGEBYSCORE', key, 0, now - window)

        -- Check current count
        local current = redis.call('ZCARD', key)

        if current < max_calls then
            -- Add new entry
            redis.call('ZADD', key, now, now)
            redis.call('EXPIRE', key, window)
            return 1  -- Allowed
        else
            return 0  -- Rate limited
        end
        """

        result = await self.redis.eval(
            lua_script,
            keys=[f"rate_limit:{key}"],
            args=[time.time(), window_seconds, max_calls]
        )
        return bool(result)
```

#### Configuration

```python
# src/core/config/security.py
class SecuritySettings(BaseSettings):
    rate_limit_per_minute: int = Field(60, description="API calls per minute")
    rate_limit_burst: int = Field(100, description="Burst allowance")
```

**Intégration** :

```python
# src/domains/connectors/clients/base_google_client.py
class BaseGoogleClient:
    def __init__(self, rate_limiter: RedisRateLimiter):
        self.rate_limiter = rate_limiter

    async def _make_request(self, url: str):
        # Check rate limit before API call
        allowed = await self.rate_limiter.acquire(
            key=f"google_api:{self.user_id}",
            max_calls=60,
            window_seconds=60
        )

        if not allowed:
            raise RateLimitExceeded("API rate limit exceeded")

        # Make request
        response = await self.session.get(url)
        return response
```

**Bénéfices** :
- ✅ **Distributed** : Works across multiple backend instances
- ✅ **Atomic** : Lua scripts prevent race conditions
- ✅ **Scalable** : Redis O(log N) operations
- ✅ **Configurable** : Per-endpoint, per-user limits

**Tests** : 35 tests (unit + integration + multi-process)

**Voir** : [RATE_LIMITING.md](./technical/RATE_LIMITING.md)

---

### Embeddings Gemini (ADR-069)

**Problème résolu** : Fournir des embeddings sémantiques de haute qualité multilingues pour la mémoire, le routing, et la recherche vectorielle. Les embeddings OpenAI présentaient un biais de langue (textes non reliés d'une même langue scorés 0.25–0.35).

**Solution** : Google `gemini-embedding-001` (1536 dims par défaut, configurable 768/1536/3072) avec task types asymétriques `RETRIEVAL_QUERY` / `RETRIEVAL_DOCUMENT` et stratégie dual-vector (`embedding` + `keyword_embedding`).

#### Architecture

```python
# src/infrastructure/llm/gemini_embeddings.py — client natif async
# src/infrastructure/llm/memory_embeddings.py — service mémoire (Gemini)
# Toujours utiliser les méthodes async (aembed_documents) sur un chemin async
```

#### Performance

| Métrique | Value |
|----------|-------|
| Model | Google gemini-embedding-001 |
| Dimensions | 1536 (défaut, configurable 768/1536/3072) |
| Task types | RETRIEVAL_QUERY / RETRIEVAL_DOCUMENT |
| Languages | 100+ |

**Usages** :
- Semantic Memory Store (mémoire long-terme)
- Semantic Tool Router (sélection tools)
- Interests, Journals, RAG Spaces
- pgvector semantic search

**Historique** : E5 local (384d) → OpenAI text-embedding-3-small (v1.14.0) → Gemini (v1.14.1, [ADR-069](./architecture/ADR-069-Gemini-Embedding-Migration.md)). [ADR-049](./architecture/ADR-049-Local-E5-Embeddings.md) superseded.

---

### Semantic Tool Router (ADR-048)

**Problème résolu** : Le routing par mots-clés nécessitait maintenance i18n par langue et produisait des scores faibles (~0.60) par dilution sémantique.

**Solution** : Architecture à deux niveaux avec `SemanticDomainSelector` + `SemanticToolSelector`.

#### Architecture Deux Niveaux

```
┌─────────────────────────────────────────────────────────────────────┐
│                    SEMANTIC ROUTER PIPELINE                          │
├─────────────────────────────────────────────────────────────────────┤
│                                                                      │
│  Query → Embeddings (1536D)                                          │
│                  │                                                   │
│                  ▼                                                   │
│  ┌──────────────────────────────────────────────────────────────┐   │
│  │ NIVEAU 1: SemanticDomainSelector                              │   │
│  │ 38 domaines → Filtrage → 1-3 domaines pertinents             │   │
│  │ Seuils: PRIMARY=0.75, SECONDARY=0.65                         │   │
│  └──────────────────────────────────────────────────────────────┘   │
│                  │                                                   │
│                  ▼                                                   │
│  ┌──────────────────────────────────────────────────────────────┐   │
│  │ NIVEAU 2: SemanticToolSelector                                │   │
│  │ N tools (du domaine) → Filtrage → K tools pertinents         │   │
│  │ Seuils: PRIMARY=0.70, SECONDARY=0.60                         │   │
│  └──────────────────────────────────────────────────────────────┘   │
│                  │                                                   │
│                  ▼                                                   │
│  RÉSULTAT: 370 tools → 8 tools au plus (réduction ~98%)             │
│                                                                      │
└─────────────────────────────────────────────────────────────────────┘
```

#### Stratégie Max-Pooling

```python
# Pour chaque domaine/tool, calcule MAX(sim(query, keyword_i))
# Évite la dilution par moyenne des keywords peu pertinents

score = max(
    cosine_similarity(query_emb, kw_emb)
    for kw_emb in keyword_embeddings
)
```

#### Double Threshold Strategy

| Score | Niveau | Action |
|-------|--------|--------|
| ≥ 0.75/0.70 | PRIMARY | Sélection haute confiance |
| ≥ 0.65/0.60 | SECONDARY | Fallback si aucun PRIMARY |
| < 0.65/0.60 | - | Non sélectionné |

#### Domain Taxonomy (11 domaines)

```python
# src/domains/agents/registry/domain_taxonomy.py
DOMAINS = [
    "weather",      # Météo et prévisions
    "calendar",     # Événements et rendez-vous
    "reminders",    # Rappels et notifications
    "tasks",        # Tâches et to-do
    "contacts",     # Contacts et communications
    "notes",        # Notes et mémos
    "search",       # Recherche d'informations
    "memory",       # Mémoire conversationnelle
    "preferences",  # Préférences utilisateur
    "location",     # Localisation et géographie
    "general",      # Conversations générales (fallback)
]
```

**Bénéfices** :
- ✅ **80-90% réduction tokens** : De 15K à 1.5-3K tokens/requête
- ✅ **Zero i18n maintenance** : Embeddings multilingues natifs (Gemini)
- ✅ **+48% accuracy** : 0.90 vs 0.61 baseline
- ✅ **Low API cost** : gemini-embedding-001, cache d'embeddings de requête

**Voir** : [SEMANTIC_ROUTER.md](./technical/SEMANTIC_ROUTER.md) | [ADR-048](./architecture/ADR-048-Semantic-Tool-Router.md)

---

### Connecteurs Google (OAuth 2.1 + APIs)

**Architecture multi-domaine** : 6 clients Google, 3 clients Apple iCloud, 5 clients Microsoft 365 avec clients séparés par API.

#### Clients Implémentés

```
src/domains/connectors/clients/
├── base_google_client.py         # Base abstraite commune
│   ├── OAuth 2.1 token refresh automatique
│   ├── Rate limiting distribué Redis
│   ├── HTTP client avec connection pooling
│   ├── Circuit breaker (Sprint 16)
│   └── Retry logic avec exponential backoff
│
├── google_people_client.py       # Google People API v1 (Contacts)
│   ├── search_contacts()         # Recherche fuzzy
│   ├── list_contacts()           # Liste paginée (max 1000)
│   ├── get_contact()             # Détails complets
│   ├── create/update/delete      # CRUD complet (LOT 5.4 HITL)
│   └── Redis cache (list: 5min, search: 3min)
│
├── google_gmail_client.py        # Gmail API v1 (Emails)
│   ├── search_emails()           # Syntaxe Gmail complète
│   ├── get_message()             # Détails + MIME parsing
│   ├── send_email()              # Envoi text/html + CC/BCC
│   ├── reply/forward             # Réponses et transferts
│   └── Redis cache (search: 5min, details: 3min)
│
├── google_calendar_client.py     # Google Calendar API v3
│   ├── list_calendars()          # Liste calendriers utilisateur
│   ├── list_events()             # Recherche événements
│   ├── get_event()               # Détails événement
│   ├── create/update/delete      # CRUD événements (LOT 9 HITL)
│   └── Redis cache (list: 60s, details: 120s)
│
├── google_tasks_client.py        # Google Tasks API v1
│   ├── list_task_lists()         # Liste des listes
│   ├── list_tasks()              # Tâches d'une liste
│   ├── create/update/complete    # Gestion tâches
│   └── Redis cache (list: 60s, details: 120s)
│
├── google_drive_client.py        # Google Drive API v3
│   ├── search_files()            # Recherche fichiers
│   ├── list_files()              # Liste avec folder navigation
│   ├── get_file()                # Métadonnées
│   ├── download_content()        # Téléchargement
│   └── Redis cache (list: 60s, details: 300s)
│
├── google_places_client.py       # Google Places API (New)
│   ├── text_search()             # Recherche textuelle
│   ├── nearby_search()           # Recherche proximité
│   ├── get_place_details()       # Détails lieu
│   ├── autocomplete()            # Auto-complétion
│   └── Redis cache (search: 5min, details: 10min)
│
├── base_microsoft_client.py      # Microsoft Graph base (3 hook overrides + OData pagination)
│
├── microsoft_outlook_client.py  # Microsoft Graph /me/messages (Outlook)
│   ├── search_emails()          # $search KQL
│   ├── send/reply/forward       # Graph API actions
│   └── Normalizers → Gmail format
│
├── microsoft_calendar_client.py # Microsoft Graph /me/calendarView
│   ├── list_events()            # calendarView (expand recurrences)
│   ├── create/update/delete     # PATCH semantics
│   └── Normalizers → Google Calendar format
│
├── microsoft_contacts_client.py # Microsoft Graph /me/contacts
│   ├── search/list/CRUD         # OData pagination
│   └── Normalizers → Google People format
│
├── microsoft_tasks_client.py    # Microsoft Graph /me/todo/lists
│   ├── list/create/complete     # @default → first list
│   └── Normalizers → Google Tasks format
│
├── microsoft_onedrive_client.py # Microsoft Graph, catégorie files (FilesClientProtocol)
│   ├── browse/organize/share    # les mots de Drive à la frontière du client
│   └── delta + abonnement Graph # flux et notifications de changements
│
└── src/domains/voice/
    ├── client.py                 # EdgeTTSClient (Microsoft Neural voices - GRATUIT)
    │   ├── synthesize()          # Génération audio MP3
    │   ├── Streaming support     # Audio streaming chunks
    │   └── Multilingual Neural   # FR: Remy (M), Vivienne (F)
    ├── service.py                # VoiceCommentService
    │   └── stream_voice_comment()    # Commentaire vocal, phrase par phrase
    └── schemas.py                # VoiceRequest, VoiceResponse
```

#### BaseGoogleClient (Pattern Template Method)

**Responsabilités communes** :

```python
class BaseGoogleClient(ABC):
    """
    Base abstraite pour tous les clients Google APIs.

    Features:
    - OAuth 2.1 token refresh automatique avec Redis lock
    - Rate limiting (configurable, default 10 req/s)
    - HTTP client persistent (httpx AsyncClient)
    - Retry logic avec exponential backoff (3 retries max)
    - Error handling standardisé
    """

    # Subclasses MUST define
    connector_type: ConnectorType  # GOOGLE_CONTACTS, GOOGLE_GMAIL
    api_base_url: str              # https://people.googleapis.com/v1

    async def _make_request(
        self,
        method: str,
        endpoint: str,
        **kwargs
    ) -> dict[str, Any]:
        """
        Template method - implémente le flow complet:
        1. Check access token expiry
        2. Auto-refresh si nécessaire (avec Redis lock)
        3. Apply rate limiting
        4. Execute HTTP request
        5. Handle errors (401 → refresh, 429 → backoff)
        6. Return parsed JSON
        """
```

**Bénéfices** :
- ✅ **DRY** : -300 lignes de code dupliqué
- ✅ **Consistency** : OAuth refresh identique pour tous clients
- ✅ **Extensibility** : Nouveau client = override 2 properties
- ✅ **Testability** : Base class testée indépendamment

#### GooglePeopleClient (Contacts API v1)

**Fonctionnalités** :

```python
# Recherche fuzzy multi-critères
results = await client.search_contacts(
    query="John Doe",
    max_results=25,
    fields=["names", "emailAddresses", "phoneNumbers"]  # Field projection
)

# Liste complète avec pagination
all_contacts = await client.list_contacts(
    page_size=100,
    max_results=1000  # API limit
)

# Détails complets d'un contact
contact = await client.get_contact(
    resource_name="people/c1234567890",
    fields=["names", "emailAddresses", "phoneNumbers", "organizations", "photos"]
)
```

**Cache Strategy** :
- List operations : TTL 5min (données stables)
- Search operations : TTL 3min (moins prévisible)
- Cache key : includes `user_id` + `query` + `fields` (prevent collisions)

**Pydantic Models** : 14+ types structurés
- `ContactName`, `ContactEmail`, `ContactPhone`, `ContactAddress`
- `ContactBasic` (minimal), `ContactDetailed` (complet)
- `SearchContactsOutput`, `ListContactsOutput`, `GetContactDetailsOutput`

**Tools LangChain** : 3 outils exposés
- `search_contacts_tool` : Recherche intelligente
- `list_contacts_tool` : Liste complète
- `get_contact_details_tool` : Détails contact

#### GoogleGmailClient (Gmail API v1)

**Fonctionnalités** :

```python
# Recherche avec syntaxe Gmail complète
emails = await client.search_emails(
    query="from:john@example.com subject:invoice is:unread after:2025/01/01",
    max_results=50
)

# Détails email + MIME parsing
message = await client.get_message(
    message_id="18a4f2b3c5d6e7f8",
    format="full",  # minimal, metadata, full, raw
    include_body=True
)

# Envoi email (MIME encoding automatique)
result = await client.send_email(
    to="recipient@example.com",
    subject="Meeting Confirmation",
    body="Hi John,\n\nConfirming meeting tomorrow.",
    cc="manager@example.com",
    is_html=False
)
```

**HTML → Text Conversion** :

```python
class HTMLToTextConverter(HTMLParser):
    """
    Convert HTML to readable plain text (for LLM consumption).

    Preserves structure:
    - Paragraphs: Double newlines
    - Links: [lien](url) markdown format
    - Lists: Bullet points
    - Headers: Newlines before/after

    Ignores: <style>, <script>, non-content tags
    """
```

**Defense in Depth (Session 39 fix)** :

```python
# Layer 1 (Prevention): Planner prompts instruct LLM to add "in:anywhere" by default
# Layer 2 (Fallback): Code enforces new default if LLM forgot

if "label:" not in query and "in:" not in query:
    if user_requested_inbox_only:  # Semantic keywords detection
        query = f"{query} label:inbox"
    else:
        query = f"{query} in:anywhere"  # NEW DEFAULT (all emails, not just inbox)
```

**Semantic Label Mapping** :

| User Query (FR/EN) | Gmail Query |
|--------------------|-------------|
| "boîte de réception" / "inbox" | `label:INBOX` |
| "envoyés" / "sent" | `label:SENT` |
| "brouillons" / "drafts" | `label:DRAFT` |
| "corbeille" / "trash" | `label:TRASH` |
| "spam" / "indésirables" | `label:SPAM` |
| "importants" / "starred" | `label:STARRED` |
| "non lus" / "unread" | `is:unread` |

**Tools LangChain** : lecture par un seul outil, écriture par trois
- `get_emails_tool` : recherche ou lecture par id, à trois niveaux de détail (`metadata` | `summary` | `full`), corps paginé au paragraphe, pagination opaque (ADR-287)
- `send_email_tool` / `reply_email_tool` / `forward_email_tool` : envoi, réponse, transfert (HITL approval obligatoire)

#### OAuth Flow & Token Management

`OAuthFlowHandler` construit l'URL à partir du client fournisseur, conserve
le state, le vérificateur PKCE et les métadonnées dans Redis, puis échange le
code au callback. Pour Google et Microsoft, « Tout connecter » et « Reconnecter
mes services » groupent les scopes admissibles d'un **seul compte vérifié** ;
le callback contrôle l'ID token signé, son `at_hash` éventuel et les scopes
réellement accordés avant une transition atomique. `oauth_grants` détient le
credential chiffré par compte, tandis que chaque service conserve sa ligne
`connectors`. Le refresh d'un grant est sérialisé par verrou PostgreSQL et
dédupliqué dans le job proactif. Les connexions historiques sans grant gardent
leur mécanisme unitaire jusqu'à une reconnexion explicite.

**Security** :
- ✅ PKCE obligatoire (S256)
- ✅ State token single-use (CSRF protection)
- ✅ Credentials encryption (Fernet)
- ✅ Verrou de ligne sur le grant partagé ; verrou historique sur les connexions unitaires
- ✅ Scopes validation (prevent scope creep)

**Voir** :
- [ADR-010: Email Domain Renaming](./architecture/ADR-010-Email-Domain-Renaming.md) - Architecture multi-provider
- [EMAIL_FORMATTER.md](./technical/EMAIL_FORMATTER.md) - Formatage emails
- [OAUTH.md](./technical/OAUTH.md) - OAuth 2.1 flow complet
- [ADR-302](./architecture/ADR-302-OAuth-Grant-Par-Compte-Et-Consentement-Groupe.md) - Un grant par compte vérifié

---

### Orchestration Multi-Domaines

> **IMPORTANT**: Cette section décrit l'architecture v1.0 **obsolète**. L'architecture actuelle (v2.0)
> utilise `parallel_executor.py` avec `asyncio.gather()`. Voir [MULTI_DOMAIN_ARCHITECTURE.md](technical/MULTI_DOMAIN_ARCHITECTURE.md).
>
> **Composants supprimés en v2.0**:
> - `domain_handler.py`, `domain_registry.py`, `multi_domain_composer.py`, `relation_engine.py`, `plan_executor.py`
>
> **Composants actuels (v2.0)**:
> - `parallel_executor.py` - Exécution parallèle native asyncio
> - `task_orchestrator_node.py` - Dispatch des plans
> - `dependency_graph.py` - Calcul des vagues de dépendances

**Fonctionnalité clé** : Recherches complexes combinant plusieurs domaines (contacts + emails, emails + calendar, etc.).

#### Architecture v1.0 (Obsolète - pour référence historique)

```python
# [OBSOLETE] src/core/multi_domain_composer.py - Ce fichier n'existe plus
class MultiDomainComposer:
    """
    Orchestrates multi-domain query execution with:
    - Domain detection (confidence scoring)
    - Parallel execution (asyncio.gather)
    - Relation resolution (contacts ↔ emails)
    - Partial error handling (graceful degradation)
    """

    async def compose(
        self,
        agent_results: dict[str, Any],
        current_turn_id: int
    ) -> ComposedResult:
        """
        Compose results from multiple domains.

        Flow:
        1. Detect domains présents (DomainDetector per domain)
        2. Normalize to typed models (Pydantic)
        3. Resolve cross-domain relations
        4. Format for LLM consumption
        """
```

#### Cas d'Usage Typique

**Query** : "Trouve les emails de mes contacts qui travaillent dans une startup"

```python
# 1. Router détecte multi-domain query
router_output = {
    "intention": "actionable",
    "domains": ["contacts", "emails"],  # 2 domaines détectés
    "confidence": 0.92
}

# 2. Planner génère ExecutionPlan multi-step
plan = {
    "steps": [
        {
            "id": "step_1",
            "tool": "search_contacts",
            "args": {"query": "startup", "fields": ["names", "emailAddresses"]},
            "domain": "contacts"
        },
        {
            "id": "step_2",
            "tool": "search_emails",
            "args": {"query": "from:{contact_emails}"},  # Dynamic reference
            "domain": "emails",
            "depends_on": ["step_1"]  # Dependency
        }
    ]
}

# 3. TaskOrchestrator exécute en parallèle (quand dépendances OK)
results = await orchestrator.execute_plan(plan)
# Parallélisation automatique : step_1 puis step_2 (avec filter dynamique)

# 4. MultiDomainComposer compose les résultats
composed = await composer.compose(results)
# Output: {
#   "contacts": [12 contacts],
#   "emails": [47 emails],
#   "relations": [
#       {"contact_id": "c123", "email_ids": ["e456", "e789"]},
#       ...
#   ]
# }

# 5. RelationEngine resolve contacts ↔ emails
enriched = relation_engine.resolve(composed)
# Enrichit emails avec metadata contact (nom, organisation)
```

#### Composants

**1. DomainRegistry** (singleton, thread-safe)
```python
registry = DomainRegistry()
registry.register(ContactsDomainHandler())
registry.register(EmailsDomainHandler())

# Auto-detect domains in agent results
detected = registry.detect_domains(agent_results)
# Returns: [("contacts", 0.95), ("emails", 0.88)]
```

**2. DomainDetector** (per domain)
```python
class ContactsDomainDetector:
    def detect(self, data: dict) -> tuple[bool, float]:
        """
        Détecte si data contient des contacts.
        Returns: (is_present, confidence_score)
        """
        if "connections" in data or "resourceName" in data:
            return (True, 0.95)
        return (False, 0.0)
```

**3. RelationEngine** (cross-domain linking)
```python
class ContactsEmailsResolver:
    def resolve(self, contacts: list, emails: list) -> list[Relation]:
        """
        Link emails to contacts via email addresses.

        Algorithm:
        1. Extract email addresses from contacts
        2. Match email.from_email with contact emails
        3. Create bidirectional relations
        """
        relations = []
        contact_email_map = {
            email: contact
            for contact in contacts
            for email in contact.email_addresses
        }

        for email in emails:
            if email.from_email in contact_email_map:
                relations.append(Relation(
                    type="contact_sent_email",
                    source_domain="contacts",
                    source_id=contact.id,
                    target_domain="emails",
                    target_id=email.id
                ))

        return relations
```

**4. Partial Error Handling**
```python
# Si 1 domaine échoue, les autres continuent
try:
    contacts = await execute_step(plan.step("contacts"))
except Exception as e:
    logger.warning("contacts_domain_failed", error=str(e))
    contacts = []  # Continue avec emails uniquement

try:
    emails = await execute_step(plan.step("emails"))
except Exception:
    emails = []

# Compose avec données partielles
composed = composer.compose({
    "contacts": contacts,
    "emails": emails
})
# LLM reçoit : "J'ai trouvé 47 emails, mais je n'ai pas pu accéder aux contacts."
```

#### Bénéfices

- ✅ **Queries complexes** : "emails + contacts" en 1 requête
- ✅ **Parallel execution** : 2+ domaines simultanés (latence réduite)
- ✅ **Relation resolution** : Linking automatique cross-domain
- ✅ **Graceful degradation** : Partial success si 1 domaine échoue
- ✅ **Type safety** : Pydantic models pour chaque domaine

#### Performance

| Métrique | Single Domain | Multi-Domain (2) | Gain |
|----------|---------------|------------------|------|
| Latency | 1.8s | 2.1s (+0.3s) | Acceptable (parallel exec) |
| Tokens | 2,000 | 3,100 (+55%) | Raisonnable (2 domaines) |
| API Calls | 1 | 2 | Nécessaire |
| User Value | Limité | **Élevé** | Queries impossibles avant |

**Voir** : [MULTI_DOMAIN_ARCHITECTURE.md](./technical/MULTI_DOMAIN_ARCHITECTURE.md) - Documentation complète

---

## 🎨 Architecture Frontend

### Structure Next.js 16

```
apps/web/
├── src/
│   ├── app/                     # App Router (Next.js 16)
│   │   ├── [lng]/               # i18n locale wrapper
│   │   │   ├── layout.tsx       # Root layout
│   │   │   ├── page.tsx         # Homepage
│   │   │   ├── chat/
│   │   │   │   └── page.tsx     # Chat interface
│   │   │   ├── dashboard/
│   │   │   │   ├── page.tsx
│   │   │   │   └── settings/
│   │   │   │       └── page.tsx
│   │   │   └── auth/
│   │   │       ├── login/
│   │   │       └── register/
│   │   └── api/                 # API routes (BFF proxies)
│   │       └── auth/
│   │           └── [...nextauth]/
│   │
│   ├── components/              # React components
│   │   ├── chat/
│   │   │   ├── ChatMessage.tsx
│   │   │   ├── ChatMessageList.tsx
│   │   │   ├── ChatInput.tsx
│   │   │   └── MarkdownContent.tsx
│   │   ├── settings/
│   │   │   ├── LanguageSettings.tsx
│   │   │   ├── TimezoneSelector.tsx
│   │   │   └── UserConnectorsSection.tsx
│   │   └── ui/                  # shadcn/ui components
│   │       ├── button.tsx
│   │       ├── avatar.tsx
│   │       └── image-lightbox.tsx
│   │
│   ├── hooks/                   # Custom React hooks
│   │   ├── useChat.ts           # SSE streaming hook
│   │   ├── useAuth.ts
│   │   └── useSettings.ts
│   │
│   ├── reducers/                # State management
│   │   ├── chat-reducer.ts      # Chat state reducer
│   │   └── chat-reducer-errors.ts
│   │
│   ├── types/                   # TypeScript types
│   │   ├── chat.ts
│   │   ├── user.ts
│   │   └── api.ts
│   │
│   ├── lib/                     # Utilities
│   │   ├── api-client.ts        # Fetch wrapper
│   │   └── utils.ts
│   │
│   └── styles/
│       └── globals.css          # TailwindCSS globals
│
├── public/                      # Static assets
├── messages/                    # i18n translations
│   ├── fr.json
│   ├── en.json
│   └── es.json
├── tailwind.config.ts
├── next.config.mjs
└── package.json
```

### State Management

**Chat State** (Reducer Pattern) :
```typescript
// src/reducers/chat-reducer.ts
type ChatState = {
  messages: Message[];
  isStreaming: boolean;
  streamingMessageId: string | null;
  error: string | null;
};

type ChatAction =
  | { type: 'ADD_USER_MESSAGE'; payload: { content: string } }
  | { type: 'START_STREAMING'; payload: { messageId: string } }
  | { type: 'APPEND_STREAMING_CONTENT'; payload: { content: string } }
  | { type: 'COMPLETE_STREAMING' }
  | { type: 'ERROR'; payload: { error: string } };

function chatReducer(state: ChatState, action: ChatAction): ChatState {
  switch (action.type) {
    case 'ADD_USER_MESSAGE':
      return {
        ...state,
        messages: [...state.messages, {
          id: generateId(),
          role: 'user',
          content: action.payload.content,
          timestamp: new Date(),
        }],
      };

    case 'START_STREAMING':
      return {
        ...state,
        isStreaming: true,
        streamingMessageId: action.payload.messageId,
        messages: [...state.messages, {
          id: action.payload.messageId,
          role: 'assistant',
          content: '',
          timestamp: new Date(),
        }],
      };

    case 'APPEND_STREAMING_CONTENT':
      return {
        ...state,
        messages: state.messages.map(msg =>
          msg.id === state.streamingMessageId
            ? { ...msg, content: msg.content + action.payload.content }
            : msg
        ),
      };

    case 'COMPLETE_STREAMING':
      return {
        ...state,
        isStreaming: false,
        streamingMessageId: null,
      };

    default:
      return state;
  }
}
```

### SSE Streaming Hook

```typescript
// src/hooks/useChat.ts
export function useChat(conversationId: string) {
  const [state, dispatch] = useReducer(chatReducer, initialState);

  const sendMessage = useCallback(async (content: string) => {
    // Add user message
    dispatch({ type: 'ADD_USER_MESSAGE', payload: { content } });

    const messageId = generateId();
    dispatch({ type: 'START_STREAMING', payload: { messageId } });

    try {
      // Open SSE connection
      const response = await fetch('/api/v1/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ message: content, conversation_id: conversationId }),
      });

      const reader = response.body!.getReader();
      const decoder = new TextDecoder();

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;

        const chunk = decoder.decode(value);
        const lines = chunk.split('\n');

        for (const line of lines) {
          if (line.startsWith('data: ')) {
            const data = JSON.parse(line.slice(6));

            if (data.type === 'token') {
              dispatch({
                type: 'APPEND_STREAMING_CONTENT',
                payload: { content: data.content },
              });
            }
          }
        }
      }

      dispatch({ type: 'COMPLETE_STREAMING' });
    } catch (error) {
      dispatch({ type: 'ERROR', payload: { error: error.message } });
    }
  }, [conversationId]);

  return { state, sendMessage };
}
```

---

## 🤖 Architecture Multi-Agents

### LangGraph StateGraph

Le graphe est assemblé par `build_graph()` dans `apps/api/src/domains/agents/graph.py`. La compaction du contexte ouvre chaque tour ; le routeur choisit ensuite la réponse directe ou un moteur : Pipeline (planificateur → validateur sémantique → orchestrateur) ou ReAct (boucle à cinq nœuds). La personne demande `pipeline`, `react` ou `auto` : en automatique, le routeur fixe le moteur une fois pour la demande, et une reprise conserve ce choix ([ADR-390](architecture/ADR-390-The-Automatic-Mode-Chooses-The-Engine-Per-Request.md)). Les deux moteurs convergent vers le nœud d'initiative puis vers le nœud de réponse, et tout brouillon à valider passe par le même dispatch HITL. L'état est checkpointé dans PostgreSQL après chaque nœud, ce qui rend chaque interruption reprenable.

```mermaid
graph TD
    A[User Message] --> CP[Compaction]
    CP --> B[Router Node]
    B -->|conversation| C[Response Node]
    B -->|pipeline mode| D[Planner Node]
    B -->|react mode| R1[ReAct Setup]
    D -->|empty plan| C
    D --> E[Semantic Validator]
    E -->|ambiguous| CL[Clarification]
    CL --> E
    E -->|replan| D
    E --> F{Approval Gate}
    F --> G[Task Orchestrator]
    G --> H[Tools]
    G -->|drafts| HD[HITL Dispatch]
    G -->|bulk action| FE[FOR_EACH Confirm]
    FE -->|approved| G
    H --> I[Initiative]
    HD --> I
    I --> C
    R1 --> R2[ReAct Call Model]
    R2 -->|tool_calls| R3[ReAct Execute Tools]
    R3 --> R2
    R3 -->|draft| HD
    R2 -->|declared gap| R5[ReAct Recovery]
    R5 --> R2
    R2 -->|done| R4[ReAct Finalize]
    R4 --> I
    C --> J[SSE Stream]
```

| Nœud | Rôle |
|---|---|
| `compaction` | Résume l'historique quand il dépasse le seuil de la fenêtre du slot |
| `router` | Conversation, mode Pipeline ou mode ReAct ; classe les outils par pertinence depuis un seul embedding |
| `planner` | Écrit un plan d'exécution typé (DSL), réparé mécaniquement avant validation |
| `semantic_validator`, `clarification` | Vérifie la couverture du plan ; pose une question quand la demande est ambiguë |
| `approval_gate` | Pass-through : la validation porte sur chaque action sensible (HITL au niveau de l'outil) |
| `task_orchestrator` | Exécute les étapes par vagues de dépendances, en parallèle |
| `browser_agent` | La navigation web interactive. Les autres domaines n'ont pas de nœud : `task_orchestrator` appelle leurs outils ([ADR-371](architecture/ADR-371-Domain-Agent-Slots-Leave-With-Their-Nodes.md)) |
| `hitl_dispatch`, `for_each_confirm` | Présente les brouillons un par un ; confirme un lot FOR_EACH |
| `initiative` | Décide d'une action de suivi après l'exécution |
| `react_setup`, `react_call_model`, `react_execute_tools`, `react_recovery`, `react_finalize` | La boucle ReAct : un seul prédicat d'arrêt, une passe de rattrapage bornée quand un fait manque |
| `response` | Synthèse finale, diffusée en SSE |

La [carte technique](./maps/technical-map.html) place ce graphe dans le système complet ; la [carte fonctionnelle](./maps/functional-map.html) en montre les parcours du point de vue de la personne.

Pour les détails complets, voir [ARCHITECTURE_LANGRAPH.md](./ARCHITECTURE_LANGRAPH.md)

---

## 🧠 INTELLIPLANNER - Orchestration Avancée

**Version**: 1.2 (2026-10-14) | **Status**: Phase B+ ✅ Production Ready | Phase E retirée ([ADR-346](./architecture/ADR-346-Advisory-Replanner-Retired-A-Pipeline-Failure-Is-Said-Never-Replayed.md))

INTELLIPLANNER est une amélioration architecturale du système d'orchestration multi-agents : les étapes d'un plan se transmettent des données structurées (Phase B+).

> **Note** : la Phase E, un analyseur consultatif des échecs d'exécution, n'existe plus ([ADR-346](./architecture/ADR-346-Advisory-Replanner-Retired-A-Pipeline-Failure-Is-Said-Never-Replayed.md)). Ce que devient une étape en échec est décrit ci-dessous.

### Composants

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                          INTELLIPLANNER ARCHITECTURE                         │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                              │
│  Phase B+: Flux de Données Structurées                                       │
│  ─────────────────────────────────────                                       │
│                                                                              │
│  StandardToolOutput ──► StepResult ──► completed_steps ──► Jinja2 Template  │
│  structured_data        structured_data   {"calendars": [...]}    {{ steps.X }}│
│                                                                              │
│  ✅ Résout: Templates Jinja2 échouaient car seul summary_for_llm était stocké│
│                                                                              │
└─────────────────────────────────────────────────────────────────────────────┘
```

### Phase B+: Données Structurées pour Templates

**Problème**: Les templates Jinja2 `{{ steps.list_calendars.calendars[0].id }}` échouaient car `completed_steps` stockait uniquement `summary_for_llm` (texte).

**Solution**: Nouveau champ `structured_data` dans `StandardToolOutput` propagé à travers toute la chaîne d'exécution.

```python
# Avant (non fonctionnel)
return StandardToolOutput(summary_for_llm="Found 3 calendars")
# → completed_steps["list"] = "Found 3 calendars"  # String!

# Après (INTELLIPLANNER B+)
return StandardToolOutput(
    summary_for_llm="Found 3 calendars",
    structured_data={"calendars": [...], "count": 3}
)
# → completed_steps["list"] = {"calendars": [...], "count": 3}  # Dict!
```

### Ce que devient une étape en échec

L'orchestrateur ne rejoue jamais une étape en échec : il la transmet à la réponse, qui la dit par la directive des échecs ([ADR-303](./architecture/ADR-303-Tool-Failure-Restitution.md)). Chaque échec est traité là où il peut l'être ([ADR-346](./architecture/ADR-346-Advisory-Replanner-Retired-A-Pipeline-Failure-Is-Said-Never-Replayed.md)) :

| Échec | Où il est traité |
|-------|------------------|
| Passager (`TIMEOUT`, `EXTERNAL_API_ERROR`, `RATE_LIMIT_EXCEEDED`) | Retenté dans le client qui a appelé le fournisseur (backoff, disjoncteur), dans la limite de temps de l'étape, puis dit comme l'échec du fournisseur |
| Refus d'un compte ou d'un site (`CONNECTOR_NOT_ACTIVATED`, `UNAUTHORIZED`, `FORBIDDEN`) | Dit, avec ce qui le corrige quand la directive le sait |
| Causé par le plan | Rattrapé avant l'exécution quand c'est possible : le validateur sémantique renvoie le plan au planificateur, dans la limite de `PLANNER_MAX_REPLANS` ; le mode ReAct, au choix de la personne, reste celui qui se corrige lui-même ([ADR-310](./architecture/ADR-310-ReAct-Turn-Judged-On-Its-Result.md)) |
| Résultat vide | Une réponse |

### Configuration

```env
# apps/api/.env

# Phase B+ - Templates Jinja2
JINJA_MAX_RECURSION_DEPTH=10              # Profondeur max évaluation (5-50)
```

### Métriques Prometheus

```prometheus
# Étapes en échec des plans exécutés, par code typé (un membre de ToolErrorCode, sinon « unclassified »)
pipeline_step_failures_total{error_code="CONNECTOR_NOT_ACTIVATED|INVALID_INPUT|TIMEOUT|...|unclassified"}
```

C'est la seule vue Prometheus d'un échec survenu avant l'appel d'un outil (une référence `$steps` non résolue, par exemple) : aucune métrique d'outil ni aucun registre ne le voit. Tableau de bord 07, rangée « Pipeline Step Failures ».

### Fichiers Clés

| Module | Fichier | Description |
|--------|---------|-------------|
| **Phase B+** | `tools/output.py` | `StandardToolOutput.structured_data` + `get_step_output()` + `REGISTRY_TYPE_TO_KEY` |
| | `orchestration/parallel_executor.py` | `StepResult.structured_data` + `_merge_single_step_result()` |
| | `orchestration/schemas.py` | `StepResult` export pour orchestration |
| | `orchestration/jinja_evaluator.py` | `JinjaEvaluator` pour templates sécurisés |
| **Étapes en échec** | `nodes/task_orchestrator_node.py` | Transmet les étapes en échec à la réponse, sans les rejouer |
| | `orchestration/step_failure_metrics.py` | Compte chaque étape en échec sous son code typé |
| | `diagnostics/failure_context.py` | Le prédicat d'échec unique (`failed_step_codes`), partagé avec la directive des échecs |
| **Config** | `core/config/agents.py` | `planner_max_replans` setting |
| | `core/config/advanced.py` | `jinja_max_recursion_depth` setting |

Pour les détails complets, voir:
- [ARCHITECTURE_LANGRAPH.md - Section 13](./ARCHITECTURE_LANGRAPH.md#13-intelliplanner---orchestration-avancée)
- [ARCHITECTURE_AGENT.md - Section 22](./ARCHITECTURE_AGENT.md#22-intelliplanner---orchestration-avancée)
- [PLANNER.md](./technical/PLANNER.md)

---

## 📦 Gestion de l'État

L'identité métier d'une discussion reste stable. Sa révision et son UUID d'exécution isolent le checkpoint LangGraph, le Store, les confirmations et le flux SSE. La réinitialisation ouvre un nouveau contexte dans une transaction PostgreSQL qui laisse un reçu de nettoyage. Les écritures différées, la mémoire et les coûts vérifient la source exacte aux points prévus par [l'ADR-378](architecture/ADR-378-Permanent-Main-And-Isolated-Discussion-Runtimes.md).

### Layers de Persistance

```
┌─────────────────────────────────────────────────────────────┐
│ Layer 1: Browser (Frontend)                                 │
│ - React state (useReducer)                                  │
│ - LocalStorage (user preferences)                           │
│ - Session cookie (HTTP-only, SameSite=Lax)                 │
└────────────────────────┬────────────────────────────────────┘
                         │ HTTP
┌────────────────────────┴────────────────────────────────────┐
│ Layer 2: Redis (Sessions & Cache)                           │
│ - session:{session_id} → {user_id, remember_me}            │
│ - user:{user_id}:sessions → SET {session_ids}              │
│ - Tool context cache (5-10 min TTL)                        │
│ - OAuth locks (SETNX pattern)                              │
└────────────────────────┬────────────────────────────────────┘
                         │
┌────────────────────────┴────────────────────────────────────┐
│ Layer 3: LangGraph State (In-Memory + Checkpoints)          │
│ - MessagesState with 4 reducers                            │
│ - Turn-based agent_results isolation                       │
│ - Message windowing (5/10/20 turns)                        │
│ - Routing history & orchestration plans                    │
└────────────────────────┬────────────────────────────────────┘
                         │
┌────────────────────────┴────────────────────────────────────┐
│ Layer 4: PostgreSQL (Long-term Persistence)                 │
│ - checkpoints table (per thread_id + checkpoint_id)        │
│ - conversations table (metadata)                            │
│ - users, connectors, plan_approvals                        │
└─────────────────────────────────────────────────────────────┘
```

### MessagesState Structure

```python
class MessagesState(TypedDict):
    """
    Central state for LangGraph.
    Updated via reducers (immutable pattern).
    """
    # Message management (with truncation)
    messages: Annotated[list[BaseMessage], add_messages_with_truncate]

    # Routing & orchestration
    routing_history: list[RouterOutput]
    orchestration_plan: OrchestratorPlan | None
    execution_plan: ExecutionPlan | None
    completed_steps: dict[str, Any]  # step_id → result

    # Turn-based result isolation
    current_turn_id: int  # Increments per user message
    agent_results: dict[str, Any]  # "turn_id:agent_name" → result

    # User context
    user_timezone: str  # "Europe/Paris"
    user_language: str  # "fr"
    oauth_scopes: list[str]

    # HITL Phase 8
    validation_result: ValidationResult | None
    plan_approved: bool | None
    plan_rejection_reason: str | None

    # Metadata
    metadata: dict[str, Any]
    _schema_version: str  # "1.0" for migrations
```

Pour les détails complets, voir [STATE_AND_CHECKPOINT.md](./technical/STATE_AND_CHECKPOINT.md)

---

## 🔐 Sécurité & Authentification

### OAuth 2.1 avec PKCE

Le `state` et PKCE S256 protègent le départ et le retour chez Google comme chez
Microsoft. Le backend consomme le state une fois, vérifie l'identité et les
droits du fournisseur, chiffre les tokens et écrit le grant et les connecteurs
concernés. Le diagramme du parcours et les URI de callback par environnement
sont maintenus dans [OAUTH.md](./technical/OAUTH.md).

### BFF Pattern (Backend for Frontend)

**Problem avec JWT en LocalStorage** :
- XSS vulnerable (JavaScript peut lire localStorage)
- Refresh token exposure
- No automatic expiration

**Solution BFF** :
```
Frontend                    Backend                 Redis
   │                           │                       │
   │ POST /auth/login          │                       │
   ├──────────────────────────>│                       │
   │                           │ Validate credentials  │
   │                           │ Create session        │
   │                           ├──────────────────────>│
   │                           │  session:{id} → data  │
   │                           │<──────────────────────┤
   │ Set-Cookie: session_id    │                       │
   │   HttpOnly=true           │                       │
   │   Secure=true             │                       │
   │   SameSite=Lax            │                       │
   │<──────────────────────────┤                       │
   │                           │                       │
   │ POST /api/v1/agents/chat/stream │                       │
   │ Cookie: session_id=abc    │                       │
   ├──────────────────────────>│                       │
   │                           │ Validate session      │
   │                           ├──────────────────────>│
   │                           │  GET session:abc      │
   │                           │<──────────────────────┤
   │                           │ user_id=123           │
   │                           │ Proceed with request  │
   │<──────────────────────────┤                       │
```

**Benefits** :
- XSS immune (JavaScript cannot access HttpOnly cookies)
- CSRF protected (SameSite=Lax)
- Automatic expiration (TTL in Redis)
- Revocable (delete from Redis)

Pour les détails complets, voir [OAUTH.md](./technical/OAUTH.md) et [AUTHENTICATION.md](./technical/AUTHENTICATION.md)

### Authentification forte & compte (programme sécurité 2026-07)

Quatre capacités livrées sur le socle BFF, chacune tracée par un ADR :

| Capacité | Résumé | ADR |
|----------|--------|-----|
| **Passkeys WebAuthn + TOTP** | Credentials discoverable (conditional UI), TOTP avec codes de secours hashés, step-up 403 `step_up_required` (jamais 401) | `ADR-143-Strong-Authentication-Passkeys.md` |
| **Sessions appareils** | Payload session v4 (métadonnées bornées : familles UA/OS, IP /24), « Mes appareils », révocation step-up, notification de nouvelle connexion attestée par token FCM | `ADR-144-Device-Sessions.md` |
| **Export de compte RGPD** | Jobs durables `FOR UPDATE SKIP LOCKED`, classification totale des tables (`user_data_map`) gardée en CI, ZIP streamé avec cap 2 GiB | `ADR-145-Account-Export.md` |
| **Offline PWA** | Service worker unifié push + offline (`firebase-messaging-sw.js`), cache shell versionné aligné sur `package.json` (garde CI), jamais de cache sur `/api/` | `ADR-146-Offline-PWA.md` |

Les quatre ADR sont détaillés dans l'[index des ADR](./architecture/ADR_INDEX.md) (fichiers sous `docs/architecture/`). Feature flags : `MFA_ENABLED`, `ACCOUNT_EXPORT_ENABLED` (défaut `false` — activation post-smoke en production).

---

## 📊 Observabilité

### Stack Complet

```
Application Code
       ↓
┌──────────────────────────────────────────────────┐
│ Instrumentation Layer                            │
│ - structlog (JSON logs with context)            │
│ - Prometheus client (metrics)                   │
│ - OpenTelemetry (traces)                        │
│ - Langfuse (LLM-specific)                       │
└─────────┬────────────────────────────────────────┘
          │
          ├─────────────> Prometheus (scrape :8000/metrics)
          │                    ↓
          │               Recording Rules (80+ rules)
          │                    ↓
          │               Grafana Dashboards (9)
          │
          ├─────────────> Loki (push logs)
          │                    ↓
          │               Log aggregation & search
          │
          ├─────────────> Tempo (push traces)
          │                    ↓
          │               Distributed tracing
          │
          └─────────────> Langfuse Cloud
                               ↓
                          LLM observability & analytics
```

### Métriques Clés (500+)

**Categories** :
- **HTTP/API** (10) : Request rate, latency (P50/P95/P99), error rate
- **LLM** (15) : Token consumption, API calls, latency, cost, cache hit rate
- **Agents** (50+) : Node executions, SSE streaming, TTFT, context size
- **HITL** (20+) : Classification, approvals, decisions, user behavior
- **Router** (7) : Decision rate, confidence, fallbacks, data presumption
- **Planner** (15) : Plans created, errors, retries, domain filtering
- **Tools** (30+) : Google Contacts API calls, cache hits, results count
- **Database** (10) : Query latency, connection pool, errors
- **Redis** (5) : Cache operations, hit/miss ratio
- **OAuth** (8) : Callbacks, PKCE validation, token exchange
- **Business** (20+) : Conversations, user engagement, token efficiency

Pour les détails complets, voir [OBSERVABILITY_AGENTS.md](./technical/OBSERVABILITY_AGENTS.md)

---

## 🎓 Patterns & Best Practices

### 1. Async Context Managers

```python
async with UnitOfWork(session_factory) as uow:
    user = await uow.users.get_by_id(user_id)
    # Auto-commit on success, auto-rollback on error
```

### 2. Dependency Injection (FastAPI)

```python
async def get_uow() -> AsyncGenerator[UnitOfWork, None]:
    async with UnitOfWork(session_factory) as uow:
        yield uow

@router.post("/users")
async def create_user(
    data: UserCreate,
    uow: UnitOfWork = Depends(get_uow),  # Injected
):
    user = await uow.users.create(User(**data.dict()))
    return user
```

### 3. Reducer Pattern (Immutable State)

```python
def add_messages_with_truncate(
    left: list[BaseMessage],
    right: list[BaseMessage]
) -> list[BaseMessage]:
    """
    Reducer: Never mutate left, always return new list.
    """
    merged = add_messages(left, right)  # LangGraph built-in
    truncated = trim_messages(merged, max_tokens=100_000)
    validated = remove_orphan_tool_messages(truncated)
    return validated
```

### 4. Factory Pattern (Multi-Provider LLM)

```python
def create_llm(llm_type: str, provider: str) -> BaseChatModel:
    """
    Factory creates appropriate LLM instance based on provider.
    Abstracts away provider-specific configuration.
    """
    if provider == "openai":
        return ChatOpenAI(model=model, temperature=temp)
    elif provider == "anthropic":
        return ChatAnthropic(model=model, temperature=temp)
    elif provider == "deepseek":
        return ChatDeepSeek(model=model, temperature=temp)
    # ...
```

**Quatre providers ne passent PAS par `init_chat_model`** (`_create_with_dedicated_client`) :
DeepSeek et Gemini ont une intégration officielle, les modèles OpenAI éligibles prennent
l'API Responses pour son cache, et **Ollama a son client natif** depuis
[ADR-267](architecture/ADR-267-Ollama-Native-Provider-And-Discovered-Capabilities.md)
(`providers/ollama_chat.py`, `langchain-ollama`). Le pont OpenAI-compatible d'Ollama ne
sait exprimer ni `think` (couper la réflexion d'un modèle qui pense, ou en choisir la
profondeur), ni `num_ctx` (la fenêtre de contexte, qu'un serveur local choisit sinon selon
sa VRAM et qui tronque le début d'un prompt trop long en silence), ni séparer la trace de
pensée de la réponse — mesuré en production le 2026-09-05 : douze jetons demandés, douze
jetons de pensée, réponse vide.

Corollaire côté catalogue : `ModelCapabilitiesCache` gagne une **couche découverte**
(`merge_discovered`, provenance `discovered`, en mémoire uniquement) alimentée par
`/api/show`. Elle survit à `load_from_db` (qui remplace `_cache` en bloc), gagne sur une
ligne de seed homonyme, et se rafraîchit quand l'ADRESSE du serveur change plutôt qu'à
chaque rechargement de configuration — ce chemin tourne aussi quand un admin enregistre
n'importe quel emplacement, et la découverte est de l'I/O réseau. La famille de
raisonnement `ollama` en dérive son échelle PAR MODÈLE (`ladder_from_catalogue`), si bien
qu'une profondeur positive n'atteint jamais un modèle sans capacité `thinking`, que le
serveur refuserait en 400.

### 5. Decorator Pattern (Metrics)

```python
@node_with_metrics(node_name="router")
async def router_node(state: MessagesState) -> dict:
    """
    Decorator automatically:
    - Records execution time
    - Tracks success/error
    - Increments counter
    - Logs structured event
    """
    # Node logic
    return {"routing_history": [output]}
```

### 6. Strategy Pattern (HITL interactions)

```python
# services/hitl/registry.py — interactions register themselves by type;
# the streaming dispatcher instantiates the right one per interrupt.
@HitlInteractionRegistry.register(HitlInteractionType.PLAN_APPROVAL)
class PlanApprovalInteraction: ...

interaction = HitlInteractionRegistry.from_action_type(action_type, ...)
```

> The former plan-approval strategy evaluator (`ApprovalEvaluator` +
> strategies) was removed in v1.21.16 (ADR-107) — dead code since the
> approval gate became a pass-through.

---

## ⚡ Scalabilité & Performance

### Performance Actuelle (P95)

| Métrique | Valeur | Target |
|----------|--------|--------|
| API Latency | 450ms | < 500ms |
| TTFT | 380ms | < 500ms |
| Router Latency | 800ms | < 2s |
| Planner Latency | 2.5s | < 5s |
| Checkpoint Save | 15ms | < 50ms |
| Token Reduction | 93% | > 80% |

### Optimisations Implémentées

**1. Message Windowing**
- Router: 5 turns (68% latency reduction)
- Planner: 10 turns (42% latency reduction)
- Response: 20 turns (52% TTFT improvement)

**2. Prompt Caching**
- OpenAI: prefixes of 1,024+ tokens are cached (a read costs 0.1x); on GPT-5.6 and
  GPT-6, which cache by breakpoint, the static prefix carries an explicit breakpoint
  and a write is billed at 1.25x
  ([ADR-306](./architecture/ADR-306-Claude-Request-Surface-And-Billed-Prompt-Cache.md))
- Anthropic: the static prefix is marked at the `DYNAMIC CONTEXT` marker whatever the
  system's shape; in tool loops only, the history's end is a read point and the rolling
  breakpoint covers the request's tail; a cache write is billed at its price on every cost
  path — 1.25x for five minutes, 2x for the hour the two cross-turn read points of a
  frequent turn a person waits for are written for; an earlier turn's thinking goes back
  only to the model that wrote it, where it keeps it unbound
  ([ADR-306](./architecture/ADR-306-Claude-Request-Surface-And-Billed-Prompt-Cache.md),
  [ADR-362](./architecture/ADR-362-Claude-Cross-Turn-Cache-History-Read-Point-Hour-Lifetime-And-Prior-Thinking.md))

**3. Parallel Execution**
- asyncio.gather() for independent tools
- Dependency graph prevents unnecessary sequencing
- Wave-based execution (all ready steps in parallel)

**4. Connection Pooling**
- httpx: 100 max connections, 20 keepalive
- PostgreSQL: SQLAlchemy pool sized per worker — a few persistent connections (each an idle Postgres backend with private memory) and an overflow opened on demand; the shipped figures live in `.env.prod.example`, bounded by the F004 burst budget and the ADR-283 floor guard
- Redis: connection pool reused

**5. Caching Strategies**
- Tool context: 5-10 min TTL
- LLM pricing: 1 hour TTL (LRU)
- Prompts: LRU cache (maxsize=32)
- User sessions: 7-30 days TTL

### Scaling Strategy

**Horizontal Scaling** :
```
Load Balancer (AWS ALB / Cloudflare)
       ↓
┌──────────────────────────────────────┐
│ Frontend (Next.js)                   │
│ - Stateless (no server-side sessions)│
│ - CDN-cached static assets          │
│ - Scale: Auto-scaling group          │
└──────────────────────────────────────┘
       ↓
┌──────────────────────────────────────┐
│ Backend (FastAPI)                    │
│ - Stateless (state in DB/Redis)     │
│ - No in-memory sessions              │
│ - Scale: Kubernetes HPA (CPU/Memory) │
└──────────────────────────────────────┘
       ↓
┌──────────────────────────────────────┐
│ PostgreSQL (RDS Multi-AZ)            │
│ - Read replicas for queries          │
│ - Master for writes                  │
└──────────────────────────────────────┘
       ↓
┌──────────────────────────────────────┐
│ Redis (ElastiCache Cluster)          │
│ - Cluster mode for sharding          │
│ - Automatic failover                 │
└──────────────────────────────────────┘
```

**Bottleneck Analysis** :
1. **LLM API Calls** (dominant) : 80% du temps total
   - Solution : Prompt optimization, caching, parallel calls
2. **Database Queries** : 10% du temps
   - Solution : Connection pooling, read replicas, indexes
3. **Redis Operations** : <5% du temps
   - Solution : Pipelining, clustering

---

## 🔧 Infrastructure Avancée

### Administration & RGPD Compliance

#### Admin Endpoints (Superuser Only)

**LLM Pricing Management** (`/admin/llm/pricing`) :

```python
# List all active pricing (with pagination)
GET /admin/llm/pricing?search=gpt&page=1&page_size=10&sort_by=model_name&sort_order=asc
Response: LLMPricingListResponse {
    total: 42,
    page: 1,
    page_size: 10,
    total_pages: 5,
    models: [
        {
            id: UUID,
            model_name: "gpt-4-turbo",
            input_price_per_1m_tokens: Decimal("10.00"),
            cached_input_price_per_1m_tokens: Decimal("1.00"),  # 90% discount
            output_price_per_1m_tokens: Decimal("30.00"),
            is_active: true,
            created_at: datetime,
            updated_at: datetime
        },
        ...
    ]
}

# Create new pricing
POST /admin/llm/pricing
Body: {
    model_name: "gpt-5",
    input_price_per_1m_tokens: 15.00,
    cached_input_price_per_1m_tokens: 1.50,
    output_price_per_1m_tokens: 45.00
}
# Audit log created automatically (AdminAuditLog)

# Update pricing (versioned - deactivates old, creates new)
PUT /admin/llm/pricing/{model_name}
# Maintains pricing history (all versions in DB)

# Deactivate pricing (soft delete)
DELETE /admin/llm/pricing/{pricing_id}
# is_active = False (history preserved)

# Bulk administration by workbook (ADR-228) — the whole catalogue in one file
GET  /admin/llm/pricing/sheet/export.xlsx
# Excel workbook: translated notice, dropdowns, cell validations, referentials.
# Columns are matched on a hidden row of technical keys, never by position.

POST /admin/llm/pricing/sheet/import?dry_run=true
# Writes NOTHING. Returns the plan field by field, with the sheet and cell of
# every problem. A row missing from the file never deletes anything.

POST /admin/llm/pricing/sheet/import?dry_run=false&plan_fingerprint=...
# Applies, and only the plan that was reviewed: the server re-derives it and
# refuses if it differs. Per-row optimistic lock; all-or-nothing; a tariff is
# rewritten only if it actually changed.
```

> Two database invariants back these routes since ADR-228:
> `uq_llm_model_pricing_active` (one active tariff per model) and
> `uq_currency_rate_active` (one active rate per pair). Every read orders
> explicitly — exact name before normalized name, then `effective_from DESC,
> id DESC` — through `resolve_priced_name`, the single shared implementation.
> See [`TABULAR_ADMIN_IO.md`](technical/TABULAR_ADMIN_IO.md).

**Image Generation Pricing** (`/admin/image-pricing/pricing`) :

```python
# List all active image pricing (with pagination)
GET /admin/image-pricing/pricing?search=gpt&page=1&page_size=20&sort_by=model&sort_order=asc
Response: ImagePricingListResponse {
    total: 9, entries: [
        { id, provider: "openai", model: "gpt-image-2", quality: "low", size: "1024x1024",
          cost_per_image_usd: "0.011000", cost_per_input_image_usd: null,
          effective_from, is_active: true }
    ]
}

# Create / Update (versioned) / Deactivate — every row is held to its model's
# family (ADR-305): 400 when no family declares the model, when the family refuses
# the quality or the size, or when the reference-image price is missing (Qwen) or
# present (OpenAI)
POST /admin/image-pricing/pricing
PUT /admin/image-pricing/pricing/{pricing_id}
DELETE /admin/image-pricing/pricing/{pricing_id}

# Reload in-memory cache (cross-worker via Redis Pub/Sub)
POST /admin/image-pricing/pricing/reload-cache
```

**Currency Exchange Rates** (`/admin/llm/currencies`) :

```python
# List active rates
GET /admin/llm/currencies
Response: {
    total: 2,
    rates: [
        { from_currency: "USD", to_currency: "EUR", rate: 0.92, is_active: true },
        { from_currency: "EUR", to_currency: "USD", rate: 1.09, is_active: true }
    ]
}

# Create/update rate (auto-deactivates old rate for pair)
POST /admin/llm/currencies
Body: { from_currency: "USD", to_currency: "EUR", rate: 0.93 }
```

**User Management** (`/admin/users`) :

```python
# Search users (advanced filters + pagination)
GET /admin/search?q=john&is_active=true&is_verified=true&page=1&page_size=10&sort_by=created_at&sort_order=desc
Response: UserListResponse {
    total: 156,
    page: 1,
    page_size: 10,
    total_pages: 16,
    users: [...]
}
# Optimization: Window function (single query count+data) → 40% faster

# Activate/deactivate user
PATCH /admin/{user_id}/activation
Body: {
    is_active: false,
    reason: "Violation terms of service"  # Required if deactivating
}
# Actions:
# 1. Update user.is_active
# 2. Invalidate all sessions (Redis bulk delete)
# 3. Send email notification (i18n support)
# 4. Create audit log entry

# RGPD deletion (CASCADE complete)
DELETE /admin/{user_id}/gdpr
# Cascade deletes:
# - User account (users table)
# - All connectors (connectors table)
# - All sessions (Redis)
# - Future: conversations, documents, etc.
# Cannot delete superuser accounts (safety check)
```

**Audit Trail** :

```python
# Model: AdminAuditLog
{
    id: UUID,
    admin_user_id: UUID,  # Who performed action
    action: str,  # "llm_pricing_created", "user_deactivated", "connector_disabled", etc.
    resource_type: str,  # "llm_model_pricing", "user", "connector", etc.
    resource_id: UUID,  # Target resource ID
    details: JSON,  # Action-specific metadata
    ip_address: str,  # Request IP
    user_agent: str,  # Browser/client info
    created_at: datetime
}

# Examples:
AdminAuditLog(
    action="llm_pricing_updated",
    details={
        "model_name": "gpt-4-turbo",
        "old_pricing_id": "...",
        "new_pricing_id": "...",
        "old_input_price": 10.00,
        "new_input_price": 12.00
    }
)
```

#### Email Notification Service

**Architecture** :

```python
# src/infrastructure/email/email_service.py
class EmailService:
    """
    SMTP email service for user notifications.

    Configuration: Unified ALERTMANAGER_SMTP_* variables
    - ALERTMANAGER_SMTP_SMARTHOST → smtp_host:smtp_port (auto-extracted)
    - ALERTMANAGER_SMTP_AUTH_USERNAME → smtp_user
    - ALERTMANAGER_SMTP_AUTH_PASSWORD → smtp_password
    - APPLICATION_SMTP_FROM → smtp_from
    """

    async def send_user_deactivated_notification(
        self,
        user_email: str,
        user_name: str | None,
        reason: str | None,  # no line at all when none was given
        user_language: str,  # required: the account's, never the declared one (ADR-323)
    ) -> bool:
        """Send notification when admin deactivates user account."""
        # Internationalized email (6 languages: fr, en, es, de, it, zh-CN) — ADR-323
        lang = normalize_language(user_language)
        subject = _("Your LIA account has been deactivated", lang)
        greeting = _("Hello {name},", lang).format(name=user_name or user_email)
        reason_html, reason_text = _reason_lines(reason, lang)  # the label + label_separator(lang)

        html_body = f"""
        <html>
        <body>
            <h2>{_("Account deactivated", lang)}</h2>
            <p>{html.escape(greeting)}</p>
            <p>{_("We inform you that your LIA account has been deactivated by an administrator.", lang)}</p>
            {reason_html}
            ...
        </body>
        </html>
        """

        return await self.send_email(user_email, subject, html_body, text_body)

    async def send_user_activated_notification(...):
        """Send notification when admin reactivates user account."""
        # Includes login button link

    async def send_connector_disabled_notification(...):
        """Send notification when connector type disabled globally."""
```

**Email Templates** :
- **Deactivation** : Red theme, the reason line (the admin API refuses a deactivation without one — the helper prints no line for an empty reason), no action button
- **Activation** : Green theme, login button with `frontend_url/login`
- **Connector Disabled** : Orange theme, the connector named by the registry's display name
- Every e-mail speaks its reader's language (the account's for the person, the administrator's for the registration notice), in the application's informal register; the greeting is a msgid of its own, a label joins its value through `label_separator(language)` — the reader's punctuation — and every value a person typed is escaped in the HTML part ([ADR-323](architecture/ADR-323-Declared-Language-Complete-Tables-English-For-The-Model.md)). The six gettext catalogs hold exactly the msgids the code names (`test_gettext_catalog_guard.py`), kept equal to the code by `apps/api/scripts/i18n/sync_catalogs.py`.

### Context Resolution Avancé

#### Service Architecture

```python
# src/domains/agents/services/context_resolution_service.py
class ContextResolutionService:
    """
    Multi-turn conversation context resolution.

    Resolves references like:
    - Ordinals: "le deuxième", "le 3ème", "the second"
    - Demonstratives: "celui-ci", "celle-là", "this one", "that one"

    Strategy (3 levels):
    1. Explicit references → resolve to last_action_turn items
    2. Active context → default to last action turn
    3. Turn-based fallback → classify turn type
    """

    async def resolve_context(
        self,
        query: str,
        state: MessagesState,
        config: RunnableConfig,
        run_id: str
    ) -> tuple[ResolvedContext, str]:
        """
        Resolve context for user query.

        Returns:
            (ResolvedContext, turn_type)
            turn_type: "action" | "reference" | "conversational"
        """
        # 1. Extract references from query
        references = self.reference_resolver.extract_references(query)

        if references.has_explicit():
            # Resolve ordinals/demonstratives
            result = await self._resolve_explicit_references(references, state, run_id)
            turn_type = "reference"
        else:
            # No references → action turn
            result = ResolvedContext(items=[], confidence=1.0, method="none")
            turn_type = "action"

        # Instrumentation
        context_resolution_attempts_total.labels(turn_type=turn_type).inc()
        context_resolution_confidence_score.labels(turn_type=turn_type).observe(result.confidence)

        return result, turn_type

    # =======================================================================
    # Domain Detection Strategies (Updated 2025-12-25)
    # =======================================================================
    # Items extracted from registry_updates are enriched with metadata:
    # - _item_type: Registry type (e.g., "PLACE", "CONTACT")
    # - _registry_id: Item ID from registry (e.g., "place_abc123")
    #
    # Domain detection uses multi-strategy approach:
    # 1. _detect_domain_from_agent_results() - Analyze data keys, tool_name
    # 2. Fallback to _item_type using TYPE_TO_DOMAIN_MAP
    #
    # See ADR-030 for full documentation.
```

#### Domain Mapping Centralization (type_domain_mapping.py)

`src/domains/agents/utils/type_domain_mapping.py` is the **single source of truth** for all domain-related mappings:

| Constant | Purpose | Consumers |
|----------|---------|-----------|
| `TYPE_TO_DOMAIN_MAP` | RegistryItemType → (domain, items_key) | response_node, SSE, formatters, context resolution |
| `ALL_RESULT_KEYS` | Auto-derived frozenset of all items_key values | planner prompt (`result_keys_list`: the result keys a step can hand on) |
| `SKIP_FILTER_RESULT_KEYS` | Domains where LLM filtering is skipped | response_node (intelligent filtering) |
| `SKIP_ENRICHMENT_DOMAINS` | Domains where Brave enrichment is skipped | response_node (knowledge enrichment) |
| `TOOL_PATTERN_TO_DOMAIN_MAP` | Tool name substring → domain | task_orchestrator, context resolution |
| `ITEMS_KEY_TO_REGISTRY_CONFIG` | items_key → (type, unique_field) | FOR_EACH HITL filtering, entity resolution |

**When adding a new domain**: add to `TYPE_TO_DOMAIN_MAP` + update skip sets if needed → all consumers pick it up automatically.

#### Recent-Entity Grounding (ADR-147)

`filter_registry_by_current_turn` returns `{}` when a turn produced no `registry_updates` (anti-contamination, 2025-12-26), and the earlier turns reach the response LLM as the answers' prose (a card answer reduced to its leading text) — so on a tool-less turn it has **no authoritative structured data** and can only echo prose (production symptom: an appointment quoted at "16h" instead of 11h15).

`context/recent_entities.py` closes that gap **for text only**:

| Aspect | Rule |
|--------|------|
| Gate | Current-turn registry empty **and** turn not REFERENCE (their empty registry is a data-leak fail-safe) |
| Selection | **By recency**, from `agent_results` turn keys — never by the current query's domains (`RoutingDecider` routes to the response node precisely when no domain is detected) |
| Source | Merged `state["registry"]` — no store round-trip |
| Bounds | `RESPONSE_RECENT_ENTITIES_MAX_TURN_AGE` (0 disables) and `RESPONSE_RECENT_ENTITIES_MAX_ITEMS`, truncation logged |
| Prompt | `<RecentEntities>` after the dynamic-context marker, explicitly non-authoritative (current-turn data wins) |

The HTML/photo/widget path keeps reading the empty current-turn registry, so a tool-less turn still yields **no data cards** — the invariant documented in [REACT_EXECUTION_MODE.md](./technical/REACT_EXECUTION_MODE.md) is preserved.

#### Identity of correlated FOR_EACH items

A FOR_EACH branch tags the items its tool produces with `meta.correlated_to = <parent registry id>`; `correlation_detector.detect_correlations` then renders one cluster per parent (an appointment and *its* weather). Tools derive their registry id from the payload alone — the weather tools key on place + day, the route tools on origin + destination — so **two parents that share those attributes yield the same id**, and the accumulator (`accumulated_registry.update(...)`) lets the second branch overwrite the first: the first parent loses its child entirely and renders without the data that was fetched for it (measured 2026-07-23: two same-day appointments, both branches emitting `weather_fee011`, registry size stuck at 4 instead of 5).

`parallel_executor._correlated_item_id` therefore re-derives a **per-parent id** — `generate_registry_id(type, f"{item_id}@{parent_id}")` — at the exact point where `correlated_to` is injected. Properties that matter:

| Aspect | Rule |
|--------|------|
| Scope | Correlated items only; an uncorrelated item keeps its id untouched |
| Self-enrichment | `item_id == parent_id` (a FOR_EACH re-emitting its own parent: `update_event`, `get_*_details`) keeps the parent id — it is an UPDATE, not a derivation, and re-identifying would duplicate the entity |
| Determinism | Pure SHA-256, so checkpoint replay and HITL resumption recompute the same id |
| Shape | Keeps `{type}_{hash}`, which `filter_registry_by_relevant_ids` relies on for suffix matching |
| Downstream | `FIELD_REGISTRY_ID` is injected into `structured_data` **after** re-identification, so a nested FOR_EACH propagates the correct parent |

#### Plan integrity guards (2026-07-23)

Two deterministic guards protect the step between "the planner emitted JSON" and "a paid API call happens". Both were added after a single production conversation produced two different wrong answers.

**Primary-domain coverage** (`plan_predicates.plan_covers_domain`, consumed by `should_trigger_semantic_validation`). The read-only exemption skipped validation for any single-step plan, on the assumption that the planner had *consolidated* several detected domains into one call. It cannot distinguish that from *dropping* the primary domain — which is what happened: `primary_domain=weather`, plan = `get_events_tool` alone, no weather data, invented temperatures. The guard now forces validation when a single-step plan calls no tool of the primary domain. Domain ↔ tool is resolved through `DOMAIN_REGISTRY` (`get_result_key` / `get_result_key_for_tool`), never by name heuristics, and fails open on an unknown domain or unregistered tools. It routes to the **silent auto-replan** path (`is_valid=False`, `requires_clarification=False`), never to a user clarification, and stays bounded by `PLANNER_MAX_REPLANS`.

**Textual "no value" arguments** (`param_guard.strip_placeholder_arguments`, applied in both execution modes). `$item.field` used to be substituted *inside* the JSON quotes of a parameter, so a `None` became the literal string `"null"` — accepted by every `if not value` guard, then geocoded as a city name (production: a forecast for Cappaghnanool, IE). Two layers now:

- `dependency_graph` substitutes FOR_EACH references on the parameters themselves, never on their JSON text: a `None` reference leaves the parameter **absent** and the tool applies its own default (auto-geolocation), and a bare `$item` is the item it names — a string, an object or a list. Spliced into the JSON text, a string item carried its own quotes inside the parameter's, the parse failed and the step ran with the literal `"$item"` (Docker dev 2026-10-16: three walking routes sent to Google with destination `$item`);
- `param_guard` drops planner-written stand-ins (`"null"`, `"none"`, `"undefined"`, …) on parameters the manifest declares with a `semantic_type` **and** as not required — exact match only, so `Nullarbor` and a free-text query are never touched, and a *required* slot holding `"null"` still fails loudly.

#### Reference Resolver (Linguistic Patterns)

```python
# src/domains/agents/services/reference_resolver.py
class ReferenceResolver:
    """
    Extract and resolve linguistic references in French/English.

    Patterns:
    - Ordinals FR: "premier", "deuxième", "troisième", ..., "dernier"
    - Ordinals EN: "first", "second", "third", "fourth", "fifth", "last"
    - Demonstratives FR: "celui-ci", "celle-là", "ceux-ci", "celles-là"
    - Demonstratives EN: "this one", "that one", "these ones", "those ones"
    """

    ORDINAL_PATTERNS_FR = {
        r'\b(?:le |la |l\')?premier\b': 1,
        r'\b(?:le |la |l\')?deuxième\b': 2,
        r'\b(?:le |la |l\')?2ème\b': 2,
        r'\b(?:le |la |l\')?troisième\b': 3,
        r'\b(?:le |la |l\')?3ème\b': 3,
        r'\b(?:le |la |l\')?dernier\b': -1,
    }

    ORDINAL_PATTERNS_EN = {
        r'\bfirst\b': 1,
        r'\bsecond\b': 2,
        r'\bthird\b': 3,
        r'\blast\b': -1,
    }

    def extract_references(self, query: str) -> ExtractedReferences:
        """Extract all references from query."""
        references = []

        # Extract ordinals
        for pattern, index in {**self.ORDINAL_PATTERNS_FR, **self.ORDINAL_PATTERNS_EN}.items():
            if re.search(pattern, query, re.IGNORECASE):
                references.append(Reference(type="ordinal", index=index, text=pattern))

        # Extract demonstratives
        demonstrative_patterns = [
            r'\bcelui-ci\b', r'\bcelle-là\b',  # FR
            r'\bthis one\b', r'\bthat one\b',  # EN
        ]
        for pattern in demonstrative_patterns:
            if re.search(pattern, query, re.IGNORECASE):
                references.append(Reference(type="demonstrative", index=0, text=pattern))

        return ExtractedReferences(references=references)
```

#### State Tracking & Metrics

```python
# Conversation state keys
STATE_KEY_LAST_ACTION_TURN_ID = "last_action_turn_id"  # Last turn with actionable result
STATE_KEY_AGENT_RESULTS = "agent_results"  # Dict[str, Any] keyed by "turn_id:agent_name"

# Metrics (Prometheus)
context_resolution_attempts_total = Counter(
    "context_resolution_attempts_total",
    "Total context resolution attempts",
    ["turn_type"]  # action, reference, conversational, disabled, error
)

context_resolution_confidence_score = Histogram(
    "context_resolution_confidence_score",
    "Confidence score distribution for resolved context",
    ["turn_type"],
    buckets=[0.0, 0.25, 0.5, 0.75, 0.85, 0.95, 1.0]
)

context_resolution_duration_seconds = Histogram(
    "context_resolution_duration_seconds",
    "Duration of context resolution operation",
    ["turn_type"],
    buckets=[0.01, 0.025, 0.05, 0.1, 0.25, 0.5]  # <50ms avg target
)
```

### Smart Planner (Architecture v3 - Token Efficient)

#### Problematique & Solution

**Probleme** : L'ancienne architecture 3-stage (HierarchicalPlannerService) provoquait ~14,100 tokens par requete multi-domaine.

**Solution** : Architecture v3 avec Smart Services :

```python
# src/domains/agents/services/smart_planner_service.py
class SmartPlannerService:
    """
    Architecture v3 - Single LLM call with filtered catalogue.

    Token efficiency:
    - Legacy: Stage1 (1600) + Stage2 (12000) + Stage3 (500) = 14,100 tokens
    - Smart: Single call with filtered catalogue = ~1,500 tokens
    - Savings: 89%

    PANIC MODE: If planning fails with filtered catalogue,
    retry ONCE with expanded catalogue.
    """

    async def plan(
        self,
        intelligence: QueryIntelligence,
        config: RunnableConfig,
        validation_feedback: str | None = None,
    ) -> PlanningResult:
        """Generate execution plan based on query intelligence."""

        # Step 0: FAST PATH - Bypass LLM for resolved references
        if self._can_use_reference_bypass(intelligence):
            return await self._plan_from_resolved_reference(intelligence, config)

        # Step 1: Filter catalogue based on intelligence
        filtered = self.catalogue_service.filter_for_intelligence(intelligence)
        # ~200-500 tokens instead of ~5,500

        # Step 2: Generate plan with filtered tools
        result = await self._plan_with_catalogue(
            intelligence, filtered, config, validation_feedback
        )

        # Step 3: PANIC MODE if planning failed, on an outcome that is known
        if not result.success and result.may_widen and not panic_mode_attempted.get():
            return await self._retry_with_panic_mode(intelligence, config, result.error)

        return result
```

#### Smart Services Ecosystem

```python
# QueryAnalyzerService - Unified intelligence
analyzer = get_query_analyzer_service()
intelligence = await analyzer.analyze_full(query, messages, state, config)
# Returns: QueryIntelligence with intent, domains, resolved_context, route_to

# SmartCatalogueService - Token-efficient filtering
catalogue = get_smart_catalogue_service()
filtered = catalogue.filter_for_intelligence(intelligence)
# Returns: FilteredCatalogue with ~200 tokens (vs ~5,500 full)

# SmartPlannerService - Single LLM call planning
planner = get_smart_planner_service()
result = await planner.plan(intelligence, config)
# Returns: PlanningResult with plan, tokens_saved, used_panic_mode
```

#### PANIC MODE (Resilience)

```python
# Normal flow: Filtered catalogue (~200 tokens/domain)
# If planning fails → PANIC MODE: Expanded catalogue (all tools)
# ONE-TIME ONLY per request (prevents infinite loops), and never after a call the
# provider may have run (`may_widen`, ADR-221 amendment 2026-10-28)

if not result.success and result.may_widen and not panic_mode_attempted.get():
    panic_mode_attempted.set(True)
    panic_catalogue = self.catalogue_service.filter_for_intelligence(
        intelligence, panic_mode=True  # All tools for domain
    )
    result = await self._plan_with_catalogue(intelligence, panic_catalogue, config)
    result.used_panic_mode = True
```

#### Reference Bypass (Zero-Token Planning)

```python
# For "detail du premier" with resolved context:
# - turn_type == REFERENCE_PURE
# - intent == "search"
# - resolved_context has valid item IDs
# → Direct plan generation WITHOUT LLM

step = ExecutionStep(
    tool_name="get_contacts_tool",  # Based on source_domain
    parameters={"resource_name": "people/123456"},  # From resolved item
)
# tokens_used = 0, tokens_saved = ~500
```

#### Plan Pattern Learning (Token Optimization)

```python
# src/domains/agents/services/plan_pattern_learner.py
# Systeme d'apprentissage automatique des patterns de planification

# 1. Recording (fire-and-forget, <1ms impact)
record_plan_success(plan, intelligence)  # semantic_validator_node
record_plan_failure(plan, intelligence)  # response_node

# 2. Suggestion injection (~45 tokens for 3 patterns)
patterns = await get_learned_patterns_prompt(domains, is_mutation)
# "VALIDATED PATTERNS: 1. get_contacts→send_email (92% success)"

# 3. Validation bypass (si 90%+ confiance, ≥10 observations)
if await can_skip_validation(plan):
    return ValidationResult(is_valid=True)  # Skip LLM validation
```

**Modele Bayesien Beta(2,1)** : Confiance initiale 67%, montee rapide
- **Suggerable** : ≥3 observations + ≥75% confiance
- **Bypass** : ≥10 observations + ≥90% confiance

**Training** : `task patterns:train:all` execute des requetes via API pour entrainer les patterns

> Voir [PLAN_PATTERN_LEARNER.md](./technical/PLAN_PATTERN_LEARNER.md) et [PATTERN_LEARNER_TRAINING.md](./technical/PATTERN_LEARNER_TRAINING.md)

> **Documentation complete** : Voir [SMART_SERVICES.md](./technical/SMART_SERVICES.md)

### API Key Connectors Architecture

#### BaseAPIKeyClient (Abstract Base)

```python
# src/domains/connectors/clients/base_api_key_client.py
class BaseAPIKeyClient(ABC):
    """
    Abstract base for API Key-based clients (vs OAuth BaseGoogleClient).

    Subclasses must define:
    - connector_type: ConnectorType enum
    - api_base_url: str

    Optional overrides:
    - auth_header_name: str = "Authorization"
    - auth_header_prefix: str = "Bearer"
    - auth_method: "header" | "query" = "header"
    - auth_query_param: str = "api_key"
    """

    # Required class attributes
    connector_type: ConnectorType
    api_base_url: str

    # Optional class attributes (defaults)
    auth_header_name: str = "Authorization"
    auth_header_prefix: str = "Bearer"
    auth_method: str = "header"  # "header" or "query"
    auth_query_param: str = "api_key"

    def __init__(
        self,
        user_id: UUID,
        credentials: APIKeyCredentials,
        rate_limit_per_second: int = 10
    ):
        self.user_id = user_id
        self.credentials = credentials
        self._rate_limit_per_second = rate_limit_per_second
        self._rate_limit_interval = 1.0 / rate_limit_per_second
        self._last_request_time = 0.0
        self._http_client: httpx.AsyncClient | None = None

    async def _make_request(
        self,
        method: str,
        endpoint: str,
        params: dict | None = None,
        json_data: dict | None = None,
        max_retries: int = 3
    ) -> dict[str, Any]:
        """
        Make HTTP request with API key auth and retry logic.

        Features:
        - Rate limiting (time-based throttling)
        - HTTP client connection pooling (max 100 connections)
        - Retry logic with exponential backoff (max 3 retries)
        - Error handling (429 → wait Retry-After, 5xx → retry, 401/403 → fail fast)
        - API key masking for logs (sk-a...xyz)
        """
        # Apply rate limiting
        await self._rate_limit()

        # Build URL and auth
        url = f"{self.api_base_url.rstrip('/')}/{endpoint.lstrip('/')}"
        headers = self._build_auth_headers()  # Authorization: Bearer {key}
        auth_params = self._build_auth_params()  # ?api_key={key}

        # Retry loop with exponential backoff
        for attempt in range(max_retries):
            try:
                response = await client.request(method, url, headers=headers, ...)

                if response.status_code == 429:  # Rate limited
                    wait_time = int(response.headers.get("Retry-After", 2**attempt))
                    await asyncio.sleep(wait_time)
                    continue

                if response.status_code >= 500:  # Server error
                    await asyncio.sleep(2**attempt)
                    continue

                if response.status_code in (401, 403):  # Auth error → fail fast
                    raise ExternalServiceError(  # typed 503, ADR-108 domain contract
                        service_name=self.connector_type.value,
                        detail="Invalid or expired API key",
                        error_type="unauthorized",
                    )

                return response.json()

            except httpx.RequestError as e:
                if attempt == max_retries - 1:
                    raise MaxRetriesExceededError(operation, max_retries, last_error=e)
                await asyncio.sleep(2**attempt)

    def _mask_api_key(self, key: str) -> str:
        """Mask API key for safe logging: sk-a...xyz"""
        if len(key) <= 8:
            return "***"
        return f"{key[:4]}...{key[-4:]}"
```

#### Example Subclass

```python
class OpenAIClient(BaseAPIKeyClient):
    """OpenAI API client."""
    connector_type = ConnectorType.OPENAI
    api_base_url = "https://api.openai.com/v1"
    auth_header_name = "Authorization"
    auth_header_prefix = "Bearer"

    async def list_models(self) -> list[str]:
        """List available models."""
        response = await self._make_request("GET", "/models")
        return [model["id"] for model in response["data"]]
```

### Middleware Stack (Observability)

#### Middleware Architecture

```python
# src/core/middleware.py
def setup_middleware(app: FastAPI) -> None:
    """
    Configure middleware stack for FastAPI application.

    Execution order (add_middleware applies in REVERSE):
    1. RequestIDMiddleware (first - generates/propagates request_id)
    2. SecurityHeadersMiddleware (security headers on every response)
    3. LoggingMiddleware (logs + GeoIP with request_id bound)
    4. ErrorHandlerMiddleware (catches unhandled exceptions)
    5. CORSMiddleware (built-in Starlette)
    (PrometheusMiddleware is added separately in main.py, outermost.)
    """
    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, ...)
    app.add_middleware(ErrorHandlerMiddleware)
    app.add_middleware(LoggingMiddleware)
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(RequestIDMiddleware)
```

> **Pure ASGI depuis 2026-07 (F28)** : les quatre middlewares custom ne sont
> plus des `BaseHTTPMiddleware` (qui créaient une task anyio + des memory
> streams par requête et re-wrappaient chaque chunk SSE) mais des classes
> ASGI pures (`__call__(scope, receive, send)` + `send`-wrappers). Mêmes
> contrats, même ordre d'exécution ; les contextvars structlog se propagent
> naturellement (même task) et le streaming est traversé sans surcoût.
> Source de vérité : `apps/api/src/core/middleware.py` (docstrings complètes).

#### RequestIDMiddleware

Génère un UUID (ou réutilise le header `X-Request-ID` entrant), le binde dans
les contextvars structlog (tous les logs de la requête le portent), l'expose
aux routes via `scope["state"]["request_id"]` (→ `request.state.request_id`)
et l'ajoute aux headers de réponse pour la corrélation côté client.

#### SecurityHeadersMiddleware

Ajoute les headers de sécurité sur chaque réponse (X-Frame-Options,
X-Content-Type-Options, CSP `script-src 'self'`, COOP/COEP pour le WASM KWS,
HSTS en production uniquement) via un `send`-wrapper sur
`http.response.start`.

#### LoggingMiddleware

Logue `request_started`/`request_completed` (niveau configurable
`HTTP_LOG_LEVEL`, exclusions `http_log_exclude_paths` — `/health`, `/ready`,
`/metrics`)
avec `duration_ms` mesurée au `http.response.start` (≈ TTFB pour les réponses
streaming, sémantique historique documentée). Enrichit les contextvars GeoIP
et incrémente `http_requests_by_country_total` (chemins exclus non comptés).
Les erreurs sont toujours loguées à ERROR (`request_failed`), exclusion ou pas.

#### ErrorHandlerMiddleware

Capture les exceptions non gérées : `logger.exception("unhandled_exception")`
puis JSON 500 structuré (`error`, `detail` — masqué hors debug —,
`request_id`). Si la réponse a déjà commencé (échec mid-stream SSE), les
headers sont partis : l'exception est re-levée (même limitation que la
version historique, désormais explicite via un flag `response_started`).

### Background Jobs & Scheduler (APScheduler)

Le système utilise **APScheduler** (AsyncIOScheduler) pour les tâches planifiées en arrière-plan. En multi-worker (`--workers N`), un seul worker est élu "leader" via `SchedulerLeaderElector` (Redis SETNX) et démarre le scheduler. Les non-leaders vérifient toutes les 5s si le lock est libre (re-election automatique). Un leader qui perd son bail met ses jobs en pause et attend de nouveau le bail ; à l'arrêt, aucun job ne démarre plus dès la première étape et le scheduler s'arrête avant les dépendances de ses jobs ([ADR-046](./architecture/ADR-046-Background-Job-Scheduling.md), amendement 2026-10-13).

#### Architecture

```
┌──────────────────────────────────────────────────────────────────────┐
│                    APSCHEDULER INFRASTRUCTURE                        │
├──────────────────────────────────────────────────────────────────────┤
│                                                                      │
│  FastAPI Lifespan                                                    │
│       │                                                              │
│       ▼                                                              │
│  SchedulerLeaderElector (Redis SETNX + background re-election)       │
│       │                                                              │
│       ▼ (leader only)                                                │
│  ┌────────────────────────────────────────────────────────────────┐   │
│  │              AsyncIOScheduler (16+ jobs)                       │   │
│  │                                                                │   │
│  │  Cron: currency_sync, memory_cleanup, memory_consolidation,    │   │
│  │        interest_cleanup, ...                                   │   │
│  │  Interval: reminder (1m), token_refresh (15m), heartbeat, ...  │   │
│  │  Interval: journal_consolidation, attachment_cleanup, ...      │   │
│  │  Internal: scheduler_leader_lock_renewal (30s)                 │   │
│  └────────────────────────────────────────────────────────────────┘   │
│                                                                      │
│  Per-job safety: SchedulerLock (Redis SETNX, non-blocking skip)      │
│                                                                      │
└──────────────────────────────────────────────────────────────────────┘
```

#### Reminder Notification Job (ADR-051, ADR-268)

`infrastructure/scheduler/reminder_notification.py` orchestre les rappels échus ;
`reminder_delivery.py` porte leur publication.

1. Un rappel est réclamé par `FOR UPDATE SKIP LOCKED`, passé à `PROCESSING` et
   committé avant tout appel au modèle ou à un service externe.
2. Le message est personnalisé, puis l'occurrence est enregistrée dans
   `reminder_firings`. Un échec de cet enregistrement est compté et laisse le rappel
   sonner, sans bouton de report.
3. La livraison atteint les appareils Firebase, les abonnements ntfy et les canaux
   externes actifs, puis la conversation et son signal temps réel. SSE seul ne
   constitue pas une livraison durable.
4. Une transaction distincte clôt la tentative. La récurrence fournit le prochain
   instant ; s'il n'en reste aucun, le rappel est supprimé. Un échec épuisant les
   tentatives abandonne l'occurrence, pas toute la série.
5. Le report depuis le chat, la notification web ou Telegram nomme l'occurrence
   enregistrée. Sous son verrou, un seul appui crée une copie ponctuelle en gardant
   la date de la demande initiale ; arrêter la série supprime ce qui reste à venir.

La porte push atteint aussi ntfy quand aucun appareil Firebase n'est enregistré.
Le contenu y reste minimal par défaut ; la personne choisit le texte complet par
abonnement. Le serveur fourni par l'instance est facultatif et activé séparément
par l'installateur.

**Voir** : [REMINDERS.md](./technical/REMINDERS.md),
[NOTIFICATIONS_FLOW.md](./technical/NOTIFICATIONS_FLOW.md),
[NTFY.md](./technical/NTFY.md).

---

### Lifetime Metrics (DB-Backed Gauges)

#### Problématique & Architecture

**Problem** : Prometheus in-memory counters reset on API restart → underreporting (~20% discrepancy)

```
Token Usage Event → DB Persistence (authoritative source)
                 ↓
              Counter++ (real-time, volatile)
                 ↓
    Background Task (30s interval)
        ↓ Query DB (aggregation)
        ↓ Update Gauges (lifetime totals, restart-safe)
                 ↓
          Prometheus Scrape
                 ↓
         Grafana Dashboards
```

**Solution Hybride** :
- **Counters** : Real-time increments (traditional Prometheus) → monitoring/alerting
- **Gauges** : Lifetime totals depuis DB (restart-safe) → billing/reports

#### Implementation

```python
# src/infrastructure/observability/lifetime_metrics.py

# Prometheus Gauges (Lifetime Totals - Restart-Safe)
llm_tokens_consumed_lifetime = Gauge(
    "llm_tokens_consumed_lifetime",
    "Lifetime LLM token consumption from database (restart-safe)",
    ["model", "node_name", "token_type"]  # prompt_tokens | completion_tokens | cached_tokens
)

llm_cost_lifetime = Gauge(
    "llm_cost_lifetime",
    "Lifetime LLM cost from database (restart-safe)",
    ["model", "node_name", "currency"]  # EUR default
)

# Updater observability metrics
lifetime_metrics_update_duration_seconds = Gauge(
    "lifetime_metrics_update_duration_seconds",
    "Duration of lifetime metrics update operation"
)

lifetime_metrics_last_update_timestamp = Gauge(
    "lifetime_metrics_last_update_timestamp",
    "Unix timestamp of last successful update"
)

async def update_lifetime_metrics() -> None:
    """
    Background task: Sync lifetime metrics DB → Prometheus gauges.

    Runs continuously with 30s interval (configurable).

    Optimizations:
    1. In-memory cache (skip gauge update if values unchanged)
    2. Indexed query (<50ms with ix_token_usage_logs_lifetime_aggregation)
    3. Batch processing (GROUP BY reduces row scans)
    4. Error isolation (failure doesn't break application)

    Performance SLOs:
    - Query time: <50ms (with indexes)
    - Update interval: 30s
    - Memory overhead: <1KB per model/node combo
    - Error rate: <0.1%
    """
    update_interval = getattr(settings, "lifetime_metrics_update_interval", 30)

    while True:
        try:
            start_time = datetime.now(UTC)

            async with get_db_context() as db:
                # Optimized aggregation query (uses index)
                stmt = select(
                    TokenUsageLog.model_name,
                    TokenUsageLog.node_name,
                    func.sum(TokenUsageLog.prompt_tokens).label("total_input"),
                    func.sum(TokenUsageLog.completion_tokens).label("total_output"),
                    func.sum(TokenUsageLog.cached_tokens).label("total_cached"),
                    func.sum(TokenUsageLog.cost_eur).label("total_cost")
                ).group_by(TokenUsageLog.model_name, TokenUsageLog.node_name)

                result = await db.execute(stmt)
                rows = result.all()

                updated_count = 0
                for row in rows:
                    cache_key = (row.model_name, row.node_name)
                    current_values = (row.total_input, row.total_output, row.total_cached, row.total_cost)

                    # Skip if unchanged (optimization)
                    if cache_key in _lifetime_cache and _lifetime_cache[cache_key] == current_values:
                        continue

                    # Update gauges
                    llm_tokens_consumed_lifetime.labels(model=row.model_name, node_name=row.node_name, token_type="prompt_tokens").set(row.total_input)
                    llm_tokens_consumed_lifetime.labels(model=row.model_name, node_name=row.node_name, token_type="completion_tokens").set(row.total_output)
                    llm_tokens_consumed_lifetime.labels(model=row.model_name, node_name=row.node_name, token_type="cached_tokens").set(row.total_cached)
                    llm_cost_lifetime.labels(model=row.model_name, node_name=row.node_name, currency="EUR").set(float(row.total_cost))

                    _lifetime_cache[cache_key] = current_values
                    updated_count += 1

                duration = (datetime.now(UTC) - start_time).total_seconds()
                lifetime_metrics_update_duration_seconds.set(duration)
                lifetime_metrics_last_update_timestamp.set(datetime.now(UTC).timestamp())

            await asyncio.sleep(update_interval)

        except asyncio.CancelledError:
            break
        except Exception as e:
            logger.error("lifetime_metrics_update_failed", error=str(e), exc_info=True)
            await asyncio.sleep(min(update_interval * 2, 300))  # Exponential backoff
```

#### Grafana Usage

```promql
# Use Gauges for billing/reports (restart-safe)
sum(llm_tokens_consumed_lifetime{model="gpt-4-turbo"}) by (node_name)

# Use Counters for real-time monitoring/alerting (volatile but accurate for current period)
rate(llm_tokens_consumed_total{model="gpt-4-turbo"}[5m])
```

### Bootstrap & Event Loop Configuration

#### UTF-8 Encoding (Starlette 0.50+)

Since Starlette 0.50.0, `Config.__init__` accepts an `encoding` parameter defaulting to `"utf-8"`.
This makes the previous `patch_starlette_utf8()` monkey-patch obsolete — it was removed in v1.3.0.

No special import ordering or patching is needed in `main.py` anymore.

#### LLM Configuration Validation

`validate_llm_configuration()` (`apps/api/src/core/bootstrap.py`) fails the boot when `LLM_DEFAULTS` lacks one of the critical slots (`response`, `planner`, `hitl_classifier`, `hitl_question_generator`) and logs their effective models; `validate_llm_defaults_against_matrix()` then checks every default against the model catalogue. A slot's configuration is never read from environment variables (ADR-244).

#### Event Loop Configuration (Windows/psycopg Compatibility)

```python
def log_event_loop_configuration() -> None:
    """
    Log event loop configuration details.

    Important for Windows compatibility:
    - psycopg v3 requires SelectorEventLoop (not ProactorEventLoop)
    - ProactorEventLoop is default on Windows but incompatible with psycopg
    - Must use SelectorEventLoop explicitly on Windows

    Logs:
    - Platform (win32, linux, darwin)
    - Loop type (SelectorEventLoop, ProactorEventLoop, etc.)
    - Policy type (WindowsSelectorEventLoopPolicy, DefaultEventLoopPolicy, etc.)
    - psycopg_compatible flag (True if SelectorEventLoop on Windows)
    """
    import asyncio
    import sys

    policy = asyncio.get_event_loop_policy()

    try:
        loop = asyncio.get_running_loop()
        loop_type = type(loop).__name__
    except RuntimeError:
        # No running loop (expected during startup before async context)
        loop_type = "NotRunning"

    logger.info("event_loop_configured",
        platform=sys.platform,
        loop_type=loop_type,
        policy_type=type(policy).__name__,
        is_windows=sys.platform == "win32",
        psycopg_compatible=(
            "Selector" in loop_type if sys.platform == "win32" and loop_type != "NotRunning" else True
        )
    )

# In main.py (Windows-specific configuration):
if sys.platform == "win32":
    # Force SelectorEventLoop on Windows (required for psycopg v3)
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
```

---

## 🚀 Fonctionnalités v6.0

### Skills System

**Architecture [agentskills.io](https://agentskills.io/)** : Implémentation du standard ouvert agentskills.io pour les skills — instructions spécialisées qui étendent les capacités de l'assistant. Skills stockés sous forme de fichiers `SKILL.md` sur disque (YAML frontmatter + corps markdown), chargés dans un cache en mémoire au démarrage. Pas de base de données requise.

**Feature flag** : `SKILLS_ENABLED=true` (défaut : `false`)

```
data/skills/
├── system/                    # Skills admin (git-tracked, livrés avec l'app)
│   ├── briefing-quotidien/
│   │   └── SKILL.md
│   ├── redaction-professionnelle/
│   │   └── SKILL.md
│   └── ...                    # 5 skills système inclus
└── users/{user_id}/           # Skills importés par l'utilisateur
    └── my-skill/
        ├── SKILL.md
        ├── scripts/           # Optionnel : scripts Python exécutables
        ├── references/        # Optionnel : documentation chargée à la demande
        └── assets/            # Optionnel : templates, icônes
```

**Format SKILL.md** : Frontmatter YAML (champs requis : `name`, `description`) + corps markdown contenant les instructions. Extensions LIA : `category`, `priority`, `always_loaded`, `plan_template` (plan déterministe).

**Progressive Disclosure (3 niveaux)** :

| Niveau | Chargement | Coût tokens | Contenu |
|--------|-----------|-------------|---------|
| L1 Catalogue | Démarrage session | ~50-100/skill | name + description + location |
| L2 Instructions | Skill activé | <5000 tokens | Corps SKILL.md + listing ressources |
| L3 Resources | À la demande | Variable | scripts/, references/, assets/ |

**Activation** : Modèle hybride avec 3 stratégies :

1. **Détection par QueryAnalyzer** (unifié) : Le `QueryAnalyzer` voit le catalogue skills (`{available_skills}`) dans son prompt et pose `skill_name` dans son output. Le `response_node` lit `detected_skill_name` depuis le state et active selon la nature : scripts → `ReactSubAgentRunner` isolé (LLM `mcp_react_agent`) ; resources seules → chargement Python + L2 passif ; ni l'un ni l'autre → L2 passif seul. Fonctionne de manière identique pour les routes planner et response
2. **Planner pre-activation** (complémentaire) : Le LLM planner peut aussi inclure `"skill_name"` dans sa sortie JSON via le catalogue L1. Le `response_node` traite ce skill_name de la même manière (scripts → runner, resources → Python, etc.)
3. **Bypass déterministe** (optimisation) : Skills avec `plan_template.deterministic: true` contournent le planner LLM via `SkillBypassStrategy`

**Rich Outputs — frames HTML et images (v1.16.8, [ADR-075](architecture/ADR-075-Rich-Skill-Outputs.md))** : Un script Python peut émettre, en plus du texte, une **frame HTML interactive** (iframe srcDoc ou URL externe) et/ou une **image** (QR code, graphique) via le contrat JSON `SkillScriptOutput` sur stdout. Les trois canaux (`text`, `frame`, `image`) sont indépendants et combinables. Le rendu réutilise la pipeline Data Registry (`RegistryItemType.SKILL_APP` → sentinel HTML → `SkillAppWidget` React). Sécurité : iframe sandbox strict (`allow-scripts allow-popups`, jamais `allow-same-origin`), CSP auto-injectée pour les skills utilisateur (`connect-src 'none'; frame-src 'none'`), limite `SKILLS_FRAME_MAX_HTML_BYTES = 200 KB`, bridge `postMessage` minimaliste sans `tools/call`. Conventions runtime : `_lang`/`_tz` auto-injectés, thème/langue synchronisés en live, auto-resize, CSPRNG. Sept skills pilotes : `interactive-map`, `weather-dashboard`, `calendar-month`, `qr-code`, `pomodoro-timer`, `unit-converter`, `dice-roller`.

**Chat UX polish (v1.16.9)** : LaTeX rendering (`remark-math` + `rehype-katex`) pour les formules mathématiques inline (`$...$`) et bloc (`$$...$$`). Syntax highlighting sur les blocs de code via `react-syntax-highlighter` (PrismAsyncLight lazy-loaded, 25 langages à la demande, thème `one-dark`/`one-light` piloté par `next-themes`). Bouton copy sur chaque message assistant et chaque bloc de code (toggle Copy → Check + toast i18n). Dates relatives dans ChatMessage (aujourd'hui/hier/weekday/full). Recherche d'historique via `GET /conversations/me/messages?search=` (PostgreSQL `ILIKE` case-insensitive, MVP accent-sensitive) + filtre client-side instantané. Primitive `Tooltip` (Radix) + migration sur chat zone complète. Accessibilité : `TypingIndicator` avec `role="status"` + `aria-live="polite"`, textarea chat avec `autoCapitalize/autoCorrect/spellCheck/enterKeyHint="send"`. Bug fixes : persistance du feedback proactif via `jsonb_set` sur `message_metadata` (cross-session / cross-device) ; weather tools propagent désormais correctement `language` à `gettext` ; 6 tools Hue refactorés en Option C thread-safe (`_fetch_language` + `_language_from_result` + `_LANGUAGE_RESULT_KEY` constant sur `ConnectorTool`) avec 126 nouvelles entrées `.po`/`.mo`.

**Observability overhaul (v1.16.10)** : 90+ métriques Prometheus réveillées dans 40 fichiers backend (router, planner, HITL, OAuth, connecteurs, voice, drafts, initiative, data-registry, conversations, sub-agents, browser, proactive). Deux nouveaux dashboards Grafana : **19 — Sub-agents & Skills** (20 panels) et **20 — ReAct & Browser** (22 panels). Total : 20 dashboards / 354+ panels. Nouvelle migration Alembic `obs_indexes_001` ajoutant `ix_conversations_updated_at` (DAU/WAU), `ix_conversations_created_at` (daily-conversations histogram), `ix_connectors_status` (connector_activation_rate) : queries du background updater ~500ms → <50ms. Handler FastAPI `RequestValidationError` comptabilisant les 422 par `field` + `error_type` (cap à 10/requête, truncate à 40 chars). SQLAlchemy event listeners `before_insert` / `after_insert` sur `Connector` pour mesurer la durée d'activation réelle (flush → completion). Gauges DB-backed : DAU, WAU, Redis pool (`redis_connection_pool_size_current`, `redis_connection_pool_available_current`), `checkpoints_table_size_bytes`, `connector_activation_rate`. Fixes : `planner_plans_created_total` label mismatch (argument `agents_count` retiré), `hitl_question_ttft_seconds.observe()` sans `.labels()` (ajout `.labels(type="tool_confirmation")`), cardinality bomb sur `connector_api_*{operation}` résolue par sanitizer segment-par-segment (UUID/id/hex_id/token → placeholders), dashboards 19/20 vides corrigés (structure flat required quand `collapsed: false`), `Connector.is_active` → `Connector.status == ConnectorStatus.ACTIVE`, label `ConnectorType.BRAVE_SEARCH` → `ctype.value`, imports `metrics_business` corrigés, double import dans `runner.py` fusionné, magic number `0.5` remplacé par `get_confidence_bucket() == "low"`, proactive runner helpers rebranchés.

**DeepSeek V4 + provider base URLs paramétrables (v1.19.1, [ADR-078](architecture/ADR-078-LLM-Catalogue-DB-Source-Of-Truth.md) section "Adding a new provider")** : La famille DeepSeek V4 (`deepseek-v4-flash`, `deepseek-v4-pro`) entre dans le catalogue DB-driven via 2 lignes de seed et une branche dédiée dans `_create_deepseek_llm` (~25 lignes) qui mappe `reasoning_effort` (échelle 6 niveaux LIA) vers `extra_body.thinking.type` + `reasoning_effort` (échelle 2 niveaux DeepSeek `high`/`max`). Le toggle d'admin `is_reasoning_model=true` du catalogue gate l'UI de Configuration LLM côté frontend. Deux fallbacks transparents : (a) les requêtes structured output sur V4-thinking-on sont automatiquement downgradées en JSON-mode (l'API rejette le `tool_choice` forcé dans cette combinaison) via le helper `_is_v4_thinking_enabled(llm)` au point de dispatch ; (b) sous-classe locale `ChatDeepSeekPatched` (`apps/api/src/infrastructure/llm/providers/_deepseek_patched.py`, ~50 lignes) qui round-trip `reasoning_content` entre tours pour respecter la contrainte API multi-tours — workaround pour un bug `langchain-deepseek==1.0.1` documenté upstream depuis 6 mois sans merge ([issue #37178](https://github.com/langchain-ai/langchain/issues/37178)). En parallèle, les base URLs de Perplexity et Qwen deviennent paramétrables via les variables d'environnement `PERPLEXITY_BASE_URL` et `QWEN_BASE_URL` (cohérent avec `OLLAMA_BASE_URL` existant) : helper `_get_base_url(provider)` env-first avec fallback sur l'endpoint vendor officiel. Permet régions alternatives (Qwen us → cn DashScope), gateways OpenAI-compatibles auto-hébergés, mocks de test — sans code change. Seed du catalogue : 119 → 121 modèles chat, garde de comptage mise à jour.

**LLM Catalogue DB-Source-of-Truth (v1.19.0, [ADR-078](architecture/ADR-078-LLM-Catalogue-DB-Source-Of-Truth.md))** : Le catalogue LLM (chat + image) bascule des constantes Python figées (`FALLBACK_PROFILES` ~750 lignes, `IMAGE_GENERATION_MODELS`, `REASONING_MODELS_PATTERN`) vers la base de données comme source de vérité. **Schéma** : trois tables — `llm_models` (catalogue avec `provider: LLMProviderEnum` + 8 capacités `max_input_tokens`, `max_output_tokens`, `supports_tools`, `supports_structured_output`, `supports_strict_mode`, `supports_streaming`, `supports_vision`, `is_reasoning_model`), `llm_model_pricing` refactorée (FK `model_id` sur `llm_models`, suppression de `model_name`, contrainte unique composite `(model_id, effective_from)`), `image_generation_pricing` étendue avec `provider` NOT NULL. **Migrations 3-step (ADR-040)** : `2026_05_05_0001` schéma → `..._0002` backfill 47 modèles depuis `MODELS_DATA` figé → `..._0003` flip NOT NULL + drop legacy + contraintes. Toutes réversibles. **Caches singletons** : `ModelCapabilitiesCache` (`infrastructure/llm/model_capabilities_cache.py`) et `ImageOptionsCache` (`domains/image_generation/options_cache.py`) chargés au boot dans le lifespan, `get(model_name)` / `get_models_grouped_by_provider()` en O(1). **Invalidation cross-worker** via Redis Pub/Sub (ADR-063) : tout write admin déclenche `publish_cache_invalidation(CACHE_NAME_MODEL_CAPABILITIES | CACHE_NAME_IMAGE_GENERATION_OPTIONS)`, chaque worker recharge en < 50 ms. **Détection reasoning-model consolidée** : 3 sites (`AdminLLMConfigSection.getModelConstraints` frontend, `responses_adapter._is_reasoning_model`, `adapter._prepare_provider_config`) consultent désormais le cache en priorité, regex en fallback uniquement pour les modèles inconnus. **Frontend admin** : `AdminLLMPricingSection` réécrit avec un modal 3-sections (Modèle / Capacités / Tarification) et 14 champs ; `AdminImagePricingSection` gagne un champ `provider` ; `ImageGenerationSettings` piloté par `useImageGenerationOptions` (dropdowns reconstruits depuis le catalogue live). **Cross-sibling invalidation** : nouveau `apps/web/src/lib/catalogue-invalidation-context.tsx` Provider + hooks `useCatalogueInvalidator` / `useCatalogueInvalidationListener`. Après un write admin, les sections sœurs (Configuration LLM, Préférences Génération d'images) refetch automatiquement, sans page reload. **Seeds remaniés** : `llm_pricing_seed.sql` insère 119 modèles dans `llm_models` puis les pricing rows via `INSERT … SELECT … JOIN llm_models ON model_name` ; `image_generation_pricing_seed.sql` ajoute `provider='openai'::llm_provider_enum` sur les 27 lignes existantes.

**Today Briefing polish + screenshots refresh (v1.18.1)** : Itération de finition au-dessus de la v1.18.0 — pas de changement architectural, polish de l'expérience produit. **Greeting LLM intégré dans le Hero** : `<HeroLiaCard>` accepte deux props optionnelles `greeting?: TextSection | null` + `isLoadingGreeting?: boolean`, le composant `<BriefingGreeting>` autonome au-dessus du Hero n'est plus monté par `<TodayBriefing>` (la `headlineText` du Hero est désormais le greeting LLM, avec fallback sur une tagline statique localisée pendant l'appel LLM). `<LLMUsageBadge>` reste affiché sous le greeting si `usage` est présent. **Bouton refresh des cards visible sur mobile** : `<BriefingCard>` affiche le bouton refresh par défaut sur mobile (pas de hover sur les écrans tactiles) et conserve le `opacity-0 group-hover:opacity-100` + rotation +12° uniquement sur `sm+`. **Statistiques utilisateur enrichies** : `UserStatisticsResponse` ajoute `total_since: datetime` (default factory pour ne pas casser `model_validate(stats)`, override par le service depuis `user.created_at`). Le frontend formate via `Intl.DateTimeFormat` avec la locale active et affiche « depuis le JJ/MM/AAAA » sous chaque cumul total dans `<UsageStatistics>`. **Icônes d'en-tête** : `Sunrise` devant « Mon dashboard » (cohérent avec la feature card `todayBriefing` de la FAQ), `BarChart3` devant « Statistiques d'utilisation ». Les deux titres partagent désormais la même typographie (`text-base sm:text-lg font-semibold tracking-tight`). **12 captures d'écran rafraîchies** (8 remplacées + 4 nouvelles : `chat-debug-panel`, `chat-interactive-skills`, `settings-features-memory`, `settings-features-psyche`) avec **cache-busting automatique** sur la landing : `<ScreenshotsSection>` ajoute `?v={APP_VERSION}` à chaque `<Image src>`, ce qui force le navigateur, le Next.js Image optimizer (`.next/cache/images`) et tout CDN amont (Cloudflare) à re-fetch les nouvelles images à chaque release sans intervention manuelle. **Descriptions landing condensées** : « Skills with maps & mini-apps » et « Health data » réécrites à ~150 chars (vs ~430) en 6 langues pour matcher la typographie des descriptions adjacentes.

**Today Briefing — read-only daily ritual home (v1.18.0, [BRIEFING_DOMAIN.md](technical/BRIEFING_DOMAIN.md), [ADR-077](architecture/ADR-077-Today-Briefing-Domain.md))** : Nouveau bounded context `apps/api/src/domains/briefing/` qui transforme la home du dashboard en briefing quotidien. **Choix architectural fort** : aucun graphe LangGraph, aucun modèle DB, aucune migration, aucun job scheduler — orchestration directe via `asyncio.gather` de 6 fetchers indépendants (météo / agenda / mails / anniversaires / rappels / santé), chacun acquérant sa propre `AsyncSession` via `get_db_context()` (l'`AsyncSession` SQLAlchemy ne supporte pas l'usage concurrent depuis une session partagée). **Cache Redis par section** avec TTL adapté (météo 1 h, agenda 10 min, mails 5 min, anniversaires 24 h, rappels live, santé 15 min), encodé `CardSection.model_dump_json` ; `ConnectorNotConfiguredError` → `NOT_CONFIGURED` (carte cachée), `ConnectorAccessError` → `ERROR` (CTA mappé via `error_code` stable). **Endpoints split** : `GET /briefing/cards` (rapide, sans LLM) + `GET /briefing/synthesis` (LLM-bound, lit les cartes depuis Redis) + `POST /briefing/refresh` (force-refresh). Le frontend appelle les deux endpoints en parallèle via `useApiQuery` pour un rendu progressif non-bloquant. **Deux appels LLM** (greeting + synthesis) sur un seul slot `briefing` dans `LLM_TYPES_REGISTRY` (`gpt-4.1-nano` par défaut, T=0.7, 500 tokens), prompts versionnés `v1` distincts. La synthesis est **skippée** quand `< BRIEFING_SYNTHESIS_MIN_CARDS_WITH_DATA` cartes ont des données (évite un coût LLM pour un dashboard vide), et un fallback localisé (6 langues) garantit que la home rend toujours même si le LLM est down. **Tracking tokens + coût** via `track_proactive_tokens(task_type="briefing", ...)` qui alimente `token_usage_logs`, `message_token_summary` et `user_statistics` ; les `cached_input_tokens` sont soustraits de `input_tokens` avant tracking pour éviter le double comptage de coût (alignement avec `TokenAccumulator`). Chaque appel LLM retourne un `(text, LLMUsage | None)` — `LLMUsage` (`tokens_in`, `tokens_out`, `tokens_cache`, `cost_eur` calculé via `get_cached_cost_usd_eur`, `model_name`) est attaché à `TextSection.usage` pour que le frontend affiche un badge inline à côté du timestamp. **Frontend** : composant générique `<BriefingCard>` (4 status states + prop `centerContent`), `<BriefingSkeleton>` mirroir layout final, `<BriefingSynthesis>`/`<BriefingGreeting>` avec `<LLMUsageBadge>`. Carte santé refondue en CSS Grid unique avec `display: contents` sur les `<li>` pour aligner verticalement les séparateurs aujourd'hui/moyenne entre métriques. Carte météo avec strip 5 jours dont les abréviations sont localisées côté client via `Intl.DateTimeFormat` (suppression du champ `weekday_short` C-locale du backend). 4 nouvelles métriques Prometheus dans `metrics_briefing.py` (`briefing_build_duration_seconds`, `briefing_section_status_total`, `briefing_refresh_requests_total`, `briefing_llm_invocations_total`). Tests unitaires sur formatters + service orchestration avec mocks fetchers + LLM, dont un test happy-path validant la propagation de `LLMUsage` dans `TextSection.usage`.

**Health Metrics — lectures partagées** ([ADR-076](architecture/ADR-076-Health-Metrics-Ingestion.md), [ADR-148](architecture/ADR-148-Health-Daily-Rollup.md)) : les mesures reçues restent intactes ; `fusion.counted_samples` décide une seule fois comment compter les intervalles qui se chevauchent, selon la règle du type de mesure. Les pas prennent le débit maximal de chaque tranche commune, tandis que chaque mesure de fréquence cardiaque reste une observation. Les graphiques passent par `chart_read.read_chart_statistics`, et les lignes journalières sont groupées à minuit dans le fuseau de la personne. Conversation, briefing, Heartbeat et discussions proactives lisent ces mêmes mesures ; l'autorisation d'usage par l'assistant reste le choix du compte. Le registre `HEALTH_KINDS` porte les stratégies et les bornes, les résultats des outils voyagent dans `structured_data`, et une absence de données reste distincte d'une mesure nulle. Voir [HEALTH_METRICS.md](technical/HEALTH_METRICS.md) pour les contrats de lecture, les changements d'heure et les preuves PostgreSQL.

**Health Metrics — iPhone Shortcuts ingestion (v1.17.0, [ADR-076](architecture/ADR-076-Health-Metrics-Ingestion.md))** : Nouveau domaine DDD `health_metrics` exposant deux endpoints par-kind `POST /api/v1/ingest/health/steps` et `POST /api/v1/ingest/health/heart_rate`, authentifiés par le même token Bearer (préfixe `hm_`, hash SHA-256 stocké, valeur brute révélée une seule fois). Le contrat client est un **tableau de samples auto-horodatés** `[{date_start, date_end, steps|heart_rate, o}, …]` (ISO 8601 avec offset, normalisé UTC + tronqué à la seconde côté serveur pour une clé d'idempotence stable). Parser flexible acceptant quatre formes d'enveloppe (tableau JSON, NDJSON, `{"data":[…]}`, wrapping « Dictionnaire » iOS `{"<ndjson>":{}}`) pour absorber les variantes d'auteurs Raccourcis. Stockage **polymorphe** en table unique `health_samples(user_id, kind, date_start, date_end, value, source)` avec `UniqueConstraint(user_id, kind, date_start, date_end)` comme ancre d'idempotence et `CheckConstraint` sur `kind` ∈ {`heart_rate`, `steps`}. UPSERT PostgreSQL `ON CONFLICT DO UPDATE ... RETURNING (xmax = 0)` discriminant inserts vs updates en un aller-retour. Dedupe intra-batch avec **arbitrage per-kind** (MAX pour `steps` — Watch+iPhone comptent des sous-ensembles complémentaires ; AVG arrondi pour `heart_rate` — fusion de deux capteurs visant le même signal) pour absorber les samples overlap Apple Watch + iPhone sans `CardinalityViolationError`. Validation mixte par-sample (hors plage [20, 250] bpm ou [0, 15 000] pas → sample rejeté individuellement avec index + reason bornée `out_of_range|malformed|missing_field|invalid_date`, voisins valides préservés). Rate-limit Redis 60 req/h/token (sliding window), plafond `health_metrics_max_samples_per_request` (1000 par défaut) avec `HTTP 413`. Migration `health_metrics_003` (drop `health_metrics` → create `health_samples` polymorphe, feature flag off en prod au moment de la coupure). Aggregator polymorphe Python (`AVG/MIN/MAX` HR + `SUM` steps par bucket heure/jour/semaine/mois/année, gaps préservés `has_data=False`). UI Settings 4 sous-sections (API + tokens avec deux URLs, charts recharts, statistiques avec fenêtre temporelle affichée, gestion par kind). Métriques Prometheus bornées (`health_samples_upserted_total{kind, operation}`, `health_samples_batch_duplicates_total{kind}`, `health_metrics_validation_rejected_total{field, reason}`, …) + dashboard Grafana 21. Feature flag `HEALTH_METRICS_ENABLED`.

**Per-user toggle** : Table `user_skill_states` (user_id, skill_id, is_active) pour chaque utilisateur. Table `skills` pour le registre (name, is_system, admin_enabled, description, descriptions). Configurable dans Settings > Features.

**Fichiers clés** :

| Fichier | Rôle |
|---------|------|
| `domains/skills/loader.py` | Parse SKILL.md, scan des répertoires |
| `domains/skills/cache.py` | `SkillsCache` singleton en mémoire (cross-worker invalidation via ADR-063) |
| `domains/skills/injection.py` | Constructeur du catalogue L1 (XML) |
| `domains/skills/activation.py` | Wrapping structuré L2 |
| `domains/skills/executor.py` | Exécution scripts en conteneur jetable (SEC-001 : sans socket Docker, sans réseau, rootfs read-only, uid 65534) ; mode `subprocess` historique conservé pour les environnements sans démon Docker |
| `domains/skills/tools.py` | Outils LangChain (`activate_skill`, `run_skill_script`, `read_skill_resource`) — auto-injection `_lang`/`_tz` |
| `domains/skills/script_output.py` | `SkillScriptOutput` (contrat JSON rich outputs), `parse_skill_stdout()` |
| `domains/skills/output_builder.py` | `build_skill_app_output()` — `RegistryItem(type=SKILL_APP)`, CSP injection, snippet auto-resize |
| `domains/skills/catalogue_manifests.py` | Manifestes pour le catalogue sémantique |
| `domains/skills/router.py` | Endpoints API (list, import, delete, toggle, reload) |
| `core/config/skills.py` | `SkillsSettings` |

> Voir [SKILLS_INTEGRATION.md](technical/SKILLS_INTEGRATION.md) pour le guide complet d'intégration.

### Voice Mode

**Architecture WebSocket + WASM** : Saisie vocale avec détection wake word et transcription temps-réel.

```
┌─────────────────────────────────────────────────────────────────────┐
│                     VOICE MODE ARCHITECTURE                          │
├─────────────────────────────────────────────────────────────────────┤
│                                                                      │
│  Browser (WebRTC)                                                   │
│       │                                                              │
│       ▼                                                              │
│  ┌──────────────────────────────────────────────────────────────┐   │
│  │ getUserMedia → AudioWorklet (PCM 16 kHz, sans isolation)     │   │
│  └──────────────────────────────────────────────────────────────┘   │
│       │                    │                    │                    │
│       ▼                    ▼                    ▼                    │
│  ┌──────────┐      ┌──────────────┐      ┌──────────────┐          │
│  │ Wake ONNX│      │   VAD WASM   │      │   STT API    │          │
│  │ worker   │      │   Silero     │      │  Whisper     │          │
│  │ Dis LIA β│      │   0.5 seuil  │      │  Small       │          │
│  └──────────┘      └──────────────┘      └──────────────┘          │
│       │                    │                    │                    │
│       ▼                    ▼                    ▼                    │
│  Wake Word         Voice Activity        Transcription              │
│  Detected          End of Speech         Complete                   │
│       └────────────────────┴──────────────────┘                     │
│                            │                                         │
│                            ▼                                         │
│                    TTS Response (catalogue-driven, ADR-081)         │
│                    ├─ Edge TTS (gratuit, défaut)                    │
│                    ├─ OpenAI TTS (tts-1 / tts-1-hd)                 │
│                    ├─ ElevenLabs (multilingual_v2 / turbo / flash)  │
│                    ├─ Gemini (jetons rapportés)                     │
│                    └─ Fish Audio (S2 / S3 / s1 / drama-3, ADR-345)  │
│                                                                      │
└─────────────────────────────────────────────────────────────────────┘
```

**Composants Backend** :

```
apps/api/src/domains/voice/
├── router.py                  # WebSocket /ws/audio (STT) + REST endpoints
├── admin_router.py            # GET /admin/voice/voices?provider=X (voice picker)
├── library_router.py          # /admin/voice/fishaudio/library (clone, design, rename, delete — ADR-345)
├── factory.py                 # TTS factory — reads llm_config_overrides.voice_tts
├── service.py                 # VoiceCommentService (sentence streaming, ADR-082)
├── sentence_streamer.py       # ProgressiveSentenceStreamer (ADR-082)
├── client.py                  # EdgeTTSClient (free)
├── openai_tts_client.py       # OpenAITTSClient (paid)
├── elevenlabs_tts_client.py   # ElevenLabsTTSClient (paid, persistent httpx)
├── gemini_tts_client.py       # GeminiTTSClient (reported token usage)
├── fishaudio/                 # Fish Audio: client, WebSocket, dialogue, voices, library (ADR-345)
├── spoken.py                  # speak() / speak_dialogue(): one door, billed as the engine that spoke
├── provider_capacity.py       # One allowance per vendor account (Redis leases)
├── expressive_cues.py         # Cue vocabulary + one dialect per engine
├── cue_prompt.py              # The cue block a spoken comment is written with
├── egress.py                  # The outbound proxy every socket honours
├── families.py                # Provider billing units and delivery controls
├── billing.py                 # Billed synthesis seam
├── voices_catalog.py          # Curated lists + ElevenLabs live API
├── protocol.py                # TTSClient runtime protocol
├── schemas.py                 # VoiceAudioChunk + AUDIO_MIME_TYPES
└── stt/
    ├── factory.py             # STT factory — local Sherpa vs the slot's remote engine
    ├── sherpa_stt.py          # Sherpa-onnx Whisper (local, free)
    ├── elevenlabs_stt.py      # ElevenLabsSttService (remote)
    ├── openai_stt.py          # OpenAISttService (remote)
    └── fishaudio_stt.py       # FishAudioSttService (remote, ADR-345)
```

**Configuration** :

TTS provider/model/voice/tuning is admin-driven through Configuration LLM
(LLM type `voice_tts`) — settings live on `llm_config_overrides.voice_tts`
(`provider_config` JSONB). Provider families are declared in
`domains/voice/families.py`: Edge is free, OpenAI and ElevenLabs bill characters,
Fish Audio bills UTF-8 bytes, and Gemini bills reported tokens; every heard
synthesis goes through `voice/spoken.speak`, billed once by the engine that spoke
(ADR-345), so a token-billed engine serves the chat as well as the radio.
The factory rejects an unservable configuration for strict callers and otherwise
falls back to Edge. The runtime catalogue owns available models and prices.
STT mode is per-user
(`users.voice_stt_mode`: `local` for Sherpa-onnx, `remote` for the engine of the
`voice_transcription` slot — ElevenLabs Scribe, OpenAI or Fish Audio — decided
once by `core/remote_stt.py`, ADR-345).

```bash
# .env — TTS no longer here (moved to admin LLM catalogue)
# Only the voice-comment behaviour, Sherpa STT path, and WebSocket transport vars
# remain (the voice comment's model is the `voice_comment` slot, admin UI)
VOICE_CHAT_MODE_MAX_SENTENCES=3   # 1..50 cap on sentence streaming

# Wake Word : pas de variable d'environnement (VOICE_WAKE_WORD_ENABLED et
# VOICE_VAD_THRESHOLD n'existent pas). Le modele ONNX (francais, beta) est
# pilote cote client (ADR-329).
# Variables voix reellement exposees : grep '^VOICE_' .env.example
```

> Voir [VOICE.md](./technical/VOICE.md) (TTS) et [VOICE_MODE.md](./technical/VOICE_MODE.md) (STT/wake word). ADRs : [ADR-080](./architecture/ADR-080-Voice-STT-Remote-Pricing-Unit.md), [ADR-081](./architecture/ADR-081-Voice-TTS-Catalogue-Driven.md), [ADR-082](./architecture/ADR-082-Progressive-Sentence-Streaming.md).

### Personal speaking avatar

The authenticated dashboard owns one optional Simli engine and floating window.
`AvatarSettings` supplies a deployment ceiling, disabled by default, and finite
session/admission bounds; the person separately connects their own key and opts
in. The `avatars` domain owns preferences, temporary session credentials and
protected leases. It introduces no agent, tool, LangGraph state, prompt or TTS
request, and requires no new Compose service or runtime dependency.

The browser's shared voice-output port consumes existing comments or Live audio
and chooses one audible destination per production. A muted video element presents
the avatar while a gesture-resumed Web Audio context plays remote sound. Live
standby closes the avatar, wake requests a fresh connection, and failure after a
potentially heard prefix never replays it locally. Radio remains outside this
integration. [SPEAKING_AVATAR.md](technical/SPEAKING_AVATAR.md) documents the
resource and personal-credit boundaries. [ADR-334](architecture/ADR-334-Personal-Speaking-Avatar-And-One-Audible-Output.md)
is Proposed pending real provider and physical Android/iOS media trials.

### Interest Learning System

**Architecture Bayesian Learning** : Extraction automatique des centres d'intérêt via analyse LLM des conversations.

```python
# Modèle Bayesian Beta(2,1) - Confiance initiale 67%
class InterestScore:
    alpha: float = 2  # Succès initiaux
    beta: float = 1   # Échecs initiaux

    @property
    def confidence(self) -> float:
        return self.alpha / (self.alpha + self.beta)

    def update_positive(self):
        self.alpha += 1  # Renforcement

    def decay(self, factor: float = 0.95):
        # Decay pour intérêts non utilisés
        self.alpha = max(1, self.alpha * factor)
```

**Pipeline d'Extraction** :

```
User Message → LLM Analysis → Interest Candidates → Confidence Filter → DB Storage
                   │                                        │
                   ▼                                        ▼
             Extract topics                         min_confidence=0.6
             sentiment analysis                     decay_factor=0.95
```

**Composants** :

```
apps/api/src/domains/interests/
├── models.py         # Interest, UserInterest SQLAlchemy
├── repository.py     # CRUD operations
├── selection.py      # Subject-rarity notification selection (ADR-131)
├── sources.py        # Source hyperlink block for notifications (ADR-131)
├── service.py        # Extraction logic + LLM
├── router.py         # REST API endpoints
└── schemas.py        # Pydantic DTOs
```

**API Endpoints** :

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/interests` | GET | Liste des intérêts utilisateur |
| `/interests/{id}` | DELETE | Suppression intérêt |
| `/interests/sync` | POST | Synchronisation manuelle |

> Voir [INTERESTS.md](./technical/INTERESTS.md) pour la documentation complète.

### Scheduled Actions (Actions Planifiees)

**Systeme d'actions recurrentes** : L'utilisateur configure des taches executees automatiquement par l'assistant selon un calendrier (jours + heure). Le resultat est archive dans la conversation et notifie via Firebase, ntfy, SSE et les canaux externes actifs.

**Composants** :

```
apps/api/src/domains/scheduled_actions/
├── models.py           # ScheduledAction SQLAlchemy + ScheduledActionStatus enum
├── repository.py       # CRUD + get_and_lock_due_actions (FOR UPDATE SKIP LOCKED)
├── service.py          # CRUD, toggle, timezone recalculation
├── router.py           # 7 REST API endpoints (/week declare avant /{id})
├── schemas.py          # Pydantic Create/Update/Response/ListResponse
├── run_repository.py   # Historique des executions scheduled_action_runs (ADR-265)
├── runs.py             # record_run : une ligne par sortie de l'executeur, dans un savepoint
└── week.py             # Pliage pur de la semaine en cours (une cellule = le dernier run au slot EGAL)

apps/api/src/infrastructure/scheduler/
└── scheduled_action_executor.py  # Job scheduler (60s) + execute_single_action
```

**API Endpoints** :

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/scheduled-actions` | GET | Liste actions de l'utilisateur |
| `/scheduled-actions` | POST | Creer (verifie limite par user) |
| `/scheduled-actions/{id}` | PATCH | Modifier |
| `/scheduled-actions/{id}` | DELETE | Supprimer |
| `/scheduled-actions/{id}/toggle` | PATCH | Toggle is_enabled |
| `/scheduled-actions/{id}/execute` | POST | Tester maintenant (fire-and-forget) |
| `/scheduled-actions/week` | GET | La semaine en cours de chaque routine, instants + issue par creneau (ADR-265) |

> Voir [SCHEDULED_ACTIONS.md](./technical/SCHEDULED_ACTIONS.md) pour la documentation complète.

### OAuth Health Check

Le job de refresh proactif renouvelle les tokens proches de l'expiration, une
fois par grant partagé Google/Microsoft ou par connecteur historique. Un échec
temporaire ne force pas le statut `ERROR`. Le job distinct
`check_oauth_health_all_users` surveille **seulement** les connecteurs déjà en
`ERROR`, envoie un seul rappel par autorisation à redonner (les services d'un même
compte sont nommés ensemble, sous un seul cooldown Redis), publie un événement SSE
et envoie une notification FCM si la personne n'est pas connectée. Depuis les
réglages, plusieurs services en erreur du même fournisseur et du même compte
peuvent être réautorisés en un parcours (ADR-302). Les métriques de durée et
d'échec du job sont `background_job_duration_seconds` et
`background_job_errors_total` avec `job_name="oauth_health_check"` ; il
n'existe pas de métrique `oauth_health_check_total`.

> Voir [OAUTH_HEALTH_CHECK.md](./technical/OAUTH_HEALTH_CHECK.md) et
> [OAUTH.md](./technical/OAUTH.md) pour les détails.

### Hybrid Memory Search

> **Statut : historique.** Cette recherche hybride des mémoires a été supprimée en v1.25.30
> ([ADR-168](architecture/ADR-168-Removal-Of-Dead-Hybrid-Memory-Search.md)) ; l'index BM25
> en mémoire qui servait encore les espaces de connaissances a été supprimé le 2026-12-21 :
> leur route lexicale compte les mots des passages en base
> ([ADR-242](architecture/ADR-242-RAG-Hybrid-Fusion-Semantic-Gate.md), amendement du 2026-12-21).
> La section est gardée comme trace de conception.

**Architecture BM25 + Sémantique** : Recherche combinée pour améliorer le recall des mémoires long-terme.

```
Query → ┬─── BM25 Index (lexical) ────────────────┐
        │    Elasticsearch-like term matching      │
        │                                          │
        └─── OpenAI Embeddings (semantic) ─────────┤
             1536D vector similarity               │
                                                   ▼
                                          Reciprocal Rank Fusion
                                          α=0.6 (semantic bias)
                                                   │
                                                   ▼
                                          Merged Results
                                          (deduplicated, ranked)
```

**Composants** :

```python
# src/infrastructure/store/bm25_index.py — supprimé le 2026-12-21, n'existe plus
class BM25Index:
    """
    In-memory BM25 index with LRU cache per user.

    Features:
    - Incremental updates (add/remove documents)
    - Token stemming (French snowball)
    - Cache TTL: 30min (configurable)
    """

    def search(self, query: str, k: int = 10) -> list[ScoredDocument]:
        tokens = self._tokenize(query)
        scores = self._compute_bm25_scores(tokens)
        return self._top_k(scores, k)

# src/infrastructure/store/ (bm25_index.py + semantic_store.py)
class HybridMemorySearch:
    """
    Combine BM25 + semantic search with RRF fusion.
    """

    async def search(
        self,
        query: str,
        user_id: UUID,
        k: int = 10,
        alpha: float = 0.6  # Semantic weight
    ) -> list[Memory]:
        # Parallel execution
        bm25_results, semantic_results = await asyncio.gather(
            self.bm25_index.search(query, k * 2),
            self.semantic_store.similarity_search(query, k * 2)
        )

        # Reciprocal Rank Fusion
        return self._rrf_merge(bm25_results, semantic_results, alpha, k)
```

**Performance** :

| Métrique | BM25 Only | Semantic Only | Hybrid (α=0.6) |
|----------|-----------|---------------|----------------|
| Recall@10 | 0.72 | 0.81 | **0.89** |
| Latency | 5ms | 45ms | 50ms |
| Memory | 10MB/user | 50MB/user | 60MB/user |

> ⚠️ **Historique** : ce chemin hybride pour la mémoire a été supprimé (ADR-168) — il n'avait plus d'appelant depuis la migration v1.14.0 vers PostgreSQL/pgvector. Les mémoires utilisent une recherche sémantique multi-vecteurs ; le BM25 vivant est celui des RAG Spaces.
>
> Voir [HYBRID_SEARCH.md](./technical/HYBRID_SEARCH.md) pour la documentation complète.

---

## 🆕 Fonctionnalités v6.1

### Google API Tracking

**Système de suivi des coûts Google Maps Platform** avec tracking implicite via ContextVar.

```python
# Pattern ContextVar pour tracking implicite
from contextvars import ContextVar
from src.core.context import current_tracker

# TrackingContext propage automatiquement le tracker
async with TrackingContext(user_id, run_id) as tracker:
    # Tout appel Google API est automatiquement tracké
    places = await google_places_client.search_text(query)
    # track_google_api_call() appelé implicitement via ContextVar
```

**Tables** :

| Table | Description |
|-------|-------------|
| `google_api_pricing` | Tarification par endpoint (USD/1000 req) |
| `google_api_usage_logs` | Audit trail immutable des appels API |

**Colonnes ajoutées à `user_statistics`** :

- `total_google_api_requests` / `cycle_google_api_requests`
- `total_google_api_cost_eur` / `cycle_google_api_cost_eur`

> Voir [GOOGLE_API_TRACKING.md](./technical/GOOGLE_API_TRACKING.md) pour la documentation complète.

### Consumption Exports

**Exports CSV pour facturation** (Admin only) :

| Endpoint | Description |
|----------|-------------|
| `/admin/google-api/export/token-usage` | Export détaillé LLM tokens |
| `/admin/google-api/export/google-api-usage` | Export détaillé Google API |
| `/admin/google-api/export/consumption-summary` | Agrégation par user |

**Composants Frontend** :

- `AdminConsumptionExportSection` : Interface exports avec presets de dates
- `AdminGoogleApiPricingSection` : CRUD pricing avec rechargement cache

> Voir [LLM_PRICING_MANAGEMENT.md](./technical/LLM_PRICING_MANAGEMENT.md) pour la documentation complète.

---

## 🆕 Fonctionnalités v6.2 (evolution)

> Features issues de l'analyse et intégration du projet evolution. Voir [NANOBOT_INTEGRATION_ROADMAP.md](./technical/NANOBOT_INTEGRATION_ROADMAP.md) pour la roadmap complète.

### Web Fetch Tool (evolution F1)

**Extraction de contenu web** : outil `web_fetch` permettant aux agents de récupérer et analyser le contenu de pages web.

- Extraction Markdown via `readability` + `markdownify`
- SSRF prevention (DNS resolution + IP blocklist RFC 1918/6598)
- Rate limiting per-user Redis
- Limite de taille configurable (`WEB_FETCH_MAX_CONTENT_LENGTH`)

> Voir [WEB_FETCH.md](./technical/WEB_FETCH.md) pour la documentation complète.

### MCP Per-User (evolution F2)

**Model Context Protocol** : chaque utilisateur connecte ses propres serveurs MCP exposant des outils tiers via le protocole `streamable_http`.

- Authentification flexible : None, API Key, Bearer, OAuth 2.1 (DCR + PKCE S256)
- Credentials Fernet-encrypted, jamais exposées en API
- Tool discovery avec cache embeddings OpenAI pour le routing sémantique
- `UserMCPToolAdapter` : wrapper BaseTool avec structured JSON parsing en N RegistryItems
- `json_schema.py` (ADR-255) : autorité unique sur ce qu'une déclaration d'outil dit — lue par l'adaptateur ET par le catalogue du planificateur, avec un test de parité. Réduit tout mot-clé JSON Schema 2020-12 que la spec MCP admet (`$ref`/`$defs`, `anyOf`/`oneOf`/`allOf`, `const`, types union), publie les contraintes déclarées dans le vocabulaire `ParameterConstraint` existant, et ne lève jamais : une déclaration inutilisable dégrade la propriété, jamais l'outil
- Annotations de comportement (`readOnlyHint`, `destructiveHint`) lues dans un seul sens — elles peuvent resserrer une décision HITL, jamais la relâcher (la spec impose de les traiter comme non fiables)
- `UserMCPClientPool` : connections éphémères (fresh HTTP par tool call)
- SSRF prevention, rate limiting per-server, HITL configurable per-server

### Admin MCP Per-Server Routing (evolution F2.5)

**Admin MCP per-server** : les serveurs MCP configurés par l'admin (`.env`) obtiennent chacun un agent dédié avec domain routing ciblé.

- **Per-server agents** : chaque serveur admin MCP crée un agent `mcp_{slug}_agent` (ex: `mcp_google_flights_agent`) au lieu d'un agent `mcp_agent` générique
- **Domain routing unifié** : `collect_all_mcp_domains()` fusionne admin + user MCP en un seul path pour le query analyzer — DRY
- **Auto-description** : `auto_generate_server_description()` génère une description de domaine depuis les descriptions d'outils si non fournie en config. Auto-génération persistée au `test_connection()` + endpoint `POST /mcp/servers/{id}/generate-description` pour forcer la régénération
- **Per-user toggle** : colonne JSONB `admin_mcp_disabled_servers` sur User, API `PATCH /mcp/admin-servers/{key}/toggle`, ContextVar `admin_mcp_disabled_ctx`
- **Docker-internal SSRF bypass** : champ `internal: true` sur `MCPServerConfig` pour les services Docker internes (skip validation HTTPS + IPs privées)
- **Suffix hallucination recovery** : `strip_hallucinated_mcp_suffix()` partagé entre admin et user MCP — le planner ajoute parfois `_tool` aux noms MCP

> Voir [MCP_INTEGRATION.md](./technical/MCP_INTEGRATION.md) pour la documentation complète.

### Multi-Channel Telegram (evolution F3)

**Canaux de messagerie externes** : les utilisateurs interagissent avec LIA via Telegram en plus de l'interface web.

**Architecture** :

| Couche | Composant | Rôle |
|--------|-----------|------|
| Domain | `domains/channels/` | Service, Repository, Schemas, OTP linking |
| Infrastructure | `infrastructure/channels/telegram/` | Transport, webhook, rendu partagé, voix et fichiers |
| Observabilité | `metrics_channels.py` | Délais, résultats et refus du canal |

**Fonctionnalités** :

- **Chat bidirectionnel** : texte, messages cités, position, photos, documents et albums ; réponse vocale aux notes vocales selon la préférence du canal
- **OTP Linking** : code 6 digits, single-use, TTL 5min, anti-brute-force Redis
- **HITL Inline Keyboards** : 3 types de boutons × 6 langues localisées
- **Notifications proactives** : rappels et alertes d'intérêts via `NotificationDispatcher` Step 4
- **Tour partagé avec le chat** : mêmes outils et confirmations, choix Pipeline/ReAct/Automatique, `/stop` pour annuler, mots conservés en attente pendant un tour occupé puis réponse dans Telegram
- **Passerelle injectée** : les besoins du canal passent par les ports de `AssistantGateway` ; fichiers et voix réutilisent les portes du chat ([ADR-389](architecture/ADR-389-Telegram-Reads-And-Answers-Like-The-Chat.md))

**Table** : `user_channel_bindings` avec 2 contraintes UNIQUE + 1 partial index (webhook hot path).

> Voir [CHANNELS_INTEGRATION.md](./technical/CHANNELS_INTEGRATION.md) pour la documentation complète.

### File Attachments & Vision Analysis (evolution F4)

**Pièces jointes (images, PDF)** : les utilisateurs joignent des fichiers dans le chat pour analyse par un LLM vision.

**Architecture "Reference + Late Resolution"** :

| Couche | Composant | Rôle |
|--------|-----------|------|
| Domain | `domains/attachments/` | Service, Repository, Schemas, Router (upload/download/delete) |
| LLM | `domains/attachments/llm_content.py` | Construction HumanMessage multimodal (base64 images, texte PDF) |
| Pipeline | `response_node.py` | Switch `get_llm("vision_analysis")` + substitution éphémère |
| Observabilité | `metrics_attachments.py` | 7 métriques Prometheus (upload RED + vision LLM + cleanup) |

**Fonctionnalités** :

- **Upload 2 étapes** : `POST /attachments/upload` → `attachment_id`, référencé dans `ChatRequest.attachment_ids[]`
- **Compression client-side** : Canvas API 1600px max, JPEG 0.82 (photos 8MB → ~300KB)
- **Vision LLM configurable** : type `vision_analysis` (35ème type LLM), modifiable via Admin UI
- **Sécurité stricte** : isolation par `user_id`, MIME par magic bytes, anti-traversal UUID
- **Cleanup dual** : reset conversation + scheduler TTL 24h (filet de sécurité orphelins)
- **Un document d'un espace, joint comme copie** ([ADR-295](./architecture/ADR-295-Knowledge-Documents-As-Message-Attachments.md)) : `POST /attachments/from-knowledge-document` (`knowledge_copy.py`, la seule arête `attachments → rag_spaces`) copie le fichier stocké sous un UUID neuf, extrait le texte par le pipeline des espaces (quinze formats) et crée une ligne `origin = upload` — l'espace n'est jamais touché, la réinitialisation retire la copie ; seul un document `ready` est proposé, les deux gardes de capacité portent la route, et une coupe du texte est ÉNONCÉE au modèle. le sélecteur s'ouvre sur les espaces, puis `GET /rag-spaces/documents` liste les documents de l'espace choisi (`space_id`) ou, pour un nom tapé d'emblée, de chaque espace, actif ou non, page et total exact
- **Une pièce jointe de mail se lit** ([ADR-296](./architecture/ADR-296-Mail-Attachments-Read-By-Text-Or-Vision.md)) : `EmailClientProtocol.download_attachment(max_bytes=)` sur les trois clients, une sélection partagée (identifiant, sinon nom ; un identifiant Gmail expire entre deux lectures), `agents/emails/attachment_content.py` (texte par `extract_text`, image ou scan par le slot `vision_analysis` en pages PNG bornées, coupe de pages énoncée), `get_email_attachment_tool` (borne appliquée AVANT téléchargement sur la taille listée, texte en parties, contenu externe, refus nommés, métrique `email_attachment_reads_total`)
- **HEIC décodé côté serveur** : `pillow-heif` enregistré paresseusement (`infrastructure/media/heif.py`) aux trois sites qui ouvrent l'image d'un tiers

**Table** : `attachments` avec index `(user_id, created_at)` et `(expires_at)`.

> Voir [ATTACHMENTS_INTEGRATION.md](./technical/ATTACHMENTS_INTEGRATION.md) pour la documentation complète.

### Bookmarks de messages (ADR-282)

**Réponses conservées** : une bulle de l'assistant se conserve d'un clic ; le bookmark est une **copie** (réponse, demande qui l'a produite, date), jamais un pointeur — il survit à la réinitialisation de la conversation.

| Couche | Composant | Rôle |
|--------|-----------|------|
| Domain | `domains/bookmarks/` | Modèle, requêtes (page + total exact d'un même `WHERE`), dépôt déclaré `VISIBLE_ONLY`, service, routeur, erreurs |
| Capacité | `PlatformCapability.BOOKMARKS` | Garde sur le `POST` seul — lister, état, supprimer, exporter restent ouverts |
| Frontend | `lib/bookmark-state-context.tsx`, `chat/BookmarkButton.tsx`, `settings/generated-assets/Bookmark*.tsx` | Un état par chat, bascule optimiste, onglet « Bookmarks » |

**Table** : `message_bookmarks` — `message_id` / `conversation_id` en `SET NULL`, index unique **partiel** `(user_id, message_id)`, ordre `(user_id, answered_at DESC, id DESC)`. Classée `USER_PURGED` + export `FULL`.

**Espace de connaissances** ([ADR-291](./architecture/ADR-291-Kept-Answers-Knowledge-Space.md)) : chaque réponse conservée est projetée en document Markdown d'un espace par compte trouvé par son rôle (`rag_spaces.kind = 'bookmarks'`), créé au premier bookmark, actif par défaut, hors des plafonds d'espaces et de documents. Le bookmark reste l'enregistrement (`rag_document_id` en `SET NULL`, `index_state` = pourquoi il n'y a PAS de projection, `indexed_at`) ; l'état exposé est dérivé du document tant qu'il existe. Projection réclamée par un `UPDATE` conditionnel, capacités et plafond de dépense lus à l'acte (`disabled` / `deferred` / `error`), rattrapage composé dans `infrastructure/scheduler/rag_maintenance.py` sur le tick du reaper. Le document n'est ni déplaçable ni supprimable depuis l'espace (409 `document_managed_by_bookmarks`), l'espace géré par rôle non supprimable à la main (403 `space_managed_by_domain`).

> Voir [BOOKMARKS.md](./technical/BOOKMARKS.md) pour la documentation complète.

### Heartbeat Autonome (evolution F5)

**Notifications proactives LLM-driven** : LIA prend l'initiative de contacter l'utilisateur avec des informations pertinentes, sans attendre de requête.

**Architecture 2-phase LLM** :

| Phase | Créneau LLM | Rôle |
|-------|--------|------|
| Decision | `heartbeat_decision` | Structured output → skip \| notify |
| Message | `heartbeat_message` | Réécriture personnalité + langue |

**Context Aggregator** (fetch parallèle `asyncio.gather`) :

| Source | Dépendance | Fallback |
|--------|------------|----------|
| Calendar | Google Calendar connector | None |
| Weather + Changes | OpenWeatherMap + home_location | None |
| Tasks | Google Tasks connector | None |
| Emails | Gmail / Apple Email / Microsoft Outlook | None |
| Interests | Au moins 1 intérêt ACTIVE | None |
| Memories | Table `memories` (recherche sémantique) | None |
| Activity | Dernière interaction | None |
| Recent heartbeats | `heartbeat_notifications` table | [] |
| Recent interest notifications | `interest_notifications` JOIN | [] |

**Fonctionnalités** :

- **Détection changements météo** : début/fin pluie, chute température, alerte vent (seuils configurables)
- **Anti-redondance** : historique récent + cross-type dedup heartbeat ↔ intérêts
- **Push aligné sur l'opt-in global** (v1.27.11) : FCM/Telegram suivent l'activation générale des notifications (archive + SSE toujours) ; plus aucun interrupteur par fonctionnalité.
- **Pas de quota quotidien** ([ADR-328](architecture/ADR-328-Heartbeat-Without-A-Daily-Quota.md)) : le modèle de décision juge la pertinence de chaque passage ; la plage horaire et les cooldowns bornent seuls le rythme.
- **Plages horaires dédiées** : `heartbeat_notify_start_hour` / `heartbeat_notify_end_hour` (indépendantes des intérêts)
- **Early-exit** : skip si utilisateur inactif > N jours (économie tokens)
- **Continuité conversationnelle** : la notification est archivée dans la discussion, où le tour suivant la lit, et la décision suivante relit ses notifications récentes (`heartbeat_notifications`). Le résumé autrefois écrit dans le LangGraph Store, que rien ne relisait, n'est plus écrit ([ADR-357](architecture/ADR-357-Phone-Ingestion-And-Personal-SMS-Archive.md), amendement 2026-12-22).

**Infrastructure réutilisée** : `ProactiveTask` Protocol, `EligibilityChecker`, `ProactiveTaskRunner`, `NotificationDispatcher`, `SchedulerLock`, `SchedulerLeaderElector`, `get_structured_output()`, `PersonalityService`.

**Table** : `heartbeat_notifications` (audit trail immuable) + 3 colonnes User (heartbeat_enabled, heartbeat_notify_start_hour, heartbeat_notify_end_hour).

> Voir [HEARTBEAT_AUTONOME.md](./technical/HEARTBEAT_AUTONOME.md) pour la documentation complète.

### RAG Knowledge Spaces (evolution F6)

**Espaces de connaissances personnels** : les utilisateurs créent des espaces, importent des documents (PDF, TXT, MD, DOCX), et LIA enrichit automatiquement ses réponses avec le contenu pertinent.

**Architecture** :

| Couche | Composant | Rôle |
|--------|-----------|------|
| Domain | `domains/rag_spaces/` | Models, Repository, Service, Schemas, Router (CRUD spaces + documents) |
| Processing | `domains/rag_spaces/processing.py` | Pipeline background : extraction texte → chunking → embedding Gemini → bulk insert pgvector |
| Retrieval | `domains/rag_spaces/retrieval.py` | Seuil sur la similarité sémantique seule (pgvector cosine), puis BM25 en bonus borné de ré-ordonnancement — jamais admettre ni évincer (ADR-242) |
| Injection | `response_node.py` | Contexte RAG injecté dans le prompt de réponse (après mémoire, avant enrichment) |
| Embedding | `infrastructure/llm/tracked_embeddings.py` | `TrackedOpenAIEmbeddings` avec tracking automatique tokens/coûts |
| Observabilité | `metrics_rag_spaces.py` | 14 métriques Prometheus (processing RED, retrieval, lifecycle Gauges, reindex) |

**Fonctionnalités** :

- **Table dédiée `rag_chunks`** : colonne pgvector `Vector(1536)` avec index HNSW — séparée de `store_vectors` pour isolation des espaces vectoriels
- **Recherche hybride** : seuil sur le score sémantique, puis un bonus borné des mots de la question qui sont rares dans les espaces interrogés, comptés en base dans le même instantané (`rag_chunks.lexemes`, `domains/rag_spaces/lexical.py` ; [ADR-242](architecture/ADR-242-RAG-Hybrid-Fusion-Semantic-Gate.md) et son amendement du 2026-12-21)
- **Tracking coûts** : intégré dans `TokenUsageLog`, `MessageTokenSummary`, `UserStatistics` via `EmbeddingTrackingContext`
- **Ré-indexation admin** : `POST /rag-spaces/admin/reindex`, cible durable par espace (modèle et dimension), générations coexistantes et bascule atomique après validation ; Redis coordonne les workers sans remplacer l'autorité SQL. La découverte des générations utilise un index compact, sans relire chaque vecteur ([ADR-150](architecture/ADR-150-RAG-Generational-Continuity.md)).
- **Feature flag** : `RAG_SPACES_ENABLED=true` (default: true)
- **Un dossier Drive est un arbre, et le compte est exact** ([ADR-297](./architecture/ADR-297-Drive-Folder-Is-A-Tree-And-The-Count-Is-Exact.md)) : `drive_walk.walk_drive_tree` (largeur, borné par `RAG_DRIVE_MAX_FILES_PER_SYNC` et `RAG_DRIVE_MAX_FOLDERS_PER_WALK`, coupe déclarée, raccourcis ignorés) partagé par la synchronisation et par `GET …/drive-sources/{id}/preflight` (classement avec les prédicats de l'ingestion, seuil `RAG_DRIVE_SYNC_CONFIRM_THRESHOLD` publié) ; `rag_drive_sources.folder_ids` route le push sur l'arbre ; un lien imbriqué est refusé (409 `drive_folder_nested`) ; chaque synchronisation dépose sa consultation (`space_read` publie son propre run hors de tout collecteur — `consultation_sink.collector_is_active`)
- **System RAG Spaces** : espaces pré-chargés (FAQ built-in) avec `is_system=True`, lazy loading au premier accès, détection automatique des questions app-help via `is_app_help_query()`, et injection du App Identity Prompt pour les réponses self-descriptives (voir ADR-058)

**Tables** : `rag_spaces`, `rag_documents`, `rag_chunks` avec FKs cascade et indexes optimisés.

> Voir [GUIDE_RAG_SPACES.md](./guides/GUIDE_RAG_SPACES.md) et [ADR-055](./architecture/ADR-055-RAG-Spaces-Architecture.md) pour la documentation complète.

---

## 🆕 Fonctionnalités v6.3

### Sub-Agents — Délégation éphémère (F6 → ADR-083)

Système de délégation permettant à l'assistant principal de créer des experts éphémères pour des tâches complexes (recherche, analyse, synthèse).

**Architecture actuelle (ADR-083, 2026-05)** :
- Chemin unique : `delegate_to_sub_agent_tool` — le principal rédige persona + expertise et inline toutes les données dans l'instruction
- Exécution : boucle ReAct scopée sur `ReactSubAgentRunner` (tools read-only, budget d'itérations serré) / appel expert one-shot
- Le plumbing F6 « persistent » historique (ORM `SubAgent`, `SubAgentExecutor`, API REST `/sub-agents`, templates utilisateur, budget Redis quotidien) a été **supprimé** en Phase 2 cleanup
- Invisible pour l'utilisateur : le principal orchestre et présente les résultats

> Voir [SUB_AGENTS.md](./technical/SUB_AGENTS.md) et [ADR-083](./architecture/ADR-083-Sub-Agent-Delegation-React.md) pour la documentation complète.

### Browser Control — Web Automation (F7)

Connecteur browser autonome basé sur Playwright pour l'interaction web interactive.

**Architecture** :
- `browser_task_tool` — tool autonome avec une boucle ReAct native (`create_agent`)
- Infrastructure dans `src/infrastructure/browser/` (pool, session, sécurité, accessibilité)
- Session pool avec coordination Redis cross-workers
- Anti-détection (UA Chrome, webdriver supprimé, locale dynamique)
- Activation via admin connector panel

> Voir [BROWSER_CONTROL.md](./technical/BROWSER_CONTROL.md) et [ADR-059](./architecture/ADR-059-Browser-Control.md) pour la documentation complète.

### Personal Journals — Carnets de Bord stratifiés (F8)

Carnets de bord introspectifs donnant à l'assistant une personnalité vivante et évolutive, structurés depuis v1.20.0 en organe de méta-cognition stratifiée ([ADR-079](./architecture/ADR-079-Stratified-Journal-Consciousness.md)).

**Architecture** :
- Domaine DDD complet `src/domains/journals/` (models, repository, service, router, schemas, extraction, consolidation, context_builder, **portrait_builder**)
- **Quatre niveaux d'abstraction** par entrée : `L0` observation brute / `L1` directive opérationnelle (`WHEN→DO BECAUSE`) / `L2` pattern transversal / `L3` facette de portrait. L2 et L3 sont produits exclusivement à la consolidation par regroupement actif.
- **Statut épistémique** par entrée : `confidence` ∈ {low, medium, high} + compteurs `evidence_count` / `contradiction_count`.
- **Auto-évaluation différée T → T+1** : `MessagesState.injected_journal_ids` (symétrique de `injected_memories`) transporte les IDs entre tours ; l'extracteur post-conversation voit les directives appliquées + la réaction utilisateur dans le même prompt et signale `evidence_outcome="evidence" | "contradiction"` — le service incrémente atomiquement les compteurs (anti-hallucination niveau 4). **Coût LLM additionnel zéro**.
- Double déclencheur : extraction post-conversation (fire-and-forget) + consolidation APScheduler (4–12 h) ; consolidation manuelle via `POST /journals/consolidate`.
- **Embeddings dual-vector Gemini** (`gemini-embedding-001`, 1536d, ADR-069) : un vecteur sur title+content, un sur les `search_hints`. Recherche `LEAST(dist_content, dist_keyword)`.
- **Diffusion ambiante du portrait utilisateur** : la consolidation compile dans le même appel LLM un `portrait_full` (la lecture analytique) et un `portrait_brief` (deux ou trois phrases, ses propres affirmations), chacun sous une cible de tokens annoncée au modèle (`JOURNAL_PORTRAIT_FULL_MAX_TOKENS`, `JOURNAL_PORTRAIT_BRIEF_MAX_TOKENS`), persistés sur `users`. Builder standalone `build_journal_user_model_block(user_id, format, flow)` symétrique de `build_psyche_prompt_block`. Diffusé dans **8 flux** : 2 primaires (`response_node`, `planner_node_v3` en full) + 6 secondaires (`react_setup_node`, `interests/proactive_task`, `scheduler/reminder_notification`, `voice/service`, `heartbeat/prompts`, `agents/services/fallback_response` sync+async, en brief).
- **Trois leviers de correction utilisateur** sur le portrait (jamais directement éditable) : édition CRUD des entrées L3, `POST /journals/portrait/feedback` (texte libre → entrée L0 `user_correction` + consolidation synchrone), `POST /journals/consolidate` (manuelle, bypass cooldown).
- **11 métriques Prometheus dédiées** dans `src/infrastructure/observability/metrics_journals.py` (lifecycle, niveau, evidence, promotions, portrait diffusion, feedback…).
- Gestion autonome du cycle de vie via prompt engineering (pas de règles hardcodées) ; dédoublonnage explicite par paires à la consolidation STEP 1, audit de classification, regroupement actif L1→L2 à STEP 5.
- **Neuf sources de portrait, lues en entier** ([ADR-292](./architecture/ADR-292-Portrait-Reads-Four-Sources.md), [ADR-343](./architecture/ADR-343-Portrait-Reads-The-Whole-Material-And-Its-Brief-Is-A-Synthesis.md)) : mémoires, intérêts, habitudes apprises, débriefs de relation, fils ouverts, tickets du Workboard, routines, rappels et réponses conservées entrent dans le prompt de consolidation comme matière de synthèse, OFFERTS par `domains/shared/portrait_sources.py` (vocabulaire fermé `PORTRAIT_SOURCE_KEYS`, un `portrait_source.py` par domaine, installation explicite au boot, registre incomplet refusé) parce que `journals` n'importe aucun domaine source. Un lecteur répond `used | empty | disabled | unavailable` avec un total exact sous ses portes lues à l'acte et ne lève jamais ; l'assembleur (`journals/portrait_sources.py`) lit une source à la fois sous UNE part de la fenêtre du créneau (`JOURNAL_CONSOLIDATION_SOURCES_WINDOW_FRACTION`), une coupe étant dite ; la consolidation écrit une ANALYSE sur sept facettes (jamais un inventaire), le bref comme ses propres affirmations, admises par des gardes déterministes sans second modèle ; la provenance est persistée dans `users.journal_portrait_sources` avec le portrait et dessinée sous lui ; une source qui a bougé rouvre l'éligibilité (`FreshnessProbe`) ; un changement des carnets marque le portrait périmé (`stale`), jamais effacé, et une suppression d'entrées retire seulement les lectures qu'elles appuyaient.
- **GDPR** : suppression de compte scrube les trois colonnes portrait sur `users` ; export inclut le portrait compilé.
- Feature flag : `JOURNALS_ENABLED=false` (système) + toggle utilisateur dans Settings > Features.

> Voir [JOURNALS.md](./technical/JOURNALS.md) et la chaîne ADR : [ADR-057](./architecture/ADR-057-Personal-Journals.md) → [ADR-064](./architecture/ADR-064-Journal-Analyst-Persona.md) → [ADR-069](./architecture/ADR-069-Gemini-Embedding-Migration.md) → [ADR-079](./architecture/ADR-079-Stratified-Journal-Consciousness.md).

---

## 🆕 Fonctionnalités v6.4 → v7.0 (2026-05 → 2026-07)

> Synthèse des évolutions livrées après la v6.5 de ce document. Chaque ligne renvoie
> vers l'ADR (décision) et la doc technique (fonctionnement). Ce tableau est la table
> d'orientation — le détail ne vit pas ici.

| Évolution | ADR | Documentation |
|-----------|-----|---------------|
| Voice TTS piloté par le catalogue LLM (Edge/OpenAI/ElevenLabs) + STT remote ElevenLabs Scribe | [ADR-081](./architecture/ADR-081-Voice-TTS-Catalogue-Driven.md), [ADR-080](./architecture/ADR-080-Voice-STT-Remote-Pricing-Unit.md) | [VOICE.md](./technical/VOICE.md), [VOICE_MODE.md](./technical/VOICE_MODE.md) |
| Streaming TTS progressif par phrases (TTFA ÷5) | [ADR-082](./architecture/ADR-082-Progressive-Sentence-Streaming.md) | [VOICE.md](./technical/VOICE.md) |
| Sub-agents : passage au one-shot expert (suppression du plumbing F6 persistant) | [ADR-083](./architecture/ADR-083-Sub-Agent-Delegation-React.md) | [SUB_AGENTS.md](./technical/SUB_AGENTS.md) |
| Principe INDEXABLE vs SEMANTIC (garde anti-fuite de critères sémantiques) | [ADR-084](./architecture/ADR-084-Indexable-vs-Semantic-Criteria.md) | [PLANNER.md](./technical/PLANNER.md) |
| Registre déclaratif d'affichage des drafts (assert de complétude au boot) | [ADR-085](./architecture/ADR-085-Draft-Display-Registry.md) | [HITL.md](./technical/HITL.md) |
| Compaction v2 de l'historique de conversation | [ADR-086](./architecture/ADR-086-Conversation-History-Compaction-v2.md) | [COMPACTION_v2.md](./technical/COMPACTION_v2.md) |
| Journal : écriture restraint-first + injection routée par niveau | [ADR-088](./architecture/ADR-088-Journal-Restraint-And-Level-Routed-Injection.md) | [JOURNALS.md](./technical/JOURNALS.md) |
| Métriques Prometheus multi-worker (multiprocess) | [ADR-089](./architecture/ADR-089-Prometheus-Multiprocess-Metrics.md) | [OBSERVABILITY_AGENTS.md](./technical/OBSERVABILITY_AGENTS.md) |
| Couche sémantique : gouvernance, évidence déterministe, back-fill des annotations | [ADR-090](./architecture/ADR-090-Semantic-Layer-Governance.md), [ADR-120](./architecture/ADR-120-Semantic-Evidence-Expansion-And-Param-Guard.md), [ADR-121](./architecture/ADR-121-Semantic-Annotation-Backfill.md) | [AGENT_MANIFEST.md](./technical/AGENT_MANIFEST.md) |
| Prefetch du contexte de réponse depuis le node initiative (latence) | [ADR-091](./architecture/ADR-091-Response-Context-Prefetch.md) | [Plan latence](./superpowers/plans/2026-07-10-latency-optimization-plan.md) |
| HITL replay-safe : un interrupt par exécution de node, self-loops, FOR_EACH dédié | [ADR-092](./architecture/ADR-092-Replay-Safe-HITL-Interrupts.md), [ADR-106](./architecture/ADR-106-HITL-Contract-Coherence.md) | [HITL.md](./technical/HITL.md), [hitl-flow.mmd](./architecture/hitl-flow.mmd) |
| Hardening sécurité : proxy de confiance + sanitize XSS, gardes systémiques, boundaries perf, concurrence/GDPR/sandbox, CSP stricte + widget airlock, suppression nginx mort | [ADR-093](./architecture/ADR-093-Security-Hardening-Proxy-XSS.md) → [ADR-099](./architecture/ADR-099-Remove-Dead-Nginx-Config.md) | [SECURITY.md](./technical/SECURITY.md), [PII_LOGGING_SECURITY.md](./technical/PII_LOGGING_SECURITY.md) |
| Garde structured-output vs prompts « JSON only » (rescue net) | [ADR-100](./architecture/ADR-100-Structured-Output-Prompt-Conflict-Guard.md) | [LLM_PROVIDERS.md](./technical/LLM_PROVIDERS.md) |
| Durcissement recherche calendrier + cap volumétrie centralisé | [ADR-101](./architecture/ADR-101-Calendar-Search-Hardening.md) | [PLANNER.md](./technical/PLANNER.md) |
| Vocabulaire domaines single-source (axes singulier/result_key) | [ADR-102](./architecture/ADR-102-Domain-Vocabulary-Single-Source.md) | [AGENT_MANIFEST.md](./technical/AGENT_MANIFEST.md) |
| i18n backend HITL 6 langues | [ADR-103](./architecture/ADR-103-HITL-Backend-i18n.md) | [HITL.md](./technical/HITL.md) |
| Psyché : dé-saturation + expression incarnée | [ADR-104](./architecture/ADR-104-Psyche-De-Saturation.md), [ADR-105](./architecture/ADR-105-Psyche-Embodied-Expression.md) | [PSYCHE_ENGINE.md](./technical/PSYCHE_ENGINE.md) |
| Psyché : observabilité + recentrage dominance (leviers inertes, mesure avant activation) | [ADR-142](./architecture/ADR-142-Psyche-Observability-And-Dominance-Recentering.md) | [PSYCHE_ENGINE.md](./technical/PSYCHE_ENGINE.md) |
| Remédiation code mort + adoption BaseAPIKeyClient | [ADR-107](./architecture/ADR-107-Dead-Code-Remediation-S7.md), [ADR-108](./architecture/ADR-108-BaseAPIKeyClient-Adoption.md) | [CONNECTORS_PATTERNS.md](./technical/CONNECTORS_PATTERNS.md) |
| OAuth Google/Microsoft : un grant par compte signé et client, un consentement pour plusieurs services du même compte, refresh partagé et déconnexion unitaire | [ADR-302](./architecture/ADR-302-OAuth-Grant-Par-Compte-Et-Consentement-Groupe.md) (amende ADR-021) | [OAUTH.md](./technical/OAUTH.md), [DATABASE_SCHEMA.md](./technical/DATABASE_SCHEMA.md) |
| Backups PostgreSQL (sidecar pg_dump, restauration testée) | [ADR-109](./architecture/ADR-109-PostgreSQL-Backup-Strategy.md), [ADR-110](./architecture/ADR-110-Backup-Encryption-Options.md) | [DATABASE_BACKUP_RESTORE.md](./runbooks/DATABASE_BACKUP_RESTORE.md) |
| Pools de connexions checkpointer & store LangGraph | [ADR-111](./architecture/ADR-111-LangGraph-Postgres-Connection-Pooling.md) | [STATE_AND_CHECKPOINT.md](./technical/STATE_AND_CHECKPOINT.md) |
| Lockfiles Python universels (uv, garde CI) | [ADR-112](./architecture/ADR-112-Python-Dependency-Locking.md) | [CI_CD.md](./technical/CI_CD.md) |
| Réhabilitation suite de tests backend + fondation tests frontend | [ADR-113](./architecture/ADR-113-Backend-Test-Suite-Rehabilitation.md), [ADR-116](./architecture/ADR-116-Frontend-Test-Foundation.md) | [GUIDE_TESTING.md](./guides/GUIDE_TESTING.md) |
| Contrats d'erreur : clients connecteurs puis routers/services (règle #18) | [ADR-114](./architecture/ADR-114-Connector-Client-Domain-Error-Contract.md), [ADR-124](./architecture/ADR-124-Router-Service-Error-Contract.md) | — |
| Split liveness/readiness (`/health` vs `/ready`) | [ADR-115](./architecture/ADR-115-Liveness-Readiness-Probes.md) | [DEPLOYMENT_INSTRUCTIONS.md](./technical/DEPLOYMENT_INSTRUCTIONS.md) |
| Background Chat Runs : producteur détaché + Redis Streams, reprise live, stop cross-worker | [ADR-117](./architecture/ADR-117-Background-Chat-Runs.md) | [BACKGROUND_RUNS.md](./technical/BACKGROUND_RUNS.md) |
| Import de skills piloté par le chat (pipeline durci) | [ADR-118](./architecture/ADR-118-Chat-Driven-Skill-Import.md) | [SKILLS_INTEGRATION.md](./technical/SKILLS_INTEGRATION.md) |
| Réactivation de l'alerting (14 alertes → Alertmanager e-mail) | [ADR-119](./architecture/ADR-119-Alerting-Reactivation-Minimal-Core.md) | [ALERTING.md](./technical/ALERTING.md) |
| Décompositions structurelles : stream voix, lifespan startup, preview renderer | [ADR-122](./architecture/ADR-122-AgentService-Stream-Decomposition-B2.md), [ADR-123](./architecture/ADR-123-Lifespan-Startup-Decomposition.md), [ADR-125](./architecture/ADR-125-Draft-Preview-Renderer-Extraction.md) | — |
| Découplage auth/users : auth = identité/session (feuille), users = agrégat User | [ADR-126](./architecture/ADR-126-Auth-Users-Domain-Decoupling.md) | [AUTHENTICATION.md](./technical/AUTHENTICATION.md) |
| Téléphonie agentique : appels sortants pilotés par agent, protection par capacité (libre/occupé, jamais le contenu), aucun enregistrement, synthèse asynchrone réinjectée via webhook signé par utilisateur | [ADR-127](./architecture/ADR-127-Agentic-Telephony.md) | [TELEPHONY.md](./technical/TELEPHONY.md) |
| Le téléphone comme canal : numéro déclaré et vérifié par un code, appel du titulaire sans carte, un agent et trois mandats par override, transcript relayé en tour de la personne, dix verdicts de relais, outils en direct dérivés du catalogue (lecture seule, projection vocale, une dépense par appel, domaines à la main de la personne), ce que l'agent a dans la voix appartient au portail du fournisseur | [ADR-290](./architecture/ADR-290-Phone-As-A-Channel-Owner-Calls.md) | [TELEPHONY.md](./technical/TELEPHONY.md) |
| Enregistrement de réunion → compte rendu structuré : segments par fichier, la ligne `meetings` comme job durable, chaîne de moteurs reparcourue au traitement, modèle utilisateur comme contrat, un sérialiseur pour l'espace RAG / le PDF / l'e-mail, chaque unité payante comptée | [ADR-258](./architecture/ADR-258-Meeting-Recording-And-Structured-Minutes.md) | [MEETINGS.md](./technical/MEETINGS.md) |
| Bibliothèque de formats de compte rendu : une référence (`builtin:`/`user:`) plutôt qu'une ligne, une seule précédence pour le choix (réunion → préférence → modèle → intégré), section `transcript` réécrite par parties sous la fenêtre de sortie effective, reformatage en place ou en compte rendu dérivé ; documents d'espaces téléchargeables, archivables, déplaçables avec leurs morceaux et leur fichier | [ADR-259](./architecture/ADR-259-Meeting-Template-Library-And-Reformatting.md) | [MEETINGS.md](./technical/MEETINGS.md), [GUIDE_RAG_SPACES.md](./guides/GUIDE_RAG_SPACES.md) |
| Workboard : une ligne par ticket partagée par son propriétaire et son détenteur, sept colonnes, `SET NULL` sur le porteur (aucun `CHECK` croisant deux colonnes qu'une cascade touche), un balayage qui revendique UN ticket et solde depuis un résultat explicite, HITL hors du chat (le ticket porte le brouillon, un commentaire répond, rejeu sous verrou d'empreinte), source heartbeat rétrécie en SQL, des catégories du propriétaire et un couloir par catégorie (`SET NULL`, comptes exacts par case) | [ADR-276](./architecture/ADR-276-Workboard.md) | [WORKBOARD.md](./technical/WORKBOARD.md) |
| Concentration : temps personnel déterministe, partage consenti, requête propriétaire de son unique appel natif, contenu effaçable distinct de la clôture et de la comptabilité | [ADR-392](./architecture/ADR-392-Focus-Keeps-Time-Private-And-Execution-Owned.md) | [FOCUS.md](./technical/FOCUS.md) |
| Rédaction privée, versions immuables, contrôle d’application des propositions LIA, copies liées à une version | [ADR-398](./architecture/ADR-398-Writing-Proposals-Need-Revision-Authority.md) | [WRITING_WORKSPACE.md](./technical/WRITING_WORKSPACE.md) |
| Mes favoris : les sections de réglages épinglées appartiennent au COMPTE, la position du dock à l'APPAREIL ; le backend garde la forme d'un jeton et jamais la liste ; une seule mécanique flottante partagée avec le widget des yeux | [ADR-277](./architecture/ADR-277-Settings-Shortcuts-Dock.md) | — |
| Yeux expressifs : un moteur pur sur les signaux existants (aucun appel LLM, aucun endpoint), le mouvement dans un rig qui publie `--rig-*` et une feuille de style qui ne fait que lire, le registre de chaque réponse déclaré par le modèle qui l'écrit, des sourcils et une bouche vivants (une respiration pour tout le visage, couplages écrits en valeurs absolues, mimiques et saynètes tirées d'un flux d'aléa séparé), un visage qui ne joue jamais deux fois la même chose (sourcils ancrés sur l'œil et pesés par leur mouvement, parole générée, performances déformées par canal, relâchés propres, saynètes comptées en temps de repos sur une horloge que l'hôte garde), le même widget sur la page d'accueil avec une position par surface | [ADR-240](./architecture/ADR-240-expressive-eyes-widget.md), [ADR-252](./architecture/ADR-252-Expressive-Eyes-Animation-Rig.md), [ADR-253](./architecture/ADR-253-Per-Turn-Expressivity-Annotation.md), [ADR-264](./architecture/ADR-264-Living-Brows-And-Mouth.md), [ADR-294](./architecture/ADR-294-A-Face-That-Never-Plays-The-Same-Twice.md) | [LANDING_PAGE.md](./technical/LANDING_PAGE.md), [apps/web/CLAUDE.md](../apps/web/CLAUDE.md) |
| Boucles silencieuses : une famille de clés Redis déclare sa portée (une remise à zéro purge par famille, jamais par motif), un push traité met en file un réveil servi sous l'éligibilité COMPLÈTE, une source RAG qui suit un LIBELLÉ Gmail plutôt qu'une boîte | [ADR-260](./architecture/ADR-260-Redis-Key-Families-Scope-And-Reset-Purge.md), [ADR-261](./architecture/ADR-261-Push-Driven-Heartbeat-Wake-And-Incremental-Drive-Sync.md), [ADR-262](./architecture/ADR-262-Opt-In-Mail-Label-RAG-Source.md) | [AI_ACT_TRACEABILITY.md](./technical/AI_ACT_TRACEABILITY.md) |
| Chaîne d'autorité d'exécution et registres : une capacité DÉCLARE ce qu'elle doit au lecteur, un effet est RÉCLAMÉ avant d'avoir lieu et clos sur un résultat explicite, deux registres devenus trois (actes, consultations, tours) puis scellés par COMPTE | [ADR-263](./architecture/ADR-263-Execution-Authority-Chain-And-Effect-Register.md) | [AI_ACT_TRACEABILITY.md](./technical/AI_ACT_TRACEABILITY.md) |
| Récurrence générique : UN moteur (quels jours × quels moments) pour les routines ET les rappels, plafonds INJECTÉS par consommateur, un sélecteur STOCKÉ est un sélecteur LU, transcription MESURÉE sur 18 familles × 6 langues | [ADR-268](./architecture/ADR-268-Generic-Recurrence-And-Reminder-Management.md), [ADR-265](./architecture/ADR-265-Routine-Week-Timeline-And-Run-History.md) | [SCHEDULED_ACTIONS.md](./technical/SCHEDULED_ACTIONS.md), [REMINDERS.md](./technical/REMINDERS.md) |
| Débrief par relation : l'assemblage 360° EXTRAIT de l'outil et épinglé par un fichier doré capturé AVANT, construit au plus une fois par jour LOCAL à l'ouverture de la carte, injecté dans le chat avec la directive INVERSE de celle du bloc pair | [ADR-269](./architecture/ADR-269-Relationship-Debrief.md) | [DATABASE_SCHEMA.md](./technical/DATABASE_SCHEMA.md) |
| Routes de la dépense et auteur d'une ligne de registre : où un module enregistre est DÉCLARÉ (jamais déduit — la comptabilité est ambiante), un euro sans propriétaire atteint quand même un registre, chaque surface à lecture directe déclare son vocabulaire | [ADR-270](./architecture/ADR-270-Spend-Roads-And-Register-Authorship.md) | [TOKEN_TRACKING_AND_COUNTING.md](./technical/TOKEN_TRACKING_AND_COUNTING.md) |
| Un chargement de page, un seul acte de lecture : coalescence intra-processus et inter-workers du lot de briefing (mesuré : 39 % des chargements ouvraient les connecteurs deux fois) | [ADR-271](./architecture/ADR-271-One-Page-Load-One-Act-Of-Reading.md) | [BRIEFING_DOMAIN.md](./technical/BRIEFING_DOMAIN.md) |
| Tout jeton payé par la plateforme répond aux DEUX plafonds : une seule garde d'usage sur la porte la plus INTERNE, un refus dont la FORME suit le transport (une requête lève, une tâche de fond journalise « sauté ») | [ADR-272](./architecture/ADR-272-Every-Platform-Paid-Token-Answers-To-Both-Ceilings.md) | [USAGE_LIMITS.md](./technical/USAGE_LIMITS.md) |
| Une extraction de registre est complète, ou ce n'est pas une extraction : curseur côté serveur, compte EXACT publié avant la première ligne, gzip de transport (mesuré : 97,9 % du dossier d'inférence était absent) | [ADR-273](./architecture/ADR-273-Complete-Register-Extractions.md) | [AI_ACT_TRACEABILITY.md](./technical/AI_ACT_TRACEABILITY.md) |
| Une réponse conservée est indexée comme un document d'un espace de connaissances : un espace par compte trouvé par son RÔLE (`rag_spaces.kind`), le bookmark comme enregistrement et le document Markdown comme projection (état dérivé du document, coût annoncé une fois prêt), projection RÉCLAMÉE avant d'être calculée, portes de capacité et de dépense lues à l'acte, rattrapage sur le tick d'entretien des espaces servi par ancienneté de tentative, document ni déplaçable ni supprimable depuis l'espace | [ADR-291](./architecture/ADR-291-Kept-Answers-Knowledge-Space.md) | [BOOKMARKS.md](./technical/BOOKMARKS.md) |
| Le portrait lit toute la matière et dit laquelle : neuf sources OFFERTES par un registre partagé (`journals` n'importe aucun domaine source) et lues en entier sous une seule part de la fenêtre du créneau, un lecteur répond `used \| empty \| disabled \| unavailable` avec un total exact sous ses portes lues à l'acte, une source aveugle est NOMMÉE et jamais lue comme vide ; une analyse sur sept facettes et un bref qui est une synthèse, admis par des gardes déterministes ; provenance persistée avec le portrait et dessinée sous lui, un changement des carnets le marque périmé sans jamais l'effacer | [ADR-292](./architecture/ADR-292-Portrait-Reads-Four-Sources.md), [ADR-343](./architecture/ADR-343-Portrait-Reads-The-Whole-Material-And-Its-Brief-Is-A-Synthesis.md) | [JOURNALS.md](./technical/JOURNALS.md) |
| La boucle ReAct lie ses outils par PERTINENCE, le planner garde son catalogue : un embedding, deux lecteurs (scores de domaines pour le planner, classement global de chaque manifeste pour la boucle), sélection composée sans aucun nom d'outil écrit (domaines détectés, couverture de chaque famille, tête du classement sous `REACT_TOOL_SEMANTIC_TOP_K`), le plafond réduit à un filet de sécurité par tri stable, une liste « de base » écrite puis refusée, une unité de liaison liée entière ou pas du tout et, pour une famille de plusieurs unités (le catalogue des réglages), par son DOMAINE routé, jamais par la queue du classement ; la boucle lit le bloc des espaces de connaissances du pipeline | [ADR-293](./architecture/ADR-293-React-Tools-Bound-By-Relevance.md) | [REACT_EXECUTION_MODE.md](./technical/REACT_EXECUTION_MODE.md) |
| Un document d'un espace de connaissances rejoint un message comme COPIE, espace en pause ou non : le « + » liste les documents `ready` de chaque espace (page, total exact), la copie passe par le mécanisme des pièces jointes en `origin = upload` (la réinitialisation la retire, l'espace n'est jamais touché), les deux gardes de capacité sur la route, une coupe du texte énoncée au modèle | [ADR-295](./architecture/ADR-295-Knowledge-Documents-As-Message-Attachments.md) | [ATTACHMENTS_INTEGRATION.md](./technical/ATTACHMENTS_INTEGRATION.md) |
| Une pièce jointe de mail se lit — son texte quand elle en a un, le slot de vision sinon : une porte de téléchargement sur les trois clients, un identifiant Gmail qui expire résolu par le nom, borne appliquée avant tout octet, pages bornées et coupe énoncée, dépense du tour, contenu externe | [ADR-296](./architecture/ADR-296-Mail-Attachments-Read-By-Text-Or-Vision.md) | [REACT_EXECUTION_MODE.md](./technical/REACT_EXECUTION_MODE.md) |
| Un dossier Drive lié est un ARBRE et une synchronisation au-delà du seuil dit son compte exact : un parcours borné partagé par le sync et le preflight, l'ensemble parcouru persisté pour router le push, un lien imbriqué refusé, la confirmation demandée au clic ; et chaque lecture d'un espace atteint enfin le registre (un `space_read` hors de tout collecteur publie son propre run) | [ADR-297](./architecture/ADR-297-Drive-Folder-Is-A-Tree-And-The-Count-Is-Exact.md) | [GUIDE_RAG_SPACES.md](./guides/GUIDE_RAG_SPACES.md) |
| Le bac à sable devient une boîte à outils : un run réseau rejoint un réseau `internal` dont le seul membre routé est un proxy de sortie épinglé (iron-proxy), chaque hôte porte un statut sur quatre (connecteur DÉRIVÉ des classes de clients, opérateur, accord, inconnu), une clé personnelle voyage en jeton par run que le proxy échange sur cet hôte seul, un hôte inconnu est DEMANDÉ avec trois réponses et la question se règle DANS la boucle (le même appel ré-invoqué sous la réponse), un run réseau revendiqué avant le conteneur, quatre rôles et vingt-deux bibliothèques importées dans l'image construite, prompt mesuré avant d'être cru | [ADR-298](./architecture/ADR-298-Sandbox-Egress-Toolbox.md) | [REACT_EXECUTION_MODE.md](./technical/REACT_EXECUTION_MODE.md) |
| Le mode Live vocal — deux intelligences, une couture : une session parole à parole sur la clé de la personne, l'audio jamais par l'API, le modèle vocal qui tient la conversation et délègue chaque demande au moteur du chat par UNE fonction `NON_BLOCKING` (le tour délégué tourne dans le graphe avec HITL, registres, quotas, archive, apprentissage), quatre faits mesurés sur le fournisseur avant de figer le design, une session par compte, une carte de clôture qui additionne les runs délégués | [ADR-299](./architecture/ADR-299-Live-Voice-Mode-Two-Intelligences-One-Seam.md) | [LIVE_MODE.md](./technical/LIVE_MODE.md) |
| Un second puis un troisième fournisseur live sans qu'une ligne de la couture ne bouge : un fournisseur DÉCLARE son fil (`connection` jeton ou offre SDP, `delegation_wire` fonction ou native), la catégorie `live` additive, un connecteur qui se souvient de chaque modèle, durées et plafond par modèle, le coût de la session montré depuis les relevés du fournisseur et jamais enregistré, un modèle live offert seulement si tarifé, la session DIRECTE (les outils de lecture derrière une porte unique, ×9 jetons mesuré), ElevenLabs Agents sur le premier fil (`AgentSyncing`, `portal_voice`, facturation `vendor` : la plateforme ne tarife rien, la facture du fournisseur lue une fois à la fin) | [ADR-300](./architecture/ADR-300-A-Second-Live-Provider-One-Seam-Two-Wires.md) | [LIVE_MODE.md](./technical/LIVE_MODE.md) |
| Sessions vocales : une politique par MODE, quelle que soit la ligne — Live (chaque demande un tour de chat de la personne pendant qu'elle parle, par un pont serveur sur le téléphone) ou Live direct (la voix lit, n'agit sur rien, les mots relayés à la fin), UNE clôture pour le téléphone et le navigateur, ce que les lignes partagent sorti dans `domains/voice_sessions/`, le mode effectif dérivé et publié, un runner qui ne tient aucune session de base pendant le tour, l'admission des consultations en UNE séquence | [ADR-301](./architecture/ADR-301-Voice-Sessions-One-Policy-Per-Mode.md) | [TELEPHONY.md](./technical/TELEPHONY.md) |
| Chaque euro que la plateforme paie pour une personne est tracé, affiché, attribué et compté, quelle que soit la modalité : un prédicat de persistance couvrant chaque famille du traceur, un compteur Google qui échoue fermé dans une alerte, chaque surface hors tour sous sa propre comptabilité, la route déclarée dans `google_api/spend_roads.py`, les images comptées au proxy sous un run id signé, `billed_cost_eur` | [ADR-272 (amendement)](./architecture/ADR-272-Every-Platform-Paid-Token-Answers-To-Both-Ceilings.md) | [USAGE_LIMITS.md](./technical/USAGE_LIMITS.md) |
| Un échec d'outil est DIT, jamais deviné : un vocabulaire de statut dont chaque membre est produit et lu, un agrégat binaire dont `failed_steps` porte le partiel, un fait sur un canal (la directive d'honnêteté, plus conditionnée au diagnostic), un verdict STRUCTUREL en ReAct (`ToolMessage.status`), un prédicat de succès unique pour le registre, les métriques et la boucle, un ratchet contre la classification par les mots d'un message | [ADR-303](./architecture/ADR-303-Tool-Failure-Restitution.md) | [RESPONSE.md](./technical/RESPONSE.md) |
| Aucune transaction ouverte pendant un appel réseau : un client connecteur jamais construit sur la session de son appelant (garde exacte), une porte unique vers le client actif d'une catégorie, des jobs qui committent avant chaque attente, les opérations de connecteur du tour qui terminent leur transaction, le tampon de clé API en fusion atomique à part, le flux Drive poussé borné et repris par comparer-et-échanger, les réveils servis un par un sous plafond (`PushWakeSweepStalled`), les rappels réclamés un par un, le webhook Telegram posé par le leader seul, WebSockets sans E/S, tas V8 borné | [ADR-304](./architecture/ADR-304-No-Transaction-Across-A-Network-Call.md) | [CONNECTORS_PATTERNS.md](./technical/CONNECTORS_PATTERNS.md) |
| Un modèle d'image déclare son offre, un client par fournisseur la sert : des familles (OpenAI GPT Image, Qwen Image 3.0, Gemini Nano Banana 2.1) qui déclarent qualités, tailles, paliers et facturation de l'image de référence, rien d'inservable ni tarifé ni proposé ni choisi, la retouche OpenAI sur le modèle configuré, une préférence résolue comme intention, le format de la personne appliqué une fois pour tous | [ADR-305](./architecture/ADR-305-Image-Model-Declares-Its-Offer.md) | [IMAGE_GENERATION.md](./technical/IMAGE_GENERATION.md) |
| La surface de requête Claude déclarée une fois et le cache de prompt façonné et facturé comme le fournisseur le mesure : huit modèles, une table mesurée (`core/claude_surface.py`), le point d'arrêt sur le préfixe statique quelle que soit la forme du système, l'écriture de cache facturée à son prix sur chaque porte, la même règle pour GPT-5.6/GPT-6 | [ADR-306](./architecture/ADR-306-Claude-Request-Surface-And-Billed-Prompt-Cache.md) | [LLM_PROVIDERS.md](./technical/LLM_PROVIDERS.md) |
| Un connecteur qui ne demande rien à la personne appartient à l'instance : aucune ligne par compte, un prédicat unique (`connectors/keyless.py`), le fournisseur météo de la personne gagne et Google Weather est le défaut | [ADR-307](./architecture/ADR-307-Keyless-Connectors-Belong-To-The-Instance.md) | [CONNECTORS_PATTERNS.md](./technical/CONNECTORS_PATTERNS.md) |
| Un drapeau fait du préfixe d'un tour ReAct celui du tour précédent : tous les outils liés et le contexte du tour après la question, une forme par fournisseur déclarée et vérifiée au démarrage, un repli compté ; jugé sur la moyenne des mécanismes de cache, puis confié au choix de chacun (ADR-311) | [ADR-308](./architecture/ADR-308-ReAct-Cross-Turn-Prompt-Cache.md) | [REACT_EXECUTION_MODE.md](./technical/REACT_EXECUTION_MODE.md) |
| Une mise en page de prompt pour tous les mécanismes de cache : le stable avant le volatil, une frontière lue une fois, les appels uniques en message système, la conversation de la réponse envoyée une fois, les familles à cache explicite marquées | [ADR-309](./architecture/ADR-309-One-Prompt-Layout-For-Every-Cache-Mechanism.md) | [PROMPTS.md](./technical/PROMPTS.md) |
| Un tour ReAct est jugé sur son résultat : ce que la boucle entreprend finit obtenu ou déclaré (`<unresolved>`), un écart déclaré achète une passe de reprise bornée par un nœud sans modèle, des dates absolues avant tout paramètre, un outil qui refuse une valeur illisible | [ADR-310](./architecture/ADR-310-ReAct-Turn-Judged-On-Its-Result.md) | [REACT_EXECUTION_MODE.md](./technical/REACT_EXECUTION_MODE.md) |
| Une identité fédérée ne donne aucun droit (la liaison Google ne change jamais le statut d'un compte) et « qui appelle ? » n'a qu'une réponse (`resolve_client_ip`, garde AST) ; le run id d'une config de graphe n'a qu'un lecteur et les actes d'un tour ReAct sont dits comme les siens ; le cache des prix reconstruit depuis la base et publié par chaque écrivain | [ADR-002](./architecture/ADR-002-BFF-Pattern-Authentication.md), [ADR-213](./architecture/ADR-213-L-Identite-De-L-Appelant-Vient-D-Un-En-Tete-Qu-Il-Ne-Peut-Pas-Ecrire.md), [ADR-263 §23](./architecture/ADR-263-Execution-Authority-Chain-And-Effect-Register.md), [ADR-063](./architecture/ADR-063-Cross-Worker-Cache-Invalidation.md) (amendements) | [AUTHENTICATION.md](./technical/AUTHENTICATION.md) |
| Le rythme d'échanges appartient à la personne : échanges fréquents (tous les outils, le contexte après la question, l'historique par blocs de tours entiers ancrés sur le compteur de tours) ou ponctuels (sélection par pertinence, coût stable), choisi par compte et lu une fois par tour ; le drapeau d'instance n'est plus que le défaut d'un compte qui n'a pas choisi, et l'historique d'un tour ne bouge plus quand le réducteur rogne la tête du fil | [ADR-311](./architecture/ADR-311-Exchange-Rhythm-Is-The-Persons-Choice.md) | [REACT_EXECUTION_MODE.md](./technical/REACT_EXECUTION_MODE.md) |
| Une radio personnelle à la demande, dans la langue de chacun : une rédaction d'instance qui lit les flux publics sans modèle et seulement pour des auditeurs récents, une antenne par auditeur qui ne tourne que pendant qu'il écoute, une grille déterministe qui décide, des postes de modèle qui n'écrivent que ce que des faits citent, chaque euro sur la ligne du tour de la session, un plafond d'instance pris sans course, des refus codés traduits, une alerte sur l'âge de la dernière passe, un bandeau qui publie sa hauteur au chat | [ADR-324](./architecture/ADR-324-A-Personal-Radio-A-Grid-Decides-Models-Only-Write.md) | [RADIO.md](./technical/RADIO.md) |
| Les brouillons de la boîte mail appartiennent à la personne : un contrat client commun à Gmail, Outlook et iCloud, une poignée (`mailbox_draft_id`) que seuls la liste et l'outil qui enregistre produisent, enregistrer, modifier et mettre à la corbeille sans confirmation (`reversible`, la corbeille récupérable), ENVOYER après une seule carte (`DraftType.MAILBOX_DRAFT_SEND`) qui montre le brouillon tel que la boîte le tient et porte son empreinte : un brouillon modifié dans la boîte depuis n'est pas envoyé, un changement demandé sur la carte est écrit d'abord ; une suppression déplace une borne publiée par appel et dit ce qui reste ; la carte de réponse HITL montre, et envoie à, les destinataires que les clients adressent | [ADR-344](./architecture/ADR-344-Mailbox-Drafts-Kept-Freely-Sent-After-One-Confirmation.md) | [HITL.md](./technical/HITL.md), [CONNECTORS_PATTERNS.md](./technical/CONNECTORS_PATTERNS.md) |
| Fish Audio servi tout entier : synthèse (cinq modèles facturés à l'octet UTF-8), reconnaissance vocale, WebSocket, dialogue à plusieurs voix et bibliothèque de voix ; une porte unique par synthèse entendue, facturée une fois par le moteur qui a parlé (`voice/spoken.speak`), une allocation par compte fournisseur partagée par toutes ses requêtes (`provider_slot`), un vocabulaire de balises expressives et un dialecte par moteur (LIA n'en écrit que dans un texte écrit pour être dit, le texte littéral est neutralisé) ; le moteur de dictée distante est celui du créneau `voice_transcription`, décidé une fois (`core/remote_stt.py`) ; le clonage exige une attestation inscrite au journal d'audit avant l'appel, le design est payé par l'instance, plafond demandé d'abord, et une voix qu'un créneau utilise n'est jamais supprimée | [ADR-345](./architecture/ADR-345-Fish-Audio-Served-Whole-One-Door-One-Allowance-Cues-Each-Engine-Reads.md) | [VOICE.md](./technical/VOICE.md), [VOICE_MODE.md](./technical/VOICE_MODE.md), [RADIO.md](./technical/RADIO.md) |

---

## 📚 Références

### Documentation Interne

**Architecture Core** :
- [ARCHITECTURE_LANGRAPH.md](./ARCHITECTURE_LANGRAPH.md)
- [STATE_AND_CHECKPOINT.md](./technical/STATE_AND_CHECKPOINT.md)
- [SMART_SERVICES.md](./technical/SMART_SERVICES.md)
- [PLANNER.md](./technical/PLANNER.md)

**Sécurité & Auth** :
- [OAUTH.md](./technical/OAUTH.md)
- [SECURITY.md](./technical/SECURITY.md)
- [AUTHENTICATION.md](./technical/AUTHENTICATION.md)

**Observabilité** :
- [OBSERVABILITY_AGENTS.md](./technical/OBSERVABILITY_AGENTS.md)
- [LLM_PRICING_MANAGEMENT.md](./technical/LLM_PRICING_MANAGEMENT.md)

**HITL & Tools** :
- [HITL.md](./technical/HITL.md)
- [TOOLS.md](./technical/TOOLS.md)
- [PROMPTS.md](./technical/PROMPTS.md)

**Fonctionnalités v6.0** :
- [VOICE_MODE.md](./technical/VOICE_MODE.md)
- [INTERESTS.md](./technical/INTERESTS.md)
- [OAUTH_HEALTH_CHECK.md](./technical/OAUTH_HEALTH_CHECK.md)
- [HYBRID_SEARCH.md](./technical/HYBRID_SEARCH.md)

**Fonctionnalités v6.1** :
- [GOOGLE_API_TRACKING.md](./technical/GOOGLE_API_TRACKING.md)
- [LLM_PRICING_MANAGEMENT.md](./technical/LLM_PRICING_MANAGEMENT.md)

**Fonctionnalités v6.2 (evolution)** :
- [WEB_FETCH.md](./technical/WEB_FETCH.md) — Web Fetch Tool (evolution F1)
- [MCP_INTEGRATION.md](./technical/MCP_INTEGRATION.md) — MCP Per-User (evolution F2/F2.1) + Admin Per-Server Routing (F2.5)
- [CHANNELS_INTEGRATION.md](./technical/CHANNELS_INTEGRATION.md) — Multi-Channel Telegram (evolution F3)
- [HEARTBEAT_AUTONOME.md](./technical/HEARTBEAT_AUTONOME.md) — Heartbeat Autonome (evolution F5)
- [GUIDE_RAG_SPACES.md](./guides/GUIDE_RAG_SPACES.md) — RAG Knowledge Spaces

**Fonctionnalités v6.3** :
- [SUB_AGENTS.md](./technical/SUB_AGENTS.md) — Sub-Agents persistants (F6)
- [BROWSER_CONTROL.md](./technical/BROWSER_CONTROL.md) — Browser Control Playwright (F7)
- [JOURNALS.md](./technical/JOURNALS.md) — Personal Journals (F8)

### Documentation Externe

- **LangGraph** : https://langchain-ai.github.io/langgraph/
- **FastAPI** : https://fastapi.tiangolo.com/
- **SQLAlchemy Async** : https://docs.sqlalchemy.org/en/20/orm/extensions/asyncio.html
- **Pydantic** : https://docs.pydantic.dev/
- **Prometheus** : https://prometheus.io/docs/
- **Next.js 16** : https://nextjs.org/docs

---

---

**LIA Architecture** - Version 6.3 - Mars 2026
