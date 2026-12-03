# Semantic Intent Detection

> ⚠️ **DOCUMENT HISTORIQUE (2026-07-11)** : le `SemanticIntentDetector` (classification
> d'intention par embeddings) **n'existe plus dans le code**. La détection d'intention
> est aujourd'hui portée par le **QueryAnalyzerService** (LLM-based, champ `intent`
> action/conversation + heuristiques de mutation) — voir
> [SMART_SERVICES.md](SMART_SERVICES.md). Seul le champ d'état `detected_intent`
> subsiste comme vestige lu par `response_node`. Ce document décrit l'ancien système.
>
> **Technical Documentation** - Phase 7 Token Optimization
>
> Version: 1.1
> Date: 2025-12-27
> Related: [SEMANTIC_ROUTER.md](SEMANTIC_ROUTER.md) | [ROUTER.md](ROUTER.md) | [PLANNER.md](PLANNER.md)

---

## Overview

Le **SemanticIntentDetector** est un service de classification d'intention basé sur des embeddings OpenAI text-embedding-3-small (1536 dims). Il remplace la detection par mots-clés (`keyword_strategies.py`) pour determiner la strategie de filtrage des tools.

### Key Features

- **Zero Maintenance** : Plus de listes de mots-cles a maintenir par langue
- **Multilingual Native** : OpenAI embeddings gerent automatiquement FR/EN/DE/ES/...
- **Max-Pooling Strategy** : Meilleure precision semantique
- **Category-Based Filtering** : Filtrage intelligent par categorie de tool
- **Fallback Mechanism** : Retry avec strategie "full" si echec

---

## Architecture

```
                          USER QUERY
                              |
                              v
+-------------------------------------------------------------+
|                      ROUTER NODE                             |
|                                                              |
|  1. SemanticIntentDetector                                   |
|     Query: "envoie un email a Jean"                         |
|              |                                               |
|              v                                               |
|     +-----------------------+                                |
|     | OpenAI Embeddings     |                                |
|     | (1536 dims)           |                                |
|     +-----------------------+                                |
|              |                                               |
|              v                                               |
|     +-----------------------+                                |
|     | Max-Pooling vs        |                                |
|     | Intent Anchors (EN)   |                                |
|     +-----------------------+                                |
|              |                                               |
|              v                                               |
|     Intent: "action" (0.87)                                  |
|                                                              |
|  2. Turn Type Refinement                                     |
|     - REFERENCE_PURE  -> strategy = "detail"                |
|     - REFERENCE_ACTION -> strategy = detected_intent        |
|     - ACTION          -> strategy = detected_intent         |
|                                                              |
|  3. Store in State: detected_intent                          |
+-------------------------------------------------------------+
                              |
                              v
+-------------------------------------------------------------+
|                      PLANNER NODE                            |
|                                                              |
|  1. Read detected_intent from state                          |
|  2. Load filtered catalogue by category                      |
|                                                              |
|     Strategy -> Categories Included                          |
|     ----------------------------------------                 |
|     action   -> BASE + create/update/delete/send/details    |
|     detail   -> BASE + details + readonly                   |
|     search   -> BASE + readonly                             |
|     list     -> BASE + readonly                             |
|     full     -> ALL categories                              |
|                                                              |
|     BASE = {search, list, system}                           |
|                                                              |
|  3. If planner fails AND strategy != "full"                 |
|     -> FALLBACK: Retry with strategy = "full"               |
+-------------------------------------------------------------+
```

---

## Intent Types

Le systeme detecte 5 types d'intentions :

| Intent | Description | Tool Categories |
|--------|-------------|-----------------|
| `action` | Actions CRUD (creer, modifier, supprimer, envoyer) | BASE + create, update, delete, send, details, readonly |
| `detail` | Demande de details sur un element | BASE + details, readonly |
| `search` | Recherche d'elements | BASE + readonly |
| `list` | Lister des elements | BASE + readonly |
| `full` | Fallback (faible confiance) | ALL |

**BASE** = `{search, list, system}` - toujours inclus

---

## Tool Categories

Chaque outil natif déclare toujours `tool_category` pour le filtrage. La
convention ci-dessous ne sert plus qu'aux outils tiers sans catégorie déclarée,
dans le registre ; le catalogue du planificateur garde sa lecture historique
distincte pour ces seuls outils (`_third_party_seat`).

| Category | Convention de nommage (`infer_tool_category_or_none`) | Exemples |
|----------|----------------------|----------|
| `search` | `get_*`, `search_*`, `list_*`, `*_details*` | get_emails, search_contacts, list_calendars |
| `create` | `create_*`, `add_*` | create_event, add_task |
| `update` | `update_*`, `modify_*` | update_event, modify_contact |
| `delete` | `delete_*`, `remove_*` | delete_event, remove_task |
| `send` | `send_*`, `reply_*`, `forward_*` | send_email, reply_email |
| `readonly` | lecture externe : nom contenant `weather`, `wikipedia` ou `perplexity` | get_weather, search_wikipedia |
| `system` | `SYSTEM_TOOL_NAMES` (outils de contexte) | resolve_reference, get_context_list |

Le démarrage refuse tout natif sans déclaration, même si son nom suit une
convention. Une politique `read` exige `search` ou `readonly`, sauf `system` pour
les outils de contexte de `SYSTEM_TOOL_NAMES` ; une politique d'acte exige une
catégorie d'acte. Ces règles ne déduisent pas l'action du nom. Le planificateur
assied le natif par sa déclaration et l'outil MCP par la mutation déclarée par
son serveur lorsqu'elle existe. Sans annotation de mutation exploitable, le cas
MCP reste inchangé (décision 2b)
([ADR-256](../architecture/ADR-256-React-Budget-Conservation-And-Declared-Tool-Safety.md),
amendement 2026-11-30 c).

### Inférence historique pour les outils tiers seulement

```python
from src.domains.agents.registry.catalogue import infer_tool_category

# Registry implementation only; production readers use get_tool_category(manifest).
infer_tool_category("mcp_example_search_contacts")  # -> "search"
infer_tool_category("mcp_example_get_event_details")  # -> "search"
infer_tool_category("mcp_example_create_event")  # -> "create"
infer_tool_category("mcp_example_get_weather")  # -> "readonly"
```

### Category Explicite dans Manifest

```python
ToolManifest(
    name="special_tool",
    agent="my_agent",
    description="...",
    tool_category="create",  # Required for every native tool
)
```

---

## Intent Anchors

Les anchors sont des phrases en **anglais uniquement** qui servent de reference pour la classification. Le semantic pivot traduit automatiquement les requêtes non-anglaises avant le calcul d'embeddings.

```python
INTENT_ANCHORS = {
    "action": [
        "create a new item",
        "modify this item",
        "delete this item",
        "send a message",
        "update the information",
        "add a new entry",
        "remove this element",
        "write an email",
        "schedule a meeting",
        "book an appointment",
    ],
    "detail": [
        "show me the details",
        "give me more information",
        "what are the specifics",
        "tell me about this",
        "get the full information",
        "display the content",
        "read the details",
    ],
    "search": [
        "search for something",
        "find items matching",
        "look for results",
        "search in the database",
        "find by criteria",
        "lookup information",
    ],
    "list": [
        "list all items",
        "show everything",
        "display all entries",
        "enumerate the elements",
        "get the complete list",
        "show me all",
    ],
}
```

---

## Reference Type Refinement

Pour les requetes de type REFERENCE (suivi d'une action precedente), le systeme distingue :

| Type | Exemple | Comportement |
|------|---------|--------------|
| `REFERENCE_PURE` | "detail du premier" | Strategy = "detail", Domains = source uniquement |
| `REFERENCE_ACTION` | "envoie-lui un email" | Strategy = detected_intent, Domains = semantic + source |

```python
# Dans router_node_v3.py
if turn_type == TURN_TYPE_REFERENCE:
    if detected_intent == "action":
        refined_turn_type = TURN_TYPE_REFERENCE_ACTION
        # Garder domains semantiques + source
    else:
        refined_turn_type = TURN_TYPE_REFERENCE_PURE
        detected_intent = "detail"  # Forcer detail
        # Utiliser uniquement le domain source (75% token reduction)
```

---

## Fallback Mechanism

Si le planner echoue avec un catalogue filtre, le systeme retry automatiquement avec la strategie "full" :

```python
# Dans planner_node_v3.py
if tool_strategy != "full":
    # Re-prepare avec full strategy
    catalogue_retry, _ = _load_catalogue(
        registry, state, settings, run_id,
        force_full_strategy=True  # Override
    )

    # Retry plan generation
    execution_plan_retry = await planner_service.generate_plan(
        catalogue=catalogue_retry,
        ...
    )
```

---

## Usage

### Basic Detection

```python
from src.domains.agents.services.semantic_intent_detector import (
    get_intent_detector,
    initialize_intent_detector,
)

# Initialize (lazy - done automatically in router)
await initialize_intent_detector()

# Detect intent
detector = await get_intent_detector()
result = await detector.detect("envoie un email a Jean")

print(result.intent)       # "action"
print(result.confidence)   # 0.87
print(result.is_high_confidence)  # True
```

### Check All Scores

```python
result = await detector.detect("recherche mes contacts")

for intent, score in sorted(result.all_scores.items(), key=lambda x: -x[1]):
    print(f"{intent}: {score:.3f}")
# search: 0.823
# list: 0.654
# action: 0.432
# detail: 0.398
```

---

## Configuration

### Threshold

```python
# Default threshold (50% confidence - below this, use "full" strategy)
DEFAULT_THRESHOLD = 0.50

# If max score < threshold, fallback to "full"
if best_score < self._threshold:
    return IntentResult(intent="full", confidence=0.0)
```

### Custom Threshold

```python
await initialize_intent_detector(threshold=0.75)  # More strict
```

---

## Performance

| Metric | Value |
|--------|-------|
| Model | OpenAI text-embedding-3-small |
| Dimensions | 1536 |
| Anchor Count | ~35 phrases |
| Init Time | ~2s (embedding all anchors) |
| Detection Time | ~50ms per query |
| Memory | Shared with SemanticToolSelector |

---

## Token Reduction

| Scenario | Strategy | Tools Loaded | Reduction |
|----------|----------|--------------|-----------|
| "recherche mes contacts" | search | ~8 | ~75% |
| "detail du premier" | detail | ~6 | ~80% |
| "envoie un email" | action | ~15 | ~55% |
| "cree un evenement demain" | action | ~15 | ~55% |
| Low confidence | full | ~34 | 0% |

---

## Debugging

### Logs

```json
{
  "event": "semantic_intent_detected",
  "query_preview": "envoie un email a Jean",
  "intent": "action",
  "confidence": 0.87,
  "is_high_confidence": true,
  "top_3": [
    ["action", 0.87, "send a message"],
    ["detail", 0.45, "show me the details"],
    ["search", 0.32, "search for something"]
  ]
}
```

### Test Detection

```python
# Python shell
from src.domains.agents.services.semantic_intent_detector import (
    get_intent_detector,
    initialize_intent_detector,
)

await initialize_intent_detector()
detector = await get_intent_detector()

# Test various queries
queries = [
    "recherche mes contacts",
    "envoie un email a Jean",
    "detail du premier",
    "liste mes evenements",
    "cree un rdv demain",
]

for q in queries:
    r = await detector.detect(q)
    print(f"{q[:30]:30} -> {r.intent:8} ({r.confidence:.2f})")
```

---

## API Reference

### Classes

#### `SemanticIntentDetector`

```python
class SemanticIntentDetector:
    async def initialize(
        self,
        threshold: float | None = None,
    ) -> None

    async def detect(
        self,
        query: str,
    ) -> IntentResult

    def is_initialized(self) -> bool
```

#### `IntentResult`

```python
@dataclass
class IntentResult:
    intent: IntentType  # "action" | "detail" | "search" | "list" | "full"
    confidence: float   # 0.0 - 1.0
    all_scores: dict[str, float]  # All intent scores

    @property
    def is_high_confidence(self) -> bool:
        return self.confidence >= 0.75

    @property
    def is_uncertain(self) -> bool:
        return 0.5 <= self.confidence < 0.75
```

### Functions

```python
# Get singleton instance
async def get_intent_detector() -> SemanticIntentDetector

# Initialize at startup
async def initialize_intent_detector(
    threshold: float | None = None,
) -> SemanticIntentDetector

# Reset for testing
def reset_intent_detector() -> None
```

---

## Related Documentation

- [SEMANTIC_ROUTER.md](SEMANTIC_ROUTER.md) - Tool selection semantique
- [ROUTER.md](ROUTER.md) - Router node integration
- [PLANNER.md](PLANNER.md) - Planner node et tool strategy
- [LOCAL_EMBEDDINGS.md](LOCAL_EMBEDDINGS.md) - Embeddings configuration
