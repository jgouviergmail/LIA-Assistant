# Configuration Architecture - LIA

> **Version**: 3.0.0
> **Date**: 2026-11-28
> **Updated**: structure re-measured on the code (64 modules, one settings class each)
> **Related**: [ADR-009: Config Module Split](../architecture/ADR-009-Config-Module-Split.md)

---

## Overview

LIA's configuration uses **composition through multiple inheritance** with Pydantic v2: a
modular organisation behind one unified interface.

Media's `core/config/media.py` also owns Stream admission, candidate, freshness and polling
bounds; their defaults live in `core/constants.py` and the environment templates. Builder and
HTTP limits are instance-wide, not per worker. The person chooses Stream view, work kind,
platform preferences and typed genres through `media_preferences`; these are not deployment
settings or evidence of subscriptions. `MEDIA_ENABLED` and `MEDIA_AI_ENABLED` remain the two
capabilities. Turning AI off retains authenticated receipt reads. See [Media](../technical/MEDIA.md)
for the receipt-aware rollout and rollback sequence; an environment switch alone cannot make
a mixed old/new paid endpoint fleet safe to replay.

### Before (monolith)

The state ADR-009 split, in December 2025:

```python
# src/core/config/ - 1782 lines ❌
class Settings(BaseSettings):
    # OAuth (150 lines)
    oauth_client_id: str
    oauth_client_secret: str
    # ... 148 more lines

    # Database (80 lines)
    postgres_host: str
    # ... 78 more lines

    # LLM (400 lines)
    # ... 400 lines

    # Total: 1782 lines
```

**Problems**:
- ❌ Hard to maintain (1782 lines)
- ❌ No test per module
- ❌ Degraded IDE performance
- ❌ SRP violations

### After (modular)

```python
# src/core/config/__init__.py — 586 lines (measured 2026-11-28)
from .security import SecuritySettings
from .database import DatabaseSettings
# ... one import per module

class Settings(
    SecuritySettings,
    AdaptiveSettings,
    DatabaseSettings,
    ObservabilitySettings,
    LLMSettings,
    AgentsSettings,
    # ... 57 more classes, one per module
    TrainingSettings,
    BaseSettings,
):
    """Unified settings via multiple inheritance."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
        env_parse_none_str="null",
    )
```

---

## Module Structure

Measured on 2026-11-28 in `apps/api/src/core/config/`: **64 modules** (17,222 lines) plus
`__init__.py` (586 lines), **64 settings classes**, one per module, composed into `Settings`.
Each module declares its fields, their defaults (read from `src/core/constants.py`) and its
validators: the code is the reference, and this guide restates none of its values.

The fourteen largest modules:

| Module | Class | Lines | Fields | Role |
| --- | --- | ---: | ---: | --- |
| [`agents.py`](../../apps/api/src/core/config/agents.py) | `AgentsSettings` | 3,566 | 324 | Agent graph: SSE, router, planner, ReAct, HITL, memory |
| [`connectors.py`](../../apps/api/src/core/config/connectors.py) | `ConnectorsSettings` | 1,095 | 126 | Connectors: Google Maps and Places, weather, cadences |
| [`advanced.py`](../../apps/api/src/core/config/advanced.py) | `AdvancedSettings` | 497 | 40 | Pricing and conversion, default language, spreadsheets |
| [`radio.py`](../../apps/api/src/core/config/radio.py) | `RadioSettings` | 467 | 55 | Personal radio (ADR-324) |
| [`mcp.py`](../../apps/api/src/core/config/mcp.py) | `MCPSettings` | 465 | 39 | Administrator and personal MCP, MCP Apps |
| [`skills.py`](../../apps/api/src/core/config/skills.py) | `SkillsSettings` | 464 | 45 | Skills and their sandbox |
| [`llm.py`](../../apps/api/src/core/config/llm.py) | `LLMSettings` | 449 | 15 | Embeddings (rate, retries), LLM retries (ADR-221), thinking, Ollama discovery |
| [`rag_spaces.py`](../../apps/api/src/core/config/rag_spaces.py) | `RAGSpacesSettings` | 447 | 40 | Knowledge spaces |
| [`security.py`](../../apps/api/src/core/config/security.py) | `SecuritySettings` | 427 | 58 | Environment, sessions, Web Risk screening, logging |
| [`scheduler.py`](../../apps/api/src/core/config/scheduler.py) | `SchedulerSettings` | 420 | 24 | Scheduled jobs |
| [`proactive_discussions.py`](../../apps/api/src/core/config/proactive_discussions.py) | `ProactiveDiscussionSettings` | 415 | 46 | Proactive discussions (ADR-358 to ADR-360) |
| [`voice.py`](../../apps/api/src/core/config/voice.py) | `VoiceSettings` | 388 | 33 | Speech synthesis and recognition |
| [`diagnostics.py`](../../apps/api/src/core/config/diagnostics.py) | `DiagnosticsSettings` | 354 | 37 | Self-diagnostics |
| [`habits.py`](../../apps/api/src/core/config/habits.py) | `HabitsSettings` | 330 | 43 | Habits (ADR-214) |

LLM provider keys are not environment settings: they live in the database and are
administered in **LLM Configuration** ([LLM_CONFIG_ADMIN.md](../technical/LLM_CONFIG_ADMIN.md)),
like the speech provider, model and voice ([VOICE.md](../technical/VOICE.md)).
`LLMSettings` keeps what bounds the calls, for example:

```python
class LLMSettings(BaseSettings):
    embedding_rate_limit_max_calls: int = Field(...)
    embedding_retry_max_attempts: int = Field(...)
    llm_transient_retry_max: int = Field(...)
    llm_thinking_max_tokens_floor: int = Field(...)
    ollama_discovery_timeout_seconds: float = Field(...)
```

A new subsystem adds **one module, one class and one entry in the composition** of
`Settings` (integration rule 1 of `CLAUDE.md`), never a field in a neighbouring module.

---

## Usage Patterns

### Standard import

```python
from src.core.config import settings

settings.database_url
settings.redis_url
settings.router_confidence_high
```

### Modular import (unit tests)

The tests of a settings module live in `apps/api/tests/unit/core/config/` (279 tests in
28 files, measured 2026-11-28): they instantiate the module's class and check its defaults,
bounds and validators without loading the rest of `Settings`.

### Pydantic validation

```python
# src/core/config/advanced.py (extract)
@field_validator("default_language", mode="before")
@classmethod
def canonical_default_language(cls, value: object) -> Language:
    """Canonicalise the instance's default language, refusing one it cannot name."""
```

---

## Migration Guide

The ADR-009 split changed neither the import nor the environment variables:

```python
# ✅ Existing code keeps working
from src.core.config import settings

url = settings.database_url
```

```bash
# .env — the same variable names before and after the split
SECRET_KEY=...
DATABASE_URL=...
REDIS_URL=...
```

---

## Measured Benefits

| Metric | Before the split | At the split (2025-12) | Today (2026-11-28) |
| --- | --- | --- | --- |
| **Largest file** | 1,782 lines | 380 lines (`llm.py`) | 3,566 lines (`agents.py`) |
| **Config files** | 1 file | 11 modules | 64 modules |
| **Config unit tests** | 5 global tests | 17 tests (per module) | 279 tests (28 files) |
| **config/ coverage** | 45% | 72% | not re-measured |
| **IDE autocomplete** | ~800 ms | ~250 ms | not re-measured |
| **Breaking changes** | N/A | 0 | — |

`agents.py` alone holds a fifth of the configuration lines: it is the one module the
split by domain has not absorbed yet.

---

## Env templates: the code's default, or a written reason (AC-036)

The owner's rule (2026-10-22): **the database overrides the environment, which overrides
the code's constants**. A template (`.env.example`, `.env.prod.example`,
`.env.min.prod.example`) sits at the environment's level: a value it states replaces the
constant for whoever copies it. Every template line therefore does one of three things:

- it states the **code's default**;
- it **omits** the key (the default applies);
- it says **why it differs**: `# … — differs from default: <reason>`, inline, or on the
  comment line just above when the value is empty (an inline comment after an empty value
  would become the value).

Since 2026-10-23 the two complete templates carry the values **production has proven**
(`.env.prod`), hence the reason « proven in production »: their list is where the code's
defaults lag behind production. The features one switches on knowingly stay at the code's
default, each with a « differs from production » reason — the product analytics (owner
decision of 2026-10-23) and the opt-ins of the
[2026-08-06 spec](../superpowers/specs/2026-08-06-config-defaults-vs-production.md) (MFA,
peers, paid telephony, the `PSYCHE_AD_RELAXATION` safeguard). Production never supplies a
secret, an identifier, an address, a host, a fact of its host, or an environment's
identity (`DEBUG`, `NODE_ENV`, `ENVIRONMENT`…).

`apps/api/tests/unit/test_env_template_parity_guard.py` holds the rule: a value that
differs from the default without a reason fails, a `(default: X)` a comment states must be
the code's (29 per complete template no longer were), and each template, its secrets
filled in, must be a configuration the settings' validators accept.

---

## Références

- **[ADR-009: Config Module Split](../architecture/ADR-009-Config-Module-Split.md)** - Décision architecturale
- **[ARCHITECTURE.md](../ARCHITECTURE.md)** - Section "Configuration & Infrastructure"
- **Source Code** : `src/core/config/` (9 modules)
- **Tests** : `tests/unit/core/` (17 tests config modules)
