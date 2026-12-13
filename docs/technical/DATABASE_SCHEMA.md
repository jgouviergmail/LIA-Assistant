# Database Schema - LIA

> **Référence technique du schéma PostgreSQL et de ses modèles déclarés**
>
> **Version**: 1.10
> **Date**: 2026-10-26
> **Reviewed**: sources des commandes, révisions d’apprentissage et réservations relues le 2026-10-12. L’inventaire ORM du 2026-07-11 est un snapshot historique ; les modèles enregistrés et les migrations restent l’autorité, pas une preuve de migration d’une instance.
>
> Architecture: PostgreSQL 16 avec SQLAlchemy 2.0 ORM
> Migration: Alembic avec versioning temporel
> Controls: ownership, account-data policies, encrypted credentials and audit trails. These mechanisms are not a deployment certification.

---

## Table des Matières

1. [Vue d'Ensemble](#vue-densemble)
2. [Architecture Générale](#architecture-générale)
3. [Tables Core (7)](#tables-core)
4. [Tables Token Tracking (3)](#tables-token-tracking)
5. [Tables LLM Pricing (2)](#tables-llm-pricing)
6. [Tables Google API (2)](#tables-google-api-v61)
7. [Tables HITL (1)](#tables-hitl)
8. [Tables Personalities (2)](#tables-personalities)
9. [Tables Audit (2)](#tables-audit)
10. [Tables Interests (1)](#tables-interests)
11. [Tables MCP (1)](#tables-mcp)
12. [Tables Sub-Agents (1)](#tables-sub-agents-1-new-v15)
13. [Tables Skills (2)](#tables-skills-2-new-v15)
14. [Indexes & Performance](#indexes--performance)
15. [Relations & Foreign Keys](#relations--foreign-keys)
16. [Migrations Alembic](#migrations-alembic)
17. [Best Practices](#best-practices)
18. [Troubleshooting](#troubleshooting)
19. [Ressources](#ressources)

---

## Vue d'Ensemble

### Statistiques Base de Données

| Métrique | Valeur |
|----------|--------|
| **PostgreSQL Version** | 15+ (recommandé 16) |
| **Tables** | Modèles enregistrés dans `apps/api/src/infrastructure/database/registry.py`; schéma effectif déterminé par les migrations appliquées |
| **Extensions** | pgvector (embeddings), pg_trgm (full-text), unaccent |
| **ORM** | SQLAlchemy 2.0 (Mapped annotations) |
| **Migrations** | Chaîne Alembic dans `apps/api/alembic/versions/` |
| **Indexes** | Déclarés par les modèles et migrations ; vérifier le schéma de l’instance |
| **Données personnelles** | Export et purge par `users/user_data_map.py`; exploitation et conformité restent à qualifier |

### Domaines DDD

Le schéma suit l’architecture Domain-Driven Design. Vue simplifiée des propriétaires historiques ; les tables complémentaires et le registre ORM précisent les domaines ajoutés :

```
📁 domains/
├── auth/           → users (1 table)
├── connectors/     → connectors, oauth_grants, connector_global_config (3 tables)
├── conversations/  → conversations, conversation_messages, conversation_audit_log (3 tables)
├── chat/           → token_usage_logs, message_token_summary, user_statistics (3 tables)
├── llm/            → llm_models, llm_model_pricing, currency_exchange_rates (3 tables) [llm_models added in v1.19.0]
├── google_api/     → google_api_pricing, google_api_usage_logs (2 tables) [NEW v1.9]
├── agents/         → approvals, commandes applicatives et registres de travail
├── users/          → admin_audit_log (1 table)
├── personalities/  → personalities, personality_translations (2 tables)
├── user_mcp/       → user_mcp_servers (1 table MCP per-user) [NEW v6.2]
├── channels/       → user_channel_bindings (1 table multi-channel messaging) [NEW v6.2]
├── sub_agents/     → (table sub_agents SUPPRIMÉE — migration 2026-05-13, ADR-083)
├── skills/         → skills, user_skill_states (2 tables normalized skill registry) [NEW v1.5]
├── memories/       → memories (PostgreSQL + pgvector)
└── voice/          → (Google Cloud TTS, pas de table DB)
```

La vue ci-dessus n’est pas un compteur du schéma actuel. Les checkpoints LangGraph restent distincts des tables métier.

### Monde LIA : préférences durables, texte éphémère

Le [domaine World](WORLD_PROTOTYPE.md) sépare les données de compte, les
clôtures de tentatives et la présence partagée ([ADR-365](../architecture/ADR-365-Private-Native-LIA-In-An-Authoritative-Isometric-World.md)).

| Stockage | Contrat |
| --- | --- |
| `users.world_preferences` | Préférences JSONB de couleurs de la maison, privées et révisées ; aucun souvenir, centre d'intérêt ou contenu de source n'y est copié |
| `users.world_avatar_preferences` | Apparence publique choisie dans le catalogue et révision d'édition ; publication du nom natif et de l'apparence soumise à consentement |
| `world_message_attempts` | Tentatives et clôtures durables : espace d'autorité, propriétaire, destinataire, empreinte, jeton de fencing, statut et échéances ; aucun corps de message ou traduction |
| Redis | Autorité d'admission et de déplacement, file et baux, projections destinataire, textes et variantes éphémères ; une panne suspend l'autorité |

Les références propriétaire/destinataire de la table de tentatives sont liées à
`users.id` avec suppression en cascade. Les préférences participent à l'export
et à l'effacement natifs ; la révocation supprime la présence sans effacer celle
des autres comptes. Les index de file et d'expiration bornent la reprise et le
nettoyage, et les clôtures empêchent une relance automatique d'un appel payant
incertain. Le [modèle](../../apps/api/src/domains/world/message_models.py), les
[règles de données du compte](../../apps/api/src/domains/users/user_data_map.py)
et les migrations restent l'autorité sur les colonnes et leur cycle de vie.

La migration de convergence du 26 octobre joint les deux historiques sans
rejouer leurs migrations. Pour le retour sur la fusion seule, utiliser un parent
explicite, puis réappliquer la montée : `-1` est ambigu à une fusion. Les chemins
de rejeu et la sauvegarde sont décrits dans le
[rapport de réconciliation](WORLD_MAIN_RECONCILIATION.md).

---

## Architecture Générale

### Diagramme ER Simplifié

```mermaid
erDiagram
    %% Core Entities
    USERS ||--o{ CONNECTORS : "has many"
    USERS ||--o{ CONVERSATIONS : "has one active"
    USERS ||--o{ TOKEN_USAGE_LOGS : "generates"
    USERS ||--o{ ADMIN_AUDIT_LOG : "performs (admin)"
    USERS }o--|| PERSONALITIES : "has optional"
    USERS ||--o{ USER_MCP_SERVERS : "has many (per-user MCP)"
    USERS ||--o{ USER_CHANNEL_BINDINGS : "has many (Telegram, etc.)"

    %% Conversations
    CONVERSATIONS ||--o{ CONVERSATION_MESSAGES : "contains"
    CONVERSATIONS ||--o{ CONVERSATION_AUDIT_LOG : "tracked by"
    CONVERSATIONS ||--o{ MESSAGE_TOKEN_SUMMARY : "links to"
    CONVERSATIONS ||--o{ PLAN_APPROVALS : "requires (HITL)"

    %% Token Tracking
    MESSAGE_TOKEN_SUMMARY ||--o{ TOKEN_USAGE_LOGS : "aggregates (via run_id)"
    USERS ||--|| USER_STATISTICS : "has stats cache"

    %% Pricing
    LLM_MODEL_PRICING ||..o{ TOKEN_USAGE_LOGS : "prices"
    CURRENCY_EXCHANGE_RATES ||..o{ TOKEN_USAGE_LOGS : "converts"

    %% Connector Config
    CONNECTOR_GLOBAL_CONFIG ||..o{ CONNECTORS : "enables/disables"

    USERS {
        uuid id PK
        string email UK
        string hashed_password
        string timezone "Europe/Paris"
        string language "fr, en, es, de, it, zh-CN"
        uuid personality_id FK "SET NULL"
        text home_location_encrypted "Fernet"
        boolean memory_enabled "default true"
        boolean voice_enabled "default false"
        datetime last_login
        boolean is_active
        boolean is_verified
    }

    CONNECTORS {
        uuid id PK
        uuid user_id FK
        enum connector_type "google_*, openweathermap, etc."
        enum status "active, inactive, revoked, error"
        jsonb scopes
        text credentials_encrypted
        text preferences_encrypted "Fernet"
    }

    CONVERSATIONS {
        uuid id PK
        uuid user_id FK "unique (1:1)"
        string title
        int message_count
        bigint total_tokens
        datetime deleted_at "soft delete"
    }

    CONVERSATION_MESSAGES {
        uuid id PK
        uuid conversation_id FK
        string role "user, assistant, system"
        text content
        jsonb message_metadata
    }

    TOKEN_USAGE_LOGS {
        uuid id PK
        uuid user_id FK
        string run_id "LangGraph run"
        string node_name "router, planner, response"
        string model_name "gpt-4.1-mini"
        int prompt_tokens
        int completion_tokens
        int cached_tokens
        int cache_write_tokens "nullable, ADR-362"
        int cache_write_extended_tokens "nullable, ADR-362"
        decimal cost_usd
        decimal cost_eur
    }

    MESSAGE_TOKEN_SUMMARY {
        uuid id PK
        uuid user_id FK
        string run_id UK "links to token_usage_logs"
        uuid conversation_id FK
        int total_prompt_tokens
        int total_completion_tokens
        int total_cached_tokens
        decimal total_cost_eur
    }

    USER_STATISTICS {
        uuid id PK
        uuid user_id UK
        bigint total_prompt_tokens "lifetime"
        bigint total_cost_eur "lifetime"
        datetime current_cycle_start
        bigint cycle_prompt_tokens "monthly"
        bigint cycle_cost_eur "monthly"
    }

    LLM_MODEL_PRICING {
        uuid id PK
        string model_name "gpt-4.1-mini, o1-mini"
        decimal input_price_per_1m_tokens
        decimal output_price_per_1m_tokens
        datetime effective_from
        boolean is_active
    }

    PLAN_APPROVALS {
        uuid id PK
        uuid plan_id "ExecutionPlan UUID"
        uuid user_id FK
        uuid conversation_id FK
        jsonb plan_summary
        array strategies_triggered
        string decision "APPROVE, REJECT, EDIT, REPLAN"
        float approval_latency_seconds
    }

    %% Google API Tracking (v6.1)
    USERS ||--o{ GOOGLE_API_USAGE_LOGS : "generates"
    GOOGLE_API_PRICING ||..o{ GOOGLE_API_USAGE_LOGS : "prices"
    MESSAGE_TOKEN_SUMMARY ||--o{ GOOGLE_API_USAGE_LOGS : "links via run_id"

    GOOGLE_API_PRICING {
        uuid id PK
        string api_name "places, routes, geocoding"
        string endpoint
        string sku_name
        decimal cost_per_1000_usd
        datetime effective_from
        boolean is_active
    }

    GOOGLE_API_USAGE_LOGS {
        uuid id PK
        uuid user_id FK
        string run_id "LangGraph run_id"
        string api_name
        string endpoint
        int request_count
        decimal cost_usd
        decimal cost_eur
        boolean cached
    }

    %% MCP Per-User (evolution F2.1)
    USER_MCP_SERVERS {
        uuid id PK
        uuid user_id FK
        string name "unique per user"
        string url "streamable_http only"
        text domain_description "LLM routing"
        string auth_type "none, api_key, bearer, oauth2"
        text credentials_encrypted "Fernet"
        jsonb oauth_metadata "RFC 8414/9728"
        string status "active, inactive, auth_required, error"
        boolean is_enabled
        smallint timeout_seconds "default 30"
        boolean hitl_required "NULL = inherit global"
        jsonb discovered_tools_cache
        jsonb tool_embeddings_cache "OpenAI 1536-dim"
        datetime last_connected_at
        text last_error
    }
```

### Principes de Design

1. **UUID Primary Keys**: Tous les IDs sont UUID v4 (128-bit, globally unique)
2. **Timestamps Automatiques**: `created_at`, `updated_at` via mixins SQLAlchemy
3. **Soft Delete**: `deleted_at IS NULL` identifie les conversations actives ; ce marquage conserve la ligne et ne démontre pas un effacement des données
4. **Audit Trail Immuable**: `AdminAuditLog`, `ConversationAuditLog` sans `updated_at`
5. **JSONB Columns**: Métadonnées flexibles (scopes, metadata, plan_summary)
6. **Temporal Versioning**: LLM pricing avec `effective_from` + `is_active`
7. **Foreign Keys CASCADE**: Suppression en cascade (user → conversations → messages)

---

## Tables Core

### 1. users

**Table principale utilisateurs avec authentification et préférences.**

```sql
CREATE TABLE users (
    -- Primary Key
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    -- Authentication
    email VARCHAR(255) NOT NULL UNIQUE,
    hashed_password VARCHAR(255) NULL,  -- Nullable for OAuth-only users

    -- Profile
    full_name VARCHAR(255) NULL,
    picture_url VARCHAR(2048) NULL,  -- OAuth profile picture (extended to 2048 chars)

    -- Status Flags
    is_active BOOLEAN NOT NULL DEFAULT FALSE,      -- Requires email verification
    is_verified BOOLEAN NOT NULL DEFAULT FALSE,    -- Email verified
    is_superuser BOOLEAN NOT NULL DEFAULT FALSE,   -- Admin privileges

    -- OAuth Integration
    oauth_provider VARCHAR(50) NULL,       -- 'google', 'github', etc.
    oauth_provider_id VARCHAR(255) NULL,   -- Provider's user ID

    -- User Preferences (Phase 5.4 - Multilingual Support)
    timezone VARCHAR(50) NOT NULL DEFAULT 'Europe/Paris',  -- IANA timezone
    language VARCHAR(10) NOT NULL DEFAULT 'fr',            -- ISO 639-1 code

    -- Personality Preference (Phase 6 - Personalities)
    personality_id UUID NULL REFERENCES personalities(id) ON DELETE SET NULL,

    -- Location (Phase 7 - Places)
    home_location_encrypted TEXT NULL,  -- Fernet-encrypted {address, lat, lon, place_id}

    -- Feature Preferences (Phase 7+)
    memory_enabled BOOLEAN NOT NULL DEFAULT TRUE,   -- Long-term memory enabled
    voice_enabled BOOLEAN NOT NULL DEFAULT FALSE,   -- Voice/TTS enabled (opt-in)
    last_login TIMESTAMPTZ NULL,                    -- Last successful login

    -- Timestamps
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Indexes
CREATE UNIQUE INDEX ix_users_email ON users(email);
CREATE INDEX ix_users_oauth_provider ON users(oauth_provider);
CREATE INDEX ix_users_personality_id ON users(personality_id);
```

**Modèle SQLAlchemy:**

```python
# apps/api/src/domains/users/models.py
from sqlalchemy import DateTime, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from src.infrastructure.database.models import BaseModel

class User(BaseModel):
    """
    User model for authentication and profile.
    """
    __tablename__ = "users"

    email: Mapped[str] = mapped_column(
        String(255), unique=True, nullable=False, index=True
    )
    hashed_password: Mapped[str | None] = mapped_column(
        String(255), nullable=True
    )  # Nullable for OAuth-only users

    full_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_active: Mapped[bool] = mapped_column(default=False, nullable=False)
    is_verified: Mapped[bool] = mapped_column(default=False, nullable=False)
    is_superuser: Mapped[bool] = mapped_column(default=False, nullable=False)

    # OAuth fields
    oauth_provider: Mapped[str | None] = mapped_column(String(50), nullable=True)
    oauth_provider_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    picture_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)

    # User preferences (Phase 5.4)
    timezone: Mapped[str] = mapped_column(
        String(50), nullable=False, server_default="Europe/Paris",
    )
    language: Mapped[str] = mapped_column(
        String(10), nullable=False, server_default="fr",
    )

    # Personality preference (Phase 6)
    personality_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("personalities.id", ondelete="SET NULL"),
        nullable=True,
    )

    # Location (Phase 7 - Places)
    home_location_encrypted: Mapped[str | None] = mapped_column(
        Text, nullable=True,
        comment="Fernet-encrypted home location JSON: {address, lat, lon, place_id}",
    )

    # Feature preferences (Phase 7+)
    memory_enabled: Mapped[bool] = mapped_column(
        default=True, nullable=False, server_default="true",
    )
    voice_enabled: Mapped[bool] = mapped_column(
        default=False, nullable=False, server_default="false",
    )
    last_login: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, default=None,
    )

    # Relationships
    personality: Mapped["Personality | None"] = relationship(back_populates="users")
    connectors: Mapped[list["Connector"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    conversations: Mapped[list["Conversation"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
```

**Champs Importants:**

- **email**: Unique constraint pour authentification (index B-Tree)
- **hashed_password**: Bcrypt hash (rounds=12, OWASP 2024)
- **timezone**: IANA timezone (e.g., `Europe/Paris`, `America/New_York`)
- **language**: ISO 639-1 code pour i18n (fr, en, es, de, it, zh-CN)
- **picture_url**: Extended to 2048 chars (OAuth URLs avec paramètres longs)
- **personality_id**: FK vers `personalities` (SET NULL on delete)
- **home_location_encrypted**: Localisation Fernet-encrypted (GDPR compliance)
- **memory_enabled**: Préférence mémoire long-terme (default: true)
- **voice_enabled**: Préférence TTS/voice (default: false, opt-in)
- **last_login**: Timestamp dernière connexion (audit/analytics)
- **lia_voices** (JSONB, nullable, `none_as_null`, ADR-345): the voices LIA speaks with in the chat for this account, kept per voice PROVIDER — `{provider: {male, female}}`, every model of a provider offering the same voices. NULL until the person chooses; a gender left out speaks with the instance's voice. An entry an older release keyed `provider/model` is still read and replaced at the next save. Declared by the `VoicePreferencesColumns` mixin (`src/domains/users/voice_preferences_columns.py`), written as a new mapping by `src/domains/voice/lia_voices.py`, scrubbed by account deletion

**Migration Clé:**

- **2025_10_19_1337**: Extension `picture_url` 500 → 2048 chars
- **2025_10_26_0000**: Ajout `timezone` (default: `Europe/Paris`)
- **2025_11_07_0000**: Ajout `language` (default: `fr`)
- **2025_12_03_0000**: Ajout `personality_id` FK
- **2025_12_12_0000**: Ajout `home_location_encrypted`
- **2025_12_21_0000**: Ajout `memory_enabled` + embedding pricing
- **2025_12_24_0001**: Ajout `voice_enabled`
- **2025_12_27_0001**: Ajout `last_login`
- **2026_10_14_1900** (`4c2e8a6f1d3b`): adds `lia_voices` (nothing backfilled)
- **2026_10_16_1300** (`1ed6c591761a`): `lia_voices` column comment names the per-provider key (no row rewritten)

---

### 2. connectors

**Connexions utilisateur aux services externes (OAuth).**

```sql
CREATE TABLE connectors (
    -- Primary Key
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    -- Foreign Keys
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    oauth_grant_id UUID NULL REFERENCES oauth_grants(id) ON DELETE SET NULL,

    -- Connector Configuration
    connector_type VARCHAR(50) NOT NULL,  -- ENUM: google_gmail, google_contacts, etc.
    status VARCHAR(20) NOT NULL DEFAULT 'active',  -- ENUM: active, inactive, revoked, error

    -- OAuth/API Credentials (encrypted with Fernet)
    scopes JSONB NOT NULL DEFAULT '[]',          -- OAuth scopes granted
    credentials_encrypted TEXT NOT NULL,          -- Encrypted access_token, refresh_token

    -- Metadata
    metadata JSONB NULL,  -- Connector-specific metadata

    -- User Preferences (encrypted)
    preferences_encrypted TEXT NULL,  -- Fernet-encrypted user preferences (calendar names, etc.)

    -- Timestamps
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Indexes
CREATE INDEX ix_connectors_user_id ON connectors(user_id);
CREATE INDEX ix_connectors_connector_type ON connectors(connector_type);
CREATE INDEX ix_connectors_status ON connectors(status);
CREATE INDEX ix_connectors_oauth_grant_id ON connectors(oauth_grant_id);
```

### 2a. oauth_grants

One encrypted Google or Microsoft authorization per LIA user, OAuth client,
and verified provider subject. The unique `(user_id, provider, client_id,
subject)` key distinguishes multiple external accounts even when their display
email changes. `connectors.oauth_grant_id` links logical services to that
authorization. Legacy service credentials keep a null link until the person
explicitly reconnects them together; no migration assumes two old credentials
belong to one provider account. The grant owns refresh token rotation, while
linked connector rows retain synchronized encrypted snapshots for compatibility.
The last linked service removes its grant; disconnecting one service leaves
other links usable. A provider rejection marks linked active services in error;
a temporary network failure preserves their state. The account boundary and
shared consent decision are recorded in
[ADR-302](../architecture/ADR-302-OAuth-Grant-Par-Compte-Et-Consentement-Groupe.md).

**Modèle SQLAlchemy:**

```python
# apps/api/src/domains/connectors/models.py
import enum
from sqlalchemy import Enum, ForeignKey, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

class ConnectorType(str, enum.Enum):
    """Connector type enum."""
    # Google services (OAuth)
    GOOGLE_GMAIL = "google_gmail"
    GOOGLE_CALENDAR = "google_calendar"
    GOOGLE_DRIVE = "google_drive"
    GOOGLE_CONTACTS = "google_contacts"
    GOOGLE_TASKS = "google_tasks"
    GOOGLE_PLACES = "google_places"

    # Microsoft 365 services (OAuth)
    MICROSOFT_OUTLOOK = "microsoft_outlook"
    MICROSOFT_CALENDAR = "microsoft_calendar"
    MICROSOFT_CONTACTS = "microsoft_contacts"
    MICROSOFT_TASKS = "microsoft_tasks"
    MICROSOFT_ONEDRIVE = "microsoft_onedrive"

    # External API services (API Key)
    OPENWEATHERMAP = "openweathermap"
    WIKIPEDIA = "wikipedia"
    PERPLEXITY = "perplexity"

    # Legacy (deprecated)
    GMAIL = "gmail"

    # Future connectors
    SLACK = "slack"
    NOTION = "notion"
    GITHUB = "github"

class ConnectorStatus(str, enum.Enum):
    """Connector status enum."""
    ACTIVE = "active"
    INACTIVE = "inactive"
    REVOKED = "revoked"
    ERROR = "error"

class Connector(BaseModel):
    __tablename__ = "connectors"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    connector_type: Mapped[ConnectorType] = mapped_column(
        Enum(ConnectorType, native_enum=False),
        nullable=False,
        index=True,
    )
    status: Mapped[ConnectorStatus] = mapped_column(
        Enum(ConnectorStatus, native_enum=False),
        nullable=False,
        default=ConnectorStatus.ACTIVE,
    )
    scopes: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    credentials_encrypted: Mapped[str] = mapped_column(Text, nullable=False)
    connector_metadata: Mapped[dict[str, Any] | None] = mapped_column(
        "metadata", JSONB, nullable=True, default=dict
    )
    preferences_encrypted: Mapped[str | None] = mapped_column(
        Text, nullable=True, default=None
    )  # Encrypted user preferences (calendar names, task lists, etc.)

    # Relationships
    user: Mapped["User"] = relationship(back_populates="connectors")
```

**Sécurité:**

- **credentials_encrypted**: Fernet encryption (AES-128-CBC + HMAC-SHA256)
- **preferences_encrypted**: Fernet encryption pour préférences utilisateur
- **scopes**: OAuth scopes array (e.g., `["https://www.googleapis.com/auth/contacts.readonly"]`)
- **Status enum**: Track connector health (active, revoked, error)

**ConnectorType Categories:**

| Category | Types | Auth |
|----------|-------|------|
| **Google OAuth** | google_gmail, google_calendar, google_drive, google_contacts, google_tasks, google_places | OAuth 2.0 |
| **Microsoft OAuth** | microsoft_outlook, microsoft_calendar, microsoft_contacts, microsoft_tasks, microsoft_onedrive | OAuth 2.0 |
| **API Key** | openweathermap, wikipedia, perplexity | API Key |
| **Legacy** | gmail (deprecated → use google_gmail) | OAuth |
| **Future** | slack, notion, github | TBD |

---

### 3. conversations

**Conteneur conversation pour checkpoints LangGraph (1:1 avec user).**

```sql
CREATE TABLE conversations (
    -- Primary Key
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    -- Foreign Keys
    user_id UUID NOT NULL UNIQUE REFERENCES users(id) ON DELETE CASCADE,

    -- Metadata
    title VARCHAR(500) NULL,
    message_count INTEGER NOT NULL DEFAULT 0,
    total_tokens BIGINT NOT NULL DEFAULT 0,

    -- Soft Delete (GDPR Right to Erasure)
    deleted_at TIMESTAMPTZ NULL,

    -- Timestamps
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Indexes
CREATE UNIQUE INDEX ix_conversations_user_id ON conversations(user_id);
CREATE INDEX ix_conversations_deleted_at ON conversations(deleted_at);
CREATE INDEX ix_conversations_user_created ON conversations(user_id, created_at);
```

**Modèle SQLAlchemy:**

```python
# apps/api/src/domains/conversations/models.py
class Conversation(BaseModel):
    """
    User conversation container for LangGraph checkpoints.

    One conversation per user (1:1 mapping via unique user_id).
    Stores conversation metadata and links to checkpoints via thread_id.

    Notes:
        - LangGraph checkpoints stored separately in checkpoints table
        - thread_id in LangGraph = conversation.id for checkpoint retrieval
        - Soft delete pattern: deleted_at IS NULL = active conversation
    """
    __tablename__ = "conversations"

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
        index=True,
    )
    title: Mapped[str | None] = mapped_column(String(500), nullable=True)
    message_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total_tokens: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )

    # Relationships
    user: Mapped["User"] = relationship(back_populates="conversations")
    messages: Mapped[list["ConversationMessage"]] = relationship(
        back_populates="conversation",
        cascade="all, delete-orphan",
        order_by="ConversationMessage.created_at.desc()",
    )
```

**Design Pattern:**

- **1:1 Mapping**: `user_id` unique constraint (un seul conversation active par user)
- **Soft Delete**: `deleted_at IS NULL` pour une conversation active ; la purge physique et les règles de conservation sont des chemins distincts
- **thread_id LangGraph**: `conversation.id` utilisé comme thread_id pour checkpoints

**Migration Clé:**

- **2025_10_24_1949**: Ajout table conversations (Phase 5 persistence)

---

### 4. conversation_messages

**Archive messages pour affichage UI rapide (séparé des checkpoints LangGraph).**

```sql
CREATE TABLE conversation_messages (
    -- Primary Key
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    -- Foreign Keys
    conversation_id UUID NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,

    -- Message Data
    role VARCHAR(20) NOT NULL,  -- 'user', 'assistant', 'system'
    content TEXT NOT NULL,
    message_metadata JSONB NULL,  -- run_id, intention, etc.

    -- Timestamps
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Indexes (history order closed by the id, read backwards for pagination)
CREATE INDEX ix_conversation_messages_conversation_id ON conversation_messages(conversation_id);
CREATE INDEX ix_conversation_messages_history_position
    ON conversation_messages(conversation_id, created_at, id);
```

**Modèle SQLAlchemy:**

```python
class ConversationMessage(BaseModel):
    """
    Message archival for fast UI display.

    Stores individual messages (user/assistant/system) for quick retrieval
    without deserializing LangGraph checkpoints.

    Notes:
        - Separate from LangGraph state for performance
        - Indexed by (conversation_id, created_at, id) for pagination
        - Cascade delete: deleted when conversation is deleted
    """
    __tablename__ = "conversation_messages"

    conversation_id: Mapped[UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    message_metadata: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)

    # Relationship
    conversation: Mapped["Conversation"] = relationship(back_populates="messages")

    __table_args__ = (
        Index(
            "ix_conversation_messages_history_position",
            "conversation_id",
            "created_at",
            "id",
        ),
    )
```

**Performance:**

- **Composite Index**: `(conversation_id, created_at, id)`, lu à rebours, pour pagination rapide
- **Separation of Concerns**: Messages UI séparés des checkpoints LangGraph (évite désérialisation)

---

### 5. connector_global_config

**Configuration globale pour activer/désactiver types de connecteurs (admin).**

```sql
CREATE TABLE connector_global_config (
    -- Primary Key
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    -- Configuration
    connector_type VARCHAR(50) NOT NULL UNIQUE,  -- ENUM: gmail, google_contacts, etc.
    is_enabled BOOLEAN NOT NULL DEFAULT TRUE,
    disabled_reason TEXT NULL,

    -- Timestamps
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Indexes
CREATE UNIQUE INDEX ix_connector_global_config_type ON connector_global_config(connector_type);
```

**Modèle SQLAlchemy:**

```python
class ConnectorGlobalConfig(BaseModel):
    """
    Global configuration for connector types.
    Allows admins to enable/disable connector types for the entire application.
    """
    __tablename__ = "connector_global_config"

    connector_type: Mapped[ConnectorType] = mapped_column(
        Enum(ConnectorType, native_enum=False),
        unique=True,
        nullable=False,
        index=True,
    )
    is_enabled: Mapped[bool] = mapped_column(
        nullable=False,
        default=True,
        server_default="true",
    )
    disabled_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
```

**Cas d'Usage:**

- Désactiver temporairement un connector (maintenance, quota API dépassé)
- Rollout progressif de nouveaux connectors
- Circuit breaker pour problèmes OAuth provider

**Migration Clé:**

- **2025_10_19_1920**: Ajout table connector_global_config (admin control)

---

## Tables Token Tracking

### 6. token_usage_logs

**Audit trail immuable pour token usage per LLM node call.**

```sql
CREATE TABLE token_usage_logs (
    -- Primary Key
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    -- Traceability
    user_id UUID NOT NULL,
    run_id VARCHAR(255) NOT NULL,  -- LangGraph run ID
    node_name VARCHAR(100) NOT NULL,  -- router, planner, response, initiative
    model_name VARCHAR(100) NOT NULL,  -- gpt-4.1-mini, gpt-4-turbo, o1-mini

    -- Token Counts
    prompt_tokens INTEGER NOT NULL DEFAULT 0,
    completion_tokens INTEGER NOT NULL DEFAULT 0,
    cached_tokens INTEGER NOT NULL DEFAULT 0,  -- Prompt caching
    -- Ecritures au cache de prompt (ADR-362) : la part du prompt ecrite, et celle
    -- ecrite pour la duree etendue (Claude : une heure, facturee 2x). Nullables :
    -- une ligne anterieure se lit « inconnu », pas « zero ».
    cache_write_tokens INTEGER,
    cache_write_extended_tokens INTEGER,

    -- Cost Tracking (6 decimals for precision)
    cost_usd NUMERIC(10, 6) NOT NULL DEFAULT 0.0,
    cost_eur NUMERIC(10, 6) NOT NULL DEFAULT 0.0,
    usd_to_eur_rate NUMERIC(10, 6) NOT NULL DEFAULT 1.0,

    -- Parametres de l'inference (ADR-263, lot 7) : lus dans ce que LangChain a
    -- REELLEMENT envoye (`invocation_params`), jamais dans la configuration --
    -- une valeur configuree n'est pas une valeur transmise. Tous nullables :
    -- un appel anterieur au lot, ou un fournisseur qui n'expose rien, se lit
    -- « inconnu » plutot que « par defaut ».
    provider VARCHAR(50),               -- famille normalisee, pas la graphie du SDK
    temperature DOUBLE PRECISION,
    top_p DOUBLE PRECISION,
    max_output_tokens INTEGER,          -- le plafond de sortie, quel que soit son nom chez le fournisseur
    reasoning_level VARCHAR(20),        -- vocabulaire de l'echelle ADR-245, jamais une graphie fournisseur
    reasoning_budget_tokens INTEGER,
    params_digest VARCHAR(64),          -- empreinte du RESTE, sur LISTE BLANCHE : un registre est
                                        -- le dernier endroit ou une cle d'API devrait atterrir

    -- Timestamps
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Indexes
CREATE INDEX ix_token_usage_logs_user_id ON token_usage_logs(user_id);
CREATE INDEX ix_token_usage_logs_run_id ON token_usage_logs(run_id);
CREATE INDEX ix_token_usage_logs_node_name ON token_usage_logs(node_name);
CREATE INDEX ix_token_usage_logs_user_created ON token_usage_logs(user_id, created_at);
```

**Modèle SQLAlchemy:**

```python
# apps/api/src/domains/chat/models.py
class TokenUsageLog(BaseModel):
    """
    Audit trail for token usage per LLM node call.

    Immutable logs for detailed tracking and billing verification.
    One record per LLM call (node execution).
    """
    __tablename__ = "token_usage_logs"

    user_id: Mapped[UUID] = mapped_column(index=True)
    run_id: Mapped[str] = mapped_column(String(255), index=True, nullable=False)
    node_name: Mapped[str] = mapped_column(String(100))
    model_name: Mapped[str] = mapped_column(String(100))

    # Token counts
    prompt_tokens: Mapped[int] = mapped_column(Integer, default=0)
    completion_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cached_tokens: Mapped[int] = mapped_column(Integer, default=0)

    # Cost tracking (6 decimals)
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(10, 6), default=Decimal("0.0"))
    cost_eur: Mapped[Decimal] = mapped_column(Numeric(10, 6), default=Decimal("0.0"))
    usd_to_eur_rate: Mapped[Decimal] = mapped_column(Numeric(10, 6), default=Decimal("1.0"))

    __table_args__ = (
        Index("ix_token_usage_logs_user_created", "user_id", "created_at"),
        Index("ix_token_usage_logs_node_name", "node_name"),
    )
```

**Champs Importants:**

- **run_id**: LangGraph run UUID (lien vers `message_token_summary`)
- **node_name**: Traçabilité par node (router, planner, response, initiative)
- **cached_tokens**: OpenAI prompt caching (coût réduit 90%)
- **cost_usd/cost_eur**: Coût calculé au moment de l'appel (immuable, audit)
- **usd_to_eur_rate**: Exchange rate utilisé (pour vérification audit)

**Indexes Performance:**

- `(user_id, created_at)`: Analytics lifetime user
- `run_id`: Jointure avec `message_token_summary`
- `node_name`: Analytics par node type

**Migration Clé:**

- **2025_10_23_2308**: Création table `token_usage_logs`
- **2025_10_23_2320**: Increase cost precision to 6 decimals (0.000001 precision)
- **2025_10_25_0032**: Ajout `run_id` column (traceability)

---

### 7. message_token_summary

**Résumé tokens par message utilisateur (agrégation de tous les nodes).**

```sql
CREATE TABLE message_token_summary (
    -- Primary Key
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    -- Traceability
    user_id UUID NOT NULL,
    session_id VARCHAR(255) NOT NULL,
    run_id VARCHAR(255) NOT NULL UNIQUE,  -- Links to token_usage_logs
    conversation_id UUID NULL REFERENCES conversations(id) ON DELETE SET NULL,

    -- Sub-agent cost attribution (F6)
    parent_run_id VARCHAR(255) NULL,  -- Parent run_id for sub-agent background executions

    -- Aggregated Token Counts
    total_prompt_tokens INTEGER NOT NULL DEFAULT 0,
    total_completion_tokens INTEGER NOT NULL DEFAULT 0,
    total_cached_tokens INTEGER NOT NULL DEFAULT 0,

    -- Total Cost (LLM only; Google API cost tracked separately)
    total_cost_eur NUMERIC(10, 6) NOT NULL DEFAULT 0.0,

    -- Google API Cost (Routes, Places, Geocoding, etc.)
    google_api_requests INTEGER NOT NULL DEFAULT 0,
    google_api_cost_eur NUMERIC(10, 6) NOT NULL DEFAULT 0.0,

    -- Timestamps
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Indexes
CREATE UNIQUE INDEX ix_message_token_summary_run_id ON message_token_summary(run_id);
CREATE INDEX ix_message_token_summary_user_id ON message_token_summary(user_id);
CREATE INDEX ix_message_token_summary_session_id ON message_token_summary(session_id);
CREATE INDEX ix_message_token_summary_conversation_id ON message_token_summary(conversation_id);
CREATE INDEX ix_message_token_summary_user_created ON message_token_summary(user_id, created_at);
CREATE INDEX ix_message_token_summary_parent_run_id ON message_token_summary(parent_run_id)
    WHERE parent_run_id IS NOT NULL;
```

**Modèle SQLAlchemy:**

```python
class MessageTokenSummary(BaseModel):
    """
    Aggregated token usage per user message (SSE request).

    One record per chat message, aggregating all LLM nodes called.
    Links to user, session, conversation, and LangGraph run_id for traceability.

    For detailed per-node/per-model breakdown, JOIN with token_usage_logs via run_id.
    """
    __tablename__ = "message_token_summary"

    user_id: Mapped[UUID] = mapped_column(index=True)
    session_id: Mapped[str] = mapped_column(String(255), index=True)
    run_id: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    conversation_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("conversations.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    # Sub-agent cost attribution (F6): links background sub-agent run to parent turn
    parent_run_id: Mapped[str | None] = mapped_column(String(255), nullable=True)

    # Aggregated token counts
    total_prompt_tokens: Mapped[int] = mapped_column(Integer, default=0)
    total_completion_tokens: Mapped[int] = mapped_column(Integer, default=0)
    total_cached_tokens: Mapped[int] = mapped_column(Integer, default=0)

    # Total LLM cost (Google API cost tracked separately)
    total_cost_eur: Mapped[Decimal] = mapped_column(Numeric(10, 6), default=Decimal("0.0"))

    # Google API cost (Routes, Places, Geocoding, Static Maps)
    google_api_requests: Mapped[int] = mapped_column(Integer, default=0)
    google_api_cost_eur: Mapped[Decimal] = mapped_column(Numeric(10, 6), default=Decimal("0.0"))

    __table_args__ = (
        Index("ix_message_token_summary_user_created", "user_id", "created_at"),
    )
```

**Design Pattern:**

- **run_id UNIQUE**: Un seul summary par message (clé naturelle)
- **Aggregation**: SUM de tous les `token_usage_logs` avec même `run_id`
- **Drill-Down**: Jointure avec `token_usage_logs` pour breakdown par node/model
- **parent_run_id**: Attribution de coûts pour les sous-agents (F6) — relie un run de sous-agent background au tour parent qui l'a déclenché
- **Cost Display**: Le total affiché à l'utilisateur combine `total_cost_eur` (LLM) + `google_api_cost_eur` (Google) au niveau service

**Query Exemple:**

```sql
-- Get message summary with per-node breakdown
SELECT
    mts.run_id,
    mts.total_cost_eur,
    tul.node_name,
    tul.model_name,
    tul.prompt_tokens,
    tul.cost_eur
FROM message_token_summary mts
JOIN token_usage_logs tul ON tul.run_id = mts.run_id
WHERE mts.user_id = :user_id
ORDER BY mts.created_at DESC, tul.created_at;
```

---

### 8. user_statistics

**Cache pré-calculé pour statistiques utilisateur (évite SUM() sur millions de lignes).**

```sql
CREATE TABLE user_statistics (
    -- Primary Key
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    -- User Reference (unique)
    user_id UUID NOT NULL UNIQUE,

    -- Lifetime Totals
    total_prompt_tokens BIGINT NOT NULL DEFAULT 0,
    total_completion_tokens BIGINT NOT NULL DEFAULT 0,
    total_cached_tokens BIGINT NOT NULL DEFAULT 0,
    total_cost_eur NUMERIC(12, 6) NOT NULL DEFAULT 0.0,
    total_messages BIGINT NOT NULL DEFAULT 0,

    -- Current Billing Cycle (monthly from signup date)
    current_cycle_start TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    cycle_prompt_tokens BIGINT NOT NULL DEFAULT 0,
    cycle_completion_tokens BIGINT NOT NULL DEFAULT 0,
    cycle_cached_tokens BIGINT NOT NULL DEFAULT 0,
    cycle_cost_eur NUMERIC(12, 6) NOT NULL DEFAULT 0.0,
    cycle_messages BIGINT NOT NULL DEFAULT 0,

    -- Timestamps
    last_updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Indexes
CREATE UNIQUE INDEX ix_user_statistics_user_id ON user_statistics(user_id);
```

**Modèle SQLAlchemy:**

```python
class UserStatistics(BaseModel):
    """
    Pre-calculated user statistics cache for dashboard.

    Avoids expensive SUM() queries on millions of rows.
    Updated incrementally after each message.
    """
    __tablename__ = "user_statistics"

    user_id: Mapped[UUID] = mapped_column(unique=True, index=True)

    # Lifetime totals
    total_prompt_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    total_completion_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    total_cached_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    total_cost_eur: Mapped[Decimal] = mapped_column(Numeric(12, 6), default=Decimal("0.0"))
    total_messages: Mapped[int] = mapped_column(BigInteger, default=0)

    # Current billing cycle
    current_cycle_start: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        nullable=False,
    )
    cycle_prompt_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    cycle_completion_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    cycle_cached_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    cycle_cost_eur: Mapped[Decimal] = mapped_column(Numeric(12, 6), default=Decimal("0.0"))
    cycle_messages: Mapped[int] = mapped_column(BigInteger, default=0)

    last_updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
        nullable=False,
    )
```

**Performance Pattern:**

- **Incremental Update**: `UPDATE user_statistics SET total_cost_eur = total_cost_eur + :new_cost`
- **Évite Full Scan**: Pas de `SUM(cost_eur) FROM token_usage_logs WHERE user_id = :id`
- **Billing Cycle**: Reset automatique chaque mois (scheduler)

**Update Example:**

```python
# Incremental update after message
await session.execute(
    update(UserStatistics)
    .where(UserStatistics.user_id == user_id)
    .values(
        total_cost_eur=UserStatistics.total_cost_eur + new_cost,
        cycle_cost_eur=UserStatistics.cycle_cost_eur + new_cost,
        total_messages=UserStatistics.total_messages + 1,
        cycle_messages=UserStatistics.cycle_messages + 1,
    )
)
```

---

## Tables LLM Pricing

### 9. llm_models

**Catalogue LLM (chat) — source de vérité unique pour les capacités et le provider de chaque modèle.** Ajoutée en v1.19.0 ([ADR-078](../architecture/ADR-078-LLM-Catalogue-DB-Source-Of-Truth.md)) pour remplacer les constantes Python figées (`FALLBACK_PROFILES` ~750 lignes, `REASONING_MODELS_PATTERN`).

```sql
CREATE TABLE llm_models (
    -- Primary Key
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    -- Identity
    model_name VARCHAR(100) NOT NULL UNIQUE,  -- 'gpt-4.1-mini', 'claude-sonnet-4-5', …
    provider llm_provider_enum NOT NULL,      -- LLMProviderEnum (domains/llm/models.py): openai|anthropic|deepseek|perplexity|ollama|gemini|qwen|elevenlabs|edge|typesafe|fishaudio

    -- Capabilities (8 columns)
    max_input_tokens INTEGER NOT NULL,
    max_output_tokens INTEGER NOT NULL,
    supports_tools BOOLEAN NOT NULL DEFAULT TRUE,
    supports_structured_output BOOLEAN NOT NULL DEFAULT TRUE,
    supports_strict_mode BOOLEAN NOT NULL DEFAULT FALSE,
    supports_streaming BOOLEAN NOT NULL DEFAULT TRUE,
    supports_vision BOOLEAN NOT NULL DEFAULT FALSE,
    -- ADR-404 — how many tools the model takes, declared, never imported
    supports_deferred_tools BOOLEAN NOT NULL DEFAULT FALSE,
    max_tools INTEGER CHECK (max_tools IS NULL OR max_tools > 0),  -- NULL = no known ceiling
    is_reasoning_model BOOLEAN NOT NULL DEFAULT FALSE,

    -- Lifecycle
    is_active BOOLEAN NOT NULL DEFAULT TRUE,  -- temporal versioning (deactivated = historical)

    -- Timestamps
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX ix_llm_models_provider ON llm_models(provider);
CREATE INDEX ix_llm_models_is_active ON llm_models(is_active);
```

**Modèle SQLAlchemy** : `LLMModel` (`apps/api/src/domains/llm/models.py`) hérite de `UUIDMixin` + `TimestampMixin`, expose une relation `pricings: Mapped[list[LLMModelPricing]]` (`lazy="raise"`, `cascade="all, delete-orphan"` désactivé pour respecter le `RESTRICT` côté FK pricing).

**Cache en mémoire** : `ModelCapabilitiesCache` (singleton, `apps/api/src/infrastructure/llm/model_capabilities_cache.py`) charge la table au boot, expose `get(model_name)` et `is_reasoning_model(model_name)` en O(1). Invalidé cross-worker via Redis Pub/Sub (ADR-063).

**Migration Clé** :
- **2026_05_05_0001** (`llm_models_schema`) : crée la table, ajoute les colonnes nullables sur `llm_model_pricing`/`image_generation_pricing`
- **2026_05_05_0002** (`llm_models_backfill`) : insère 47 modèles depuis `MODELS_DATA` figé, backfill `model_id` via JOIN sur `model_name`
- **2026_05_05_0003** (`llm_models_constraints`) : flip NOT NULL, drop legacy `llm_model_pricing.model_name`, contrainte unique composite
- **2026_10_14_1000** (`cec87eda4868`, ADR-345): adds the `fishaudio` value to `llm_provider_enum`, committed in its own autocommit block so the catalogue migration that follows (`a9326a120b55`, Fish Audio speech and transcription rows) can use it; the downgrade keeps the label, as for `typesafe`

---

### 9-bis. llm_model_pricing

**Pricing LLM avec temporal versioning (effective_from + is_active).** Refactorée en v1.19.0 : la colonne `model_name` est supprimée au profit d'une FK `model_id` sur `llm_models`. Cela garantit qu'un prix ne peut pas référencer un modèle inexistant et permet aux capacités d'évoluer indépendamment des prix.

```sql
CREATE TABLE llm_model_pricing (
    -- Primary Key
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    -- FK to catalogue (replaces the legacy model_name column dropped in v1.19.0)
    model_id UUID NOT NULL REFERENCES llm_models(id) ON DELETE RESTRICT,

    -- Pricing (USD per 1 million tokens, 6 decimals precision)
    input_price_per_1m_tokens NUMERIC(10, 6) NOT NULL,
    cached_input_price_per_1m_tokens NUMERIC(10, 6) NULL,  -- NULL if not supported
    output_price_per_1m_tokens NUMERIC(10, 6) NOT NULL,

    -- UTC time-slot tariff (ADR-223, 2026-08-17) — optional windowed pricing
    -- (DeepSeek peak/off-peak): list of {start_utc, end_utc, 3 unit prices,
    -- optional weekdays}, [start,end) at minute granularity, wraps midnight,
    -- non-overlapping on the week. weekdays = ISO days (1 = Monday) of the UTC
    -- day a window starts on; absent = every day (ADR-223 amendment 2026-09-23).
    -- NULL/[] = flat pricing (base columns apply 24/7).
    time_slots JSONB NULL,

    -- Temporal Versioning
    effective_from TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,

    -- Timestamps
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    -- Constraints
    CONSTRAINT uq_pricing_model_effective UNIQUE (model_id, effective_from)
);

-- Indexes
CREATE INDEX ix_llm_model_pricing_model_id ON llm_model_pricing(model_id);
CREATE INDEX ix_llm_model_pricing_is_active ON llm_model_pricing(is_active);

-- ADR-228 (2026-08-19) — "the" active tariff is an invariant, not a convention.
-- Measured before it existed: 96 of 114 active models carried 2 or 3 active rows.
-- Historisation unaffected: get_model_price_at_date orders by effective_from and
-- ignores is_active, so the index constrains the current row only.
CREATE UNIQUE INDEX uq_llm_model_pricing_active
    ON llm_model_pricing(model_id) WHERE is_active;
```

**Modèle SQLAlchemy** : `LLMModelPricing` (`apps/api/src/domains/llm/models.py`) avec `model: Mapped[LLMModel]` (relation back-populated, `lazy="raise"`).

**Temporal Versioning Pattern :**

```sql
-- Get current active pricing for gpt-4.1-mini (joining through the catalogue)
SELECT p.*
FROM llm_model_pricing p
JOIN llm_models m ON m.id = p.model_id
WHERE m.model_name = 'gpt-4.1-mini'
  AND p.is_active = TRUE
  AND p.effective_from <= CURRENT_TIMESTAMP
ORDER BY p.effective_from DESC, p.id DESC   -- deterministic: never rely on
LIMIT 1;                                     -- physical row order (ADR-228)
```

**Migration Clé:**

- **2025_10_20_1808**: Création table `llm_model_pricing` (legacy schema with model_name column)
- **2025_11_04_0001**: Multi-provider support
- **2025_11_05_1500**: Seed OpenAI pricing
- **2026_05_05_0001/2/3** (v1.19.0, [ADR-078](../architecture/ADR-078-LLM-Catalogue-DB-Source-Of-Truth.md)): refactor en FK `model_id`, drop `model_name`, contrainte unique composite `(model_id, effective_from)`

---

### 10. currency_exchange_rates

**Taux de change pour conversion USD → EUR (avec temporal versioning).**

```sql
CREATE TABLE currency_exchange_rates (
    -- Primary Key
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    -- Currency Pair
    from_currency VARCHAR(3) NOT NULL,  -- ISO 4217 (e.g., 'USD')
    to_currency VARCHAR(3) NOT NULL,    -- ISO 4217 (e.g., 'EUR')

    -- Exchange Rate (6 decimals precision)
    rate NUMERIC(10, 6) NOT NULL,  -- 1 from_currency = rate to_currency

    -- Temporal Versioning
    effective_from TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,

    -- Timestamps
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    -- Constraints
    CONSTRAINT uq_currency_pair_effective_from
        UNIQUE (from_currency, to_currency, effective_from)
);

-- Indexes
CREATE INDEX ix_currency_exchange_rates_from_currency ON currency_exchange_rates(from_currency);
CREATE INDEX ix_currency_exchange_rates_to_currency ON currency_exchange_rates(to_currency);

-- ADR-228 (2026-08-19) — one active rate per currency pair. The duplicates came
-- from a scheduler that inserted without deactivating; both writers now go
-- through domains/llm/currency_rates.py::replace_active_rate.
CREATE UNIQUE INDEX uq_currency_rate_active
    ON currency_exchange_rates(from_currency, to_currency) WHERE is_active;
CREATE INDEX ix_currency_exchange_rates_is_active ON currency_exchange_rates(is_active);
CREATE INDEX ix_currency_exchange_rates_active_lookup
    ON currency_exchange_rates(from_currency, to_currency, is_active);
```

**Modèle SQLAlchemy:**

```python
class CurrencyExchangeRate(Base, TimestampMixin):
    """
    Currency exchange rates for cost conversion.

    Supports temporal versioning through effective_from and is_active.

    Example:
        USD -> EUR: rate = 0.95 (1 USD = 0.95 EUR)
    """
    __tablename__ = "currency_exchange_rates"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        nullable=False,
    )

    from_currency: Mapped[str] = mapped_column(
        String(3),
        nullable=False,
        index=True,
        comment="Source currency code (ISO 4217, e.g., 'USD')",
    )

    to_currency: Mapped[str] = mapped_column(
        String(3),
        nullable=False,
        index=True,
        comment="Target currency code (ISO 4217, e.g., 'EUR')",
    )

    rate: Mapped[Decimal] = mapped_column(
        DECIMAL(10, 6),
        nullable=False,
        comment="Exchange rate (1 from_currency = rate to_currency)",
    )

    effective_from: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
        comment="Date from which this rate is effective",
    )

    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        index=True,
        comment="Whether this rate entry is currently active",
    )

    __table_args__ = (
        UniqueConstraint(
            "from_currency",
            "to_currency",
            "effective_from",
            name="uq_currency_pair_effective_from",
        ),
        Index(
            "ix_currency_exchange_rates_active_lookup",
            "from_currency",
            "to_currency",
            "is_active",
        ),
    )
```

**Update Pattern (Scheduler):**

```python
# Daily scheduler: Fetch USD/EUR from API and insert new rate
from src.infrastructure.external.currency_api import get_exchange_rate

async def update_currency_rates():
    """Daily scheduler job to update exchange rates."""
    rate = await get_exchange_rate("USD", "EUR")

    # Deactivate old rate
    await session.execute(
        update(CurrencyExchangeRate)
        .where(
            CurrencyExchangeRate.from_currency == "USD",
            CurrencyExchangeRate.to_currency == "EUR",
            CurrencyExchangeRate.is_active == True
        )
        .values(is_active=False)
    )

    # Insert new rate
    new_rate = CurrencyExchangeRate(
        from_currency="USD",
        to_currency="EUR",
        rate=Decimal(str(rate)),
        effective_from=datetime.now(UTC),
        is_active=True,
    )
    session.add(new_rate)
```

---

## Tables Google API (v6.1)

> **Nouveau domaine** ajouté en v6.1 pour le suivi des coûts Google Maps Platform.

### 11. google_api_pricing

**Tarification des endpoints Google Maps Platform avec temporal versioning.**

```sql
CREATE TABLE google_api_pricing (
    -- Primary Key
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    -- API Identification
    api_name VARCHAR(50) NOT NULL,     -- 'places', 'routes', 'geocoding', 'static_maps'
    endpoint VARCHAR(100) NOT NULL,     -- '/places:searchText', '/geocode/json', etc.
    sku_name VARCHAR(100) NOT NULL,     -- 'Text Search Pro', 'Geocoding', etc.

    -- Pricing (USD per 1000 requests, 4 decimals precision)
    cost_per_1000_usd NUMERIC(10, 4) NOT NULL,

    -- Temporal Versioning
    effective_from TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,

    -- Timestamps
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Indexes
CREATE INDEX ix_google_api_pricing_api_name ON google_api_pricing(api_name);
CREATE INDEX ix_google_api_pricing_endpoint ON google_api_pricing(endpoint);
CREATE INDEX ix_google_api_pricing_is_active ON google_api_pricing(is_active);
CREATE INDEX ix_google_api_pricing_lookup ON google_api_pricing(api_name, endpoint, is_active);
```

**Modèle SQLAlchemy:**

```python
# apps/api/src/domains/google_api/models.py
class GoogleApiPricing(BaseModel):
    """
    Pricing configuration for Google API endpoints.

    Stores cost per 1000 requests for each Google Maps Platform API endpoint.
    Supports versioning through effective_from and is_active flags.

    Example:
        Places API - Text Search:
            api_name = 'places'
            endpoint = '/places:searchText'
            sku_name = 'Text Search Pro'
            cost_per_1000_usd = 32.0000
    """
    __tablename__ = "google_api_pricing"

    # API identification
    api_name: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        index=True,
    )
    endpoint: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        index=True,
    )
    sku_name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    # Pricing
    cost_per_1000_usd: Mapped[Decimal] = mapped_column(
        Numeric(10, 4),
        nullable=False,
    )

    # Validity
    effective_from: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        index=True,
    )

    __table_args__ = (
        Index(
            "ix_google_api_pricing_lookup",
            "api_name",
            "endpoint",
            "is_active",
        ),
    )
```

**Seed Data:** `infrastructure/database/seeds/google_api_pricing_seed.sql` is the
authority (carried to upgraded instances by migration, one row per tracked endpoint
including the SKU-tier suffixes, held by `test_google_api_pricing_seed_guard.py`); the
rates are not restated here, since a copy drifts (the one that stood here still showed
the Places Pro prices corrected on 2026-08-21). A billed call's cost is stored with it
in `google_api_usage_logs`, whose `request_count` carries the billable events (a Route
Matrix is billed per element returned).

**Pricing Lookup Query:**

```sql
-- Get current active pricing for a specific endpoint
SELECT * FROM google_api_pricing
WHERE api_name = 'places'
  AND endpoint = '/places:searchText'
  AND is_active = TRUE
ORDER BY effective_from DESC
LIMIT 1;
```

---

### 12. google_api_usage_logs

**Audit trail des appels Google API (immutable, par pattern TokenUsageLog).**

```sql
CREATE TABLE google_api_usage_logs (
    -- Primary Key
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    -- Foreign Keys
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,

    -- Tracking Linkage
    run_id VARCHAR(255) NOT NULL,  -- LangGraph run_id or synthetic ID

    -- API Identification
    api_name VARCHAR(50) NOT NULL,     -- 'places', 'routes', etc.
    endpoint VARCHAR(100) NOT NULL,     -- '/places:searchText', etc.

    -- Usage Metrics
    request_count INTEGER NOT NULL DEFAULT 1,

    -- Cost Tracking (6 decimals precision)
    cost_usd NUMERIC(10, 6) NOT NULL,
    cost_eur NUMERIC(10, 6) NOT NULL,
    usd_to_eur_rate NUMERIC(10, 6) NOT NULL,

    -- Cache Indicator
    cached BOOLEAN NOT NULL DEFAULT FALSE,

    -- Timestamps
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Indexes
CREATE INDEX ix_google_api_usage_logs_user_id ON google_api_usage_logs(user_id);
CREATE INDEX ix_google_api_usage_logs_run_id ON google_api_usage_logs(run_id);
CREATE INDEX ix_google_api_usage_user_date ON google_api_usage_logs(user_id, created_at);
```

**Modèle SQLAlchemy:**

```python
# apps/api/src/domains/google_api/models.py
class GoogleApiUsageLog(BaseModel):
    """
    Audit trail for Google API calls.

    Records each billable Google API call for cost tracking and user billing.
    Follows TokenUsageLog pattern for consistency (immutable audit records).

    Attributes:
        user_id: User who made the API call
        run_id: LangGraph run ID (links to MessageTokenSummary), or synthetic ID
        api_name: API identifier (places, routes, geocoding, static_maps)
        endpoint: Endpoint called
        request_count: Number of requests (usually 1, can be batch)
        cost_usd: Cost in USD for this call
        cost_eur: Cost in EUR for this call
        usd_to_eur_rate: Exchange rate used for conversion (for audit)
        cached: Whether result was served from cache (no cost)
    """
    __tablename__ = "google_api_usage_logs"

    # Foreign keys
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    # Tracking linkage
    run_id: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        index=True,
    )

    # API identification
    api_name: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
    )
    endpoint: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    # Usage metrics
    request_count: Mapped[int] = mapped_column(
        nullable=False,
        default=1,
    )

    # Cost tracking
    cost_usd: Mapped[Decimal] = mapped_column(
        Numeric(10, 6),
        nullable=False,
    )
    cost_eur: Mapped[Decimal] = mapped_column(
        Numeric(10, 6),
        nullable=False,
    )
    usd_to_eur_rate: Mapped[Decimal] = mapped_column(
        Numeric(10, 6),
        nullable=False,
    )

    # Cache indicator
    cached: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
    )

    __table_args__ = (
        Index(
            "ix_google_api_usage_user_date",
            "user_id",
            "created_at",
        ),
    )
```

**Usage Query Examples:**

```sql
-- Get user's Google API costs for a date range
SELECT
    api_name,
    endpoint,
    SUM(request_count) as total_requests,
    SUM(cost_eur) as total_cost_eur
FROM google_api_usage_logs
WHERE user_id = :user_id
  AND created_at >= :start_date
  AND created_at <= :end_date
GROUP BY api_name, endpoint
ORDER BY total_cost_eur DESC;

-- Get costs for a specific LangGraph run
SELECT * FROM google_api_usage_logs
WHERE run_id = :run_id
ORDER BY created_at;
```

**Migration Clé:**

- **2026_02_04_0001**: Création tables `google_api_pricing` et `google_api_usage_logs`, colonnes `message_token_summary`, colonnes `user_statistics`, seed pricing data

---

## Tables HITL

### 13. plan_approvals

**Audit trail pour approbations plan-level HITL (Phase 8).**

> ⚠️ **Table vestigiale (2026-07)** : son writer (`ApprovalEvaluator`) a été supprimé en
> v1.21.16 et l'`approval_gate_node` est un pass-through auto-approve — plus aucune
> écriture applicative. La table subsiste en base (historique).

```sql
CREATE TABLE plan_approvals (
    -- Primary Key
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    -- Plan Reference
    plan_id UUID NOT NULL,  -- ExecutionPlan UUID

    -- Foreign Keys
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    conversation_id UUID NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,

    -- Plan Metadata
    plan_summary JSONB NOT NULL,  -- Plan steps, costs, tools, classifications
    strategies_triggered VARCHAR[] NOT NULL DEFAULT '{}',  -- ['ManifestBased', 'CostThreshold']

    -- Decision
    decision VARCHAR(20) NOT NULL,  -- 'APPROVE', 'REJECT', 'EDIT', 'REPLAN'
    decision_timestamp TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    modifications JSONB NULL,  -- Plan modifications (for EDIT decisions)
    rejection_reason TEXT NULL,  -- Rejection reason (for REJECT decisions)

    -- Metrics
    approval_latency_seconds FLOAT NULL,  -- Time from request to decision

    -- Timestamps
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Indexes
CREATE INDEX ix_plan_approvals_user_id ON plan_approvals(user_id);
CREATE INDEX ix_plan_approvals_conversation_id ON plan_approvals(conversation_id);
CREATE INDEX ix_plan_approvals_decision ON plan_approvals(decision);
CREATE INDEX ix_plan_approvals_decision_timestamp ON plan_approvals(decision_timestamp);
CREATE INDEX ix_plan_approvals_user_decision_timestamp
    ON plan_approvals(user_id, decision, decision_timestamp);
```

**Contexte Phase 8:**

- **Migration Architecture**: Tool-level HITL → Plan-level HITL
- **Problème Résolu**: Mid-execution interrupts causaient rollback complexe
- **Nouvelle Approche**: Présentation plan AVANT exécution, validation préalable

**Modèle (Non-Explicit dans Code - Table Pure Audit):**

La table `plan_approvals` n'a pas de modèle SQLAlchemy explicite car elle est utilisée uniquement pour audit trail. Les insertions sont faites via raw SQL dans le service HITL.

**Insertion Exemple:**

```python
# historique — le writer ApprovalEvaluator a été supprimé en v1.21.16 ; la table plan_approvals subsiste
async def record_approval_decision(
    plan_id: UUID,
    user_id: UUID,
    conversation_id: UUID,
    plan_summary: dict,
    strategies: list[str],
    decision: str,
    approval_latency: float,
    modifications: dict | None = None,
    rejection_reason: str | None = None,
):
    """Record plan approval decision to audit trail."""
    await session.execute(
        text("""
            INSERT INTO plan_approvals (
                plan_id, user_id, conversation_id,
                plan_summary, strategies_triggered,
                decision, decision_timestamp,
                modifications, rejection_reason,
                approval_latency_seconds
            ) VALUES (
                :plan_id, :user_id, :conversation_id,
                :plan_summary::jsonb, :strategies::varchar[],
                :decision, CURRENT_TIMESTAMP,
                :modifications::jsonb, :rejection_reason,
                :approval_latency
            )
        """),
        {
            "plan_id": plan_id,
            "user_id": user_id,
            "conversation_id": conversation_id,
            "plan_summary": json.dumps(plan_summary),
            "strategies": strategies,
            "decision": decision,
            "modifications": json.dumps(modifications) if modifications else None,
            "rejection_reason": rejection_reason,
            "approval_latency": approval_latency,
        }
    )
```

**Analytics Queries:**

```sql
-- Approval rate by user
SELECT
    user_id,
    COUNT(*) as total_plans,
    SUM(CASE WHEN decision = 'APPROVE' THEN 1 ELSE 0 END) as approved,
    AVG(approval_latency_seconds) as avg_latency
FROM plan_approvals
GROUP BY user_id;

-- Most rejected strategies
SELECT
    unnest(strategies_triggered) as strategy,
    COUNT(*) as rejection_count
FROM plan_approvals
WHERE decision = 'REJECT'
GROUP BY strategy
ORDER BY rejection_count DESC;
```

**Migration Clé:**

- **2025_11_09_1600**: Création table `plan_approvals` (Phase 8 HITL)

---

## Tables Personalities

### 14. personalities

**Configuration personnalités LLM avec instructions prompt.**

```sql
CREATE TABLE personalities (
    -- Primary Key
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    -- Configuration
    code VARCHAR(50) NOT NULL UNIQUE,  -- 'enthusiastic', 'professor', 'concise'
    emoji VARCHAR(10) NOT NULL,         -- Display emoji (e.g., '🔥', '🎓')
    is_default BOOLEAN NOT NULL DEFAULT FALSE,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    sort_order INTEGER NOT NULL DEFAULT 0,
    prompt_instruction TEXT NOT NULL,   -- Injected into {personnalite} placeholder

    -- Timestamps
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Indexes
CREATE UNIQUE INDEX ix_personalities_code ON personalities(code);
CREATE INDEX ix_personalities_is_active ON personalities(is_active);
```

**Modèle SQLAlchemy:**

```python
# apps/api/src/domains/personalities/models.py
class Personality(BaseModel):
    """
    LLM personality configuration.

    Defines the behavior and tone of the LLM assistant through
    prompt instructions. Each personality has localized translations
    for user-facing title and description.
    """
    __tablename__ = "personalities"

    code: Mapped[str] = mapped_column(String(50), unique=True, nullable=False, index=True)
    emoji: Mapped[str] = mapped_column(String(10), nullable=False)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    prompt_instruction: Mapped[str] = mapped_column(Text, nullable=False)

    # Relationships
    translations: Mapped[list["PersonalityTranslation"]] = relationship(
        back_populates="personality",
        cascade="all, delete-orphan",
        lazy="selectin",
    )
    users: Mapped[list["User"]] = relationship(
        back_populates="personality",
        foreign_keys="User.personality_id",
    )
```

**Champs Importants:**

- **code**: Identifiant unique (e.g., `enthusiastic`, `professor`, `concise`)
- **emoji**: Emoji affiché dans l'UI
- **is_default**: Une seule personnalité par défaut pour nouveaux utilisateurs
- **prompt_instruction**: Instructions LLM injectées dans le placeholder `{personnalite}`

---

### 15. personality_translations

**Traductions localisées pour les personnalités (i18n).**

```sql
CREATE TABLE personality_translations (
    -- Primary Key
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    -- Foreign Keys
    personality_id UUID NOT NULL REFERENCES personalities(id) ON DELETE CASCADE,

    -- Localization
    language_code VARCHAR(10) NOT NULL,  -- ISO 639-1 (fr, en, es, de, it, zh-CN)
    title VARCHAR(100) NOT NULL,          -- Localized personality name
    description TEXT NOT NULL,            -- Localized personality description
    is_auto_translated BOOLEAN NOT NULL DEFAULT FALSE,

    -- Timestamps
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    -- Constraints
    CONSTRAINT uq_personality_translation_lang UNIQUE (personality_id, language_code)
);

-- Indexes
CREATE INDEX ix_personality_translations_personality_id ON personality_translations(personality_id);
```

**Modèle SQLAlchemy:**

```python
class PersonalityTranslation(BaseModel):
    """
    Localized personality metadata (title and description).

    Each personality can have multiple translations, one per supported language.
    Translations can be manually created or auto-translated via GPT-4.1-nano.
    """
    __tablename__ = "personality_translations"

    personality_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("personalities.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    language_code: Mapped[str] = mapped_column(String(10), nullable=False)
    title: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    is_auto_translated: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # Relationships
    personality: Mapped["Personality"] = relationship(back_populates="translations")

    __table_args__ = (
        UniqueConstraint("personality_id", "language_code", name="uq_personality_translation_lang"),
    )
```

**Design Pattern - i18n:**

- **Langues supportées**: fr, en, es, de, it, zh-CN
- **Traduction automatique**: Flag `is_auto_translated` pour différencier traductions manuelles vs GPT
- **Fallback**: Priority requested → fr → en → first available

**Migration Clé:**

- **2025_12_03_0000**: Création tables `personalities` et `personality_translations`

---

## Tables Audit

### 16. conversation_audit_log

**Audit trail immuable pour lifecycle conversations (GDPR compliance).**

```sql
CREATE TABLE conversation_audit_log (
    -- Primary Key
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    -- Foreign Keys
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    conversation_id UUID NULL,  -- Nullable (conversation may be deleted)

    -- Action Metadata
    action VARCHAR(50) NOT NULL,  -- 'created', 'reset', 'deleted'
    message_count_at_action INTEGER NULL,
    audit_metadata JSONB NULL,  -- total_tokens, reason, etc.

    -- Timestamps (immutable - no updated_at)
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Indexes
CREATE INDEX ix_conversation_audit_log_user_id ON conversation_audit_log(user_id);
CREATE INDEX ix_conversation_audit_log_action ON conversation_audit_log(action);
CREATE INDEX ix_conversation_audit_log_created_at ON conversation_audit_log(created_at);
CREATE INDEX ix_conversation_audit_log_user_created
    ON conversation_audit_log(user_id, created_at);
```

**Modèle SQLAlchemy:**

```python
# apps/api/src/domains/conversations/models.py
class ConversationAuditLog(Base, UUIDMixin):
    """
    Immutable audit log for conversation lifecycle events.

    Tracks conversation creation, reset, and deletion for compliance
    and debugging. Follows AdminAuditLog pattern (no TimestampMixin).

    Notes:
        - Immutable: no updates after creation
        - No TimestampMixin: only created_at field
        - Useful for GDPR compliance and support debugging
    """
    __tablename__ = "conversation_audit_log"

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    conversation_id: Mapped[UUID | None] = mapped_column(nullable=True)
    action: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    message_count_at_action: Mapped[int | None] = mapped_column(Integer, nullable=True)
    audit_metadata: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)

    # Timestamp - only created_at (audit logs are immutable)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        nullable=False,
        index=True,
    )

    __table_args__ = (
        Index("ix_conversation_audit_log_user_created", "user_id", "created_at"),
    )
```

**Design Pattern - Immutable Audit:**

- **NO TimestampMixin**: Pas de `updated_at` (logs immuables)
- **Append-Only**: Aucune modification après insertion
- **GDPR Compliance**: Track Right to Erasure (conversation deletion)

**Usage Example:**

```python
# Record conversation reset
audit_log = ConversationAuditLog(
    user_id=user_id,
    conversation_id=conversation_id,
    action="reset",
    message_count_at_action=conversation.message_count,
    audit_metadata={
        "total_tokens": conversation.total_tokens,
        "reason": "user_requested",
    }
)
session.add(audit_log)
```

---

### 17. admin_audit_log

**Audit trail immuable pour actions admin (sécurité, compliance).**

```sql
CREATE TABLE admin_audit_log (
    -- Primary Key
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    -- Foreign Keys
    admin_user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,

    -- Action Metadata
    action VARCHAR(100) NOT NULL,       -- 'disable_connector', 'grant_superuser', etc.
    resource_type VARCHAR(50) NOT NULL, -- 'connector_global_config', 'user', etc.
    resource_id UUID NULL,              -- ID of affected resource
    details JSONB NULL,                 -- Action details

    -- Request Context
    ip_address VARCHAR(45) NULL,  -- IPv4 or IPv6
    user_agent TEXT NULL,

    -- Timestamps (immutable - no updated_at)
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Indexes
CREATE INDEX ix_admin_audit_log_admin_user_id ON admin_audit_log(admin_user_id);
CREATE INDEX ix_admin_audit_log_action ON admin_audit_log(action);
CREATE INDEX ix_admin_audit_log_resource_type ON admin_audit_log(resource_type);
CREATE INDEX ix_admin_audit_log_created_at ON admin_audit_log(created_at);
```

**Modèle SQLAlchemy:**

```python
# apps/api/src/domains/users/models.py
class AdminAuditLog(Base, UUIDMixin):
    """
    Audit log for admin actions.
    Tracks all administrative operations for compliance and security.

    Note: This model intentionally does NOT include TimestampMixin (no updated_at).
    Audit logs are immutable by design and should never be modified after creation.
    Only created_at is tracked to record when the action occurred.
    """
    __tablename__ = "admin_audit_log"

    admin_user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    action: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        index=True,
    )
    resource_type: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        index=True,
    )
    resource_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    details: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(45), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Timestamp - only created_at (audit logs are immutable)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        nullable=False,
        index=True,
    )

    # Relationship
    admin_user: Mapped["User"] = relationship()
```

**Security Pattern:**

- **Immutable Logs**: Aucune modification après création
- **IP + User Agent**: Forensic analysis en cas de compromission
- **OWASP Compliance**: Audit logging pour A09:2021-Security Logging Failures

**Usage Example:**

```python
# Record admin action: disable connector globally
admin_audit = AdminAuditLog(
    admin_user_id=admin_user.id,
    action="disable_connector",
    resource_type="connector_global_config",
    resource_id=config.id,
    details={
        "connector_type": "google_contacts",
        "reason": "API quota exceeded",
        "disabled_until": "2025-11-20T00:00:00Z",
    },
    ip_address=request.client.host,
    user_agent=request.headers.get("User-Agent"),
)
session.add(admin_audit)
```

---

## Tables Interests

### 18. user_interests

**Centres d'interet appris automatiquement via analyse LLM des conversations.**

```sql
CREATE TABLE user_interests (
    -- Primary Key
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    -- Foreign Keys
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,

    -- Interest Data
    topic VARCHAR(200) NOT NULL,           -- "IA, machine learning"
    category VARCHAR(50) NOT NULL,         -- 'technology', 'science', etc.
    positive_signals INTEGER NOT NULL DEFAULT 0,  -- Mentions, thumbs up
    negative_signals INTEGER NOT NULL DEFAULT 0,  -- Thumbs down

    -- Status & Lifecycle
    status VARCHAR(20) NOT NULL DEFAULT 'active',  -- 'active', 'blocked', 'dormant'
    last_mentioned_at TIMESTAMPTZ NULL,
    last_notified_at TIMESTAMPTZ NULL,
    dormant_since TIMESTAMPTZ NULL,

    -- Embedding for semantic dedup (OpenAI text-embedding-3-small, 1536 dims)
    embedding FLOAT[] NULL,

    -- Timestamps
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    -- Constraints
    CONSTRAINT uq_user_interests_user_topic UNIQUE (user_id, topic)
);

-- Indexes
CREATE INDEX ix_user_interests_user_id ON user_interests(user_id);
CREATE INDEX ix_user_interests_status ON user_interests(status);
CREATE INDEX ix_user_interests_category ON user_interests(category);
CREATE INDEX ix_user_interests_user_status ON user_interests(user_id, status);
```

**Modele SQLAlchemy:**

```python
# apps/api/src/domains/interests/models.py
class UserInterest(Base, UUIDMixin, TimestampMixin):
    """
    User interest learned from conversations.

    Uses Bayesian weighting Beta(2,1) for confidence calculation
    with temporal decay for relevance.
    """
    __tablename__ = "user_interests"

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    topic: Mapped[str] = mapped_column(String(200), nullable=False)
    category: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    positive_signals: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    negative_signals: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="active", nullable=False, index=True)
    last_mentioned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    dormant_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    embedding: Mapped[list[float] | None] = mapped_column(ARRAY(Float()), nullable=True)

    __table_args__ = (
        UniqueConstraint("user_id", "topic", name="uq_user_interests_user_topic"),
        Index("ix_user_interests_user_status", "user_id", "status"),
    )
```

**Algorithme de Poids Bayesien:**

```python
PRIOR_ALPHA = 2  # Prior positif
PRIOR_BETA = 1   # Prior negatif

def calculate_effective_weight(interest: UserInterest, decay_rate: float) -> float:
    """Poids Bayesien avec decay temporel."""
    # Base weight
    alpha = PRIOR_ALPHA + interest.positive_signals
    beta = PRIOR_BETA + interest.negative_signals
    base_weight = alpha / (alpha + beta)

    # Temporal decay
    if interest.last_mentioned_at:
        days_since = (now() - interest.last_mentioned_at).days
        decay = max(0.1, 1.0 - (days_since * decay_rate))
    else:
        decay = 1.0

    return base_weight * decay
```

**Categories disponibles:**

| Category | Description |
|----------|-------------|
| `technology` | IA, programmation, gadgets, logiciels |
| `science` | physique, biologie, astronomie, recherche |
| `culture` | art, musique, cinema, litterature |
| `sports` | football, tennis, course, fitness |
| `finance` | investissement, cryptos, economie |
| `travel` | destinations, cultures, aventures |
| `nature` | environnement, animaux, jardinage |
| `health` | bien-etre, nutrition, meditation |
| `entertainment` | jeux, series, podcasts |
| `other` | tout ce qui ne rentre pas ailleurs |

**Documentation:** [docs/technical/INTERESTS.md](./INTERESTS.md)

---

### 19. scheduled_actions

> Table des actions planifiees recurrentes de chaque utilisateur.

```sql
CREATE TABLE scheduled_actions (
    -- Primary Key
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    -- Foreign Keys
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,

    -- Action definition
    title VARCHAR(200) NOT NULL,
    action_prompt TEXT NOT NULL,
    recurrence JSONB,                          -- TIME only; NULL for CONDITION
    trigger_kind VARCHAR(20) NOT NULL DEFAULT 'time',
    condition_config JSONB,                     -- CONDITION only: {type, params, until}
    condition_state JSONB,                      -- fact ledger, written as a new dict
    requires_approval BOOLEAN NOT NULL DEFAULT FALSE,
    execution_mode VARCHAR(10) NOT NULL DEFAULT 'react', -- pipeline|react|auto (ADR-390)
    user_timezone VARCHAR(50) NOT NULL DEFAULT 'Europe/Paris',

    -- Scheduling state
    next_trigger_at TIMESTAMPTZ,               -- Computed, UTC; NULL = nothing follows
    is_enabled BOOLEAN NOT NULL DEFAULT TRUE,
    status VARCHAR(20) NOT NULL DEFAULT 'active', -- active|executing|error

    -- Execution tracking
    execution_token UUID,                       -- opaque reservation identity
    last_executed_at TIMESTAMPTZ,
    execution_count INTEGER NOT NULL DEFAULT 0,
    consecutive_failures INTEGER NOT NULL DEFAULT 0,
    last_error TEXT,

    -- Timestamps
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Indexes
CREATE INDEX ix_scheduled_actions_user_id ON scheduled_actions(user_id);
CREATE INDEX ix_scheduled_actions_due
    ON scheduled_actions(next_trigger_at)
    WHERE is_enabled = TRUE AND status = 'active' AND next_trigger_at IS NOT NULL;
```

**Two clock kinds, one schedule authority.** `trigger_kind=time` carries a
`recurrence`; `trigger_kind=condition` carries `condition_config`, leaves the
recurrence SQL NULL and is checked by the system. A table CHECK enforces this
pairing. `condition_state` retains the fact ledger, not one run row for every
unmet check. `requires_approval` chooses a proposal before execution; it does
not authorize mutations on its own.

For a time routine, `recurrence` holds a `RecurrenceSpec`
(`src/core/recurrence/spec.py`): which calendar days the routine serves
(`freq`, `interval`, `anchor_date`, `byweekday`, `bymonthday`, `nth_weekday`,
`bymonth`), which moments inside them (`times`), and where the series stops
(`end`). It replaced three cron columns that could not express a routine
firing twice a day; keeping them beside the spec would let one row disagree
with itself.

`next_trigger_at` is **nullable** since that rework: NULL means nothing
follows — an exhausted series, a consumed single occurrence. `NULL <= now()`
is UNKNOWN in SQL, so the poll excludes such a row by construction rather
than by a filter someone must remember to write; the index predicate states
the same thing so the partial index stays aligned with the query.

**Status lifecycle:**

```
active -> executing (scheduler picks up) -> active (success, recalculate next_trigger_at)
active -> executing -> error (5 consecutive failures -> auto-disable)
```

**SQLAlchemy Model:** `src/domains/scheduled_actions/models.py`

```python
class ScheduledActionStatus(str, Enum):
    ACTIVE = "active"
    EXECUTING = "executing"
    ERROR = "error"

class ScheduledAction(BaseModel):
    __tablename__ = "scheduled_actions"

    user_id: Mapped[UUID]
    title: Mapped[str]
    action_prompt: Mapped[str]
    recurrence: Mapped[dict | None]       # JSONB - TIME only
    trigger_kind: Mapped[str]            # time|condition
    condition_config: Mapped[dict | None]
    condition_state: Mapped[dict | None]
    requires_approval: Mapped[bool]
    execution_mode: Mapped[str]          # pipeline|react|auto
    user_timezone: Mapped[str]
    next_trigger_at: Mapped[datetime | None]  # UTC; None = nothing follows
    is_enabled: Mapped[bool]
    status: Mapped[str]
    execution_token: Mapped[UUID | None]  # opaque run reservation
    last_executed_at: Mapped[datetime | None]
    execution_count: Mapped[int]
    consecutive_failures: Mapped[int]
    last_error: Mapped[str | None]
```

**Documentation:** [docs/technical/SCHEDULED_ACTIONS.md](./SCHEDULED_ACTIONS.md)

---

## Tables MCP

### 21. user_mcp_servers

> Serveurs MCP (Model Context Protocol) configurés par chaque utilisateur. Chaque entrée représente un serveur externe exposant des outils via le protocole MCP (streamable_http uniquement). Les credentials sont chiffrés en Fernet et ne sont **jamais** exposés via l'API.

**Phase**: evolution F2.1 — MCP Per-User

```sql
CREATE TABLE user_mcp_servers (
    -- Primary Key
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    -- Foreign Keys
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,

    -- Server identity
    name VARCHAR(100) NOT NULL,                -- User-facing name (unique per user)
    url VARCHAR(2048) NOT NULL,                -- Streamable HTTP endpoint URL
    domain_description TEXT NULL,              -- Free-text for LLM domain routing

    -- Authentication
    auth_type VARCHAR(20) NOT NULL DEFAULT 'none',  -- none, api_key, bearer, oauth2
    credentials_encrypted TEXT NULL,           -- Fernet-encrypted JSON (NEVER in API response)
    oauth_metadata JSONB NULL,                -- Cached RFC 8414/9728 auth server metadata

    -- Status
    status VARCHAR(20) NOT NULL DEFAULT 'active',   -- active, inactive, auth_required, error
    is_enabled BOOLEAN NOT NULL DEFAULT TRUE,        -- User toggle

    -- Configuration
    timeout_seconds SMALLINT NOT NULL DEFAULT 30,    -- Per-server timeout
    hitl_required BOOLEAN NULL,               -- NULL = inherit global MCP_HITL_REQUIRED

    -- Tool discovery cache
    discovered_tools_cache JSONB NULL,        -- Cached list_tools() result
    tool_embeddings_cache JSONB NULL,         -- Pre-computed OpenAI embeddings (1536-dim)

    -- Connection tracking
    last_connected_at TIMESTAMPTZ NULL,
    last_error TEXT NULL,

    -- Timestamps
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    -- Constraints
    CONSTRAINT uq_user_mcp_server_name UNIQUE (user_id, name)
);

-- Indexes
CREATE INDEX ix_user_mcp_servers_user_id ON user_mcp_servers(user_id);
CREATE INDEX ix_user_mcp_servers_user_enabled
    ON user_mcp_servers(user_id)
    WHERE is_enabled = TRUE AND status = 'active';
```

**Credential Formats (JSON chiffre dans `credentials_encrypted`):**

| auth_type | Format JSON |
|-----------|-------------|
| `api_key` | `{"header_name": "X-API-Key", "api_key": "sk-..."}` |
| `bearer` | `{"token": "eyJ..."}` |
| `oauth2` | `{"access_token": "...", "refresh_token": "...", "expires_at": "ISO8601", "token_type": "Bearer", "scope": "..."}` |

**Status lifecycle:**

```
active -> auth_required (OAuth token expired)
active -> error (connection failure)
active -> inactive (user toggles is_enabled = false)
auth_required -> active (user re-authenticates via OAuth)
error -> active (successful reconnection)
```

**Modele SQLAlchemy:**

```python
# apps/api/src/domains/user_mcp/models.py
class UserMCPAuthType(str, Enum):
    NONE = "none"
    API_KEY = "api_key"
    BEARER = "bearer"
    OAUTH2 = "oauth2"

class UserMCPServerStatus(str, Enum):
    ACTIVE = "active"
    INACTIVE = "inactive"
    AUTH_REQUIRED = "auth_required"
    ERROR = "error"

class UserMCPServer(BaseModel):
    __tablename__ = "user_mcp_servers"

    user_id: Mapped[UUID]
    name: Mapped[str]                              # String(100)
    url: Mapped[str]                               # String(2048)
    domain_description: Mapped[str | None]         # Text
    auth_type: Mapped[str]                         # String(20), default "none"
    credentials_encrypted: Mapped[str | None]      # Text (Fernet)
    oauth_metadata: Mapped[dict | None]            # JSONB
    status: Mapped[str]                            # String(20), default "active"
    is_enabled: Mapped[bool]                       # Boolean, default True
    timeout_seconds: Mapped[int]                   # SmallInteger, default 30
    hitl_required: Mapped[bool | None]             # Boolean, NULL = inherit global
    discovered_tools_cache: Mapped[dict | None]    # JSONB
    tool_embeddings_cache: Mapped[dict | None]     # JSONB (OpenAI 1536-dim)
    last_connected_at: Mapped[datetime | None]
    last_error: Mapped[str | None]

    __table_args__ = (
        UniqueConstraint("user_id", "name", name="uq_user_mcp_server_name"),
        Index("ix_user_mcp_servers_user_enabled", "user_id",
              postgresql_where="is_enabled = true AND status = 'active'"),
    )
```

**Design Notes:**
- **Pas de relation ORM vers User** — `user_id` FK suffit; evite les import-order dependencies
- **Partial index** `ix_user_mcp_servers_user_enabled` — hot path: seuls les serveurs enabled + active sont charges dans le pipeline chat
- **JSONB `tool_embeddings_cache`** — embeddings pré-calculés au moment de l'enregistrement, évite le recalcul à chaque requête ; depuis 2026-09-20 une ENVELOPPE `{embedding_model, tools}` : un cache écrit par un autre modèle (ou de l'ancienne forme plate) est périmé, recalculé et re-persisté au tour suivant (`services/tool_embeddings_envelope.py`) — des vecteurs 384-d notaient 0 chaque outil face à des requêtes 1 536-d, en silence

**Documentation:** [docs/technical/MCP_INTEGRATION.md](./MCP_INTEGRATION.md)

---

## Tables Channels (1)

### 22. user_channel_bindings

> Liaisons entre un compte LIA et un compte de messagerie externe (Telegram, etc.). Chaque utilisateur peut lier **un seul compte par type de canal**. Le modèle est générique pour supporter de futurs canaux (Discord, WhatsApp) avec un minimum de changements.

**Phase**: evolution F3 — Multi-Channel Telegram Integration

```sql
CREATE TABLE user_channel_bindings (
    -- Primary Key
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    -- Foreign Keys
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,

    -- Channel identity
    channel_type VARCHAR(20) NOT NULL,              -- Discriminant canal ('telegram')
    channel_user_id VARCHAR(100) NOT NULL,          -- ID provider (Telegram chat_id)
    channel_username VARCHAR(255) NULL,             -- Display name (@username Telegram)

    -- Status
    is_active BOOLEAN NOT NULL DEFAULT TRUE,        -- Toggle utilisateur (pause/resume)

    -- Timestamps
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    -- Constraints
    CONSTRAINT uq_user_channel_binding_type UNIQUE (user_id, channel_type),
    CONSTRAINT uq_channel_type_user_id UNIQUE (channel_type, channel_user_id)
);

-- Indexes
CREATE INDEX ix_user_channel_bindings_user_id ON user_channel_bindings(user_id);
CREATE INDEX ix_channel_bindings_active_lookup
    ON user_channel_bindings(channel_type, channel_user_id)
    WHERE is_active = true;
```

**Contraintes clés :**

| Contrainte | Type | Colonnes | Objectif |
|-----------|------|----------|---------|
| `uq_user_channel_binding_type` | UNIQUE | user_id, channel_type | Un seul binding par canal par utilisateur |
| `uq_channel_type_user_id` | UNIQUE | channel_type, channel_user_id | Un seul utilisateur par compte externe |
| `ix_channel_bindings_active_lookup` | PARTIAL INDEX | channel_type, channel_user_id WHERE is_active | Hot path webhook lookup |

**Modèle SQLAlchemy:**

```python
# apps/api/src/domains/channels/models.py
class ChannelType(StrEnum):
    TELEGRAM = "telegram"

class UserChannelBinding(BaseModel):
    __tablename__ = "user_channel_bindings"

    user_id: Mapped[UUID]                          # FK → users.id, CASCADE
    channel_type: Mapped[str]                      # String(20)
    channel_user_id: Mapped[str]                   # String(100)
    channel_username: Mapped[str | None]            # String(255)
    is_active: Mapped[bool]                        # Boolean, default True

    __table_args__ = (
        UniqueConstraint("user_id", "channel_type", name="uq_user_channel_binding_type"),
        UniqueConstraint("channel_type", "channel_user_id", name="uq_channel_type_user_id"),
        Index("ix_channel_bindings_active_lookup", "channel_type", "channel_user_id",
              postgresql_where="is_active = true"),
    )
```

**Design Notes:**
- **Pas de relation ORM vers User** — `user_id` FK suffit ; même pattern que `UserMCPServer`
- **Partial index** `ix_channel_bindings_active_lookup` — hot path : lookup rapide lors de la réception d'un webhook Telegram (par `channel_type` + `channel_user_id`)
- **OTP linking flow** — le binding est créé uniquement après vérification OTP réussie (6 digits, single-use, TTL 5min, anti-brute-force Redis)
- **Extensible** — `channel_type` discriminant permet d'ajouter Discord, WhatsApp, etc. sans migration

**Documentation:** [docs/technical/CHANNELS_INTEGRATION.md](./CHANNELS_INTEGRATION.md)

---

## Tables Sub-Agents (1) [NEW v1.5]

### 23. sub_agents — ⚠️ SUPPRIMÉE

> ⚠️ **Table supprimée** par la migration `2026_05_13_0001-drop_sub_agents_table_and_parent_run_id.py`
> (ADR-083 Phase 2 : la délégation est devenue éphémère, plus de sub-agents persistants).
> Section conservée à titre historique.

> Persistent specialized sub-agents owned by a user. The principal assistant can delegate tasks to a sub-agent via the `invoke_sub_agent` tool. Each sub-agent has its own LLM overrides, allowed/blocked tools, associated skills, and execution limits. V1 sub-agents are read-only (created by user or system templates).

**Phase**: F6 — Persistent Sub-Agents

```sql
CREATE TABLE sub_agents (
    -- Primary Key
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    -- Ownership
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,

    -- Identity
    name VARCHAR(100) NOT NULL,
    description VARCHAR(500) NOT NULL,
    icon VARCHAR(10) NULL,

    -- Prompts
    system_prompt TEXT NOT NULL,
    personality_instruction TEXT NULL,
    context_instructions TEXT NULL,

    -- LLM overrides (NULL = inherit from settings defaults)
    llm_provider VARCHAR(50) NULL,
    llm_model VARCHAR(100) NULL,
    llm_temperature FLOAT NULL,

    -- Execution limits
    max_iterations INTEGER NOT NULL DEFAULT 5,
    timeout_seconds INTEGER NOT NULL DEFAULT 120,

    -- Skills & tools (JSONB arrays)
    skill_ids JSONB NOT NULL DEFAULT '[]',
    allowed_tools JSONB NOT NULL DEFAULT '[]',
    blocked_tools JSONB NOT NULL DEFAULT '[]',

    -- Status
    is_enabled BOOLEAN NOT NULL DEFAULT TRUE,
    status VARCHAR(20) NOT NULL DEFAULT 'ready',

    -- Provenance
    created_by VARCHAR(20) NOT NULL DEFAULT 'user',
    template_id VARCHAR(50) NULL,

    -- Execution tracking
    execution_count INTEGER NOT NULL DEFAULT 0,
    last_executed_at TIMESTAMPTZ NULL,
    consecutive_failures INTEGER NOT NULL DEFAULT 0,
    last_error TEXT NULL,
    last_execution_summary TEXT NULL,

    -- Timestamps
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Indexes
CREATE INDEX ix_sub_agents_user_id ON sub_agents(user_id);
CREATE UNIQUE INDEX ix_sub_agents_user_name ON sub_agents(user_id, name);
CREATE INDEX ix_sub_agents_enabled ON sub_agents(user_id) WHERE is_enabled = true;
```

**Design Notes:**
- **UNIQUE (user_id, name)**: One name per user — prevents ambiguity when the principal resolves sub-agents by name
- **Partial index** `ix_sub_agents_enabled` — hot path for tool catalogue: only enabled sub-agents are exposed to the principal LLM
- **skill_ids / allowed_tools / blocked_tools**: JSONB arrays rather than junction tables — V1 volumes are small and the list is read together; normalize if volume grows
- **parent_run_id** in `message_token_summary` links sub-agent token costs back to the parent conversation turn

**Documentation:** [docs/technical/SUB_AGENTS.md](./SUB_AGENTS.md)

---

## Tables Skills (2) [NEW v1.5]

### 24. skills

> Skill registry, synced from disk at startup via `SkillPreferenceService.sync_from_disk()`. Replaces the legacy `disabled_skills` JSONB column on `users`.

```sql
CREATE TABLE skills (
    -- Primary Key
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    -- Identity
    name VARCHAR(100) NOT NULL UNIQUE,
    is_system BOOLEAN NOT NULL DEFAULT TRUE,
    owner_id UUID NULL REFERENCES users(id) ON DELETE CASCADE,

    -- Admin toggle (system skills only)
    admin_enabled BOOLEAN NOT NULL DEFAULT TRUE,

    -- Localized descriptions
    description VARCHAR(1024) NOT NULL,
    descriptions JSONB NULL,  -- {"en": "...", "fr": "...", ...}

    -- Timestamps
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Indexes
CREATE UNIQUE INDEX ix_skills_name ON skills(name);
CREATE INDEX ix_skills_owner_id ON skills(owner_id);
CREATE INDEX ix_skills_system_enabled ON skills(is_system, admin_enabled)
    WHERE is_system = true;
```

**Design Notes:**
- System skills (`is_system=true`, `owner_id=NULL`) are seeded from disk at startup
- User skills (`is_system=false`, `owner_id=<uuid>`) are created by individual users
- `admin_enabled=false` hides a system skill from all users regardless of their personal preference
- `descriptions` JSONB holds translations keyed by BCP-47 language code (e.g. `"fr"`, `"de"`)

---

### 25. user_skill_states

> Per-user activation state for each skill. Replaces the legacy `disabled_skills` JSONB column pattern.

```sql
CREATE TABLE user_skill_states (
    -- Primary Key
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    -- Composite FK
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    skill_id UUID NOT NULL REFERENCES skills(id) ON DELETE CASCADE,

    -- Toggle
    is_active BOOLEAN NOT NULL DEFAULT TRUE,

    -- Timestamps
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Indexes
CREATE INDEX ix_user_skill_states_user_id ON user_skill_states(user_id);
CREATE INDEX ix_user_skill_states_skill_id ON user_skill_states(skill_id);
CREATE UNIQUE INDEX ix_user_skill_states_user_skill ON user_skill_states(user_id, skill_id);
CREATE INDEX ix_user_skill_states_active ON user_skill_states(user_id)
    WHERE is_active = true;
```

**Design Notes:**
- **UNIQUE (user_id, skill_id)**: At most one row per (user, skill) pair
- **Partial index** `ix_user_skill_states_active` — hot path for loading active skills per request into `active_skills_ctx` ContextVar
- Rows are created lazily on first toggle; absence of a row means the skill is active by default (if `admin_enabled=true`)

**Migration:** `2026_03_17_0001-create_skills_tables.py` — creates both tables, preserves legacy `disabled_skills` JSONB data, and drops legacy columns from `users`.

### Recipient-owned peer capability copies (ADR-350)

The [transfer models](../../apps/api/src/domains/peers/capability_models.py) add
two durable tables without making the sender an owner of the received resource:

| Table | Durable contract |
|---|---|
| `peer_capability_transfers` | Sender, recipient, connection and original source; idempotency key, immutable digest/sanitized snapshot, exact retained `payload_bytes`, fixed expiry, installation status, lease/fence and notification receipt. `(sender_id, idempotency_key)` is unique. Sender/connection erasure sets their references to null; recipient erasure cascades. |
| `peer_capability_components` | Transfer-scoped component kind/key, native resource UUID, fingerprint, installation result and bounded error code. `(transfer_id, kind, key)` and `(kind, resource_id)` are unique; deleting the transfer cascades its component records. |

`skills.provenance` accepts `peer`. The server-only `skills.peer_authored`
defaults false and grants the explicitly accepted recipient-authored execution
policy to a received skill or plugin child; it never grants `is_system`.
Received skills have an explicit inactive `user_skill_states` row, rather than
relying on the ordinary missing-row default. MCP/plugin children are also
installed disabled through their native models.

`user_mcp_servers.required_header_name` is nullable public authentication
metadata for offline installation; it carries no token. The original
`credentials_encrypted` field stays empty until the recipient supplies their
own credentials. Transfer snapshots omit configured secrets and grants, have a
bounded retention period, and are not an export of another account's credentials.
See [the transfer guide](PEER_CAPABILITY_TRANSFERS.md) for retry and erasure rules.

The additive migrations are
[`a94e30f821b6`](../../apps/api/alembic/versions/2026_10_18_1800-a94e30f821b6_peer_capability_transfers.py)
then [`b05f41e932c7`](../../apps/api/alembic/versions/2026_10_18_1830-b05f41e932c7_offline_capability_installation.py).
The existing startup migration chain applies them; no extra seed or service is
required. A downgrade removes the transfer records, so it is not a preservation
mechanism for sharing history.

Email/event annotations use the existing typed source and Redis contracts;
meeting-minutes filtering and Position rendering add no SQL table or LangGraph
state field. See [classification](EMAIL_EVENT_CLASSIFICATION.md),
[meetings](MEETINGS.md) and [HTML cards](HTML_CARDS.md).

---

### 26. user_usage_limits

Per-user usage quota configuration. One record per user (1:1 relationship with `users`). Null limit values mean unlimited.

| Column | Type | Constraints | Description |
|--------|------|-------------|-------------|
| `id` | UUID | PK, gen_random_uuid() | Primary key |
| `user_id` | UUID | FK → users.id CASCADE, UNIQUE | User reference (1:1) |
| `token_limit_per_cycle` | BIGINT | nullable | Max tokens per billing cycle (null = unlimited) |
| `message_limit_per_cycle` | BIGINT | nullable | Max messages per billing cycle |
| `cost_limit_per_cycle` | NUMERIC(12,6) | nullable | Max cost EUR per billing cycle |
| `token_limit_absolute` | BIGINT | nullable | Lifetime max tokens |
| `message_limit_absolute` | BIGINT | nullable | Lifetime max messages |
| `cost_limit_absolute` | NUMERIC(12,6) | nullable | Lifetime max cost EUR |
| `is_usage_blocked` | BOOLEAN | NOT NULL, default false | Admin manual kill switch |
| `blocked_reason` | VARCHAR(500) | nullable | Block reason |
| `blocked_at` | TIMESTAMPTZ | nullable | Block timestamp |
| `blocked_by` | UUID | nullable | Admin who set the block |
| `created_at` | TIMESTAMPTZ | NOT NULL, default NOW() | Record creation |
| `updated_at` | TIMESTAMPTZ | NOT NULL, default NOW() | Last update |

**Indexes:**
- `ix_user_usage_limits_user_id` UNIQUE on `user_id` (1:1 enforcement)

**Design Notes:**
- No record = unlimited (no migration backfill for existing users)
- Billing cycle: monthly rolling from `users.created_at` (reuses `StatisticsService.calculate_cycle_start()`)
- Current usage comes from `user_statistics` table (LEFT JOIN at query time)

**Migration:** `2026_03_21_0001-add_user_usage_limits.py`

---

## Tables complémentaires (modèles déclarés, non détaillés ci-dessus)

> Diff effectué le 2026-07-20 entre les modèles ORM (`__tablename__`), les migrations
> Alembic (`create_table`) et ce document : **52 tables réelles, 52 couvertes** au moment de ce diff. ADR-263 a depuis ajouté `agent_effects` (lot 1), `agent_treatments` (lot 4), `ledger_chain` (lot 5), `agent_decisions` (lot 6) et `agent_integrity_events` (lot 8), toutes décrites ci-dessous.
> Les tables ci-dessous sont déclarées dans le dépôt ; le détail des colonnes vit
> dans le modèle indiqué. Leur présence effective sur une instance dépend de ses
> migrations appliquées.

| Table | Modèle | Rôle |
|-------|--------|------|
| `memories` | `src/domains/memories/models.py` | Mémoire long-terme (contenu applicatif SQL, embeddings pgvector, catégorie, poids émotionnel, propriétaire) |
| `journal_entries` | `src/domains/journals/models.py` | Carnets de bord introspectifs stratifiés L0–L3 (ADR-079/088) |
| `journal_evidence_events` | `src/domains/journals/evidence_models.py` | Événements indépendants pour une révision de règle ; unicité `(journal_entry_id, rule_revision, event_key)`, propriétaire en `CASCADE`, conversation en `SET NULL` |
| `application_commands` | `src/domains/agents/application/command_models.py` | Commandes durables : contenu et résultat chiffrés, digest, phase, expiration, origine liée et claim token ; propriétaire obligatoire |
| `psyche_states` / `psyche_history` | `src/domains/psyche/models.py` | État psychologique dynamique courant + snapshots historiques (ADR-068). Since ADR-348 `psyche_states` also carries the efficacy evidence's fences: `efficacy_generation` (UUID, NOT NULL — its own epoch, renewed by a full reset so a delayed turn can never revive a reset ledger; backfilled by the migration's `gen_random_uuid()` default, then the server default is dropped), `efficacy_profile` (JSONB, nullable — the aggregated profile rebuilt from the retained episodes; no historical `self_efficacy` score is converted into it), `efficacy_evicted_at` / `efficacy_evicted_message_id` (nullable — the replay floor: an episode at or below the last evicted `(terminal_at, message_id)` is never accepted again). Migration `c8d1f4260e77` |
| `psyche_efficacy_episodes` | `src/domains/psyche/efficacy_models.py` | **Private efficacy evidence** (ADR-348): one row per logical run of the owner — `user_id` and `state_id` in `CASCADE`, `generation` (the state's epoch), `run_id` (128), `message_id` (deliberately no foreign key: clearing a conversation keeps what was learned), `terminal_at`, `observations` (JSONB array of at most two domain observations, `CHECK`), `config_fingerprint` (64), `feedback` (`helpful` \| `unhelpful` \| NULL, `CHECK`). Unique `(user_id, generation, run_id)` and `(user_id, generation, message_id)`; index `ix_efficacy_episode_owner_time (user_id, generation, terminal_at, message_id)`. No conversation text and no tool arguments. Retention is a window and a per-owner cap (`EFFICACY_WINDOW_DAYS`, `EFFICACY_MAX_EPISODES` in `src/domains/psyche/constants.py`), enforced by `efficacy_repository.py`, which advances the state's replay floor on every eviction. Migration `c8d1f4260e77` |
| `reminders` | `src/domains/reminders/models.py` | Rappels ponctuels ou récurrents ; supprimés quand plus rien ne suit. `first_asked_at` garde la date de la demande sur une copie créée par report (ADR-268) |
| `reminder_firings` | `src/domains/reminders/models.py` | Occurrence qui a sonné : contenu et date de demande copiés, instant de déclenchement, report éventuel ; propriétaire en `CASCADE`, rappel en `SET NULL`. Un verrou de ligne rend le report unique ; purge après la fenêtre de report (ADR-268) |
| `attachments` | `src/domains/attachments/models.py` | Pièces jointes chat (images/PDF) + analyse vision. `shared_by_name` : sur la copie reçue d'une connexion, le nom de qui l'a partagée, instantané affiché par la galerie (ADR-316) |
| `rag_spaces` / `rag_documents` / `rag_chunks` / `rag_drive_sources` / `rag_mail_sources` | `src/domains/rag_spaces/models.py` | Espaces de connaissances RAG, documents, chunks vectorisés, sync Drive ou OneDrive (ADR-055/056 ; `rag_drive_sources.provider` nomme le drive d'une source, ADR-369 ; ADR-297 : un dossier lié est un ARBRE — `rag_drive_sources.folder_ids`, JSONB, l'ensemble des dossiers parcourus sur lequel le push route un changement), source « libellé Gmail » opt-in (ADR-262 : `rag_mail_sources`, colonnes `mail_source_id` / `mail_thread_id` / `mail_last_message_at` de `rag_documents`) |
| `health_samples` / `health_metric_tokens` | `src/domains/health_metrics/models.py` | Métriques santé (iPhone Shortcuts) + tokens d'ingestion par utilisateur (ADR-076) |
| `heartbeat_notifications` | `src/domains/heartbeat/models.py` | Historique des notifications proactives Heartbeat |
| `interest_notifications` | `src/domains/interests/models.py` | Historique des notifications d'intérêts |
| `llm_config_overrides` / `provider_api_keys` | `src/domains/llm_config/models.py` | Overrides LLM par type + clés API providers chiffrées Fernet (ADR-078) |
| `fishaudio_pinned_voices` | `src/domains/voice/fishaudio/models.py` | Voix publiques épinglées une fois pour l'instance, administrateur en `SET NULL` à sa suppression ; migration `8ba7655b548b` (ADR-345) |
| `fishaudio_catalogue_revisions` | `src/domains/voice/fishaudio/models.py` | Une seule ligne : révision UUID et réservations de suppression `{identifiant de voix: jeton d'opération}`. Aucun secret ni échantillon vocal. Les transactions courtes protègent les choix personnels et les configurations TTS contre une suppression ou un retrait de pin concurrent. Une opération annulée ou de résultat inconnu conserve sa réservation jusqu'à une suppression explicitement relancée et vérifiée ; seul son jeton peut la libérer. Migration `7f428c3e0a19` (ADR-345) |
| `image_generation_pricing` | `src/domains/image_generation/models.py` | Tarification génération d'images (versionnée) : prix par image produite, clé (modèle, qualité, taille), et `cost_per_input_image_usd` — prix de chaque image de référence d'une retouche, EXIGÉ par une famille qui la facture à l'image (Qwen), REFUSÉ par une qui la facture en tokens (OpenAI). Chaque ligne est validée contre la famille de son modèle (ADR-305) |
| `user_usage_limits` | `src/domains/usage_limits/models.py` | Quotas par utilisateur (tokens, messages, coût — ADR-060) |
| `relation_debriefs` | `src/domains/relations/debrief/models.py` | **Débrief quotidien par relation** (ADR-269) : une ligne par (compte, relation), portant le corps rédigé, la date LOCALE de rédaction, l'empreinte des preuves qui l'ont produit, les réglages sous lesquels il a été écrit (langue, étendue) et son coût d'affichage (`usage`, JSONB — `token_usage_logs` reste l'enregistrement qui fait foi). La construction est revendiquée par une SEULE instruction (`ON CONFLICT … WHERE … RETURNING`), `claim_owner` conditionnant chaque clôture ; `held_until` porte **deux sens qui se lisent pareil** — le bail d'un constructeur mort et le refroidissement d'un échec. Trois clôtures distinctes (prête, vide, échouée) n'écrivent QUE leurs colonnes : un échec laisse intacts le texte précédent et son coût, parce que remplacer une synthèse utilisable par un panneau vide transforme « je n'ai pas pu actualiser » en « il n'y a rien » |
| `system_settings` | `src/domains/system_settings/models.py` | Réglages système clé/valeur (activation composants, ADR-061) |
| `agent_effects` | `src/domains/agents/effects/models.py` | **Registre des effets** (ADR-263) : une ligne par effet externe, *réclamée avant* l'effet et close sur un résultat explicite. Clé unique `(thread_id, idempotency_key)` — la même approbation ne peut pas être dépensée deux fois ; `claim_token` conditionne chaque clôture (jeton propriétaire) ; `result_payload` et `label` chiffrés (`encrypt_data`), le résultat plafonné par `EFFECT_RESULT_PAYLOAD_MAX_BYTES` avec `result_truncated` qui le dit ; rétention en cascade avec le compte |
| `agent_treatments` | `src/domains/agents/effects/models.py` | **Registre des consultations** (ADR-263, lot 4) : une ligne par capacité *consultée*, pendant douce de `agent_effects` et délibérément son opposé — **aucune unicité** (une consultation n'est pas idempotente), ni `claim_token`, ni `status`, ni `approval_kind` : rien à posséder, rien à confirmer, rien à rejouer. **Aucune colonne ne porte ce qui a été demandé** (ni libellé, ni arguments, ni résultat) : le registre dit QUELLE capacité, QUAND, COMBIEN DE TEMPS et AVEC QUEL résultat, et la formulation lue est le *domaine* résolu à l'affichage. Écriture en un seul lot en fin de tour ; rétention en cascade avec le compte, sans purge — la croissance est instrumentée (`lia_ledger_rows` / `lia_ledger_bytes`) |
| `agent_integrity_events` | `src/domains/agents/effects/models.py` | **Lacunes du registre lui-même** (ADR-263, lot 8) : quatre espèces bornées — un effet exécuté sans ligne de registre, un tour dont personne n'a collecté les consultations, une rupture de chaîne, une passe de notaire annulée. Chacune avait déjà une métrique ; **un compteur ne peut pas dire QUELS comptes ni QUELS tours** sont concernés, et c'est exactement la question qu'un utilisateur et un régulateur posent — d'où une ligne plutôt qu'un cinquième compteur. `user_id` et `run_id` **nullables** : l'une des quatre détections se déclenche précisément quand aucun contexte d'exécution ne nommait d'utilisateur, et en inventer un effacerait la moitié intéressante du constat. Aucune colonne de contenu ; `detail` est une classification courte et bornée. **Doit se lire VIDE en production** |
| `agent_decisions` | `src/domains/agents/effects/models.py` | **Registre des tours** (ADR-263, lot 6) : la colonne vertébrale à laquelle les deux autres se rattachent — `agent_effects` dit ce qui a été FAIT, `agent_treatments` ce qui a été LU, et tous deux classent leurs lignes sous un `run_id` auquel cette table donne enfin un sens. Elle **pointe** vers la demande et la réponse (`request_message_id` / `response_message_id`, `ON DELETE SET NULL`) et n'en **copie** rien : les mots restent dans `conversation_messages`, déjà purgé avec le compte, et supprimer une conversation laisse une **pierre tombale** datée plutôt qu'une résurrection. `UNIQUE (run_id)` : une reprise HITL est le MÊME tour, donc l'écriture est un upsert qui FUSIONNE (début le plus ancien, fin la plus récente, durée CUMULÉE — vingt minutes d'attente humaine ne sont pas vingt minutes d'exécution — et `segments` qui compte les reprises). `outcome` vaut `interrupted` tant que rien n'a dit le contraire : un tour mort ne se lit jamais comme un tour abouti. `execution_mode` y est le MOTEUR qui a tourné ; depuis ADR-390, `requested_mode` (le mode demandé : `pipeline`, `react` ou `auto`) et `resolution_reason` (pourquoi ce moteur, vocabulaire borné d'`EngineReason`) disent comment le tour l'a choisi, et une reprise garde les valeurs de son premier segment (`COALESCE`). Aucune colonne de contenu |
| `ledger_chain` | `src/domains/agents/effects/models.py` | **Scellement des registres** (ADR-263, lot 5) : une chaîne de hachage **par COMPTE**, jamais globale — supprimer un compte retire une chaîne ENTIÈRE (`ON DELETE CASCADE`) au lieu de percer un trou définitif dans celle de tout le monde, et c'est ce qui réconcilie inaltérabilité et droit à l'effacement. Une ligne par étape notariée : empreinte d'une **liste blanche explicite de colonnes** (`chain_spec.py`) liée au hachage de l'entrée précédente. `UNIQUE (user_id, seq)` rend une chaîne fourchue impossible même à deux notaires simultanés. **Aucune colonne ne porte de contenu** : empreintes et identifiants seulement (~387 octets par entrée). `digest_version` voyage avec chaque entrée — changer l'encodage ouvre une nouvelle règle au lieu d'invalider tout le passé. Notarisation **asynchrone** (mesuré : 6,0 ms contre 0,21 ms pour l'écriture elle-même, ×28 sur le chemin critique) : la fenêtre qui en résulte est publiée (`lia_ledger_chain_lag_seconds`) et alertée, jamais tue |
| `admin_broadcasts` / `user_broadcast_reads` | `src/domains/notifications/models.py` | Diffusions admin + accusés de lecture (traductions JSONB persistées). `audience` (`all` \| `selected`) dit à qui la diffusion s'adressait (ADR-312) |
| `admin_broadcast_recipients` | `src/domains/notifications/models.py` | Destinataires d'une diffusion `selected` (ADR-312) : une ligne par compte adressé, les deux clés en `CASCADE`, paire unique. La liste des non-lus filtre dessus ; l'historique de l'administrateur en lit un échantillon borné et le nombre exact |
| `peer_image_shares` | `src/domains/peers/models.py` | **Registre des images partagées** entre connexions (ADR-316) : qui, avec qui, sur quelle connexion, et quelle copie (`attachment_id` en `SET NULL` quand elle expire). **Aucun commentaire stocké.** Les quotas journaliers de l'expéditeur se comptent ici (index `sender_id, created_at`), sérialisés par un verrou consultatif transactionnel. Bilatéral : exporté aux deux, purgé avec l'un ou l'autre compte |
| `user_fcm_tokens` | `src/domains/notifications/models.py` | Tokens FCM push par appareil |
| `notification_preferences` | `src/domains/notifications/models.py` | Choix de la personne par événement (ADR-406) : une ligne par compte (`uq_notification_preferences_user`), `overrides` JSONB `{événement: {push|toast|banner: bool}}` ne gardant que ce qu'elle a changé, chaque interrupteur écrit par un upsert atomique. Une clé absente vaut « actif » |
| `notification_notices` | `src/domains/notifications/models.py` | Bandeau des non-lus (ADR-406) : un pointeur par message de discussion ou SMS reçu du même compte (les deux clés en `ON DELETE CASCADE`, `ck_notification_notices_one_target`, unique par cible), borné par compte ; lu ou écarté, il est supprimé, l'enregistrement reste ; la page, triée sur `(user_id, created_at, id)`, et son total exact sortent d'une même requête |
| `ntfy_subscriptions` | `src/domains/notifications/models.py` | Abonnements du compte : serveur `instance` ou `custom`, sujet et jeton chiffrés, contenu minimal ou complet, activation et dernier résultat. Les contraintes distinguent les deux serveurs ; le plafond se compte sous verrou du compte (ADR-391) |
| `phone_calls` | `src/domains/telephony/models.py` | Appels sortants (un par appel). Le numéro appelé (`callee_phone`) est **chiffré** par le service — PII. L’origine de discussion et sa révision désignent où publier le retour (ADR-378) |
| `meetings` | `src/domains/meetings/models.py` | Enregistrement ou import audio et son job durable ; `origin_conversation_id` / `origin_conversation_revision` gardent la discussion de départ du compte rendu (ADR-258, ADR-378) |
| `peer_messages` | `src/domains/peers/models.py` | Messages entre connexions ; la même paire d’origine rattache le retour à la discussion de l’expéditeur (ADR-378) |
| `waiting_messages` | `src/domains/conversations/waiting_models.py` | Mots gardés pendant un tour ; `reply_channel` nullable conserve Telegram comme destination de réponse, même si des mots sont ensuite ajoutés depuis le web (ADR-384) |
| `writing_styles` | `src/domains/writing_style/models.py` | Profil stylistique appris à la demande, un par compte ; `built_at` décrit l’apprentissage explicite, sans expiration ni reconstruction automatique (ADR-383) |
| `provenance_references` | `src/domains/shared/provenance.py` | Renvois **bornés** d'une conclusion (souvenir, entrée de journal, centre d'intérêt) vers le signal qui l'a produite. Pointeur et horodatage uniquement — jamais le texte. Clés vers le sujet en `CASCADE`, clés vers la conversation et le message en **`SET NULL`** : une suppression laisse une **pierre tombale** datée, jamais une résurrection. Contrainte `CHECK` : exactement un sujet par ligne (ADR-201). |

---

### Origine d'un retour différé

`phone_calls`, `meetings` et `peer_messages` portent l'identifiant et la révision
immuable de la discussion de départ. La clé étrangère est `SET NULL` : supprimer
la discussion ne supprime pas l'acte. Le retour vise cette génération tant qu'elle
existe, sinon Principale ; les lignes antérieures, laissées sans origine par la
migration, gardent le retour vers Principale. Aucun `CHECK` ne lie les deux
colonnes, puisque l'action de clé étrangère n'annule que l'identifiant.
Voir [SECONDARY_CONVERSATIONS.md](SECONDARY_CONVERSATIONS.md).

### Commandes et révisions durables

`application_commands` porte `actor_id` (FK `users`, `CASCADE`), `draft_id`
unique, `operation_id`, `content_digest`, `content_encrypted`, `phase`,
`claim_token`, `expires_at`, `result_encrypted` et `origin_binding_encrypted`.
L'index acteur/phase sert les reprises. Le contenu chiffré ne constitue pas une
autorisation : compte, origine, version et phase sont relus lors de l'exécution.
Voir [APPLICATION_COMMANDS.md](APPLICATION_COMMANDS.md).

La suppression normale d'un compte conserve une ligne utilisateur expurgée :
elle purge explicitement cette table. Les commandes transitoires sont exclues de
l'export ; conversation et registres portent déjà les résultats à exporter. La
politique appartient à `apps/api/src/domains/users/user_data_map.py`.

Les révisions de l'apprentissage ont des rôles distincts :

| Champ / table | Rôle |
| --- | --- |
| `users.extraction_revision` | Invalidation des tâches automatiques après consentement ou gestion explicite des données ; relue avant règlement |
| `journal_entries.revision` | Version de la proposition, utilisée pour les écritures et preuves admissibles |
| `users.journal_revision`, `journal_consolidated_revision` | Corpus courant et révision consolidée |
| `journal_last_attempted_at`, `journal_last_attempt_status` | Résultat de tentative, distinct du nombre d'actions |
| `journal_consolidation_owner`, `journal_consolidation_held_until` | Propriétaire et échéance du lease de consolidation |
| `journal_evidence_events` | Identité unique d'un événement pour une révision ; résultat `evidence` ou `contradiction`, conversation supprimée laissée en pierre tombale |
| `scheduled_actions.execution_token` | Réservation opaque ; une reprise applicative ne peut libérer une réservation plus récente |

Les migrations déclarant ces objets sont dans `apps/api/alembic/versions/` :
commandes `c29fba860e13` et origine `d38fa76219bc`, extraction `f19c83e2a6b0`,
règlement journal `a92d4e713b60`, réservation routine `e47c0a52d9f1`.
Leur présence au dépôt ne signifie pas qu'elles sont déjà appliquées sur une
instance. [JOURNALS.md](JOURNALS.md), [LONG_TERM_MEMORY.md](LONG_TERM_MEMORY.md)
et [SCHEDULED_ACTIONS.md](SCHEDULED_ACTIONS.md) décrivent les contrôles de règlement.

---

## Indexes & Performance

### Index Strategy Overview

| Table | Index Type | Columns | Purpose |
|-------|-----------|---------|---------|
| **users** | B-Tree UNIQUE | email | Login lookup |
| **connectors** | B-Tree | user_id | User's connectors |
| **connectors** | B-Tree | connector_type | Global config lookup |
| **conversations** | B-Tree UNIQUE | user_id | 1:1 mapping |
| **conversations** | B-Tree | deleted_at | Active conversations |
| **conversation_messages** | B-Tree Composite | conversation_id, created_at DESC | Pagination DESC |
| **token_usage_logs** | B-Tree Composite | user_id, created_at | Lifetime analytics |
| **token_usage_logs** | B-Tree | run_id | JOIN with message_token_summary |
| **message_token_summary** | B-Tree UNIQUE | run_id | Natural key |
| **user_statistics** | B-Tree UNIQUE | user_id | Cache lookup |
| **llm_model_pricing** | B-Tree FK + Composite Unique | model_id, effective_from | Pricing rows joined to `llm_models` (post v1.19.0) |
| **llm_models** | B-Tree | provider, is_active | LLM catalogue lookups (added in v1.19.0) |
| **currency_exchange_rates** | B-Tree Composite | from_currency, to_currency, is_active | Active rate lookup |
| **google_api_pricing** | B-Tree Composite | api_name, endpoint, is_active | Active pricing lookup |
| **google_api_usage_logs** | B-Tree Composite | user_id, created_at | User cost analytics |
| **google_api_usage_logs** | B-Tree | run_id | JOIN with message_token_summary |
| **plan_approvals** | B-Tree Composite | user_id, decision, decision_timestamp | Analytics queries |
| **user_mcp_servers** | B-Tree | user_id | User's MCP servers |
| **user_mcp_servers** | B-Tree UNIQUE | user_id, name | One name per user |
| **user_mcp_servers** | B-Tree Partial | user_id WHERE enabled+active | Chat hot path (enabled servers) |
| **user_channel_bindings** | B-Tree | user_id | User's channel bindings |
| **user_channel_bindings** | B-Tree UNIQUE | user_id, channel_type | One binding per channel type |
| **user_channel_bindings** | B-Tree UNIQUE | channel_type, channel_user_id | One user per external account |
| **user_channel_bindings** | B-Tree Partial | channel_type, channel_user_id WHERE is_active | Webhook hot path |

### Critical Indexes for Performance

#### 1. Conversations Pagination (keyset, read backwards)

```sql
-- Index definition
CREATE INDEX ix_conversation_messages_history_position
    ON conversation_messages(conversation_id, created_at, id);

-- Query optimized (the cursor is the last row's (created_at, id))
SELECT * FROM conversation_messages
WHERE conversation_id = :conversation_id
  AND (created_at, id) < (:cursor_created_at, :cursor_id)
ORDER BY created_at DESC, id DESC
LIMIT 50;

-- The work is bounded by the page, not by the conversation: the real plan is
-- measured by apps/api/tests/integration/domains/conversations/test_history_consistency.py
```

#### 2. Token Analytics (Composite Index)

```sql
-- Index definition
CREATE INDEX ix_token_usage_logs_user_created
    ON token_usage_logs(user_id, created_at);

-- Query optimized (lifetime user analytics)
SELECT
    DATE_TRUNC('day', created_at) as day,
    SUM(cost_eur) as daily_cost
FROM token_usage_logs
WHERE user_id = :user_id
  AND created_at >= :start_date
GROUP BY day
ORDER BY day DESC;

-- EXPLAIN result: Index Scan on ix_token_usage_logs_user_created
```

#### 3. Active Pricing Lookup (FK + Composite, refactored in v1.19.0)

```sql
-- Index definitions (post v1.19.0 — model_name column dropped)
CREATE INDEX ix_llm_model_pricing_model_id ON llm_model_pricing(model_id);
CREATE INDEX ix_llm_model_pricing_is_active ON llm_model_pricing(is_active);
-- The unique constraint (model_id, effective_from) provides an implicit btree index too.

-- Query optimized (joining through the catalogue)
SELECT p.*
FROM llm_model_pricing p
JOIN llm_models m ON m.id = p.model_id
WHERE m.model_name = 'gpt-4.1-mini'
  AND p.is_active = TRUE
ORDER BY p.effective_from DESC, p.id DESC   -- deterministic: never rely on
LIMIT 1;                                     -- physical row order (ADR-228)

-- EXPLAIN result: Nested Loop with Index Scan on llm_models(model_name) + Index Scan on ix_llm_model_pricing_model_id
```

### Index Maintenance Best Practices

```sql
-- 1. Monitor index bloat (monthly)
SELECT
    schemaname,
    tablename,
    indexname,
    pg_size_pretty(pg_relation_size(indexrelid)) as index_size
FROM pg_stat_user_indexes
ORDER BY pg_relation_size(indexrelid) DESC;

-- 2. Rebuild bloated indexes (if needed)
REINDEX INDEX CONCURRENTLY ix_token_usage_logs_user_created;

-- 3. Analyze tables after bulk inserts
ANALYZE token_usage_logs;
ANALYZE message_token_summary;
```

---

## Relations & Foreign Keys

### Foreign Key Cascade Rules

| Parent Table | Child Table | ON DELETE | Rationale |
|-------------|-------------|-----------|-----------|
| **users** | connectors | CASCADE | User deletion → revoke all connectors |
| **users** | conversations | CASCADE | User deletion → delete conversations (GDPR) |
| **users** | admin_audit_log | CASCADE | User deletion → clean admin logs |
| **users** | google_api_usage_logs | CASCADE | User deletion → delete API usage logs |
| **conversations** | conversation_messages | CASCADE | Conversation delete → delete messages |
| **conversations** | conversation_audit_log | CASCADE | Conversation delete → keep audit trail |
| **conversations** | message_token_summary | SET NULL | Conversation delete → keep token history |
| **conversations** | plan_approvals | CASCADE | Conversation delete → delete approvals |
| **users** | user_mcp_servers | CASCADE | User deletion → delete MCP server configs |

### Physical foreign-key cascade and account deletion

The SQL below illustrates a **physical** users-row deletion. The application’s
normal account-erasure path scrubs the retained user row and explicitly purges
the tables declared in `user_data_map.py`; it must not rely on this cascade alone.
Export/purge policies and provider revocation are service operations, not an
automatic effect of PostgreSQL foreign keys.

```sql
-- User deletion triggers CASCADE chain:
DELETE FROM users WHERE id = :user_id;

-- Automatic CASCADE deletions:
-- 1. connectors (OAuth tokens revoked)
-- 2. conversations (soft delete first, then hard delete)
-- 3. conversation_messages (cascade from conversations)
-- 4. conversation_audit_log (cascade from conversations)
-- 5. admin_audit_log (if user was admin)
-- 6. google_api_usage_logs (API usage audit trail)
-- 7. user_mcp_servers (MCP configs + encrypted credentials)

-- PRESERVED (SET NULL or independent):
-- 1. token_usage_logs (user_id preserved for analytics)
-- 2. message_token_summary (conversation_id SET NULL)
-- 3. user_statistics (deleted separately if needed)
-- 4. google_api_pricing (configuration table, independent)
```

### Orphan Prevention

Toutes les foreign keys utilisent `ON DELETE CASCADE` ou `SET NULL` pour éviter orphelins:

```python
# SQLAlchemy relationship cascade configuration
class User(BaseModel):
    connectors: Mapped[list["Connector"]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan"  # Orphan prevention
    )
```

---

## Migrations Alembic

### Migration Timeline

| Date | Revision | Description |
|------|----------|-------------|
| 2025-01-15 | initial_001 | Users, connectors, embeddings (baseline) |
| 2025-10-19 | 090adf8517f4 | Increase picture_url to 2048 chars |
| 2025-10-19 | cd42ca544c43 | Add connector_global_config |
| 2025-10-20 | llm_pricing_001 | Add llm_model_pricing table |
| 2025-10-23 | f7d5f80a270e | Fix user_statistics timezone columns |
| 2025-10-23 | 62f067eda14d | Add token_usage_logs, message_token_summary |
| 2025-10-23 | 5421aa3ae914 | Increase cost precision to 6 decimals |
| 2025-10-24 | conversation_001 | Add conversation persistence (Phase 5) |
| 2025-10-25 | run_id_001 | Add run_id to token_usage_logs |
| 2025-10-26 | timezone_001 | Add user timezone field |
| 2025-11-03 | f557be2223e8 | Drop unused embeddings table |
| 2025-11-04 | multi_provider_001 | Multi-provider LLM pricing |
| 2025-11-05 | indexes_001 | Add token_usage indexes for lifetime metrics |
| 2025-11-05 | seed_pricing_001 | Seed OpenAI pricing data |
| 2025-11-07 | language_001 | Add user language field |
| 2025-11-09 | plan_approvals_001 | Add plan_approvals (Phase 8 HITL) |
| 2025-11-28 | connector_prefs_001 | Add connector preferences (encrypted) |
| 2025-11-29 | seed_gemini_001 | Seed Gemini pricing data |
| 2025-12-03 | personalities_001 | Add personalities + translations tables |
| 2025-12-12 | home_location_001 | Add user home_location_encrypted |
| 2025-12-21 | memory_pref_001 | Add user memory_enabled + embedding pricing |
| 2025-12-24 | voice_pref_001 | Add user voice_enabled |
| 2025-12-27 | last_login_001 | Add user last_login tracking |
| 2026-01-XX | user_interests_001 | Add user_interests table (Interest Learning) |
| 2026-02-04 | google_api_tracking_001 | Add google_api_pricing, google_api_usage_logs + stats columns |
| 2026-02-27 | scheduled_actions_001 | Add scheduled_actions table |
| 2026-02-28 | user_mcp_servers_001 | Add user_mcp_servers table (evolution F2.1 MCP Per-User) |
| 2026-03-01 | user_mcp_servers_002 | Add domain_description + tool_embeddings_cache to user_mcp_servers |
| 2026-03-19 | journals_001 | Add journals system (journal_entries table) |
| 2026-03-20 | hue_global_config_001 | Add Philips Hue to connector_global_config |
| 2026-03-21 | usage_limits_001 | Add user_usage_limits table (per-user quotas) |
| 2026-05-05 | journals_stratified_001 | ADR-079: add `level`, `confidence`, `evidence_count`, `contradiction_count` to journal_entries; add `journal_portrait_full`, `journal_portrait_brief`, `journal_portrait_compiled_at` to users (all nullable / server_default — fully reversible) |
| 2026-10-14 | cec87eda4868 | ADR-345: add `fishaudio` to `llm_provider_enum` (autocommit block; the downgrade keeps the label) |
| 2026-10-14 | a9326a120b55 | ADR-345: Fish Audio speech and transcription models (and the ElevenLabs v4 pair) join `llm_models` / `llm_model_pricing` — data only, inserted only where unknown |
| 2026-10-14 | 8ba7655b548b | ADR-345: add `fishaudio_pinned_voices`; the pins held in the `voice_tts` / `radio_voice` slots' `provider_config.pinned_voices` move into it and the key is removed (the downgrade writes them back) |
| 2026-10-14 | 4c2e8a6f1d3b | ADR-345: add `users.lia_voices` (JSONB, nullable, nothing backfilled) |
| 2026-10-15 | 7f428c3e0a19 | ADR-345: add the singleton `fishaudio_catalogue_revisions` (revision UUID + pending removals) |
| 2026-10-16 | b62a8d193f04 | Data only: restore the stock personalities' OCEAN/PAD traits the reference seed had dropped, only where all eight columns are absent |
| 2026-10-16 | c8d1f4260e77 | ADR-348: add the efficacy fences to `psyche_states` and the `psyche_efficacy_episodes` table |
| 2026-10-16 | 1ed6c591761a | ADR-345: `users.lia_voices` comment names the per-provider key (no row rewritten) |
| 2026-10-18 | a94e30f821b6 | ADR-350: durable peer capability transfers/components; explicit `skills.peer_authored` and `peer` provenance |
| 2026-10-18 | b05f41e932c7 | Offline MCP `required_header_name` and exact retained transfer `payload_bytes` |
| 2026-12-07 | 77a522764a21 | ADR-405: add `memories.consolidation_checked_at` (NULL = to compare); pin every active `procedural` memory (the downgrade keeps the pins) |

### Alembic Commands

```bash
# Generate new migration (auto-detect changes)
alembic revision --autogenerate -m "add_new_table"

# Apply migrations (upgrade to latest)
alembic upgrade head

# Rollback to an explicitly reviewed target revision
: "${ROLLBACK_TARGET:?Set the reviewed rollback target revision first}"
alembic downgrade "$ROLLBACK_TARGET"

# Show current revision
alembic current

# Show migration history
alembic history --verbose

# Stamp database to specific revision (without running migrations)
alembic stamp head
```

Before a rollback, back up the database and review the migrations between the
deployed revision and the chosen target, including any destructive downgrades
and the application version compatible with the resulting schema. Relative
`-1` has no unique parent at a merge. Downgrading a merge can only split version
markers when its own downgrade changes no schema; this does not undo the
features introduced on either parent branch.

### Migration Best Practices

1. **Always Review Auto-Generated Migrations:**

```bash
# Alembic autogenerate peut manquer certains changements
alembic revision --autogenerate -m "description"

# Toujours éditer le fichier généré avant upgrade
vim alembic/versions/xxx_description.py
```

2. **Test Migrations Locally First:**

```bash
# Replay from scratch and test every direct parent rollback on a throwaway DB
task db:migrate:replay-check
```

3. **Production Deployment (Zero-Downtime):**

```bash
# 1. Backup database
pg_dump -Fc lia_prod > backup_$(date +%Y%m%d).dump

# 2. Apply migration with timeout
alembic upgrade head --sql > migration.sql  # Generate SQL
psql -f migration.sql -v ON_ERROR_STOP=1   # Apply with rollback on error

# 3. Monitor application logs for errors
```

4. **Complex Migrations (Data Migration):**

```python
# alembic/versions/xxx_migrate_data.py
def upgrade():
    # 1. Add new column (nullable)
    op.add_column('users', sa.Column('new_field', sa.String(50), nullable=True))

    # 2. Migrate data
    connection = op.get_bind()
    connection.execute(
        text("UPDATE users SET new_field = old_field WHERE old_field IS NOT NULL")
    )

    # 3. Make column NOT NULL
    op.alter_column('users', 'new_field', nullable=False)

    # 4. Drop old column
    op.drop_column('users', 'old_field')
```

---

## Best Practices

### 1. Schema Design Principles

✅ **DO:**

- Use UUID primary keys (globally unique, secure)
- Add `created_at`, `updated_at` timestamps via mixins
- Use JSONB for flexible metadata (not core fields)
- Implement soft delete for GDPR compliance (`deleted_at`)
- Create composite indexes for common queries
- Use temporal versioning for pricing/rates (`effective_from`, `is_active`)
- Enforce foreign key constraints (data integrity)
- Use Enums for status fields (type safety)

❌ **DON'T:**

- Use auto-increment integers for public-facing IDs (security risk)
- Store sensitive data unencrypted (use Fernet for credentials)
- Create indexes without analyzing query patterns first (bloat)
- Update audit logs (immutable by design)
- Store computed values without incremental update strategy (performance)

### 2. Query Optimization

**Problème: N+1 Queries**

```python
# ❌ BAD: N+1 queries (1 + N lookups)
users = await session.execute(select(User))
for user in users.scalars():
    connectors = await session.execute(
        select(Connector).where(Connector.user_id == user.id)
    )  # N queries

# ✅ GOOD: Single query with JOIN
users = await session.execute(
    select(User)
    .options(selectinload(User.connectors))  # Eager loading
)
```

**Problème: Missing Index**

```sql
-- ❌ BAD: Full table scan on large table
EXPLAIN ANALYZE
SELECT * FROM token_usage_logs
WHERE node_name = 'planner';

-- EXPLAIN: Seq Scan on token_usage_logs (cost=0.00..1234.56 rows=5000)

-- ✅ GOOD: Index scan
CREATE INDEX ix_token_usage_logs_node_name ON token_usage_logs(node_name);

EXPLAIN ANALYZE
SELECT * FROM token_usage_logs
WHERE node_name = 'planner';

-- EXPLAIN: Index Scan using ix_token_usage_logs_node_name (cost=0.42..12.34 rows=5000)
```

### 3. Connection Pooling (SQLAlchemy)

```python
# apps/api/src/infrastructure/database/session.py
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker

# Production configuration
engine = create_async_engine(
    settings.database_url,
    echo=False,  # Disable SQL logging in production
    pool_size=20,  # Base pool size
    max_overflow=10,  # Additional connections under load
    pool_pre_ping=True,  # Health check before using connection
    pool_recycle=3600,  # Recycle connections after 1h
    connect_args={
        "server_settings": {
            "jit": "off",  # Disable JIT for faster simple queries
            "application_name": "lia_api",
        },
        "command_timeout": 30,  # 30s query timeout
    },
)

# Session factory
async_session_maker = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
)
```

### 4. Database Backups

```bash
#!/bin/bash
# Production backup script (daily cron job)

BACKUP_DIR="/backups/postgres"
DATE=$(date +%Y%m%d_%H%M%S)
DB_NAME="lia_prod"

# Full backup (compressed)
pg_dump -Fc -h localhost -U postgres $DB_NAME \
    > "$BACKUP_DIR/${DB_NAME}_${DATE}.dump"

# Retention: Keep 30 days
find $BACKUP_DIR -name "${DB_NAME}_*.dump" -mtime +30 -delete

# Upload to S3 (optional)
aws s3 cp "$BACKUP_DIR/${DB_NAME}_${DATE}.dump" \
    s3://lia-backups/postgres/
```

### 5. Personal-data controls and deployment review

- **Effacement** : le service expurge le compte et purge les tables déclarées
  dans `users/user_data_map.py`; un `DELETE` SQL isolé ne représente pas ce parcours.
- **Export** : la politique classe les données exportées et les objets
  transitoires exclus, dont les commandes applicatives.
- **Audit** : `conversation_audit_log` et `admin_audit_log` retracent les opérations
  prévues par leurs services ; leur accès et leur rétention restent à gérer.
- **Chiffrement** : les credentials concernés utilisent Fernet. TLS protège le
  transport lorsqu'il est configuré ; il ne chiffre pas toutes les colonnes au repos.
- **Rétention** : les politiques applicatives, les journaux d'exploitation et les
  sauvegardes ont des périmètres distincts à vérifier sur l'instance.

Ces contrôles techniques contribuent à la gestion des données personnelles.
Ils ne certifient ni la conformité réglementaire ni la politique d'exploitation.

---

## Troubleshooting

### Problème 1: Slow Query on token_usage_logs

**Symptôme:**

```sql
-- Query takes 5+ seconds
SELECT SUM(cost_eur) FROM token_usage_logs WHERE user_id = :user_id;
```

**Diagnostic:**

```sql
EXPLAIN ANALYZE
SELECT SUM(cost_eur) FROM token_usage_logs WHERE user_id = :user_id;

-- Result: Seq Scan on token_usage_logs (cost=0.00..50000.00 rows=1000000)
```

**Solution:**

```sql
-- Option 1: Use user_statistics cache (recommended)
SELECT total_cost_eur FROM user_statistics WHERE user_id = :user_id;

-- Option 2: Add index (if cache not available)
CREATE INDEX ix_token_usage_logs_user_id_cost
    ON token_usage_logs(user_id, cost_eur);
```

---

### Problème 2: Foreign Key Constraint Violation

**Symptôme:**

```
sqlalchemy.exc.IntegrityError: (psycopg2.errors.ForeignKeyViolation)
insert or update on table "connectors" violates foreign key constraint
"connectors_user_id_fkey"
```

**Diagnostic:**

```python
# User doesn't exist in database
user_id = uuid.UUID("...")
connector = Connector(user_id=user_id, ...)
session.add(connector)
await session.commit()  # ERROR
```

**Solution:**

```python
# Check user exists first
user = await session.get(User, user_id)
if not user:
    raise ValueError(f"User {user_id} not found")

connector = Connector(user_id=user.id, ...)
session.add(connector)
await session.commit()
```

---

### Problème 3: Migration Failed (Alembic)

**Symptôme:**

```bash
alembic upgrade head
# ERROR: relation "new_table" already exists
```

**Diagnostic:**

```sql
-- Check current alembic version
SELECT version_num FROM alembic_version;

-- Check if table exists
SELECT table_name FROM information_schema.tables
WHERE table_schema = 'public' AND table_name = 'new_table';
```

**Solution:**

```bash
# Option 1: Stamp to correct version (if migration was partially applied)
alembic stamp <revision_id>

# Option 2: A reviewed rollback target, after backup and schema diagnosis
: "${ROLLBACK_TARGET:?Set the reviewed rollback target revision first}"
alembic downgrade "$ROLLBACK_TARGET"
alembic upgrade head

# Option 3: Drop table manually and retry
psql -c "DROP TABLE IF EXISTS new_table CASCADE;"
alembic upgrade head
```

---

### Problème 4: Connection Pool Exhausted

**Symptôme:**

```
sqlalchemy.exc.TimeoutError: QueuePool limit of size 20 overflow 10 reached,
connection timed out, timeout 30.00
```

**Diagnostic:**

```python
# Check pool status
from sqlalchemy import inspect
inspector = inspect(engine)
pool = engine.pool
print(f"Pool size: {pool.size()}")
print(f"Checked out: {pool.checkedout()}")
```

**Solution:**

```python
# Option 1: Increase pool size (temporary)
engine = create_async_engine(
    url,
    pool_size=50,  # Increase from 20
    max_overflow=20,  # Increase from 10
)

# Option 2: Find connection leaks (recommended)
# Use async context managers properly
async with async_session_maker() as session:
    # Do work
    await session.commit()
# Connection automatically returned to pool

# ❌ BAD: Connection leak
session = async_session_maker()
# ... work ...
# FORGOT to close() or commit()
```

---

### Problème 5: Deadlock on user_statistics Update

**Symptôme:**

```
psycopg2.errors.DeadlockDetected: deadlock detected
DETAIL: Process 12345 waits for ShareLock on transaction 67890;
blocked by process 54321.
```

**Diagnostic:**

```sql
-- Check current locks
SELECT
    pid,
    usename,
    pg_blocking_pids(pid) as blocked_by,
    query
FROM pg_stat_activity
WHERE wait_event_type = 'Lock';
```

**Solution:**

```python
# Option 1: Use SELECT FOR UPDATE to acquire lock explicitly
async with session.begin():
    # Lock row first
    stats = await session.execute(
        select(UserStatistics)
        .where(UserStatistics.user_id == user_id)
        .with_for_update()  # Explicit lock
    )
    stats = stats.scalar_one()

    # Update
    stats.total_cost_eur += new_cost
    await session.commit()

# Option 2: Use atomic UPDATE (no SELECT)
await session.execute(
    update(UserStatistics)
    .where(UserStatistics.user_id == user_id)
    .values(total_cost_eur=UserStatistics.total_cost_eur + new_cost)
)
```

---

## Ressources

### Documentation Officielle

- **PostgreSQL 16**: https://www.postgresql.org/docs/16/
- **SQLAlchemy 2.0**: https://docs.sqlalchemy.org/en/20/
- **Alembic**: https://alembic.sqlalchemy.org/en/latest/
- **psycopg3**: https://www.psycopg.org/psycopg3/docs/

### Schema Design References

- **OWASP Database Security**: https://cheatsheetseries.owasp.org/cheatsheets/Database_Security_Cheat_Sheet.html
- **GDPR Technical Guidelines**: https://gdpr.eu/data-protection/
- **PostgreSQL Performance Tuning**: https://wiki.postgresql.org/wiki/Performance_Optimization

### LIA Internal Docs

- **[AUTHENTICATION.md](AUTHENTICATION.md)**: BFF Pattern avec sessions
- **[TOKEN_TRACKING_AND_COUNTING.md](TOKEN_TRACKING_AND_COUNTING.md)**: Token tracking architecture
- **[LLM_PRICING_MANAGEMENT.md](LLM_PRICING_MANAGEMENT.md)**: AsyncPricingService détails
- **[HITL.md](HITL.md)**: Plan-level HITL avec plan_approvals
- **[MCP_INTEGRATION.md](MCP_INTEGRATION.md)**: MCP per-user integration (user_mcp_servers)

### Migration Scripts

- **apps/api/alembic/versions/**: 25 migrations historiques
- **apps/api/alembic/env.py**: Configuration Alembic
- **apps/api/src/infrastructure/database/**: Base models et session

---

**Fin de DATABASE_SCHEMA.md** - Documentation complète du schéma PostgreSQL LIA (v1.5, 2026-03-02).
