# ADR-022: LangGraph State & Checkpointing

**Status**: ✅ IMPLEMENTED (2025-12-21)
**Deciders**: Équipe architecture LIA
**Technical Story**: Stateful multi-turn conversations with persistence
**Related Documentation**: `docs/technical/LANGGRAPH_ARCHITECTURE.md`

---

## Context and Problem Statement

L'assistant conversationnel nécessitait une gestion d'état complexe :

1. **Multi-turn** : Conversations avec contexte persistant
2. **HITL Interrupts** : Pause/resume pour approbation utilisateur
3. **Fault Tolerance** : Recovery après crash ou redémarrage
4. **Scalability** : Multiple instances partageant le même état

**Question** : Comment implémenter un state management robuste avec checkpointing ?

---

## Decision Drivers

### Must-Have (Non-Negotiable):

1. **Persistence** : État survit aux redémarrages
2. **Thread Isolation** : Conversations séparées par thread_id
3. **Interrupt Support** : HITL pause/resume
4. **Reducers** : Merge intelligente des états

### Nice-to-Have:

- Métriques de performance checkpointing
- Token-based message truncation
- Schema versioning pour migrations

---

## Decision Outcome

**Chosen option**: "**PostgreSQL AsyncSaver + MessagesState + Custom Reducers**"

### Architecture Overview

```mermaid
graph TB
    subgraph "AGENT STATE"
        MS[MessagesState<br/>TypedDict] --> MSG[messages<br/>Annotated reducer]
        MS --> META[metadata<br/>user_id, session_id, run_id]
        MS --> TURN[current_turn_id]
        MS --> ORCH[orchestration_plan<br/>ExecutionPlan]
        MS --> REG[registry<br/>Annotated reducer]
        MS --> HITL[plan_approved<br/>HITL gate]
    end

    subgraph "CHECKPOINTING"
        GRAPH[CompiledStateGraph] --> CP[AsyncPostgresSaver]
        CP --> PG[(PostgreSQL<br/>checkpoints table)]
        CP --> INST[InstrumentedWrapper<br/>Prometheus metrics]
    end

    subgraph "EXECUTION"
        EXEC[graph.astream] --> CFG[RunnableConfig<br/>thread_id]
        CFG --> LOAD[aget_state<br/>Load checkpoint]
        LOAD --> NODE[Execute nodes]
        NODE --> SAVE[Auto-save<br/>after each node]
    end

    subgraph "REDUCERS"
        RED1[add_messages_with_truncate<br/>Token-based trimming]
        RED2[merge_registry<br/>LRU eviction]
    end

    MS --> GRAPH
    MSG --> RED1
    REG --> RED2

    style MS fill:#4CAF50,stroke:#2E7D32,color:#fff
    style CP fill:#2196F3,stroke:#1565C0,color:#fff
    style RED1 fill:#FF9800,stroke:#F57C00,color:#fff
```

### MessagesState Schema

```python
# apps/api/src/domains/agents/models.py

class MessagesState(TypedDict):
    """LangGraph state for conversational agents."""

    # Core messaging
    messages: Annotated[list[BaseMessage], add_messages_with_truncate]

    # Conversation metadata
    metadata: dict[str, Any]  # Contains user_id, session_id, run_id
    current_turn_id: int  # Conversation turn counter
    session_id: str  # Context isolation
    user_timezone: str  # IANA timezone (e.g., "Europe/Paris")
    user_language: str  # Language code (e.g., "fr", "en")
    _schema_version: str  # For backward compatibility (v1.0)

    # Routing & orchestration
    routing_history: list[Any]  # RouterOutput objects
    agent_results: dict[str, Any]  # Keys: "turn_id:agent_name"
    orchestration_plan: Any | None  # ExecutionPlan from planner
    execution_plan: Any | None  # Phase 5 planner execution
    completed_steps: dict[str, dict[str, Any]]  # asyncio.gather() results

    # Planning & validation
    planner_metadata: dict[str, Any] | None
    planner_error: dict[str, Any] | None
    validation_result: Any | None  # SemanticValidationResult
    semantic_validation: Any | None

    # HITL (Human-in-the-Loop)
    plan_approved: bool | None  # Approval gate decision
    plan_rejection_reason: str | None
    approval_evaluation: Any | None
    clarification_response: str | None
    needs_replan: bool  # Flag for clarification feedback loop
    planner_iteration: int  # Iteration counter (max: PLANNER_MAX_REPLANS)

    # Context resolution (follow-up questions)
    last_action_turn_id: int | None
    turn_type: str | None  # "action" | "reference" | "conversational"
    resolved_context: dict[str, Any] | None

    # Data Registry (frontend rendering)
    registry: Annotated[dict[str, RegistryItem], merge_registry]

    # Post-processing
    content_final_replacement: str | None
    pending_draft_critique: dict[str, Any] | None  # HITL draft confirmation
    draft_action_result: dict[str, Any] | None  # User decision

    # OAuth scopes
    oauth_scopes: list[str]
    personality_instruction: str | None
```

### PostgreSQL Checkpointer

> **Update 2026-07 ([ADR-111](ADR-111-LangGraph-Postgres-Connection-Pooling.md))**:
> the single persistent `AsyncConnection` shown below was replaced by a
> settings-driven `psycopg_pool.AsyncConnectionPool` (with a pool-aware
> `_cursor` override in `InstrumentedAsyncPostgresSaver`, removed on 2026-12-23
> once the library's own cursor became pool-aware). The snippet is kept
> as the original decision record; see
> [checkpointer.py](../../apps/api/src/domains/conversations/checkpointer.py)
> for the current implementation.

```python
# apps/api/src/domains/agents/checkpointer.py

async def get_checkpointer() -> InstrumentedAsyncPostgresSaver:
    """
    Get or create global InstrumentedAsyncPostgresSaver instance.

    Single instance with persistent connection pool shared across all executions.
    """
    global _checkpointer

    if _checkpointer is None:
        # Convert asyncpg URL to psycopg3 format
        database_url_str = str(settings.database_url)
        psycopg_url = database_url_str.replace("postgresql+asyncpg://", "postgresql://")

        # Create persistent connection
        _connection = await AsyncConnection.connect(
            psycopg_url,
            autocommit=True,
            prepare_threshold=0,
            row_factory=dict_row,
        )

        # Wrap with instrumentation (adds Prometheus metrics)
        _checkpointer = InstrumentedAsyncPostgresSaver(conn=_connection)

        # Setup checkpoint tables (idempotent)
        await _checkpointer.setup()

    return _checkpointer
```

### Instrumented Checkpointer

```python
# apps/api/src/domains/agents/instrumented_checkpointer.py

class InstrumentedAsyncPostgresSaver(AsyncPostgresSaver):
    """Wrapper adding Prometheus metrics to checkpoint operations."""

    async def aput(
        self,
        config: RunnableConfig,
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> RunnableConfig:
        """Save checkpoint with metrics tracking."""
        node_name = metadata.get("source", "unknown") if metadata else "unknown"
        start_time = time.perf_counter()

        try:
            result = await super().aput(config, checkpoint, metadata, new_versions)
            duration = time.perf_counter() - start_time

            # Track metrics
            checkpoint_save_duration_seconds.labels(node_name=node_name).observe(duration)
            checkpoint_operations_total.labels(operation="save", status="success").inc()
            checkpoint_size_bytes.labels(node_name=node_name).observe(size_bytes)

            return result

        except Exception as e:
            error_type = self._categorize_error(str(e))
            checkpoint_errors_total.labels(error_type=error_type, operation="save").inc()
            raise

    async def aget(self, config: RunnableConfig) -> CheckpointTuple | None:
        """Load checkpoint with metrics tracking."""
        start_time = time.perf_counter()

        try:
            result = await super().aget(config)
            duration = time.perf_counter() - start_time

            checkpoint_load_duration_seconds.labels(node_name="load").observe(duration)
            checkpoint_operations_total.labels(operation="load", status="success").inc()

            return result

        except Exception as e:
            error_type = self._categorize_error(str(e))
            checkpoint_errors_total.labels(error_type=error_type, operation="load").inc()
            raise
```

### Message Reducer with Token Truncation

```python
# apps/api/src/domains/agents/models.py

def add_messages_with_truncate(
    left: list[BaseMessage],
    right: list[BaseMessage],
) -> list[BaseMessage]:
    """
    Reducer for messages with token-based truncation.

    Strategy:
    1. Use add_messages() for RemoveMessage handling (LangGraph v1.0)
    2. Truncate by tokens (MAX_TOKENS_HISTORY using o200k_base)
    3. Fallback: Limit by count (MAX_MESSAGES_HISTORY)
    4. Always preserve SystemMessage
    5. Validate OpenAI message sequence
    """
    # Handle RemoveMessage operations
    all_messages = add_messages(left, right)

    # Token-based truncation
    encoding = tiktoken.get_encoding("o200k_base")
    trimmed = trim_messages(
        all_messages,
        max_tokens=settings.max_tokens_history,
        strategy="last",  # Keep recent
        token_counter=lambda msgs: sum(
            len(encoding.encode(m.content)) for m in msgs
        ),
        include_system=True,  # Preserve SystemMessage
    )

    # Fallback: count-based limit
    if len(trimmed) > settings.max_messages_history:
        system_msgs = [m for m in trimmed if isinstance(m, SystemMessage)]
        recent_msgs = trimmed[-settings.max_messages_history:]
        final = system_msgs + [m for m in recent_msgs if m not in system_msgs]
    else:
        final = trimmed

    # Validate OpenAI sequence (remove orphan ToolMessages)
    validated = remove_orphan_tool_messages(final)
    return validated
```

### Registry Reducer with LRU Eviction

```python
def merge_registry(
    current: dict[str, RegistryItem] | None,
    updates: dict[str, RegistryItem] | None,
) -> dict[str, RegistryItem]:
    """
    Merge registry updates with LRU eviction.

    Strategy:
    1. Merge updates into current (new items overwrite)
    2. Evict oldest items by timestamp if exceeding REGISTRY_MAX_ITEMS
    3. No side effects (pure function for LangGraph v1.0)
    """
    if current is None:
        current = {}
    if updates is None:
        return current

    # Last-write-wins merge
    merged = {**current, **updates}

    # LRU eviction
    if len(merged) > registry_max_items:
        sorted_items = sorted(
            merged.items(),
            key=lambda x: x[1].meta.timestamp,
            reverse=True,  # Most recent first
        )
        merged = dict(sorted_items[:registry_max_items])

    return merged
```

### State Loading & Hydration

```python
# apps/api/src/domains/agents/services/orchestration/service.py

async def load_or_create_state(
    self,
    graph: Any,
    conversation_id: uuid.UUID,
    user_message: str,
    user_id: str,
    session_id: str,
    # ... other params
) -> MessagesState:
    """
    Load existing state from checkpoints or create initial state.

    Handles:
    - Checkpoint restoration via thread_id
    - Legacy migration (old agent_results format)
    - State consistency validation
    - User preferences update (timezone, language, oauth_scopes)
    """
    # Critical: Load from PostgreSQL checkpoint using thread_id
    runnable_config = RunnableConfig(
        configurable={"thread_id": str(conversation_id)}
    )

    # Restore from checkpoint if exists
    current_state = await graph.aget_state(runnable_config)

    if current_state and current_state.values and current_state.values.get("messages"):
        # Load existing state
        state = current_state.values

        # Detect pending interrupts
        if current_state.tasks:
            for task in current_state.tasks:
                if hasattr(task, "interrupts") and task.interrupts:
                    is_interrupted = True

        # Migration: Normalize old agent_results keys
        agent_results = state.get("agent_results", {})
        has_old_keys = any(":" not in key for key in agent_results.keys())
        if has_old_keys:
            state["agent_results"] = {}

        # Update user preferences (may have changed)
        state["user_timezone"] = user_timezone
        state["user_language"] = user_language
        state["oauth_scopes"] = oauth_scopes

    else:
        # First message: create initial state
        state = create_initial_state(
            user_id,
            session_id,
            run_id,
            user_timezone=user_timezone,
            user_language=user_language,
            oauth_scopes=oauth_scopes,
        )

    # Add user message and increment turn
    state["messages"].append(HumanMessage(content=user_message))
    state["current_turn_id"] = state.get("current_turn_id", 0) + 1

    return state
```

### Graph Compilation with Checkpointer

```python
# apps/api/src/domains/agents/graph.py

async def build_graph(
    config: Settings | None = None,
    checkpointer: Any = None,
) -> tuple[CompiledStateGraph, Any]:
    """Build LangGraph with checkpointer for persistence."""

    # Initialize StateGraph
    graph = StateGraph(MessagesState)

    # Add all nodes
    graph.add_node(NODE_ROUTER, router_node)
    graph.add_node(NODE_PLANNER, planner_node)
    graph.add_node(NODE_EXECUTOR, executor_node)
    graph.add_node(NODE_RESPONSE, response_node)
    # ... more nodes

    # Add edges and conditional routing
    graph.add_conditional_edges(NODE_ROUTER, route_after_router, {...})
    # ...

    # Get checkpointer from registry if not provided
    if checkpointer is None:
        registry = get_global_registry()
        checkpointer = registry._checkpointer

    # Compile with checkpointer and store
    compiled_graph = graph.compile(
        checkpointer=checkpointer,  # Enables persistence
        store=store,  # Tool context injection
    )

    return compiled_graph, store
```

### Consequences

**Positive**:
- ✅ **Persistence** : Conversations survive restarts
- ✅ **Multi-turn** : Turn-based isolation with current_turn_id
- ✅ **HITL Ready** : Interrupt detection and resume
- ✅ **Token Control** : Automatic truncation prevents overflow
- ✅ **Metrics** : Checkpoint performance tracked
- ✅ **Schema Versioning** : Migration path for state evolution

**Negative**:
- ⚠️ PostgreSQL dependency for persistence
- ⚠️ Checkpoint size growth over time

---

## Validation

**Acceptance Criteria**:
- [x] ✅ MessagesState TypedDict avec tous les champs
- [x] ✅ PostgreSQL AsyncSaver avec setup automatique
- [x] ✅ InstrumentedWrapper avec métriques
- [x] ✅ add_messages_with_truncate reducer
- [x] ✅ merge_registry avec LRU eviction
- [x] ✅ load_or_create_state avec migration
- [x] ✅ Thread-based isolation via thread_id

---

## References

### Source Code
- **MessagesState**: `apps/api/src/domains/agents/models.py`
- **Checkpointer**: `apps/api/src/domains/agents/checkpointer.py`
- **Instrumented Wrapper**: `apps/api/src/domains/agents/instrumented_checkpointer.py`
- **Orchestration Service**: `apps/api/src/domains/agents/services/orchestration/service.py`
- **Graph Builder**: `apps/api/src/domains/agents/graph.py`

### External References
- **LangGraph Persistence**: https://langchain-ai.github.io/langgraph/concepts/persistence/
- **PostgreSQL Saver**: https://langchain-ai.github.io/langgraph/reference/checkpoints/#asyncpostgressaver

## Amendment 2026-10-12 — the graph input is the turn's diff, never the restored state

`load_or_create_state` restores the checkpoint's values, shapes them for the turn
(the new message, the refreshed preferences, the turn counter, a schema migration)
and the stream passed them WHOLE to `graph.astream`. LangGraph writes every input
key to its channel, so every channel took a new version on every turn whatever it
held: measured on production, the input landed as a `__start__` blob of about
1 MB per turn, `agent_results` (600 KB) and `registry` (350 KB) were rewritten
unchanged, a ReAct turn made about forty checkpoint saves of 1 MB and more
(p50 51 ms, p90 187 ms, p99 459 ms, on the critical path between two nodes), and
the blobs table held 1.9 GB.

**Decision.** The loader keeps a deep copy of the restored values on the state
before the turn shapes them (`orchestration/turn_input.snapshot_restored_state`,
under a temporary key like `_interrupt_resume_data`, its cost logged) and the
stream hands the graph only what changed since (`turn_input.prepare_graph_input`,
the diff of `turn_input.turn_input`): the messages reduced to those appended,
every other key by value. The diff is DERIVED, never a list of keys —
a writer between the loader and the stream (the chat service sets
`plan_approved`, the proactive messages are injected into the list, the turn's
attachments are popped from `metadata` in place) needs to declare nothing. A new
conversation, a checkpoint that could not be read and a HITL resumption (a
`Command`) travel as before. What the model reads is untouched: every node
assembles its context from the graph's state, which stays complete.

Proven on a real graph with the in-memory checkpointer
(`test_turn_input.py`): the final state is the same either way, and an unchanged
channel takes no new version. Not measured yet: the save durations on production
after deployment (`checkpoint_save_duration_seconds`, `checkpoint_size_bytes`).

## Amendment 2026-12-04 — a narrower reading never strips a card

A production turn drew six place cards, two without their photo. Two causes,
both proven on the turn's checkpoint. The details batch (`place_ids=[…]`) built
a dict of its own without the photos, the hours or the summary its paid field
mask had fetched — fixed by ONE details door, `GetPlaceDetailsTool._fetch_details`.
And the registry merged two readings of one item by « last write wins » at some
fifteen places: the card was whatever reading came last, in ReAct the order in
which the MODEL listed parallel calls (`react_execution._collect_updates`), in
the pipeline the plan's order. Replayed offline with the real producers, reducer
and renderer: a `lite` search merged after a place's details left its card with
the photo but without rating, summary or opening status.

**Decision.** Every merge of registry items goes through ONE door,
`data_registry/merge.py` (`merge_registry_items`, `merge_registry_items_into`,
`settle_registry_item`): the reducer `merge_registry`, the ReAct batch and its
`current_turn_registry`, the pipeline accumulators, the initiative, the response
node, the sub-loop accumulators and `UnifiedToolOutput.merge`.

- The newest reading always becomes the item: payload, metadata and read proof
  are untouched — what the model reads and what `semantic_registry_proofs`
  describe stay one reading.
- Its card keeps drawing a richer reading (`RegistryItemMeta.card_reading`, read
  by `card_payload` alone, so no model projection sees it) when three facts the
  producers filed all hold: both readings declare a `coverage` and the newer one's
  is a STRICT subset; both carry the same `turn_id`; both carry the same
  `read_epoch`. Equal or incomparable coverages leave the newest standing.
- `coverage` is the projection the request sent, declared at `create_registry_item`
  from the constant the request reads (Places masks in `google_places_client`,
  `field_projection.projected_fields` for Calendar, Drive and Contacts), plus the
  enrichments a reading attached (`content` for a Drive file's words, `airQuality`
  for a single place). Under-declaring only forgoes an enrichment; a reading that
  cannot say what it carries declares nothing (a contacts details batch that fell
  back to a name search). The contacts listing's cached first page declares its
  fields like a fresh one: its key names the request (fields read, page size).
- `read_epoch` is filed beside the read proof by `plan_proof_scope.file_readings`,
  the one funnel of both engines: the clock's `valid_after` cutoff (`origin`
  before any effect), and only for a usable proof. ReAct runs parallel calls under
  separate clocks, so a batch that admitted an effect withdraws its readings'
  epochs (`react_execution._batch_readings`).
- Nothing is mixed: the card draws ONE reading whole. An absence keeps its
  meaning (an omitted `business_status` is « operational ») and fields computed
  together stay together (a distance and its reference point).

**Rejected.** A field-wise merge `{**old, **new}` keeps stale values the newer
reading omits on purpose, survives a mutation and pairs a distance with another
reading's reference. Keeping the richer reading as the ITEM leaves the read proof
describing another reading, and after any unrelated effect the kept values lose
their proof. A time window reasons on wall clocks, a rank per tool cannot order
a model's own `fields` selection.

**Limits.** Across turns the newest reading stands: a new turn shows what it
read. Accumulations that run before any turn stamp (a sub-agent's own loop) keep
replacing. Measured cost: a declared coverage serialises to 165 bytes (`lite`
search) up to 821 bytes (place details), about 18 KB on a registry of 47 places —
some 5 % of the 350 KB registry measured above; a `card_reading` copies a reading
only when a narrower one followed it in the same turn. Guards:
`test_registry_merge.py` (the door), `test_registry_merge_door_guard.py` (AST
tripwire on raw merges — it reads names, so the reducer is held by its
behaviour), `test_react_registry_merge.py`, `test_read_epochs.py`,
`test_registry_coverage_declared.py` (each producer declares what its client
was asked for), `test_places_batch_details.py` (the production sequence, both
orders, rendered).

Two defects seen on the way, fixed beside it. `_collect_updates` copied
`semantic_source_revision` « last write wins » across parallel calls, so a read
listed after an effect of the same batch carried the state's revision back to
its pre-effect value: the batch now leaves its latest effect's revision and
cutoff as one pair (ADR-335 amendment 2026-12-04). The epoch still reads
`valid_after`, which a read never writes. And the Google contacts listing's first
page was cached under the account alone, so a page read with the listing's few
fields, or a few people, answered a request for more; its key now names the
request (`ContactsCache.get_list(..., request=...)`,
`test_contacts_list_cache_identity.py`), and every invalidation pattern already
reaches the variants.

## Amendment 2026-12-23 — a conversation keeps of its checkpoint history only what its next turn reads

**Found.** LangGraph saves a checkpoint at every step of every turn. A turn reads the
latest one of its thread, and its overflow replay forks from the one it started from;
nothing reads the others, and nothing removed them before their conversation was reset.
Read on the production instance on 2026-12-23: eleven live threads held 8 739
checkpoints and about five gigabytes of serialized values, for less than eight megabytes
their next turns would read, and the checkpoint tables were seven tenths of the database.

**Decision.** The owner approved the destruction on 2026-12-23: the history of a runtime
nothing runs on is pruned to its latest checkpoint (the `keep_latest` prune of
langgraph-checkpoint-postgres, in the version pinned that day), by the scheduler leader,
a batch at a time.

- **One door.** `conversations/checkpoint_pruning.prune_idle_runtime` is the only caller
  of the saver's `aprune` (`test_checkpoint_prune_door_guard.py`). It answers a
  `PruneOutcome`: a runtime in use, a retired one and one that moved under the prune are
  expected answers, named; anything else is raised.
- **Fenced like a write, with what a maintenance act needs.**
  `runtime_persistence.idle_runtime_snapshot` shares ONE transaction on ONE connection
  with the prune, as `runtime_write_connection` does with a write
  ([ADR-378](ADR-378-Permanent-Main-And-Isolated-Discussion-Runtimes.md)). The
  transaction is REPEATABLE READ: « no execution is open on the conversation »
  (`execution_authority.OPEN_EXECUTION`, the predicate a reset reads) is read in the
  snapshot the prune reads, so every save of every earlier execution is in it, and what a
  later execution saves is neither seen nor removed. It holds the conversation's KEY
  (`FOR KEY SHARE NOWAIT`), never its row: a retirement waits for a prune as it waits for
  a write, the row's ordinary columns stay free, so nothing a turn writes on its
  conversation waits for a prune, and a retirement in flight is never waited for.
- **What a prune keeps** is the library's contract: the latest checkpoint of every
  namespace, its pending writes and the values it references. A question waiting for the
  person still waits, and the next turn starts from the same state.
- **The sweep** (`infrastructure/scheduler/checkpoint_prune.py`) offers the idle current
  runtimes whose thread holds more than a prune leaves
  (`CHECKPOINT_PRUNE_KEPT_ROOT_CHECKPOINTS`), in no order, so one that keeps failing
  cannot hold the head of every batch. `CHECKPOINT_PRUNE_ENABLED` switches it off,
  `CHECKPOINT_PRUNE_INTERVAL_SECONDS` and `CHECKPOINT_PRUNE_BATCH_SIZE` pace it. Each
  runtime is counted on `checkpoint_operations_total{operation="prune"}`.

**What is lost.** The intermediate states of past turns can no longer be read back from
the checkpoint tables, which several investigations did. The final state of the last
turn stays, with the registers and the debug history. To investigate a turn through its
checkpoints, switch the prune off before reproducing it.

**Not done.** A thread no conversation names (the sub-loops that persisted their own
threads until August 2026, the threads older than ADR-378) is seen by no door: the prune
does not offer it and no cleanup removes it. Ten remained on the production instance on
2026-12-23; amendment (b) of the same day removes them. A prune frees space inside the
tables; only a `VACUUM FULL` returns it to the filesystem.

**Proof.** `tests/integration/domains/conversations/test_checkpoint_pruning.py`, on real
PostgreSQL: a twin that was never pruned, a turn saving during a prune, a retirement on
both sides of one. Each property of the fence was removed in turn and a test failed.

## Amendment 2026-12-23 (b) — a thread nothing names is removed, once

**Found.** Read on 2026-12-23, read-only and by aggregates: ten threads on the production
instance (1,757 checkpoints) and forty-eight on the development one are named by nothing.
None is the runtime of a conversation, live or deleted, nor a conversation's own
identifier, nor an account's; no cleanup operation names one, finished or not; no
execution was open and no operation unfinished on either instance. On production, seven
were written by sub-loops under a thread of their own between July and mid-August 2026
(browser, skills, sub-agents, MCP servers) and three are bare identifiers of September.

**Decision.** The owner asked on 2026-12-23 to confirm them, then to remove them. One
data migration (`53508c84d3c1`) deletes from the three checkpoint tables every thread
that is neither the runtime of a conversation (`conversations.runtime_id`, deleted or
not) nor the runtime an operation still owes (`conversation_operations.runtime_id` while
its state is not `succeeded`): what a retirement in flight has yet to purge stays its
own. An instance whose checkpoint tables do not exist yet has nothing to remove.

**Once, not a door.** Today's code cannot write such a thread:
`runtime_identity.checkpoint_identity` refuses any write whose thread is not the runtime
of a declared identity, and `ReactSubAgentRunner` builds its agent without a checkpointer
([ADR-378](ADR-378-Permanent-Main-And-Isolated-Discussion-Runtimes.md)). A recurring
sweep would be a second inventory of what the write fence already holds.

**What is lost.** Nothing a door could reach. The rows are not copied first: nothing read
them. The downgrade restores nothing.

**Proof.** `tests/integration/domains/conversations/test_unnamed_checkpoint_threads_migration.py`,
on real PostgreSQL, the threads written by the library's own saver and the revision played
in a transaction: a thread nothing names leaves the three tables, with the values and
writes left without a checkpoint; a conversation's thread stays once the conversation is
deleted; an operation still owed keeps its thread and a finished one does not; a thread
named by a conversation's identifier alone leaves; a second run and the downgrade change
nothing. Each clause of the migration was removed or inverted in turn, nine times, and a
test failed each time. Applied to the development instance the same day: forty-eight
threads left, the thirty-four checkpoints of named threads stayed.

---

**Fin de ADR-022** - LangGraph State & Checkpointing Decision Record.
