# Semantic Tool Router

> **Technical Documentation** - Phase 6 LLM-Native Architecture
>
> Version: 1.2
> Date: 2026-01-22
> Related: [ADR-048](../architecture/ADR-048-Semantic-Tool-Router.md) | [LOCAL_EMBEDDINGS.md](LOCAL_EMBEDDINGS.md) | [SEMANTIC_INTENT_DETECTION.md](SEMANTIC_INTENT_DETECTION.md) | [SMART_SERVICES.md](SMART_SERVICES.md) (Semantic Expansion)

---

## Overview

Le Semantic Tool Router remplace le routing basé sur mots-clés par une approche sémantique utilisant des embeddings locaux. Il sélectionne automatiquement les tools pertinents en fonction de la similarité sémantique avec la requête utilisateur.

### Key Features

- **Max-Pooling Strategy** : Évite la dilution sémantique
- **Sélection relative** : les scores cosinus bruts sont étirés en min-max sur
  l'ensemble des candidats puis passés en softmax ; la coupe se fait sur la
  probabilité résultante (`V3_TOOL_CALIBRATED_PRIMARY_MIN`), pas sur un seuil
  absolu. Les deux seuils absolus `SEMANTIC_TOOL_SELECTOR_{HARD,SOFT}_THRESHOLD`
  ont été **supprimés** (ADR-242) : documentés depuis toujours, ils n'étaient
  lus par aucun chemin de code.
- **Gemini Embeddings** : gemini-embedding-001 (1536 dims, 100+ langues)
- **Startup Caching** : Embeddings des tools pré-calculés

---

## Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                    SEMANTIC TOOL ROUTER                         │
├─────────────────────────────────────────────────────────────────┤
│                                                                  │
│  ┌──────────────┐    ┌──────────────────┐    ┌──────────────┐  │
│  │ User Query   │───▶│ OpenAI Embeddings │───▶│ Query Vector │  │
│  │ "mes emails" │    │ (1536 dims)       │    │ [0.12, ...]  │  │
│  └──────────────┘    └──────────────────┘    └──────────────┘  │
│                                                     │           │
│                                                     ▼           │
│  ┌──────────────────────────────────────────────────────────┐  │
│  │              MAX-POOLING COMPARISON                       │  │
│  │                                                            │  │
│  │  get_emails_tool:                                          │  │
│  │    keywords: ["emails récents", "messages", "inbox"]       │  │
│  │    scores:   [0.85, 0.72, 0.45]                           │  │
│  │    MAX = 0.85 ✓                                           │  │
│  │                                                            │  │
│  │  search_contacts_tool:                                     │  │
│  │    keywords: ["contacts", "personnes", "numéro"]          │  │
│  │    scores:   [0.32, 0.28, 0.15]                           │  │
│  │    MAX = 0.32 ✗                                           │  │
│  └──────────────────────────────────────────────────────────┘  │
│                                                     │           │
│                                                     ▼           │
│  ┌──────────────────────────────────────────────────────────┐  │
│  │              DOUBLE THRESHOLD DECISION                    │  │
│  │                                                            │  │
│  │  score >= 0.70  →  HIGH confidence (direct inject)        │  │
│  │  score >= 0.60  →  MEDIUM confidence (uncertainty flag)   │  │
│  │  score < 0.60   →  Not selected                           │  │
│  └──────────────────────────────────────────────────────────┘  │
│                                                                  │
└─────────────────────────────────────────────────────────────────┘
```

---

## Usage

### Basic Usage

```python
from src.domains.agents.services.tool_selector import (
    get_tool_selector,
    initialize_tool_selector,
)

# At startup: initialize with tool manifests.
# Embeddings are cached on disk and reloaded when the content hash matches,
# avoiding API calls on restart. The cache directory is settings-driven
# (TOOL_EMBEDDINGS_CACHE_DIR, relative to the application root) and MUST resolve
# to a mounted volume in production: it used to live in the container's writable
# layer, which `docker compose up --force-recreate` discards — measured 108 cache
# misses for ZERO hits across 27 boots, each of the four workers re-embedding the
# whole catalogue every deploy (ADR-162).
#
# On a miss, ONE worker computes: it takes an exclusive claim on the cache
# (os.open with O_CREAT | O_EXCL) and the others wait for its result rather than
# duplicating it. Without that claim the first boot on the fresh volume had all
# four workers embed the same 713 texts at once, the provider answered a capacity
# 429, and two workers died at startup (ADR-163).
selector = await initialize_tool_selector(registry.list_tool_manifests())

# Select tools for query
result = await selector.select_tools(
    query="montre-moi mes derniers emails",
    max_results=5,
)

# Check results
for tool in result.selected_tools:
    print(f"{tool.tool_name}: {tool.score:.2f} ({tool.confidence})")
    # get_emails_tool: 0.85 (high)
    # list_emails_tool: 0.72 (high)
```

### Checking Confidence

```python
result = await selector.select_tools(query="truc bizarre")

if result.has_uncertainty:
    # At least one selected tool has medium confidence
    print("Warning: uncertain tool selection")

if result.top_score < 0.60:
    # No tools matched
    print("No relevant tools found")
```

### Filtering Available Tools

```python
# Only consider email-related tools
email_tools = [t for t in manifests if t.agent == "emails_agent"]

result = await selector.select_tools(
    query="search inbox",
    available_tools=email_tools,
)
```

---

## Configuration

### Variables .env - Semantic Thresholds

| Variable | Default | Description |
|----------|---------|-------------|
| `SEMANTIC_TOOL_SELECTOR_MAX_TOOLS` | 8 | Max tools retournes |
| `V3_TOOL_CALIBRATED_PRIMARY_MIN` | — | Coupe sur le score **calibré** (softmax), seul seuil réellement appliqué |
| `SEMANTIC_DOMAIN_MAX_DOMAINS` | 5 | Max domains retournes |
| `SEMANTIC_INTENT_HIGH_THRESHOLD` | 0.75 | High confidence intent detection |
| `SEMANTIC_INTENT_FALLBACK_THRESHOLD` | 0.50 | Sous ce seuil → intent "full" |
| `SEMANTIC_FALLBACK_THRESHOLD` | 0.4 | Fallback perplexity/wikipedia |

### LLM du Semantic Pivot

Par défaut, l'analyseur de requête reçoit la requête d'origine et écrit lui-même sa version anglaise (`english_query`), qui alimente le matching anglais en aval. Le **Semantic Pivot**, un appel LLM de traduction dédié lancé avant l'analyseur, ne tourne plus que si `SEMANTIC_PIVOT_ENABLED=true` : son A/B du 14/11/2026 (580 requêtes appariées, 14 langues, trois familles de modèles) n'a mesuré aucun gain de routage, pour un appel de modèle de plus par tour.

Allumé, il est le poste `semantic_pivot` : ses valeurs par defaut sont dans `LLM_DEFAULTS` (`apps/api/src/domains/llm_config/constants.py`) et un administrateur les remplace dans Settings > Administration > LLM Configuration. Aucune variable d'environnement ne configure son modèle.

### Selection is relative, not absolute (Code)

The selector applies no absolute similarity threshold (ADR-242): the raw cosine scores are
min-max stretched, softmaxed at a temperature, and a tool is primary when its calibrated
probability reaches a minimum. The two former absolute thresholds, and the module constants
that kept them, were read by no code path and are gone (ADR-107 amendment 2026-12-04 (b)).

| What | Setting | Module default (`tool_selector.py`) |
|------|---------|-------------------------------------|
| Softmax temperature | `V3_TOOL_SOFTMAX_TEMPERATURE` | `DEFAULT_SOFTMAX_TEMPERATURE` |
| Minimum calibrated probability of a primary tool | `V3_TOOL_CALIBRATED_PRIMARY_MIN` | `DEFAULT_CALIBRATED_PRIMARY_MIN` |
| Tools returned at most | `SEMANTIC_TOOL_SELECTOR_MAX_TOOLS` | `DEFAULT_MAX_TOOLS` |

### Overrides at Init

```python
await selector.initialize(
    tool_manifests=manifests,
    max_tools=5,
    softmax_temperature=settings.v3_tool_softmax_temperature,
    calibrated_primary_min=settings.v3_tool_calibrated_primary_min,
)
```

### Embedding Model

```python
# OpenAI embedding model configuration
EMBEDDING_MODEL = "text-embedding-3-small"
EMBEDDING_DIMENSIONS = 1536
```

---

## Semantic Keywords

Les tools définissent leurs `semantic_keywords` dans leurs manifestes pour améliorer le matching sémantique.

**IMPORTANT** : Les keywords doivent être en **anglais uniquement**. L'analyseur de requête écrit une version anglaise de chaque requête (`english_query`), et c'est elle que le matching compare aux keywords. Une requête française comme "mes emails récents" correspondra correctement au keyword anglais "recent emails" grâce à cette version anglaise.

### Example: Email Tool

```python
# apps/api/src/domains/agents/emails/get_emails_manifest.py

get_emails_catalogue_manifest = ToolManifest(
    name="get_emails_tool",
    agent="emails_agent",
    description="Search emails by query, sender, date range",

    semantic_keywords=[
        # Core search actions
        "get my emails",
        "get my last emails",
        "get my recent emails",
        "fetch my emails",
        "list my emails",
        "show my emails",
        "find emails",
        "search emails",
        "look for emails",
        # Filters
        "unread emails",
        "new messages",
        "latest emails",
        "emails from",
        "emails with attachment",
        "important emails",
        "starred emails",
    ],

    # ... rest of manifest
)
```

### Best Practices for Keywords

1. **English Only** : Tous les keywords en anglais (la version anglaise écrite par l'analyseur gère le multilingue)
2. **Include action + noun** : "search emails", "find contacts", "get calendar events"
3. **Add variations** : "email", "mail", "message" - couvrir les synonymes courants
4. **Natural language phrases** : Inclure des phrases comme l'utilisateur pourrait les dire
5. **No duplicates** : Chaque keyword unique (max-pooling élimine la redondance)
6. **10-20 keywords** : Sweet spot pour coverage vs précision
7. **Discriminate read vs write** : Ensure read-only tools have keywords distinct from mutation tools. Example: `get_events_tool` needs "which appointment do I have on Saturday" (read intent) to avoid being outranked by `update_event_tool`'s "change appointment time" keyword (write intent). Without discriminant keywords, the hybrid scorer may rank the wrong tool higher (see v1.11.1 fix).

---

## Max-Pooling Strategy

### Problem with Average-Pooling

```
Query: "montre mes derniers emails"

Average-Pooling (old):
  keywords = ["emails", "messages", "inbox"]
  combined = embed("emails | messages | inbox")  # Single embedding
  score = cosine(query_emb, combined)
        = 0.58  # Diluted by irrelevant "inbox"

Result: Score too low → tool not selected
```

### Max-Pooling Solution

```
Query: "montre mes derniers emails"

Max-Pooling (new):
  kw_embeddings = [embed("emails"), embed("messages"), embed("inbox")]
  scores = [
      cosine(query_emb, embed("emails"))   = 0.85,
      cosine(query_emb, embed("messages")) = 0.72,
      cosine(query_emb, embed("inbox"))    = 0.45,
  ]
  score = MAX(scores) = 0.85

Result: High score → tool selected with high confidence
```

---

## API Reference

### Classes

#### `SemanticToolSelector`

Main selector class (singleton pattern).

```python
class SemanticToolSelector:
    async def initialize(
        self,
        tool_manifests: list[ToolManifest],
        hard_threshold: float | None = None,
        soft_threshold: float | None = None,
        max_tools: int | None = None,
    ) -> None

    async def select_tools(
        self,
        query: str,
        available_tools: list[ToolManifest] | None = None,
        max_results: int | None = None,
        include_context_utilities: bool = True,
    ) -> ToolSelectionResult

    def get_cached_tools(self) -> list[str]
    def is_initialized(self) -> bool
```

#### `ToolMatch`

Single tool match result.

```python
@dataclass
class ToolMatch:
    tool_name: str
    tool_manifest: ToolManifest
    score: float
    confidence: str  # "high", "medium", "low"
```

#### `ToolSelectionResult`

Complete selection result.

```python
@dataclass
class ToolSelectionResult:
    selected_tools: list[ToolMatch]
    top_score: float
    has_uncertainty: bool
    all_scores: dict[str, float]

    @property
    def tool_names(self) -> list[str]
```

### Functions

```python
# Get singleton instance
async def get_tool_selector() -> SemanticToolSelector

# Initialize at startup
async def initialize_tool_selector(
    tool_manifests: list[ToolManifest]
) -> SemanticToolSelector

# Reset for testing
def reset_tool_selector() -> None
```

---

## Performance

| Metric | Value |
|--------|-------|
| Model Load | ~9s (one-time, Pi 5) |
| Query Embedding | ~50ms |
| Similarity Calculation | ~5ms for 30 tools |
| Total Selection Time | ~55ms |
| Memory (model) | ~470MB |

---

## Debugging

### Enable Debug Logging

```python
# Logs automatically include:
# - semantic_tool_selection_debug_top5: Top 5 tools with best keyword
# - semantic_tool_selection_complete: Final selection summary

# Example log:
{
    "event": "semantic_tool_selection_debug_top5",
    "query": "mes derniers emails",
    "top_5_tools": [
        ("get_emails_tool", 0.852, "derniers emails"),
        ("list_emails_tool", 0.721, "emails récents"),
        ("search_contacts_tool", 0.312, "contacts"),
        ...
    ],
    "hard_threshold": 0.70,
    "soft_threshold": 0.60,
    "strategy": "max-pooling"
}
```

### Testing Tool Selection

```python
# Test in Python shell
from src.domains.agents.services.tool_selector import get_tool_selector

selector = await get_tool_selector()

# Debug all scores
result = await selector.select_tools("mes emails")
for name, score in sorted(result.all_scores.items(), key=lambda x: -x[1])[:10]:
    print(f"{name}: {score:.3f}")
```

---

## Semantic Intent Detection (Phase 7)

En complement du Tool Router, le systeme inclut un **SemanticIntentDetector** qui classifie l'intention utilisateur pour optimiser le filtrage des tools.

### Integration

```
User Query
    |
    v
+-------------------+     +----------------------+
| SemanticToolRouter |     | SemanticIntentDetector|
| (Domain Detection) |     | (Intent Classification)|
+-------------------+     +----------------------+
    |                           |
    | domains: [emails]         | intent: "action"
    |                           |
    v                           v
+-------------------------------------------+
|            PLANNER NODE                    |
|  - Filter by domains (emails_agent only)  |
|  - Filter by intent (action -> CRUD tools)|
+-------------------------------------------+
```

### Intent Types

| Intent | Included Tool Categories |
|--------|--------------------------|
| `action` | BASE + create, update, delete, send, details, readonly |
| `detail` | BASE + details, readonly |
| `search` | BASE + readonly |
| `list` | BASE + readonly |
| `full` | All categories (fallback) |

**BASE** = `{search, list, system}` - toujours inclus

### Documentation Complete

Voir [SEMANTIC_INTENT_DETECTION.md](SEMANTIC_INTENT_DETECTION.md) pour:
- Architecture complete
- Configuration des anchors
- API Reference
- Debugging

---

## Related Documentation

- [ADR-048: Semantic Tool Router](../architecture/ADR-048-Semantic-Tool-Router.md)
- [ADR-049: Embeddings](../architecture/ADR-049-Local-E5-Embeddings.md)
- [LOCAL_EMBEDDINGS.md](LOCAL_EMBEDDINGS.md)
- [SEMANTIC_INTENT_DETECTION.md](SEMANTIC_INTENT_DETECTION.md)
- [CATALOGUE_SYSTEM.md](./AGENT_MANIFEST.md)
