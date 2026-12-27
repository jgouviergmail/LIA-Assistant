# AGENTS.md - Agents, domaines et registre

**Version**: 1.6
**Date**: 2026-12-22
**Auteur**: Documentation Technique LIA
**Statut**: ✅ Complète et Validée

> Un « agent » est un **nom de domaine** : il regroupe des outils dans les manifestes, le catalogue, les métriques et `agent_results` ([ADR-371](../architecture/ADR-371-Domain-Agent-Slots-Leave-With-Their-Nodes.md)). Aucun agent compilé par domaine n'existe : le constructeur générique et l'agent `query_agent` qu'il compilait, enregistré au démarrage et jamais demandé, ont été retirés le 22/12/2026 ([ADR-107](../architecture/ADR-107-Dead-Code-Remediation-S7.md), amendement 2026-12-22 (b)). Le nom `query_agent` reste celui d'un domaine.
> Catalogue : [AGENT_MANIFEST.md](./AGENT_MANIFEST.md).

---

## Table des Matières

1. [Vue d'Ensemble](#vue-densemble)
2. [Architecture](#architecture)
3. [Agent Registry](#agent-registry)
4. [Lifecycle](#lifecycle)
5. [Catalogue & Manifests](#catalogue--manifests)
6. [Domain Taxonomy](#domain-taxonomy)
7. [AgentService](#agentservice)
8. [Testing et Troubleshooting](#testing-et-troubleshooting)
9. [Exemples Pratiques](#exemples-pratiques)
10. [Best Practices](#best-practices)
11. [Ressources](#ressources)

---

## Vue d'Ensemble

### Ce qu'est un agent dans LIA

LIA range ses capacités par **domaines fonctionnels** (contacts, e-mail, agenda, tâches, etc.). Chaque domaine porte un nom d'agent, qui sert d'étiquette commune à ses outils. Ce n'est pas un programme qui tourne.

**Standards utilisés** :
- LangGraph v1.3.0 multi-agent best practices
- LangChain v1.5 agent API (`create_agent`), pour les seules sous-boucles (voir plus bas)
- Registry pattern (un catalogue par application)
- Manifest-driven configuration

### Composants Principaux

```mermaid
graph TB
    subgraph "Application"
        A[FastAPI App] --> B[AgentService]
        B --> C[AgentRegistry, un par application]
    end

    subgraph "Ce que le registre tient"
        C --> D[Checkpointer PostgreSQL]
        C --> E[Store AsyncPostgresStore]
        C --> G[Manifestes d'agents et d'outils]
        C --> I[Instances d'outils]
        C --> J[Index des domaines]
    end

    subgraph "Qui s'en sert"
        G --> P[Planner, mode Pipeline]
        G --> R[Boucle ReAct]
        I --> X[Exécuteur du plan]
        D --> B
        E --> B
    end

    style C fill:#3498db
```

**Architecture Pattern** : **un registre, un catalogue de manifestes, des outils appelés directement**.

### Agents Actuels

Depuis [ADR-371](../architecture/ADR-371-Domain-Agent-Slots-Leave-With-Their-Nodes.md), ces agents sont des **noms de domaine** : ils regroupent les
outils dans les manifestes, le catalogue, les métriques et `agent_results`. Un plan appelle leurs
outils directement (`parallel_executor`) et la boucle ReAct les lie elle-même : aucun n'a de nœud
de graphe ni de prompt de domaine. Le domaine e-mail garde un poste LLM, `emails_agent`, qui rédige
les messages.

| Agent | Domaine | Outils Principaux | Status |
|-------|---------|-------------------|--------|
| `contact_agent` | Google Contacts | search_contacts, list_contacts, get_contact_details + context tools | ✅ Production |
| `email_agent` | Gmail | search_emails, get_email_details, send_email, send_reply, trash_email | ✅ Production |
| `event_agent` | Google Calendar | search_events, get_event_details, create_event, update_event | ✅ Production |
| `file_agent` | Google Drive or OneDrive | get_files, manage_files, share_file, read_spreadsheet, read_document, write_spreadsheet, append_document_text, replace_document_text | ✅ Production |
| `task_agent` | Google Tasks | search_tasks, list_task_lists, get_task_details, create_task, complete_task | ✅ Production |
| `place_agent` | Google Places API (New) | search_places, get_place_details | ✅ Production |
| `weather_agent` | OpenWeatherMap | get_weather | ✅ Production |
| `wikipedia_agent` | Wikipedia API | search_wikipedia | ✅ Production |
| `perplexity_agent` | Perplexity API | search_web | ✅ Production |
| `web_fetch_agent` | Web Fetch (URL → Markdown) | fetch_web_page | ✅ Production |
| `web_search_agent` | Brave + Perplexity | web_search | ✅ Production |
| `brave_agent` | Brave Search | brave_search, brave_news | ✅ Production |
| `route_agent` | Google Routes | compute_routes | ✅ Production |
| `query_agent` | Analyse de données déjà en mémoire (LocalQueryEngine), compétences | local_query_engine, outils des compétences | Nom de domaine ; l'outil d'analyse est offert en mode Pipeline seulement |
| `hue_agent` | Philips Hue Smart Home | list_lights, control_light, list_rooms, control_room, list_scenes, activate_scene | ✅ Production |

### Les sous-boucles : une seule mécanique

Quand une tâche demande sa propre boucle outillée (le navigateur, un serveur MCP, une compétence, un sous-agent de recherche), elle passe par `ReactSubAgentRunner` (`apps/api/src/domains/agents/tools/react_runner.py`). C'est la seule boucle d'agent LangChain que LIA construit. Elle porte les garde-fous du produit : issue typée, budget compté en étapes, passe de clôture sans outil, échec déclaré, registres.

Le constructeur générique d'agents (`build_generic_agent`) en était une seconde, sans ces garde-fous, et ne compilait qu'un agent que rien n'exécutait. Il n'existe plus : ne pas le recréer pour un nouveau domaine. Un besoin de sous-boucle se sert du runner.

---

## Architecture

### 1. Niveaux d'Architecture

#### Niveau 1 : Application (AgentService)

**Fichier** : `apps/api/src/domains/agents/api/service.py`

**Responsabilités** :
- Gestion du LangGraph principal (router → planner → task_orchestrator → response, ou la boucle ReAct)
- Streaming SSE des réponses
- HITL orchestration
- Token tracking

#### Niveau 2 : Registre (AgentRegistry)

**Fichier** : `apps/api/src/domains/agents/registry/agent_registry.py`

**Responsabilités** :
- Catalogue : manifestes d'agents et d'outils, instances d'outils
- Index des domaines (filtrage dynamique)
- Les deux dépendances avec lesquelles le graphe est compilé : le checkpointer et le store

Il ne construit ni ne met en cache aucun agent.

#### Niveau 3 : Outils

**Fichiers** : `apps/api/src/domains/agents/tools/` et les `catalogue_manifests.py` de chaque domaine.

Un plan (mode Pipeline) appelle les outils directement par `parallel_executor` ; la boucle ReAct lie ceux que le tour peut offrir. Voir [TOOLS.md](./TOOLS.md).

---

### 2. Flux d'Exécution

```mermaid
sequenceDiagram
    participant User
    participant AgentService
    participant Router
    participant Planner
    participant TaskOrchestrator
    participant Tools
    participant Response

    User->>AgentService: POST /chat
    AgentService->>Router: Analyze intent
    Router->>Router: Detect domains ["contacts", "email"]
    Router->>Planner: Next: planner

    Planner->>Planner: Load filtered catalogue<br/>(contacts + email tools only)
    Planner->>Planner: Generate ExecutionPlan
    Planner->>Planner: Validate plan
    Planner->>TaskOrchestrator: Next: task_orchestrator

    TaskOrchestrator->>TaskOrchestrator: Parse plan.steps
    TaskOrchestrator->>TaskOrchestrator: Compute waves (DependencyGraph)

    par Parallel Execution (asyncio)
        TaskOrchestrator->>Tools: Execute steps 1-3<br/>(search_contacts, get_details)
        Tools-->>TaskOrchestrator: Results
    and
        TaskOrchestrator->>Tools: Execute step 4<br/>(send_email)
        Tools-->>TaskOrchestrator: Results
    end

    TaskOrchestrator->>TaskOrchestrator: Aggregate agent_results
    TaskOrchestrator->>Response: Next: response

    Response->>Response: Format results with Markdown
    Response->>User: SSE Stream
```

---

## Agent Registry

### Ce que le registre tient

```python
class AgentRegistry:
    """The catalogue of an agent turn, with the two dependencies the graph is compiled with."""

    def __init__(self, checkpointer: Any | None = None, store: Any | None = None) -> None:
        self._checkpointer = checkpointer
        self._store = store

        # Catalogue manifests (planner, ReAct loop)
        self._tool_manifests: dict[str, ToolManifest] = {}
        self._agent_manifests: dict[str, AgentManifest] = {}

        # Domain index: domain -> agents and tools
        self._domain_to_agents: dict[str, list[str]] = {}
        self._domain_to_tools: dict[str, list[str]] = {}

        # Tool instances the executor invokes
        self._tool_instances: dict[str, Any] = {}
```

| Méthode | Rôle |
|---------|------|
| `register_agent_manifest`, `list_agent_manifests` | Les domaines déclarés |
| `register_tool_manifest`, `get_tool_manifest`, `list_tool_manifests` | Ce que le planner et la boucle peuvent offrir |
| `register_tool_instance`, `get_tool_instance` | Ce que l'exécuteur appelle |
| `rebuild_domain_index` | L'index domaine → agents et outils |
| `get_checkpointer`, `get_store` | Les dépendances du graphe |
| `get_stats` | Ce que le registre contient |

### Global Registry Singleton

```python
from src.domains.agents.registry import get_global_registry, set_global_registry

set_global_registry(registry)        # une fois, au démarrage
registry = get_global_registry()     # partout ailleurs
```

`get_global_registry()` crée un registre vide si rien n'a été posé (cas des tests) et le journalise : en production, le démarrage le pose avant toute lecture.

---

## Lifecycle

### Startup

**Fichier** : `apps/api/src/infrastructure/startup/agents.py::init_agent_registry`

**Ordre d'initialisation** :
1. Checkpointer (PostgreSQL), reçu du pas de démarrage précédent
2. Store des contextes (`get_tool_context_store`)
3. `AgentRegistry(checkpointer=..., store=...)`
4. `initialize_catalogue(registry)` : tous les manifestes d'agents et d'outils (les familles optionnelles seulement si leur drapeau est actif)
5. Les contrôles de complétude, qui refusent le démarrage sur une déclaration manquante (`StartupCompletenessError`)
6. `set_global_registry(registry)`

Aucun agent n'est enregistré ni construit à cette étape : il n'y en a plus.

---

### Runtime (AgentService)

```python
# apps/api/src/domains/agents/api/service.py

from src.domains.agents.registry import get_global_registry

class AgentService:
    """Service for managing LangGraph agent executions."""

    def _build_graph(self) -> CompiledStateGraph:
        """
        Build the main LangGraph orchestration graph.

        Lazy initialization: Called on first chat request.
        """
        registry = get_global_registry()

        # Get checkpointer and store from registry
        checkpointer = registry.get_checkpointer()
        store = registry.get_store()

        # Build graph
        builder = StateGraph(MessagesState)

        # Add core nodes
        builder.add_node(NODE_ROUTER, router_node)
        builder.add_node(NODE_PLANNER, planner_node)
        builder.add_node(NODE_APPROVAL_GATE, approval_gate_node)
        builder.add_node(NODE_TASK_ORCHESTRATOR, task_orchestrator_node)
        builder.add_node(NODE_RESPONSE, response_node)

        # No agent node: a plan calls the tools directly (ADR-371), and the
        # browser runs its own loop inside browser_task_tool (ADR-371 amendment 2026-12-06)

        # Set entry point (F4: compaction before router)
        builder.set_entry_point(NODE_COMPACTION)
        builder.add_edge(NODE_COMPACTION, NODE_ROUTER)

        # Add conditional edges
        builder.add_conditional_edges(NODE_ROUTER, route_from_router)
        builder.add_conditional_edges(NODE_PLANNER, route_from_planner)
        builder.add_conditional_edges(NODE_APPROVAL_GATE, route_from_approval_gate)

        # Add edges
        builder.add_edge(NODE_TASK_ORCHESTRATOR, NODE_RESPONSE)
        builder.add_edge(NODE_RESPONSE, END)

        # Compile graph with checkpointer and store
        graph = builder.compile(
            checkpointer=checkpointer,
            store=store,
            interrupt_before=[NODE_APPROVAL_GATE],  # HITL plan approval
        )

        logger.info("langgraph_compiled", node_count=len(graph.nodes))

        return graph
```

**Key points** :
- Graph est compilé avec checkpointer et store du registry
- Aucun agent n'est un nœud : un plan appelle les outils, et le navigateur mène sa boucle dans `browser_task_tool` (ADR-371, amendement 2026-12-06)
- Lazy build : Graph construit seulement au premier `/chat` request

---

## Catalogue & Manifests

### Architecture du Catalogue

Le **catalogue de manifests** est une base de données déclarative de tous les agents et outils disponibles, utilisée par le planner pour générer des plans d'exécution.

```mermaid
classDiagram
    class AgentManifest {
        +name: str
        +description: str
        +tools: list[str]
        +version: str
        +domain: str
    }

    class ToolManifest {
        +name: str
        +agent: str
        +description: str
        +parameters: list[ParameterSchema]
        +cost: CostProfile
        +permissions: PermissionProfile
        +version: str
        +response_schema: dict
    }

    class CostProfile {
        +est_tokens_in: int
        +est_tokens_out: int
        +est_latency_ms: int
        +cached_by_default: bool
    }

    class PermissionProfile {
        +oauth_scopes: list[str]
        +hitl_required: bool
        +hitl_strategy: str
    }

    class ParameterSchema {
        +name: str
        +type: str
        +required: bool
        +description: str
        +examples: list[Any]
    }

    AgentManifest --> ToolManifest : tools
    ToolManifest --> CostProfile : cost
    ToolManifest --> PermissionProfile : permissions
    ToolManifest --> ParameterSchema : parameters
```

### Tool Manifest (Exemple)

```python
@dataclass
class ToolManifest:
    """
    Declarative manifest for a tool (used by Planner LLM for catalogue).

    This manifest provides all metadata needed by the Planner to:
    - Understand tool capabilities
    - Estimate cost and latency
    - Check permissions and OAuth scopes
    - Determine HITL requirements
    - Validate parameters

    Attributes:
        name: Unique tool identifier (e.g., "search_contacts_tool").
        agent: Agent this tool belongs to (e.g., "contact_agent").
        description: Brief tool description for LLM (1-2 sentences).
        parameters: List of parameter schemas (inputs).
        cost: Cost profile (token estimates, latency).
        permissions: Permission requirements (OAuth scopes, HITL).
        version: Tool version (semantic versioning).
        response_schema: Expected response structure (for LLM guidance).
        field_mappings: Parameter name normalization rules.
        outputs: Legacy output field schemas (deprecated).

    Example:
        >>> manifest = ToolManifest(
        ...     name="search_contacts_tool",
        ...     agent="contact_agent",
        ...     description="Search Google Contacts by name, email, or phone",
        ...     parameters=[
        ...         ParameterSchema(
        ...             name="query",
        ...             type="string",
        ...             required=True,
        ...             description="Search query (name, email, or phone)",
        ...         ),
        ...         ParameterSchema(
        ...             name="limit",
        ...             type="integer",
        ...             required=False,
        ...             description="Max results (default: 10)",
        ...         ),
        ...     ],
        ...     cost=CostProfile(
        ...         est_tokens_in=150,
        ...         est_tokens_out=800,
        ...         est_latency_ms=800,
        ...     ),
        ...     permissions=PermissionProfile(
        ...         oauth_scopes=["https://www.googleapis.com/auth/contacts.readonly"],
        ...         hitl_required=False,
        ...     ),
        ...     version="1.0.0",
        ... )
    """
    name: str
    agent: str
    description: str
    parameters: list[ParameterSchema]
    cost: CostProfile
    permissions: PermissionProfile
    version: str
    response_schema: dict[str, Any] | None = None
    field_mappings: dict[str, str] | None = None
    outputs: list[OutputFieldSchema] | None = None  # Legacy
    semantic_keywords: list[str] | None = None  # For Semantic Tool Router
```

### Semantic Tool Router (ADR-048)

> **Nouveauté v1.1** : Sélection intelligente des tools via embeddings sémantiques.

Le **SemanticToolSelector** remplace le routing par mots-clés par une approche sémantique :

```python
# apps/api/src/domains/agents/services/tool_selector.py
class SemanticToolSelector:
    """
    Semantic tool selection using Gemini embedding-001.

    Strategy: Hybrid (description + keyword embeddings, alpha-weighted)
    - For each tool, compute MAX(cosine(query, keyword_i))
    - Avoids semantic dilution from averaging
    - Disk cache: embeddings persisted to tool_embeddings_cache.json
      (SHA-256 content hash invalidation on tool/model change)

    Thresholds:
    - >= 0.70: High confidence
    - >= 0.60: Medium confidence (uncertainty flag)
    """
```

**Semantic Keywords dans les Manifests** :

```python
# Exemple: emails/get_emails_manifest.py
get_emails_catalogue_manifest = ToolManifest(
    name="get_emails_tool",
    semantic_keywords=[
        "search emails", "find messages", "inbox",
        "chercher emails", "mes messages",  # FR
        "emails récents", "derniers emails",
    ],
    # ...
)
```

**Bénéfices** :
- ✅ Zero i18n maintenance (100+ langues via OpenAI embeddings multilingues)
- ✅ +48% accuracy vs keywords (0.90 vs 0.61)
- ✅ High-quality 1536-dim embeddings

**Voir** : [SEMANTIC_ROUTER.md](SEMANTIC_ROUTER.md) | [ADR-048](../architecture/ADR-048-Semantic-Tool-Router.md)

### Le catalogue que lit le planner

Le registre ne sérialise aucun catalogue pour le planner : il **garde** les manifestes
(`list_tool_manifests`, `get_tool_manifest`, `list_agent_manifests`). Ce que le planner lit
est construit, à chaque tour, par `SmartCatalogueService`
(`src/domains/agents/services/smart_catalogue_service.py`) :

- `filter_for_intelligence(intelligence, panic_mode=...)` ne retient que les outils des
  domaines détectés, dans le catalogue du tour (`services/turn_catalogue.build_turn_catalogue`,
  ADR-280) ; le mode « panic » élargit une seule fois si le planner a échoué sur le catalogue
  filtré, par une issue connue (jamais après un appel perdu, ADR-221) ;
- `_manifest_to_dict(manifest)` écrit chaque outil sous sa forme compacte : nom, description,
  paramètres (avec leurs bornes `min` / `max`, leur `enum` et leur `pattern` quand le validateur
  les applique, ADR-184), `result_key` et sorties `chemin:type[:type sémantique]`.

Les deux exports que le registre portait (`export_for_prompt`, `export_for_prompt_filtered`) et
leurs caches n'avaient plus d'appelant ; ils ont été retirés le 2026-12-04 (ADR-107, amendement
du même jour).

---

## Domain Taxonomy

### Architecture du Domain Filtering

Le **domain filtering** permet de réduire drastiquement le nombre d'outils chargés dans le prompt du planner en ne chargeant que les outils des domaines détectés par le router.

```mermaid
graph TB
    A[User Query] --> B[Router Node]
    B --> C{Detect Domains}
    C -->|contacts| D[Load Contacts Tools]
    C -->|email| E[Load Email Tools]
    C -->|calendar| F[Load Calendar Tools]

    D --> G[Filtered Catalogue]
    E --> G
    F --> G

    G --> H[Planner Node]
    H --> I[Generate Plan with 3-5 tools instead of 30+]

    style C fill:#3498db
    style G fill:#2ecc71
    style I fill:#e67e22
```

### Domain Registry

**Fichier** : `apps/api/src/domains/agents/registry/domain_taxonomy.py`

```python
from dataclasses import dataclass


@dataclass
class DomainMetadata:
    """
    Metadata for a domain in the multi-agent system.

    Attributes:
        identifier: Unique domain identifier (e.g., "contacts", "email").
        display_name: Human-readable name (e.g., "Google Contacts").
        description: Brief description of domain capabilities.
        icon: Icon identifier (for UI).
        default_agent: Default agent for this domain (e.g., "contact_agent").
        cross_domain: If True, domain tools are always included (e.g., "context").
    """
    identifier: str
    display_name: str
    description: str
    icon: str
    default_agent: str
    cross_domain: bool = False


# ============================================================================
# Domain Registry
# ============================================================================

DOMAIN_REGISTRY: dict[str, DomainMetadata] = {
    "contacts": DomainMetadata(
        identifier="contacts",
        display_name="Google Contacts",
        description="Manage Google Contacts (search, list, get details)",
        icon="users",
        default_agent="contact_agent",
    ),
    "email": DomainMetadata(
        identifier="email",
        display_name="Gmail",
        description="Send and manage emails via Gmail",
        icon="mail",
        default_agent="email_agent",
    ),
    "calendar": DomainMetadata(
        identifier="calendar",
        display_name="Google Calendar",
        description="Create and manage calendar events",
        icon="calendar",
        default_agent="event_agent",
    ),
    "tasks": DomainMetadata(
        identifier="tasks",
        display_name="Google Tasks",
        description="Manage tasks and to-do lists",
        icon="check-square",
        default_agent="task_agent",
    ),
    "context": DomainMetadata(
        identifier="context",
        display_name="Context Management",
        description="Cross-domain context utilities (resolve_reference, etc.)",
        icon="link",
        default_agent="context_agent",
        cross_domain=True,  # ✅ Always included
    ),
}
```

### Domain Index Building

```python
def _build_domain_index(self) -> None:
    """
    Build reverse index: domain -> agents -> tools.

    This index enables fast filtered lookups for dynamic domain loading.
    Called automatically after catalogue initialization.

    Example Index:
        _domain_to_agents = {
            "contacts": ["contact_agent"],
            "email": ["email_agent"],
        }
        _domain_to_tools = {
            "contacts": ["search_contacts_tool", "list_contacts_tool"],
            "email": ["send_email_tool", "get_emails_tool"],
        }
    """
    with self._catalogue_lock:
        # Clear existing index
        self._domain_to_agents.clear()
        self._domain_to_tools.clear()
        self._filtered_cache.clear()

        # Build agent index
        for agent_name, agent_manifest in self._agent_manifests.items():
            # The ONE door from an agent to the domain a request names
            # (domain_taxonomy.home_domain), the catalogue's filter reads it too
            domain = home_domain(agent_name)

            # Validate against DOMAIN_REGISTRY
            if domain not in DOMAIN_REGISTRY:
                logger.warning(
                    "domain_index_agent_unknown_domain",
                    agent=agent_name,
                    extracted_domain=domain,
                    message=f"Agent domain '{domain}' not in DOMAIN_REGISTRY. "
                    f"Add to domain_taxonomy.py for proper filtering.",
                )

            # Add agent to domain mapping
            if domain not in self._domain_to_agents:
                self._domain_to_agents[domain] = []
            self._domain_to_agents[domain].append(agent_name)

            # Build tool index for this agent
            if domain not in self._domain_to_tools:
                self._domain_to_tools[domain] = []

            for tool_name in agent_manifest.tools:
                if tool_name in self._tool_manifests:
                    self._domain_to_tools[domain].append(tool_name)

        logger.info(
            "domain_index_built",
            domains=list(self._domain_to_agents.keys()),
            agents_count=sum(len(agents) for agents in self._domain_to_agents.values()),
            tools_count=sum(len(tools) for tools in self._domain_to_tools.values()),
        )
```

### Ce que l'index sert encore

Depuis le retrait de l'export filtré (2026-12-04), plus rien ne lit les deux tables
`_domain_to_agents` / `_domain_to_tools` : le filtrage par domaine du planner passe par
`SmartCatalogueService` (voir « Le catalogue que lit le planner »). La passe reste appelée au
démarrage pour son avertissement `domain_index_agent_unknown_domain`, qui nomme un agent dont le
domaine manque à `DOMAIN_REGISTRY`.

---

## AgentService

### Architecture du Service

Le `AgentService` orchestre le graph LangGraph principal et gère les interactions avec les agents.

```python
class AgentService(
    GraphManagementMixin,
    StreamingMixin,
):
    """
    Service for managing LangGraph agent executions.
    Handles graph building, streaming responses, and session management.

    Composed with mixins for:
    - GraphManagementMixin: Graph lifecycle and lazy initialization
    - StreamingMixin: SSE streaming and event conversion
    """

    def __init__(self) -> None:
        """Initialize service (lazy graph build via GraphManagementMixin)."""
        super().__init__()
        logger.info("agent_service_initialized")

    def _build_graph(self) -> CompiledStateGraph:
        """
        Build the main LangGraph orchestration graph.

        Lazy initialization: Called on first chat request.
        """
        registry = get_global_registry()
        checkpointer = registry.get_checkpointer()
        store = registry.get_store()

        # Build graph (omitted for brevity - see docs/ARCHITECTURE_LANGRAPH.md)
        builder = StateGraph(MessagesState)
        # ... add nodes, edges, conditional edges

        graph = builder.compile(
            checkpointer=checkpointer,
            store=store,
            interrupt_before=[NODE_APPROVAL_GATE],
        )

        return graph

    async def chat(
        self,
        message: str,
        conversation_id: uuid.UUID,
        user_id: uuid.UUID,
        db: AsyncSession,
    ) -> AsyncGenerator[ChatStreamChunk, None]:
        """
        Stream chat response via SSE.

        Args:
            message: User message
            conversation_id: Conversation UUID
            user_id: User UUID
            db: Database session

        Yields:
            ChatStreamChunk with SSE events
        """
        # Build graph lazily
        if self.graph is None:
            self.graph = self._build_graph()

        # Generate run_id
        run_id = generate_run_id()

        # Build config
        config = RunnableConfig(
            configurable={"thread_id": str(conversation_id)},
            metadata={"run_id": run_id, "user_id": str(user_id)},
        )

        # Stream graph execution
        async for chunk in self.graph.astream(input_state, config, stream_mode="updates"):
            # Convert to SSE chunks
            yield await self._convert_chunk_to_sse(chunk)
```

**Mixins** :
- `GraphManagementMixin` : Lifecycle du graph (build, rebuild)
- `StreamingMixin` : Conversion des événements LangGraph → SSE

### Context Variable Setup in `_stream_with_new_services()`

The actual per-request streaming entry point is `_stream_with_new_services()`. It is responsible for
setting up and tearing down all Python `contextvars.ContextVar` tokens that make request-scoped
state available to downstream nodes and tools without explicit parameter threading.

The setup sequence, executed before the main `async with tracker:` block, is:

1. **`admin_mcp_disabled_ctx`** — set to the user's `admin_mcp_disabled_servers` JSONB field (set
   of server IDs the user has individually disabled).
2. **`user_mcp_tools_ctx`** (via `setup_user_mcp_tools()`) — populated with the MCP tools fetched
   and registered for this specific user for the duration of the request.
3. **`request_tool_manifests_ctx`** (via `build_request_tool_manifests(registry)`) — populated with
   the per-request filtered tool manifests built from the global `AgentRegistry`. This gives every
   node access to the complete, pre-built manifest map without re-querying the registry on each
   node invocation. See **ADR-061** for the centralized component activation design that motivates
   this pattern.

All three tokens are reset in **both the success path and the error/exception path** to guarantee
that no stale context bleeds across requests, even on unhandled exceptions:

```python
# Success path (after streaming completes)
cleanup_user_mcp_tools(_user_mcp_token)
admin_mcp_disabled_ctx.reset(_admin_mcp_token)
active_skills_ctx.reset(_active_skills_token)
request_tool_manifests_ctx.reset(_manifests_token)

# Error path (except block — identical cleanup)
cleanup_user_mcp_tools(_user_mcp_token)
admin_mcp_disabled_ctx.reset(_admin_mcp_token)
active_skills_ctx.reset(_active_skills_token)
request_tool_manifests_ctx.reset(_manifests_token)
```

---

## Testing et Troubleshooting

### Vérifier le Registry

```bash
# Ouvrir Python REPL
python

>>> from src.domains.agents.registry import get_global_registry
>>> registry = get_global_registry()
>>>
>>> registry.get_stats()
{
    'has_checkpointer': True,
    'has_store': True,
    'catalogue': {
        'agent_manifests': ...,
        'tool_manifests': ...,
        'agents': ['contact_agent', 'context_agent', ...],
        'tools': ['search_contacts_tool', 'list_contacts_tool', ...]
    }
}
```

### Vérifier les Manifests

```python
>>> from src.domains.agents.registry import get_global_registry
>>> registry = get_global_registry()
>>>
>>> # List agent manifests
>>> manifests = registry.list_agent_manifests()
>>> for m in manifests:
...     print(f"{m.name} v{m.version} - {len(m.tools)} tools")
>>>
>>> # Get tool manifest
>>> manifest = registry.get_tool_manifest("search_contacts_tool")
>>> print(f"Cost: {manifest.cost.est_tokens_in} in, {manifest.cost.est_tokens_out} out")
Cost: 150 in, 800 out
>>>
>>> # Count what the catalogue holds
>>> stats = registry.get_stats()["catalogue"]
>>> print(f"Agents: {stats['agent_manifests']}, tools: {stats['tool_manifests']}")
Agents: ..., tools: ...
```

### Troubleshooting « outil introuvable »

**Symptôme** : `ToolManifestNotFound` à la lecture d'un manifeste, ou un outil absent du catalogue du tour.

**Causes à vérifier, dans l'ordre** :
1. Le manifeste n'est pas déclaré dans le `catalogue_manifests.py` de son domaine, ou son domaine n'est pas chargé par `initialize_catalogue` (famille optionnelle dont le drapeau est coupé).
2. Le module de l'outil n'a pas pu être importé : hors production, `_import_tool_modules` lève ; en production il compte `tool_module_import_failures_total`.
3. L'outil existe mais le tour ne l'offre pas : capacité coupée, connecteur absent, mode d'exécution non déclaré (`build_turn_catalogue`).

---

## Exemples Pratiques

### Exemple 1 : Ajouter un Domaine

Un domaine n'a ni builder, ni nœud de graphe, ni poste LLM, ni prompt à lui
([ADR-371](../architecture/ADR-371-Domain-Agent-Slots-Leave-With-Their-Nodes.md)) : il existe par ses outils et ses manifestes.

**Étape 1** : Écrire les outils (`apps/api/src/domains/agents/tools/{domain}_tools.py`), voir
[GUIDE_TOOL_CREATION.md](../guides/GUIDE_TOOL_CREATION.md).

**Étape 2** : Déclarer les manifestes (`apps/api/src/domains/agents/{domain}/catalogue_manifests.py`) :
un `ToolManifest` par outil, un `AgentManifest` qui les regroupe. C'est ce que lisent le planner et
la boucle ReAct.

**Étape 3** : Enregistrer les manifestes dans le catalogue, voir
[GUIDE_AGENT_CREATION.md](../guides/GUIDE_AGENT_CREATION.md).

**Étape 4** : Tester

```bash
curl -X POST http://localhost:8000/api/v1/agents/chat \
  -H "Content-Type: application/json" \
  -d '{
    "message": "Send an email to john@example.com",
    "conversation_id": "...",
    "user_id": "..."
  }'
```

---

### Exemple 2 : Domain Filtering

**Scénario** : la requête touche deux domaines (contacts + e-mail).

```python
from src.domains.agents.services import get_smart_catalogue_service

# `intelligence` est le résultat de l'analyse de la requête : il porte les
# domaines détectés. Le service ne retient que leurs outils, dans le catalogue
# du tour.
filtered = get_smart_catalogue_service().filter_for_intelligence(intelligence)

filtered.domains_included   # les domaines dont des outils sont offerts
filtered.get_tool_names()   # les outils que le planner peut citer
filtered.token_estimate     # ce que le catalogue coûte au prompt
filtered.to_prompt_string() # le JSON compact injecté dans le prompt du planner

# Si le planner échoue sur ce catalogue, une seule seconde tentative l'élargit :
expanded = get_smart_catalogue_service().filter_for_intelligence(intelligence, panic_mode=True)
```

Le catalogue filtré ne porte que les outils utiles à la requête : c'est ce qui tient le prompt
du planner à une fraction du catalogue complet.

---

## Best Practices

### 1. Un domaine, pas un agent compilé

**✅ DO** :
- Déclarer un domaine par ses manifestes et ses outils
- Passer par `ReactSubAgentRunner` quand une tâche demande sa propre boucle
- Use versioned prompts (`load_prompt()`)

**❌ DON'T** :
- Recréer un constructeur d'agents par domaine ou un nœud de graphe par domaine
- Hardcode model/temperature : un poste LLM se règle dans l'administration
- Skip prompt versioning

### 2. Registry Management

**✅ DO** :
- Use global registry singleton
- Provide checkpointer + store
- Build domain index after manifest loading

**❌ DON'T** :
- Create multiple registries
- Forget to set global registry

### 3. Catalogue Manifests

**✅ DO** :
- Use YAML manifests for tools
- Provide accurate cost estimates
- Specify OAuth scopes
- Mark HITL requirements

**❌ DON'T** :
- Hardcode manifests in code
- Skip cost/permission metadata
- Forget to register manifests

### 4. Domain Filtering

**✅ DO** :
- Always include "context" domain
- Use filtered export when domains detected
- Fallback to full catalogue if confidence < 0.7
- Cache filtered catalogues

**❌ DON'T** :
- Load all tools for single-domain queries
- Skip domain detection in router
- Forget cross-domain utilities

---

## Ressources

### Documentation Externe

- [LangGraph Multi-Agent Best Practices](https://langchain-ai.github.io/langgraph/how-tos/multi-agent/)
- [LangChain Agent API v1.0](https://python.langchain.com/docs/modules/agents/)
- [Registry Pattern (Martin Fowler)](https://martinfowler.com/eaaCatalog/registry.html)

### Documentation Interne

- [ARCHITECTURE_LANGRAPH.md](../ARCHITECTURE_LANGRAPH.md) - LangGraph global
- [TOOLS.md](./TOOLS.md) - Système d'outils
- [PLANNER.md](./PLANNER.md) - Planner Node
- [ROUTER.md](./ROUTER.md) - Router Node avec domain detection
- [AGENT_MANIFEST.md](./AGENT_MANIFEST.md) - Catalogue de manifests (à générer)
- [OBSERVABILITY_AGENTS.md](./OBSERVABILITY_AGENTS.md) - Observabilité

### Fichiers Source

- `apps/api/src/domains/agents/registry/agent_registry.py` - Registre (catalogue, index des domaines, dépendances du graphe)
- `apps/api/src/domains/agents/registry/catalogue_loader.py` - Chargement des manifestes
- `apps/api/src/domains/agents/tools/react_runner.py` - La boucle des sous-agents
- `apps/api/src/domains/agents/registry/domain_taxonomy.py` - Domain registry
- `apps/api/src/domains/agents/registry/catalogue.py` - Manifest schemas
- `apps/api/src/domains/agents/api/service.py` - AgentService
- `apps/api/src/infrastructure/startup/agents.py` - Initialisation du registre au démarrage

---

**Document mis à jour le** : 2026-12-22
**Auteur** : Documentation Technique LIA
**Statut** : ✅ Complète et Validée
