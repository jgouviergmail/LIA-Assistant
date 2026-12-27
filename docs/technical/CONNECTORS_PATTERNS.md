# Patterns des Connecteurs - LIA

> Guide de référence des patterns établis pour l'implémentation de connecteurs

Version: 2.0
Date: 2025-12-25
Updated: Added new Google clients, API Key pattern, Circuit Breaker

---

## 📋 Table des Matières

- [Vue d'Ensemble](#-vue-densemble)
- [Architecture Standard](#-architecture-standard)
- [Pattern ConnectorTool Class](#-pattern-connectortool-class)
- [Helpers Centralisés](#-helpers-centralisés)
- [Checklist Nouveau Connecteur](#-checklist-nouveau-connecteur)
- [Exemples de Référence](#-exemples-de-référence)

---

## 🎯 Vue d'Ensemble

Ce document définit les patterns obligatoires pour l'implémentation de nouveaux connecteurs basés sur le retour d'expérience de Google, Apple iCloud, Microsoft 365 et Philips Hue.

**Objectifs** :
- Cohérence architecturale entre tous les connecteurs
- Réduction du boilerplate (80% minimum)
- Réutilisation des helpers centralisés
- Maintenabilité à long terme

**Deux connecteurs ne portent aucun outil** et suivent un patron plus court, celui d'une
CAPACITÉ à clé personnelle : la téléphonie (`ELEVENLABS_TELEPHONY` ou `FISHAUDIO_TELEPHONY`,
catégorie exclusive `telephony`, un vendeur par compte derrière une couture —
[TELEPHONY.md](./TELEPHONY.md), ADR-393)
et le mode Live (`GEMINI_LIVE`, `GPT_LIVE`, `ELEVENLABS_LIVE`, `FISHAUDIO_LIVE`, catégorie `live`,
[LIVE_MODE.md](./LIVE_MODE.md), ADR-299, ADR-300, ADR-393). Leur clé est vérifiée par un vérificateur
fonctionnel (`connectors/api_key_verifiers.py` — pour le Live, la liste même des modèles qui
remplit le formulaire, partagée dans `infrastructure/llm/providers/gemini_live_listing.py`,
`openai_live_listing.py`, `elevenlabs_live_listing.py` et `fishaudio_agents.py` — les agents de
l'espace de travail —
pour que `connectors` n'importe jamais `live` ni `telephony`), leurs choix vivent dans
`connector_metadata` (modèle — ou AGENT pour ElevenLabs, dont la voix est celle du portail —,
voix, niveau de réflexion, et ce que LIA tient sur l'agent de la personne : ses outils client
par empreinte, la permission de prompt accordée), et la famille de coût est `USER`
(`usage_limits/cost_bearers.py`) : rien de ce que le fournisseur facture n'est compté par LIA.
**La catégorie `live` est ADDITIVE** (`CONNECTOR_ADDITIVE_CATEGORIES`, ADR-300) : la règle « un
fournisseur actif par catégorie » vaut pour les SOURCES de données, où deux boîtes mail
répondraient deux fois à une question ; une voix live sur la clé de la personne est un choix par
session, pas une source — les deux clés restent actives et les sessions ouvrent sur le choix du
compte (`users.live_preferences.provider`).

---

## 🏗️ Architecture Standard

### Structure de fichiers obligatoire

```
apps/api/src/
├── domains/
│   ├── connectors/
│   │   └── clients/
│   │       └── {service}_client.py      # Client API (OAuth, HTTP)
│   │
│   └── agents/
│       ├── tools/
│       │   ├── {service}_tools.py       # Tools du connecteur
│       │   └── formatters.py            # Formatter (ajout ou enrichissement)
│       │
│       └── {service}/
│           └── catalogue_manifests.py   # Tool manifests uniquement
│
└── infrastructure/
    └── observability/
        └── metrics_agents.py            # Métriques Prometheus
```

### Registrations obligatoires

1. **catalogue_loader.py** : AgentManifest
2. **domain_taxonomy.py** : DomainConfig (source de vérité du domaine)

*(Il n'y a plus de `router_system_prompt.txt` : le prompt router a été fusionné
puis supprimé, et le routage/analyse d'intention est LLM-native via
`query_analyzer_prompt.txt` — aucun exemple de domaine à maintenir à la main.)*

---

## 🔷 Pattern ConnectorTool Class

### Pattern obligatoire

Tous les nouveaux connecteurs DOIVENT utiliser le pattern classe :

```python
from src.domains.agents.tools.base import ConnectorTool
from src.domains.connectors.clients.{service}_client import {Service}Client
from src.domains.connectors.models import ConnectorType


class Search{Items}Tool(ConnectorTool[{Service}Client]):
    """
    Search {items} by query.

    Uses ConnectorTool base class for:
    - Automatic dependency injection
    - OAuth token management
    - Error handling standardization
    - Metrics tracking
    """

    connector_type = ConnectorType.{SERVICE_TYPE}
    client_class = {Service}Client

    async def execute_api_call(
        self,
        client: {Service}Client,
        user_id: UUID,
        query: str,
        max_results: int = 10,
        **kwargs
    ) -> dict:
        """
        Execute API call with business logic only.

        Args:
            client: Injected API client with valid credentials
            user_id: User UUID
            query: Search query
            max_results: Maximum results to return

        Returns:
            dict: Formatted response for LLM
        """
        # 1. API call
        items = await client.search_items(query, max_results)

        # 2. Format response
        formatter = {Service}Formatter(
            tool_name="search_{items}_tool",
            operation="search",
            user_timezone=kwargs.get("user_timezone", "UTC"),
            locale=kwargs.get("locale", "fr-FR"),
        )

        return formatter.format_list_response(
            items=items,
            query=query,
            total=len(items),
        )
```

### Pourquoi ce pattern ?

| Aspect | Pattern Classe | Pattern Fonction |
|--------|---------------|------------------|
| Lignes de code | ~30 | ~150 |
| Boilerplate DI | 0 | ~50 |
| Client caching | Automatique | Manuel |
| Error handling | Hérité | Dupliqué |
| Tests | Mock client | Mock tout |

### Modèle neutre à la frontière du client (ADR-287)

Un fournisseur ne parle jamais le dialecte d'un autre. Pour l'e-mail, ce que
les trois clients rendent est le vocabulaire `EmailMessage`
(`domains/connectors/clients/normalizers/email_message.py`) : champs de premier
niveau (`subject`, `from`, `to`, `cc`, `date`, `rfc_message_id`, `snippet`,
`body`, `attachments`, `_provider`), un corps **texte** (une seule conversion
HTML → texte, `normalizers/html_text.py`) dont la citation et la signature
sont retirées (`normalizers/reply_trimming.py`, `EMAILS_TRIM_QUOTED_REPLIES`).
Graph et IMAP ne fabriquent aucun `payload` Gmail ; Gmail garde son arbre natif
jusqu'au builder d'outil qui le retire (ADR-286). Un normaliseur neuf est
mesuré contre `EmailMessage` sur une charge réelle
(`tests/unit/domains/connectors/clients/normalizers/test_email_message_contract.py`),
et la signature de `search_emails(query, max_results, fields, use_cache,
page_token, headers_only)` est celle de `EmailClientProtocol` pour les trois —
la garde de parité refuse un client qui l'étend seul. La pagination est
opaque (`page_token` / `next_page_token`) et dit où la page s'est arrêtée,
jamais combien de places elle a parcourues : `pageToken` de Gmail, identifiant
du dernier message listé en IMAP (`apple_listing.py`), instant avant lequel
tout le reste est arrivé sur Graph (`outlook_listing.py`). Où Graph ne sait que
compter (une recherche par mots), la page le dit
(`page_token_counts_places`) et porte son URL `@odata.nextLink`, refusée hors
de `api_base_url`. Un jeton illisible est refusé, jamais lu comme la première
page. Un compte du fournisseur est publié comme ESTIMATION (ADR-185).
`headers_only` a le même sens partout : sans lui, un résultat est le message
entier (Gmail `format=full`, IMAP), et chaque client DÉCLARE si ses résultats
le sont (`SEARCH_HITS_ARE_WHOLE` ; Graph non, sa liste est un aperçu), pour que
l'outil ne relise jamais un message qu'il a déjà (ADR-287, amendement du
2026-09-30).

**Un lecteur demande un nombre, jamais une page qu'il filtre (ADR-427).** Un
module qui veut N messages de la personne les demande à
`connectors/readable_mail.search_readable_mail`, et les brouillons qu'une
recherche nomme à `search_mailbox_drafts` : la porte lit au-delà des
e-mails de LIA et de ce qu'un client écarte sur sa page, dans des bornes, et dit
quand elle s'est arrêtée avant N. La fin d'une recherche est l'ABSENCE de
`next_page_token`, jamais une page vide (Graph en renvoie). La garde
`test_mail_listers_guard.py` refuse un module qui filtre sa propre page, ou qui
rend lui-même à un client le jeton d'une page précédente : l'écran des e-mails
de la personne tourne les siennes par `search_shown_mail`.

**Un nom se lit partout de la même façon (ADR-367).** `from`, `to`, `cc` et les
destinataires sortants passent par UN `name_addr`
(`infrastructure/email/recipients.py`) : « Nom <adresse> », nom décodé — Graph
encodait un nom accentué en mots RFC 2047 — et conservé — IMAP ne gardait que
l'adresse. Le CalDAV garde l'organisateur que Google et Outlook gardent. Une
description (« le mail de Marc ») se lit sur ces champs : une garde construit
la charge de chaque fournisseur avec le vrai normaliseur et le vrai
constructeur d'outil, et vérifie que chaque champ déclaré d'un type de contexte
(`reference_fields`, `content_reference_fields`, `candidate_fields`) porte du
texte (`tests/unit/domains/agents/context/test_reference_fields_carried.py`).

### Mailbox drafts: one contract, three providers (ADR-344)

The mailbox draft half of `EmailClientProtocol` — `list_drafts`, `get_draft`,
`create_draft`, `create_reply_draft`, `create_forward_draft`, `update_draft`,
`trash_drafts`, `send_draft` — is held equal on the three clients by parity
tests; each provider's mechanics live in one mixin
(`gmail_drafts_mixin.py`, `outlook_drafts_mixin.py`, `apple_drafts_mixin.py`).
What a caller can rely on, whatever the provider:

- **The handle** is `mailbox_draft_id`: Gmail's draft id (an edit keeps it while
  the message id changes — measured), Graph's message id, a scoped IMAP handle (an edit
  is a new message, so a NEW handle: use the one an edit returns).
- **IMAP IDs bind server endpoint, account, folder and SELECT UIDVALIDITY**. Relist legacy IDs,
  changed accounts or rebuilt folders before acting. Cleanup uses targeted
  UID EXPUNGE under UIDPLUS, never global EXPUNGE; trash uses native MOVE or
  one COPY with targeted removal. Unsafe server capabilities refuse before
  copying or replacement APPEND. A lost acknowledgement never replays a move.
- **A draft is read whole**: its body keeps the history a reply quotes, and an
  edit rewrites the person's words above it, never the quote.
- **A reply or a forward draft stays in its thread** (Gmail: a multipart
  upload carrying `threadId` — a media upload loses it, measured; Graph:
  `createReply` / `createForward` then a write of the words, because Graph keeps
  a `comment` for the sent message only). `create_reply_draft` takes the person's
  `to`, `cc` and `attachments`, `create_forward_draft` its `attachments`, as
  `reply_email` and `forward_email` do.
- **Trashing is recoverable** on all three (Gmail and iCloud trash, Outlook's
  Deleted Items) and draft by draft: what failed is said per draft
  (`not_found`, `refused`, `unavailable`), and a failure before anything moved
  is raised.
- **A send is one attempt, never retried**, and `draft_kept` says when IMAP
  sent the message but could not take the draft out of its folder.
- **Recipients are read once** (`infrastructure/email/recipients.py`):
  `parse_recipients` refuses an unreadable address in what LIA writes,
  `read_recipients` skips one in a header a provider handed back, and
  `encode_recipients` encodes a display name outside ASCII alone.

### Contracts the workbench added, on every provider (ADR-369)

The « Tools » section ([WORKBENCH.md](WORKBENCH.md)) reads and writes through the SAME clients as
the assistant, so every contract it needed was given to every provider of the category, and reaches
the assistant's tools in the same change:

- `mark_read(message_ids, read)` on Gmail, Outlook and IMAP; the assistant's
  `set_email_read_state_tool`.
- `get_message_html(message_id)` on the three mail clients — every `text/html` part in document
  order, a part with a file name and anything inside an attached message left out; display only,
  never handed to a model.
- `all_day` on `create_event` / `update_event` (an all-day end is exclusive) and
  `list_events_window(…, bound=)` drained up to a published bound, on Google, Graph and CalDAV;
  `send_updates` on `update_event` (Google; Graph notifies on its own, CalDAV cannot).
- Typed multi-valued `emails` / `phones` / `addresses` on `create_contact` / `update_contact` —
  a list sent replaces that list, `None` keeps it, a list the provider cannot hold raises
  `ContactValuesRefused` with its bound — on People, Graph and CardDAV.
- A provider id put in a URL path goes through `path_segments.path_segment` (one quoted segment, a
  folded `.` / `..` / empty refused before any request); a value put in Drive's `q` grammar goes
  through `_q_literal` (the backslash escaped before the quote).

---

## 🔧 Helpers Centralisés

### runtime_helpers.py

```python
from src.domains.agents.tools.runtime_helpers import (
    # Parsing
    parse_user_id,                    # Parse UUID/ULID → UUID

    # Error handling
    handle_connector_api_error,        # Gestion erreurs unifiée
    handle_tool_exception,             # Gestion exceptions génériques

    # Validation
    validate_runtime_config,           # Valide config runtime
    extract_session_id_from_state,     # Extrait session_id
)
```

### Utilisation standard

```python
from src.domains.agents.tools.runtime_helpers import (
    parse_user_id,
    handle_connector_api_error,
)

# Dans un tool
try:
    user_id = parse_user_id(user_id_raw)  # Supporte UUID + ULID
    result = await client.api_call()
    return result

except Exception as e:
    return handle_connector_api_error(
        error=e,
        operation="search",
        tool_name="search_items_tool",
        params={"query": query},
        user_id_str=str(user_id),
        metrics_counter=my_api_calls,  # Optional Prometheus counter
    )
```

### Mise en forme des données

Un outil de lecture ne met pas en forme ce qu'il lit : il remet la charge utile au registre
par un `ToolOutputMixin.build_*_output` (l'outil contacts y remet la personne brute du
fournisseur, les outils e-mail le vocabulaire `EmailMessage` normalisé au bord du client —
ADR-287), et la carte du domaine la dessine (`agents/display/components/`). Il n'y a pas de
classe de formatter à ajouter : `formatters.py` ne garde que `GmailFormatter`, le corps et les
pièces jointes d'un e-mail (amendement d'ADR-194 du 2026-10-22).

---

## ✅ Checklist Nouveau Connecteur

### Phase 1 : Setup

- [ ] Créer `{service}_client.py` dans `connectors/clients/`
- [ ] Créer `{service}_tools.py` dans `agents/tools/`
- [ ] Remettre la charge utile au registre par un `ToolOutputMixin.build_*_output` (aucune classe de formatter)
- [ ] Créer `catalogue_manifests.py` dans `agents/{service}/`

### Phase 2 : Registrations

- [ ] AgentManifest dans `catalogue_loader.py`
- [ ] DomainConfig dans `domain_taxonomy.py`
- [ ] Domaine dans `router_system_prompt.txt`

### Phase 3 : Implémentation

- [ ] Utiliser pattern ConnectorTool class
- [ ] Importer `parse_user_id` depuis runtime_helpers
- [ ] Importer `handle_connector_api_error` depuis runtime_helpers
- [ ] Ne PAS dupliquer de fonctions existantes

### Phase 4 : Observabilité

- [ ] Créer métriques Prometheus dans `metrics_agents.py`
- [ ] Configurer Langfuse tags
- [ ] Créer/enrichir dashboard Grafana

### Phase 5 : Tests

- [ ] Tests unitaires tools (mock client)
- [ ] Tests intégration agent
- [ ] Validation naming cohérent

### Phase 6 : Documentation

- [ ] Prompt agent créé
- [ ] Documentation technique mise à jour
- [ ] INDEX.md mis à jour

---

## 📚 Exemples de Référence

### Connecteurs implémentés

#### Google API Clients (OAuth 2.0)

| Connecteur | Lines | Key Features |
|------------|-------|--------------|
| **GoogleGmailClient** | 1,365 | Search, send, reply, forward, trash, labels |
| **GooglePeopleClient** | 631 | Search, CRUD contacts, caching |
| **GoogleDriveClient** | 408 | Search, list, get content, export |
| **GoogleCalendarClient** | 477 | Create events (LOT 5.4 HITL) |
| **GoogleTasksClient** | 419 | List, create, update, delete tasks |
| **GooglePlacesClient** | 689 | Search text/nearby, place details, autocomplete |

#### API Key Clients

| Connecteur | Lines | Key Features |
|------------|-------|--------------|
| **PerplexityClient** | 420 | AI web search (the vendor's Agent API, at an effort level) |
| **WikipediaClient** | 644 | Search, articles, multi-language |

#### Platform-Key Clients (global GOOGLE_API_KEY — provided by the instance, ADR-307)

| Connecteur | Key Features |
|------------|--------------|
| **GoogleWeatherClient** | Current conditions + hourly forecast, normalized to the OWM shape AT THE CLIENT BOUNDARY (icons mapped to OWM codes, km/h → m/s) so the 19 weather call sites are provider-agnostic |
| **GoogleEnvironmentClient** | Air quality (universal + LOCAL national index) and pollen forecast, outside the "weather" functional category |

#### Keyless user connectors — provided by the instance (ADR-307)

A connector that asks NOTHING of the person (no OAuth consent, no personal key) belongs
to the INSTANCE, not to the account: Wikipedia, the browser, Google Places, Google
Weather, Google Environment and the instance's own web search (SearXNG, ADR-382) serve
every account, have **no per-account row**, and
« My connectors » neither lists nor offers them. The list is ONE declaration,
`ConnectorType.get_keyless_types()` (`connectors/models.py`), and whether a type serves
the instance is ONE predicate, `connectors/keyless.py`, which refuses on four grounds:
the administrator disabled the type globally, a platform-key type runs on an instance
with no `GOOGLE_API_KEY`, the browser runs where `BROWSER_ENABLED=false`, or the
operator runs no SearXNG (`SEARXNG_URL` empty — [WEB_SEARCH.md](./WEB_SEARCH.md)).
`ConnectorService.is_connector_active` returns that predicate for every keyless type
without reading rows; in the « weather » category Google Weather is the instance's one
source since OpenWeatherMap was retired (2026-11-20).
`APIKeyActivationRequest` refuses a keyless type, and
`tests/unit/domains/connectors/test_keyless_connectors_not_offered_by_frontend.py`
refuses one in the frontend's `API_KEY_CONNECTOR_TYPES` / `API_KEY_CONNECTORS`. A tool
whose keyless service the instance withholds answers `CONFIGURATION_ERROR` (« not
available on this instance »), never « go to Settings », and a 401/403 on the platform
key raises no « Reconnect » banner.

#### Drive-token ride-along clients (no new scope)

| Connecteur | Key Features |
|------------|--------------|
| **GoogleSheetsClient** | Read values, update a range, append rows (USER_ENTERED) |
| **GoogleDocsClient** | Read structured content, append text via endOfSegmentLocation |
| **GoogleGmailSettingsClient** | Vacation responder, filters, sendAs, users.watch — separate from GoogleGmailClient, which is size-frozen |

#### Microsoft 365 Clients (OAuth — Microsoft Graph API)

| Connecteur | Key Features |
|------------|--------------|
| **MicrosoftOutlookClient** | Email search ($search KQL), send, reply, forward, trash, automatic replies and rules |
| **MicrosoftCalendarClient** | calendarView for ranges, PATCH updates |
| **MicrosoftContactsClient** | OData pagination, search, CRUD |
| **MicrosoftTasksClient** | @default resolution, status mapping, steps, no subtasks |
| **MicrosoftOneDriveClient** | Files category (`FilesClientProtocol`): Drive's words at the boundary, delta feed, Graph subscription |

#### Hybrid Auth Clients (API Key + OAuth)

| Connecteur | Key Features |
|------------|--------------|
| **PhilipsHueClient** | Local API key for LAN control, remote OAuth2 for cloud access, bridge discovery |

#### Base Classes

| Class | Purpose |
|-------|---------|
| **BaseOAuthClient** | Template Method with 3 hooks (_parse_error_detail, _get_retry_delay, _enrich_request_params) |
| **BaseGoogleClient** | Google-specific: _get_paginated_list (pageToken), _make_raw_request |
| **BaseMicrosoftClient** | Microsoft-specific: 3 hook overrides + _get_paginated_odata (@odata.nextLink) |
| **BaseAPIKeyClient** | API key auth + rate limiting |

### Fichiers clés

- **Pattern référence** : `apps/api/src/domains/agents/tools/google_contacts_tools.py`
- **Helpers centralisés** : `apps/api/src/domains/agents/tools/runtime_helpers.py`
- **Formatters** : `apps/api/src/domains/agents/tools/formatters.py`
- **Base class** : `apps/api/src/domains/agents/tools/base.py`

### Guides associés

- [GUIDE_AGENT_CREATION.md](../guides/GUIDE_AGENT_CREATION.md) - Création d'agent complet
- [GUIDE_TOOL_CREATION.md](../guides/GUIDE_TOOL_CREATION.md) - Création d'outils
- [TOOLS.md](./TOOLS.md) - Architecture tools complète

---

## ⚠️ Anti-patterns à éviter

### 1. Duplication de helpers

```python
# ❌ NE PAS FAIRE
def _parse_user_id(user_id):  # Duplication !
    if isinstance(user_id, UUID):
        return user_id
    # ...

# ✅ FAIRE
from src.domains.agents.tools.runtime_helpers import parse_user_id
```

### 2. Pattern decorator pour nouveaux connecteurs

```python
# ❌ NE PAS FAIRE pour nouveau connecteur
@connector_tool(...)
async def search_items_tool(..., runtime: ToolRuntime):
    # 150 lignes de boilerplate...

# ✅ FAIRE
class SearchItemsTool(ConnectorTool[MyClient]):
    async def execute_api_call(self, client, user_id, **kwargs):
        # Business logic uniquement
```

### 3. Error handling custom

```python
# ❌ NE PAS FAIRE
try:
    result = await client.call()
except Exception as e:
    # Debug prints, custom logging...
    print(f"Error: {e}")
    return {"error": str(e)}

# ✅ FAIRE
try:
    result = await client.call()
except Exception as e:
    return handle_connector_api_error(
        e, "operation", "tool_name", params
    )
```

---

---

## 🔄 OAuth Token Lifecycle Management

### Automatic Token Refresh

```python
# BaseOAuthClient - the client refreshes nothing itself (audit AC-029)

async def _refresh_access_token(self) -> str:
    """Obtain a valid access token through the one refresh door.

    The read runs in the client's unit of work; the door is asked once the unit is
    over, so no transaction waits on the token endpoint (ADR-304). The door
    (connectors/oauth_refresh.py) exchanges each token at most once at a time across
    callers and workers, writes only over the token it started from, and treats
    invalid_grant as a revocation only when the refused token is still the stored one.
    """
    async with connector_unit_of_work(self.connector_service) as service:
        stored = await service.read_connector_credentials(self.user_id, self.connector_type)
        if stored is None:
            ...  # 404 when the row is gone, 400 when it holds no credentials
    self.credentials = await stored.fresh()
    return str(self.credentials.access_token)
```

### Token Refresh Safety Margin

```python
OAUTH_TOKEN_REFRESH_MARGIN_SECONDS = 300  # 5 minutes

def _token_needs_refresh(self) -> bool:
    expires_at = self.credentials.get("expires_at")
    if not expires_at:
        return True

    margin = timedelta(seconds=OAUTH_TOKEN_REFRESH_MARGIN_SECONDS)
    return datetime.now(UTC) + margin >= expires_at
```

---

## ⚡ Circuit Breaker Pattern

Intégré dans les clients Base pour la gestion des pannes.

```python
class CircuitBreaker:
    """
    Circuit breaker for external API calls.

    States:
        - CLOSED: Normal operation, requests pass through
        - OPEN: Failures exceeded threshold, fast-fail all requests
        - HALF_OPEN: Testing if service recovered
    """

    def __init__(
        self,
        failure_threshold: int = 5,
        recovery_timeout: int = 60,
        half_open_requests: int = 3,
    ):
        self.failure_threshold = failure_threshold
        self.recovery_timeout = recovery_timeout
        self.state = CircuitState.CLOSED
        self.failure_count = 0
        self.last_failure_time: datetime | None = None
```

---

## 🚦 Rate Limiting

### Distributed Rate Limiting (Redis)

```python
class RedisRateLimiter:
    """
    Distributed rate limiting with sliding window.

    Features:
        - Redis-based for horizontal scaling
        - Sliding window algorithm
        - Per-user tracking
        - Local fallback when Redis unavailable
    """

    async def check_rate_limit(
        self,
        key: str,
        limit: int = 10,
        window_seconds: int = 1
    ) -> bool:
        """Check if request is within rate limit."""
        current = await self.redis.incr(key)
        if current == 1:
            await self.redis.expire(key, window_seconds)
        return current <= limit
```

### Key Format

```
rate_limit:user:{user_id}:{connector_type}
```

---

## 🔒 Error Handling

### Error Classification

```python
# error_handlers.py - Centralized error handling

class OAuthCallbackErrorCode(StrEnum):
    OAUTH_FAILED = "oauth_failed"
    INVALID_STATE = "invalid_state"           # CSRF validation
    USER_NOT_FOUND = "user_not_found"
    TOKEN_EXCHANGE_FAILED = "token_exchange_failed"
    CONNECTOR_DISABLED = "connector_disabled"
    USER_INACTIVE = "user_inactive"

def classify_http_error(status_code: int, response_body: dict) -> dict:
    """
    Classify HTTP error for appropriate handling.

    Returns:
        {
            "error_type": str,
            "retryable": bool,
            "requires_user_action": bool,
            "message": str
        }
    """
```

### HTTP Status Mapping

| Status | Error Type | Retryable | Action |
|--------|------------|-----------|--------|
| 401 | auth_error | No | Invalidate connector, re-auth |
| 403 (rate limit) | rate_limit | Yes | Wait and retry |
| 403 (permissions) | insufficient_permissions | No | Request new scopes |
| 429 | rate_limit | Yes | Respect Retry-After header |
| 5xx | server_error | Yes | Exponential backoff |
| Transport failure (timeout, lost connection) | connection_error | Only if the request cannot repeat an act | `retry_policy.may_resend`: a replay-safe method, a POST its caller declares `idempotent=True`, or a request that never left (ADR-221 amendment 2026-10-29) |

A **create** that must survive a lost answer carries the provider's own idempotency, derived from the
effect register's key by `provider_idempotency_id`: a Graph `transactionId`, a CalDAV `uid` fixed
before the retry loop, a Google event `id` (resent like the other two: Google refuses an id it holds
with a 409, measured), read back by `GET` after any failure but a 4xx other than 409 — « not found »
read again `CREATE_SETTLE_READS` times, since Google may still be writing it. An Apple contact's uid is
drawn once per call before its loop (not derived from the key). Creates with no provider idempotency to
carry — Google and Graph contacts and tasks, a mail send — are sent once after they may have been
received: a lost answer is a reported failure, never a second contact. A new create follows one of
these shapes; a new POST that is a read, or whose effect cannot repeat, passes `idempotent=True` —
anything else is sent once after it may have been received.

---

## 📦 API Key Client Pattern

```python
class BaseAPIKeyClient:
    """
    Base class for API key authenticated clients.

    Features:
        - API key header/query authentication
        - Circuit breaker integration
        - Redis rate limiting (distributed), paced in the provider's window: the
          setting's rate per second, or the shortest window the provider states
          for the key (RateLimit-Policy), learned per key (ADR-108 amendment
          2026-12-26)
        - Local fallback rate limiting
        - Secure key masking in logs
        - A provider 429 is backpressure on the key, never a breaker failure:
          retried jittered, handed back as a typed ConnectorAPIError 429 with
          Retry-After (ADR-108 amendment 2026-10-13)
    """

    async def _make_request(
        self,
        method: str,
        url: str,
        **kwargs
    ) -> dict:
        # Check circuit breaker
        if self.circuit_breaker.is_open():
            raise CircuitOpenError("Service temporarily unavailable")

        # Check rate limit
        if not await self.rate_limiter.check_rate_limit(self._rate_limit_key):
            raise RateLimitError("Rate limit exceeded")

        # Make request with retry
        return await self._request_with_retry(method, url, **kwargs)
```

---

**CONNECTORS_PATTERNS.md** - Version 2.1 - Mars 2026

*Guide des patterns de connecteurs - LIA (includes Philips Hue hybrid auth pattern)*
