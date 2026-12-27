# Architecture LangGraph - LIA

La collecte, la traduction et les aides éditoriales [News](technical/NEWS.md) sont orchestrées hors du graphe. Pipeline et ReAct partagent seulement les outils de lecture passive `news_article`, leurs références immuables et leur garde de contexte. Aucun nouvel état de conversation ne duplique les travaux News.

**Version**: 6.1 (v6.0 + revue de cohérence 2026-07-11 : section HITL réalignée sur le contrat ADR-106/092, approval gate documenté pass-through)
**Date**: 2026-07-11 (base 2026-04-07)
**Status**: Production

L'envoi direct à un pair est une politique de capacité partagée par Pipeline et
ReAct, décrite dans [ADR-263](architecture/ADR-263-Execution-Authority-Chain-And-Effect-Register.md).
Une ambiguïté de destinataire reste une question. Les menus de sélection IA
passent par [tool_assists](technical/TOOL_ASSISTS.md) sans créer de tour de chat
ni ajouter d'état au checkpoint LangGraph.

---

## Vue d'Ensemble

LIA utilise **LangGraph v1.3.0** avec exécution parallèle native **asyncio** pour orchestrer un assistant intelligent multi-domaines. L'architecture supporte:

**Domaines actifs**: Contacts, Emails, Calendar, Drive, Tasks, Weather, Wikipedia, Perplexity, Places, Routes, Brave Search, Web Fetch, Browser, MCP, Sub-Agents

- Routing intelligent avec classification binaire
- Planification LLM avec validation sémantique
- HITL (Human-in-the-Loop) à 6 niveaux
- Exécution parallèle via `asyncio.gather()`
- Streaming SSE temps réel
- Data Registry pour rendu riche frontend
- **INTELLIA v10.1**: Formatage JSON + Few-Shot avec détection dynamique d'action (search/details)
- **Dual Connector Architecture**: OAuth (Google) + API Key (Weather, Perplexity)
- **INTELLIPLANNER**: Flux de données structurées entre les étapes d'un plan

---

## 1. Schéma Global du Graph

Le graphe réel (`apps/api/src/domains/agents/graph.py`), des deux moteurs d'exécution jusqu'à la réponse ; le choix `auto` est résolu par le routeur ([ADR-390](architecture/ADR-390-The-Automatic-Mode-Chooses-The-Engine-Per-Request.md)) :

```mermaid
graph TD
    A[User Message] --> CP[Compaction]
    CP --> B[Router Node]
    B -->|conversation| C[Response Node]
    B -->|pipeline mode| D[Planner Node]
    B -->|react mode| R1[ReAct Setup]
    B -->|several shown items fit| RD[Reference Disambiguation]
    RD -->|pipeline mode| D
    RD -->|react mode| R1
    RD -->|declined| C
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

- **Entrée** : `compaction` puis `router`, qui choisit la réponse directe, le mode Pipeline ou le mode ReAct. Quand les mots de la personne désignent plusieurs des éléments qui viennent de lui être montrés, `reference_disambiguation` demande lequel avant toute planification (§2.1b).
- **Pipeline** : `planner` → `semantic_validator` (→ `clarification` si la demande est ambiguë, → `planner` pour re-planifier) → `approval_gate` (pass-through) → `task_orchestrator` → outils, appelés directement ([ADR-371](architecture/ADR-371-Domain-Agent-Slots-Leave-With-Their-Nodes.md)).
- **ReAct** : `react_setup` → `react_call_model` ↔ `react_execute_tools`, `react_recovery` quand un fait est déclaré manquant, `react_finalize` (détail en §1b).
- **Validation** : les brouillons des deux modes passent par `hitl_dispatch` ; un lot FOR_EACH par `for_each_confirm`.
- **Sortie** : `initiative` peut enchaîner une action de suivi, puis `response` synthétise et diffuse en SSE.

---

## 1b. ReAct Execution Mode (ADR-070)

Les outils Media (`broadcast`, `film`, `series`) empruntent ces mêmes chemins : catalogue
du tour, manifeste, exécution et rendu des données. `WORK_VOCABULARY` conserve l'identité
typée des films et séries jusqu'au contexte sérialisé et à la réponse des deux moteurs.
Stream n'ajoute aucun nœud, état LangGraph ou slot d'agent. Le bouton IA de la page passe
par une porte indépendante avec reçu durable, décrite dans [Media](technical/MEDIA.md).

Alternative path when `execution_mode == "react"`: the router routes to `react_setup` instead of `planner`. The turn's state carries the ENGINE: the person chose ReAct, or the automatic mode resolved the turn to the loop ([ADR-390](architecture/ADR-390-The-Automatic-Mode-Chooses-The-Engine-Per-Request.md), `services/engine_resolution.py`).

```
┌──────────────────────────────────────────────────────────────────────────────────┐
│                           ReAct Execution Loop                                   │
│                                                                                  │
│ router ──(react)──► react_setup ──► react_call_model ◄───────────────────┬────┐  │
│                                            │                             │    │  │
│                   ┌────────────────────────┼───────────────────┐         │    │  │
│        tool_calls │         none declared  │     gap declared  │         │    │  │
│                   ▼                        ▼      a pass left  ▼         │    │  │
│          react_execute_tools        react_finalize      react_recovery ──┘    │  │
│                   │                        │           (draft removed,        │  │
│           draft? ─┤                        │            pass recorded)        │  │
│      no (loop) ───┼────────────────────────┼──────────────────────────────────┘  │
│            yes    │                        │                                     │
│                   ▼                        │                                     │
│    hitl_dispatch ─► initiative             │                                     │
│    (draft_critique)      │                 │                                     │
│                          ▼                 ▼                                     │
│                         response_node ──► [END]                                  │
└──────────────────────────────────────────────────────────────────────────────────┘
```

- **react_setup**: Binds the tools the turn needs — the detected domains' tools, every other family's best-ranked tools, then the head of the router's global ranking (ADR-293; the cap is a stable-sort safety net), or every available tool in registration order when the person chose frequent exchanges (ADR-311: the rhythm the router published in the turn's state, so the prefix stays the previous turn's) — builds system prompt, injects the **same memory context as the pipeline** (ADR-248: profile block, resolved references, portrait, journal, degradations — built by `react_context.py`; the two modes previously read different subsets, so a stored directive worked in one and silently did nothing in the other) + skills catalogue — published to the dedicated `react_system_blocks` state key rather than appended to the message history (ADR-169: appending re-sent every past copy on every call, destroyed the provider prefix cache and made Anthropic reject the sequence from the second turn)
- **react_call_model**: Recomposes the system blocks as a stable leading prefix, calls the LLM with bound tools, applies message windowing (for frequent exchanges, by blocks of whole turns anchored on the turn counter, so a head trimmed by the state reducer never moves the window mid-turn — ADR-309 amendment, ADR-311), and charges its own duration to the loop's **compute** budget (ADR-170: the deadline used to run on wall clock, so human approval time was billed to the loop and cut the resumed turn)
- **react_execute_tools**: Executes tools. Two HITL paths: `interrupt()` pre-approval for tools flagged `hitl_required` (idempotence pattern), and — for mutation tools that prepare a **draft** (`requires_confirmation`, e.g. create/update/delete event·email·contact·task·file·label) — a hand-off to the shared `hitl_dispatch → draft_critique` flow via `pending_draft_critique` instead of looping back to the model. This gives ReAct the same confirm/edit/cancel-then-execute guarantee as pipeline mode (the agent no longer reports an action as done before it is confirmed and executed).
- **react_recovery** (ADR-310): Calls no model. Reached when the final message declares, in an `<unresolved>` block, a fact the loop set out to obtain — the person's, or a cross-check it started — and could not, while a pass is left (`REACT_RECOVERY_PASSES_MAX`) and no budget stops the loop — ONE predicate, `should_recover`, which calls `react_exit_reason`. It removes the draft from the thread at once (`RemoveMessage`, so every exit of the loop leaves one answer) and records the pass (`react_recovery_passes`, reset by `react_turn_reset()`); every later model call of the turn is SHOWN the draft and a directive naming the gaps right after the draft's place, never written to `messages`. Back to `react_call_model`.
- **react_finalize**: Records metrics, sets `react_agent_result` and the named exit reason (`completed` / `budget_exhausted` / `no_progress` / `timeout`, ADR-248); **refuses to hand over mid-thought content** — a last `AIMessage` carrying tool calls and no usable text is not an answer, and shipping it is how a turn came to say "let me look into your emails…" and stop; routes to `response_node` — optionally via `initiative` on the nominal path (see note below)

> **Draft hand-off (parity with pipeline)**: when `react_execute_tools` detects a prepared draft, `route_from_react_execute_tools` routes to `hitl_dispatch` (the same node the pipeline uses) → `initiative` → `response_node`, where the confirmed draft is actually executed (`execute_draft_if_confirmed`). The ReAct completion metrics are still emitted on this short-circuited path (`status="draft"`).

> **Nominal-path Initiative (ADR-062 parity, ADR-070 amendment 2026-05-21)**: when no draft is pending, `route_from_react_finalize` optionally routes `react_finalize → initiative → response_node` (gated by `INITIATIVE_REACT_ENABLED`, on by default) so the autonomous answer gets the same proactive cross-domain enrichment as the pipeline. `route_from_initiative` short-circuits to `response_node` in ReAct (one pass, no orchestrator loop), and `response_node` merges the ReAct answer (`{turn}:react_agent`) with the Initiative results (`{turn}:initiative`) so neither is dropped.

Safety: max iterations (`REACT_AGENT_MAX_ITERATIONS`) + hard timeout (`REACT_AGENT_TIMEOUT_SECONDS`). The ceiling starts from the router's domain span (ADR-238) and is extended only by **productive** iterations (ADR-248): a refusal, an empty result or an error does not buy the next one.

> **Sandboxed Python (ADR-249)**: `run_python_tool` lets the loop — and only this loop — write a short script and run it in the existing skills sandbox (SEC-001, `--network none`, throwaway container), for arithmetic over many rows, joins, timezone durations. The manifest declares `execution_modes={"react"}` and every catalogue reader applies the filter, so the planner never sees a tool whose execution it would be refused; the tool re-checks the mode from the typed runtime context at call time. Turn data travels on stdin, the per-turn run budget lives in graph state (a `ContextVar.set()` does not cross an asyncio task boundary), output is marked untrusted, and the source is surfaced to administrators only. Since [ADR-298](architecture/ADR-298-Sandbox-Egress-Toolbox.md) a run that declares hosts reaches the web through ONE egress proxy — the only routed member of the `lia-sandbox` internal network — with the person's own connector keys swapped in by the proxy for a per-run token the script reads; a host nobody permitted is ASKED with three answers (with the turn's data, without, refuse) and the question is settled INSIDE the loop (`nodes/react_egress_question.py` raises the interrupt and re-invokes the same call under the answer), because a dispatched draft answers from its result and drops every later step. A network run is claimed in the effect register before the container starts, under the `python_sandbox_egress` capability.

See [REACT_EXECUTION_MODE.md](./technical/REACT_EXECUTION_MODE.md) for full documentation.

---

## 2. Nodes et Responsabilités

### 2.1 router_node

**Fichier**: `nodes/router_node_v3.py`

> ⚠️ **Architecture v3**: Toute l'intelligence est externalisée dans `QueryAnalyzerService.analyze_full()`

```
┌─────────────────────────────────────────────────────────────────┐
│                      router_node                                │
├─────────────────────────────────────────────────────────────────┤
│ INPUT                                                           │
│   • messages: Liste des messages conversation                   │
│   • metadata: Contexte session                                  │
├─────────────────────────────────────────────────────────────────┤
│ TRAITEMENT                                                      │
│   1. Extraire dernier message utilisateur                       │
│   2. Classification LLM (gpt-4.1-nano, cache activé)                  │
│   3. Score confiance: high/medium/low/very_low                  │
│   4. Détection multi-domaines (contacts, emails, calendar)      │
├─────────────────────────────────────────────────────────────────┤
│ OUTPUT                                                          │
│   • routing_history: [RouterOutput]                             │
│     - intention: "actionable" | "conversational"                │
│     - confidence: 0.0 - 1.0                                     │
│     - detected_domains: ["contacts", "emails", ...]             │
│     - next_node: "planner" | "response"                         │
├─────────────────────────────────────────────────────────────────┤
│ ROUTING                                                         │
│   • Actionable (conf ≥ 0.45) → planner_node                     │
│   • Conversational          → response_node                     │
└─────────────────────────────────────────────────────────────────┘
```

### 2.1b reference_disambiguation_node (ADR-367)

**Fichier**: `nodes/reference_disambiguation_node.py`

Quand l'analyse désigne un élément montré **par ce qu'il est** (« le mail de Marc »), le
code le cherche parmi les éléments du tour qui les a montrés
(`services/descriptive_reference.py`), jamais par une nouvelle recherche. Un seul
correspond : `resolved_context` le porte et la planification part de lui. Plusieurs :
`resolved_context.candidates` les porte, et `route_from_router` passe d'abord par ce
nœud (`asks_which_item`), dans les deux modes — la route enregistrée reste celle de la
planification.

- **Question** : `interrupt()` de type `entity_disambiguation`, options numérotées avec
  ce qui distingue chacune (`candidate_fields` du type de contexte).
- **Réponse lue sans modèle** (`context/choice_answer.py`) : un numéro, un ordinal, un
  mot qui ne désigne qu'une option, « aucun » ou « annule », dans les six langues ; un
  clic sur la carte envoie l'index.
- **Issues** : un choix → `resolved_context.items` = cet élément, planification ;
  « aucun » → planification sans référence (nouvelle recherche) ; « annule » →
  `plan_rejection_reason`, réponse sans aucune action. Une première réponse illisible
  repose la question une fois (deux `interrupt()` successifs, sans modèle entre les
  deux : rejouable) ; une seconde est la NOUVELLE demande de la personne
  (`approval_decision._read_disambiguation` → `NEW_REQUEST`, question abandonnée).
- **Ce qui a été montré** (amendement 2026-10-31) : la réponse enregistre les éléments
  qu'elle a déclarés présenter (`shown_items`, `context/shown_items.py`) ; la
  désignation descriptive et l'ordinal lisent cet enregistrement d'abord.
- **Choix dans un plan** (amendement 2026-10-31) : quand un plan agit sur `[0]` d'une
  recherche neuve (`orchestration/choice_points.py`), `task_orchestrator` exécute
  d'abord cette recherche (`orchestration/pre_execution.py`) ; si elle trouve plusieurs
  éléments, `route_from_orchestrator` passe par ce nœud (`plan_choice`, clé plan + tour),
  qui pose « J'ai trouvé plusieurs… » puis rend la main à `task_orchestrator`
  (`route_from_reference_disambiguation`) : la liste réduite à l'élément choisi, rien
  n'est exécuté deux fois (`nodes/plan_choice.py`). « Aucun » ou un refus exécutent le
  plan SANS l'action, dite « non choisie » par la directive des étapes non exécutées.
- **Un nouveau tour repart toujours de zéro** : le chat réutilise l'identifiant de run de
  la question à laquelle il répond, et LangGraph REPREND le dernier point de contrôle
  quand les deux coïncident ; un tour normal est déclaré neuf
  (`turn_input.fresh_run_config`).

### 2.2 planner_node

**Fichier**: `nodes/planner_node_v3.py`

> ⚠️ **Architecture v3**: Utilise `SmartPlannerService` avec catalogue filtré (89% token savings)

```
┌─────────────────────────────────────────────────────────────────┐
│                      planner_node                               │
├─────────────────────────────────────────────────────────────────┤
│ INPUT                                                           │
│   • messages (windowed: 10 derniers turns)                      │
│   • routing_history (domaines détectés)                         │
│   • agent_results (résultats turn précédent)                    │
│   • resolved_context (références résolues)                      │
│   • clarification_response (si re-plan)                         │
├─────────────────────────────────────────────────────────────────┤
│ TRAITEMENT                                                      │
│   1. Charger catalogue (filtré par domaines ou complet)         │
│   2. Charger contextes actifs (Store)                           │
│   3. Injecter array counts                                      │
│   4. Générer plan via LLM (GPT-4)                               │
│   5. Parser en ExecutionPlan (Pydantic)                         │
│   6. Valider:                                                   │
│      - Références ($steps.X.field)                              │
│      - Coût vs budget                                           │
│      - Permissions                                              │
│      - Dépendances                                              │
│   7. Retry si validation échoue (max 2)                         │
├─────────────────────────────────────────────────────────────────┤
│ OUTPUT                                                          │
│   • execution_plan: ExecutionPlan avec steps                    │
│   • planner_metadata: Pour streaming frontend                   │
│   • validation_result: requires_hitl flag                       │
│   • planner_error: Si génération échoue                         │
│   • needs_replan: Reset à False                                 │
├─────────────────────────────────────────────────────────────────┤
│ ROUTING                                                         │
│   • requires_hitl=True  → approval_gate_node                    │
│   • requires_hitl=False → task_orchestrator_node                │
└─────────────────────────────────────────────────────────────────┘
```

### 2.3 semantic_validator_node

**Fichier**: `nodes/semantic_validator_node.py`

```
┌─────────────────────────────────────────────────────────────────┐
│                 semantic_validator_node                         │
├─────────────────────────────────────────────────────────────────┤
│ INPUT                                                           │
│   • execution_plan: Plan généré                                 │
│   • messages: Pour intent utilisateur                           │
│   • user_language: Langue pour questions                        │
├─────────────────────────────────────────────────────────────────┤
│ TRAITEMENT                                                      │
│   1. Feature flag check (skip si désactivé)                     │
│   2. Pattern bypass (skip si ≥90% confiance pattern connu)      │
│   3. Short-circuit: Pass si ≤1 step                             │
│   4. Validation sémantique:                                     │
│      - Cardinalité (single vs "pour chaque")                    │
│      - Dépendances manquantes                                   │
│      - Hypothèses implicites                                    │
│      - Scope overflow/underflow                                 │
│   5. LLM rapide (gpt-4.1-mini, <2s)                             │
│   6. Timeout fallback (1s → pass optimiste)                     │
│   7. Pattern Learning: record_plan_success/failure (async)      │
├─────────────────────────────────────────────────────────────────┤
│ OUTPUT                                                          │
│   • semantic_validation: SemanticValidationResult               │
│     - is_valid: Plan correspond à l'intent                      │
│     - issues: Problèmes détectés                                │
│     - requires_clarification: Input user requis                 │
│     - clarification_questions: Questions pour user              │
│     - confidence: Score validation                              │
├─────────────────────────────────────────────────────────────────┤
│ ROUTING                                                         │
│   • requires_clarification=True → clarification_node            │
│   • is_valid=False (fixable)    → planner_node (auto-replan)    │
│   • is_valid=True               → approval_gate_node            │
└─────────────────────────────────────────────────────────────────┘
```

### 2.4 clarification_node

**Fichier**: `nodes/clarification_node.py`

```
┌─────────────────────────────────────────────────────────────────┐
│                   clarification_node                            │
│                     (HITL Interrupt)                            │
├─────────────────────────────────────────────────────────────────┤
│ INPUT                                                           │
│   • semantic_validation.clarification_questions                 │
│   • user_language                                               │
├─────────────────────────────────────────────────────────────────┤
│ TRAITEMENT                                                      │
│   1. Extraire questions de semantic_validation                  │
│   2. Préparer payload HITL                                      │
│   3. interrupt() → LangGraph pause + checkpoint                 │
│   4. Attendre Command(resume={...}) du frontend                 │
│   5. Incrémenter planner_iteration                              │
├─────────────────────────────────────────────────────────────────┤
│ OUTPUT                                                          │
│   • clarification_response: Réponse utilisateur                 │
│   • needs_replan: True                                          │
│   • planner_iteration: +1                                       │
├─────────────────────────────────────────────────────────────────┤
│ ROUTING                                                         │
│   Toujours → planner_node (avec contexte clarification)         │
└─────────────────────────────────────────────────────────────────┘
```

### 2.5 approval_gate_node

**Fichier**: `nodes/approval_gate_node.py`

```
┌─────────────────────────────────────────────────────────────────┐
│                   approval_gate_node                            │
│                     (HITL Phase 8)                              │
├─────────────────────────────────────────────────────────────────┤
│ INPUT                                                           │
│   • execution_plan: Plan à approuver                            │
│   • validation_result.requires_hitl                             │
│   • user_language                                               │
├─────────────────────────────────────────────────────────────────┤
│ TRAITEMENT                                                      │
│   1. Kill switch global check                                   │
│   2. Si !requires_hitl → pass-through                           │
│   3. Construire résumé plan + coûts                             │
│   4. Générer question approbation (LLM streamé)                 │
│   5. interrupt() → Attendre décision user                       │
│   6. Traiter décision:                                          │
│      - APPROVE: plan_approved=True                              │
│      - REJECT:  Expliquer rejet                                 │
│      - EDIT:    Appliquer modifications, re-valider             │
│      - REPLAN:  Nouvelles instructions                          │
├─────────────────────────────────────────────────────────────────┤
│ OUTPUT                                                          │
│   • plan_approved: True/False/None                              │
│   • plan_rejection_reason: Si rejeté                            │
│   • execution_plan: Modifié si EDIT                             │
│   • needs_replan: Si REPLAN                                     │
│   • replan_instructions: Nouvelles instructions                 │
├─────────────────────────────────────────────────────────────────┤
│ ROUTING                                                         │
│   • APPROVE → task_orchestrator_node                            │
│   • REJECT  → response_node                                     │
│   • EDIT    → task_orchestrator_node (si valid)                 │
│   • REPLAN  → planner_node                                      │
└─────────────────────────────────────────────────────────────────┘
```

**Approval gate passthrough** (v1.14.5): This node now auto-approves all plans unconditionally. Plan-level HITL was made redundant because downstream HITL interactions (for_each_confirmation, draft_critique) already handle user confirmation for each individual mutation (`destructive_confirm` is registered but emitted by no node — ADR-323 lists it among the chains to delete). The approval gate remains in the graph as a structural pass-through to preserve routing logic.

### 2.6 task_orchestrator_node

**Fichier**: `nodes/task_orchestrator_node.py`

```
┌─────────────────────────────────────────────────────────────────┐
│                 task_orchestrator_node                          │
│              (Dispatcher Exécution Parallèle)                   │
├─────────────────────────────────────────────────────────────────┤
│ INPUT                                                           │
│   • execution_plan: Plan validé/approuvé                        │
│   • Fonctions des outils (appelées directement, ADR-371)        │
├─────────────────────────────────────────────────────────────────┤
│ TRAITEMENT                                                      │
│   1. Dispatch vers parallel_executor                            │
│   2. Calcul waves via DependencyGraph                           │
│   3. asyncio.gather() par wave                                  │
│   4. Résolution paramètres ($steps.X.field)                     │
│   5. Exécution steps (TOOL → fonction de l'outil)               │
│   6. Accumulation résultats + Data Registry                     │
│   7. Détection requires_confirmation (drafts)                   │
├─────────────────────────────────────────────────────────────────┤
│ OUTPUT                                                          │
│   • completed_steps: {step_id → StepResult}                     │
│   • registry: Data Registry items de tous les tools             │
│   • pending_draft_critique / pending_tool_confirmation :        │
│     interaction HITL en attente                                 │
│   • agent_results: "turn_id:agent_name" → result                │
├─────────────────────────────────────────────────────────────────┤
│ ROUTING                                                         │
│   • for_each_hitl_ctx (non approuvé) → for_each_confirm         │
│   • un pending_* HITL en attente → hitl_dispatch_node           │
│   • Plan d'intention navigateur → browser_agent (conditionnel)  │
│   • Terminé → initiative_node                                   │
└─────────────────────────────────────────────────────────────────┘
```

**Replay-safe FOR_EACH HITL (v1.21.x)** : la confirmation des opérations bulk (`for_each` avec
seuil HITL dépassé) ne vit plus dans une boucle `while` + `interrupt()` à l'intérieur de ce nœud
(au resume, LangGraph ré-exécute le nœud entier — la pré-exécution des providers et les filtres
LLM passés étaient rejoués à chaque décision). Le nœud pré-exécute désormais les providers **une
seule fois**, persiste le contexte complet dans le state (`for_each_hitl_ctx`, checkpointé via
le `return`) et route vers le nœud dédié **`for_each_confirm`** :

```
task_orchestrator ──(ctx non approuvé)──► for_each_confirm
      ▲                                        │  UN interrupt() par exécution
      │◄──(APPROVE : ctx.approved=True)────────┤
      │   reprend depuis le ctx persisté       ├──(EDIT : filtre LLM 1×,
      │   (AUCUN re-fetch provider)            │   indices cumulés persistés)──► self-loop
      │                                        └──(REJECT / tous exclus / max iter)──► initiative
```

Invariant : **la liste d'items que l'utilisateur a vue en dernier est exactement celle
exécutée.** Le ctx est gardé par `plan_id` + `turn_id` et purgé au résultat final. Voir
`docs/technical/HITL.md` §FOR_EACH Confirmation.

### 2.7 initiative_node (ADR-062)

**Fichier**: `nodes/initiative_node.py`

```
┌─────────────────────────────────────────────────────────────────┐
│                    initiative_node                               │
│               (Post-Execution Enrichment)                        │
├─────────────────────────────────────────────────────────────────┤
│ INPUT                                                           │
│   • agent_results: Résultats d'exécution du tour                │
│   • query_intelligence: Domaines exécutés                       │
│   • Memory facts + User interests (injected)                    │
├─────────────────────────────────────────────────────────────────┤
│ TRAITEMENT                                                      │
│   1. Pre-filter: domaines adjacents initiative-eligible?         │
│      (cross-domain only: already-executed domains excluded)      │
│   2. Format execution summary + initiative-eligible tools        │
│      (filtered via `initiative_eligible` field on ToolManifest   │
│       and `is_initiative_eligible()` helper)                     │
│   3. LLM structured output → InitiativeDecision                 │
│      (décision, actions, suggestion — sans les chips)            │
│   4. Appel des chips lancé à côté de la réponse (followup_call)  │
│   5. Si should_act: execute_plan_parallel (initiative-eligible)  │
│   6. Merge initiative results into agent_results + registry     │
│   7. Suggestion field for response_node context                 │
├─────────────────────────────────────────────────────────────────┤
│ OUTPUT                                                          │
│   • initiative_results: Résultats des actions complémentaires   │
│     (includes registry_ids for response filtering protection)   │
│   • initiative_suggestion: Suggestion write-action (optional)   │
│   • agent_results: Merged with initiative data                  │
│   • registry: Merged with initiative registry items             │
├─────────────────────────────────────────────────────────────────┤
│ ROUTING                                                         │
│   • Toujours → response_node                                    │
└─────────────────────────────────────────────────────────────────┘
```

**Per-turn state reset** (v1.11.1 fix): Initiative state fields (`initiative_iteration`, `initiative_results`, `initiative_skipped_reason`, `initiative_suggestion`) are reset to their defaults by `router_node_v3` at the start of each turn. Without this reset, the `initiative_iteration` counter persisted across turns via PostgreSQL checkpoints, causing the initiative node to be skipped on all turns after the first (`max_iterations` reached).

**Initiative registry protection** (v1.14.4): Initiative results now include `registry_ids` — the list of registry item IDs produced by initiative actions. In `response_node`, these IDs are collected and re-injected after intelligent filtering, ensuring proactive suggestions (e.g., weather cards, upcoming event reminders) are never silently dropped by the response LLM's relevance filtering.

**Protected registry items** (v1.15.1): The intelligent filtering protection in `response_node` now extends beyond initiative items. Items of type `MCP_APP` (interactive widgets like Excalidraw diagrams) and `DRAFT` (HITL confirmation flows) are unconditionally preserved after `filter_registry_by_relevant_ids()`, as they are structural items that should never be filtered by relevance. The protection handles both dict (serialized via `model_dump`) and Pydantic `RegistryItem` object formats.

**Initiative skip after HITL** (v1.14.5): The initiative node now short-circuits (skips execution entirely) when `draft_action_result` or `tool_confirmation_result` is present in state. These fields indicate a HITL interaction was just resolved, meaning the current graph re-entry is a continuation rather than a fresh turn — running initiative analysis would be redundant and potentially disruptive.

**Follow-up chips beside the answer** (ADR-062 amendment 2026-12-26): the evaluation's blocking call decides, plans its read-only checks and writes the suggestion the answer carries; the follow-up chips and their motivation, which nothing the answer writes reads, are written by a second call on the same `initiative` slot (`services/streaming/followup_call.py`, prompt `initiative_followups_prompt.txt`), started as soon as the decision is known and told the checks under way. The stream settles it once the answer ended, after signalling the voice, and before it pops the run's extras (`pop_turn_extras`), waiting at most `INITIATIVE_FOLLOWUPS_AWAIT_SECONDS`; a late call is cancelled, awaited and counted (`initiative_followup_calls_total{outcome}`), and the turn's `FollowupScope` closes any call left on every other exit, before the tracker files. The call is filed with the turn through its own `TokenTrackingCallback`, never the graph's. Measured on production's slot configuration: the answer starts 2.0 s earlier at the median, every decision unchanged. The state key `initiative_followups` is gone (the chips never were read from the state).

**Prompts judged on the production slot's model** (ADR-062 amendment 2026-12-26 (b)): the decision reasons from what the person will need to know, decide or have ready next (the frame of the heartbeat's work, ADR-431), answers a plain lookup without a check, puts what must be read or ready before the journey and the weather only where the person will be outdoors, reaches a departure before it, and its suggestion asks for ONE act named with its details, never an offer to look, check or draft; the chips close on a check of what each would add, which must be named in the results, the memories or the interests. A category tool no provider of the account serves (`unserved_category`) is never offered to the evaluation; in such a turn the decision also names its suggestion's provider category (`InitiativeDecisionWithCategory`, never told which one is missing) and the node withholds a suggestion whose category is unserved (`initiative_suggestions_withheld_total`), a turn with every provider served keeping the measured prompt and schema. A prompt that needs a stronger model than the slot's is reworked, never the slot raised; `test_initiative_prompt_contract.py` holds each measured rule.

**Cross-domain filtering**: The initiative node only considers tools from domains that were **not** already executed during the current turn. This prevents redundant calls and ensures initiative enrichment is strictly cross-domain. Tool eligibility is determined by the `initiative_eligible` field on `ToolManifest` and the `is_initiative_eligible()` function, replacing the former "read-only tools" heuristic with an explicit opt-in mechanism.

### 2.8 hitl_dispatch_node

**Fichier**: `nodes/hitl_dispatch_node.py`

```
┌─────────────────────────────────────────────────────────────────┐
│                   hitl_dispatch_node                            │
│                     (HITL Phase 8.1)                            │
├─────────────────────────────────────────────────────────────────┤
│ INPUT                                                           │
│   • pending_draft_critique (prioritaire), sinon                 │
│     pending_tool_confirmation                                   │
│   • user_language                                               │
├─────────────────────────────────────────────────────────────────┤
│ TRAITEMENT (single-pass, replay-safe v1.21.x)                   │
│   1. Dispatcher vers l'interaction appropriée                   │
│   2. DRAFT_CRITIQUE, TOOL_CONFIRMATION, etc.                    │
│   3. UN SEUL interrupt() par exécution de nœud                  │
│   4. Attendre Command(resume={action: ...})                     │
│   5. Traiter UNE décision :                                     │
│      - confirm/cancel, file non groupée → décision BANQUÉE      │
│        (confirmed_drafts), brouillon suivant → self-loop        │
│      - dernière réponse ou lot pré-approuvé → settle (terminal) │
│      - edit/replan/clarify → draft modifié UNE fois, persisté   │
│        dans le state (checkpoint) → self-loop → nouvel interrupt│
├─────────────────────────────────────────────────────────────────┤
│ OUTPUT                                                          │
│   • draft_action_result /                                       │
│     tool_confirmation_result : la décision                      │
│   • pending_draft_critique (si self-loop edit/replan/clarify)   │
│   • draft_edit_iteration, draft_clarification_question          │
│   • confirmed_drafts, pending_drafts_grouped (ADR-288)          │
├─────────────────────────────────────────────────────────────────┤
│ ROUTING (route_from_hitl_dispatch)                              │
│   • pending_draft_critique truthy → hitl_dispatch (self-loop)   │
│   • sinon → initiative → response_node                          │
└─────────────────────────────────────────────────────────────────┘
```

**Boucle draft critique replay-safe (v1.21.x)** : historiquement le nœud bouclait en interne
autour de `interrupt()` — au resume, LangGraph ré-exécutant le nœud entier, chaque décision
rejouait toutes les modifications LLM passées et le contenu envoyé pouvait diverger de la
dernière version affichée. Désormais chaque exécution du nœud traite exactement une décision ;
l'état de boucle transite par le state, checkpointé **avant** l'interrupt suivant. Invariant :
le contenu exécuté est exactement le dernier contenu affiché. Détails : `docs/technical/HITL.md`
§HITL Dispatch Node.

**Suite de brouillons (ADR-288) et surfaces (ADR-289)** : une file de brouillons qui n'est
pas un lot pré-approuvé (`is_pre_approved_lot` : les items d'une étape FOR_EACH approuvée dans
ce tour, d'un seul type) se consomme **un brouillon par interruption** — la décision est
banquée dans `confirmed_drafts`, le suivant devient `pending_draft_critique`, et la dernière
réponse règle tout (`settle` : un `confirm_batch` ordonné dont chaque entrée porte sa décision
et son type ; une sortie terminale rapporte les brouillons restants comme annulés). La position
(« Brouillon 2 sur 3 ») et le sommaire de la première présentation sont des lignes du serveur ;
la carte est décrite une fois (`drafts/card_spec.py`) et dessinée par surface
(`card_surface()` : `lia-card` dans le chat, Markdown sur un ticket, un canal externe ou
l'affichage `markdown`). Un nouveau tour repart sans brouillon en relecture
(`draft_turn_reset()`, étendu par le routeur comme `react_turn_reset()`). Détails :
`docs/technical/HITL.md` §🔢.

### 2.9 response_node (INTELLIA v10)

**Fichier**: `nodes/response_node.py`

```
┌─────────────────────────────────────────────────────────────────┐
│                     response_node                               │
│              (INTELLIA v10 - JSON + Few-Shot)                   │
├─────────────────────────────────────────────────────────────────┤
│ INPUT                                                           │
│   • messages: Historique conversation complet                   │
│   • agent_results: Résultats exécution ce turn                  │
│   • planner_error: Si génération plan échouée                   │
│   • plan_rejection_reason: Si approval rejeté                   │
│   • draft_action_result: Si draft exécuté                       │
│   • registry: Data Registry items pour données                  │
├─────────────────────────────────────────────────────────────────┤
│ TRAITEMENT (INTELLIA v10)                                       │
│   1. Check conditions erreur:                                   │
│      - planner_error → réponse fallback erreur                  │
│      - plan_rejected → explication rejet                        │
│   2. Détecter domaines depuis registry:                         │
│      → _detect_result_domains_from_registry()                   │
│   3. Charger few-shot examples dynamiques:                      │
│      → load_fewshot_examples(domain_operations)                 │
│   4. Formater données registry en JSON:                         │
│      → _format_registry_mode_results()                          │
│      → _format_type_as_json() + _simplify_*_payload()           │
│   5. Appeler LLM Response avec:                                 │
│      - JSON blocks structurés                                   │
│      - Few-shot examples pour formatage                         │
│   6. LLM génère réponse Markdown conversationnelle              │
│   7. Pattern Learning: record_plan_success/failure (async)      │
│      (pour plans simples ayant bypassé semantic_validator)      │
├─────────────────────────────────────────────────────────────────┤
│ OUTPUT                                                          │
│   • messages: +1 AIMessage (réponse formatée par LLM)           │
│   • content_final_replacement: None (pas de post-processing)    │
├─────────────────────────────────────────────────────────────────┤
│ ROUTING                                                         │
│   → END (fin du graph)                                          │
└─────────────────────────────────────────────────────────────────┘
```

---

## 3. Architecture de Formatage (INTELLIA v10)

### 3.1 Principe JSON + Few-Shot

**INTELLIA v10** utilise une architecture où:
1. Les données sont passées au LLM en **blocs JSON structurés**
2. Le LLM formate ces données en **Markdown conversationnel** grâce aux **few-shot examples**
3. Cette approche permet un formatage **naturel et contextuel** par le LLM

```
┌─────────────────────────────────────────────────────────────────┐
│                   INTELLIA v10 - Data Flow                       │
├─────────────────────────────────────────────────────────────────┤
│                                                                  │
│   Tool Execution (parallel_executor)                             │
│        │                                                         │
│        ▼                                                         │
│   RegistryItem payloads (contacts, emails, events, ...)          │
│        │                                                         │
│        ▼                                                         │
│   _format_registry_mode_results()                                │
│        │                                                         │
│        ├── Group by type (CONTACT, EMAIL, EVENT, ...)            │
│        ├── _format_type_as_json()                                │
│        │      │                                                  │
│        │      └── _simplify_*_payload() (9 fonctions)            │
│        │           • _simplify_contact_payload()                 │
│        │           • _simplify_email_payload()                   │
│        │           • _simplify_event_payload()                   │
│        │           • _simplify_task_payload()                    │
│        │           • _simplify_file_payload()                    │
│        │           • _simplify_place_payload()                   │
│        │           • _simplify_weather_payload()                 │
│        │           • _simplify_wikipedia_payload()               │
│        │           • _simplify_search_payload()                  │
│        │                                                         │
│        ▼                                                         │
│   JSON Blocks (```json ... ```)                                  │
│        │                                                         │
│        ▼                                                         │
│   response_node → LLM avec:                                      │
│     • JSON data blocks                                           │
│     • Few-shot examples (prompts/v1/fewshot/*.txt)               │
│        │                                                         │
│        ▼                                                         │
│   LLM génère réponse Markdown conversationnelle                  │
│                                                                  │
└─────────────────────────────────────────────────────────────────┘
```

### 3.2 Structure JSON Générée

Chaque type de données est converti en JSON avec cette structure:

```json
{
  "domain": "contacts",
  "action": "search",
  "count": 3,
  "contacts": [
    {
      "id": "contact_abc123",
      "name": "Jean Dupont",
      "url": "https://contacts.google.com/person/abc123",
      "emails": [{"type": "Travail", "value": "jean@company.com"}],
      "phones": [{"type": "Mobile", "value": "+33 6 12 34 56 78"}],
      "organization": "Tech Lead @ Acme Corp"
    }
  ]
}
```

### 3.3 Mapping Types → Domaines

> [!WARNING]
> **Le mécanisme de few-shot par fichiers `.txt` décrit ci-dessous n'existe plus
> dans le code** (vérifié le 2026-07-20). Il n'y a ni fonction
> `load_fewshot_examples`, ni répertoire `prompts/v1/fewshot/`, ni aucun des
> fichiers `*_search.txt` / `*_details.txt` listés — `git ls-files` et un grep
> du code le confirment. Le formatage par domaine est aujourd'hui assuré par les
> helpers `response_node._simplify_*_payload()` ; « few-shot » n'est plus qu'un
> terme dans leurs commentaires, pas un sous-système de fichiers. Le tableau
> ci-dessous est conservé comme trace de conception ; ne pas s'appuyer sur ces
> chemins de fichiers.

| Registry Type | Domain | Items Key | Few-Shot (search) | Few-Shot (details) |
|---------------|--------|-----------|-------------------|---------------------|
| `CONTACT` | contacts | contacts | `contacts_search.txt` | `contacts_details.txt` |
| `EMAIL` | emails | emails | `emails_search.txt` | `emails_details.txt` |
| `EVENT` | calendar | events | `calendar_search.txt` | `calendar_details.txt` |
| `TASK` | tasks | tasks | `tasks_search.txt` | `tasks_details.txt` |
| `FILE` | drive | files | `drive_search.txt` | — |
| `PLACE` | places | places | `places_search.txt` | `places_details.txt` |
| `WEATHER` | weather | forecasts | `weather_search.txt` | — |
| `WIKIPEDIA_ARTICLE` | wikipedia | articles | `wikipedia_search.txt` | — |
| `SEARCH_RESULT` | search | results | `search_search.txt` | — |

### 3.4 Détection Automatique d'Action (search vs details)

**Fonction**: `_detect_action_from_items(type_name, items)`

La détection d'action utilise des heuristiques basées sur:
1. **Nombre d'items**: Multiple items → toujours "search"
2. **Indicateurs de détails**: Présence de champs riches spécifiques par domaine

```python
# Indicateurs par type (présents dans details mais pas dans search)
detail_indicators_by_type = {
    "CONTACT": ["photos", "relations", "organizations", "biographies", "events", ...],
    "EMAIL": ["body", "cc", "attachments"],
    "EVENT": ["attendees", "description", "reminders", "organizer"],
    "PLACE": ["hours", "opening_hours", "features", "website", "phone", ...],
    "TASK": ["notes", "subtasks", "priority", "created", "updated"],
}
```

**Flux de détection**:
```
Items count > 1? ────► YES ────► action = "search"
     │
     NO
     │
     ▼
Has detail indicators? ────► YES ────► action = "details"
     │
     NO
     │
     ▼
action = "search" (default)
```

### 3.5 Few-Shot Examples

**Fichiers**: `prompts/v1/fewshot/*.txt`

Chaque fichier few-shot contient:
1. Les données JSON d'entrée (format attendu)
2. La présentation Markdown attendue

Exemple (`contacts_search.txt`):
```
### Exemple: Contacts Google (resultats)

Donnees recues:
```json
{
  "domain": "contacts",
  "action": "search",
  "count": 2,
  "contacts": [...]
}
```

Presentation attendue:

---
👤 **[Jean Dupont](https://contacts.google.com/person/abc123)**
- 📧 Email (Travail): jean@example.com
- 📱 Mobile: +33 6 12 34 56 78
- 🏢 Tech Lead @ Acme Corp
---
```

### 3.6 Fonctions Clés

| Fonction | Rôle |
|----------|------|
| `_format_registry_mode_results()` | Point d'entrée: groupe et formate tous les items |
| `_format_type_as_json()` | Génère un bloc JSON pour un type donné |
| `_detect_action_from_items()` | **Nouveau v10.1**: Détecte search vs details par heuristiques |
| `_simplify_payload_for_json()` | Dispatcher vers les simplifiers |
| `_simplify_*_payload()` | 9 fonctions: extraient les champs pertinents |
| `_detect_result_domains_from_registry()` | Détecte les domaines présents dans le registry |
| `_detect_domain_operations()` | Génère les tuples (domain, operation) pour few-shot |
| `_format_resolved_context_for_prompt()` | Formate contexte résolu en JSON pour références |
| `load_fewshot_examples()` | Charge dynamiquement les few-shot pertinents |

---

## 4. State Management (MessagesState)

**Fichier**: `models.py`

> **Depuis la v1.30.12 (ADR-231)** : le state est complété par un **contexte
> d'exécution typé**, `LiaRuntimeContext`
> (`src/domains/agents/context/runtime_context.py`) — dataclass gelée déclarée
> comme `context_schema` du graphe. Il porte le run-scoped (identité `uuid.UUID`
> unique, préférences, dépendances vivantes : file SSE, conteneur d'outils) que
> `config["configurable"]` transportait en 17 clés non typées. Deux propriétés
> mesurées le distinguent du state : il n'est **jamais checkpointé** (rien de ce
> qui doit survivre à une reprise HITL ne peut y vivre) et **jamais copié**
> (l'identité des objets traverse nœud → sous-graphe → outil). Un assert à
> l'entrée du graphe refuse tout run dont le contexte manque ; hors nœud, la
> lecture passe par `runtime_context_if_running()` (ContextVar traversant
> `asyncio.gather` / `to_thread` / `create_task`), et dans un outil par
> `tool_runtime_context(runtime)` — jamais par une clé de `configurable`.
>
> **Depuis le 2026-08-29, la migration est terminée** : `configurable` ne porte
> plus que `thread_id` (la plomberie LangGraph), plus une seule des 17 valeurs
> run-scoped. Deux gardes shrink-only le tiennent — l'une refuse un nouveau
> lecteur du sac, l'autre refuse que le point de construction unique y réécrive
> une clé de contexte. Le scanner **découvre** les alias constants
> (`configurable.get(FIELD_USER_ID)`), après avoir annoncé « 0 lecteur » alors
> que huit fichiers lisaient encore.

```python
class MessagesState(TypedDict):
    # ═══════════════════════════════════════════════════════════
    # CORE CONVERSATION
    # ═══════════════════════════════════════════════════════════
    messages: Annotated[list[BaseMessage], add_messages_with_truncate]
    metadata: dict[str, Any]

    # ═══════════════════════════════════════════════════════════
    # ROUTING (router_node)
    # ═══════════════════════════════════════════════════════════
    routing_history: list[RouterOutput]  # Décisions avec confidence

    # ═══════════════════════════════════════════════════════════
    # PLANNING (planner_node)
    # ═══════════════════════════════════════════════════════════
    execution_plan: ExecutionPlan        # Plan LLM généré
    planner_metadata: dict | None        # Pour streaming frontend
    planner_error: dict | None           # Détails erreur
    validation_result: Any | None        # Résultat validation

    # ═══════════════════════════════════════════════════════════
    # SEMANTIC VALIDATION (Phase 2 OPTIMPLAN)
    # ═══════════════════════════════════════════════════════════
    semantic_validation: SemanticValidationResult
    clarification_response: str | None   # Input user clarification
    needs_replan: bool                   # Trigger re-génération
    planner_iteration: int               # Compteur (max: 2)

    # ═══════════════════════════════════════════════════════════
    # HITL APPROVAL (Phase 8)
    # ═══════════════════════════════════════════════════════════
    plan_approved: bool | None           # Décision user
    plan_rejection_reason: str | None    # Raison rejet

    # ═══════════════════════════════════════════════════════════
    # EXECUTION (task_orchestrator_node)
    # ═══════════════════════════════════════════════════════════
    completed_steps: dict[str, dict]     # Résultats par step_id
    agent_results: dict[str, Any]        # "turn_id:agent_name" → result

    # ═══════════════════════════════════════════════════════════
    # HITL INTERACTIONS (Phase 8.1)
    # ═══════════════════════════════════════════════════════════
    pending_draft_critique: dict | None         # PendingDraftInfo (parallel_executor)
    draft_action_result: dict | None            # Décision : confirm/edit/cancel
    pending_tool_confirmation: dict | None      # Appel d'outil en attente d'approbation
    tool_confirmation_result: dict | None       # Décision : confirm/cancel

    # ═══════════════════════════════════════════════════════════
    # DATA REGISTRY (Rendu Frontend + INTELLIA v10)
    # ═══════════════════════════════════════════════════════════
    registry: Annotated[dict[str, RegistryItem], merge_registry]

    # ═══════════════════════════════════════════════════════════
    # SESSION/USER CONTEXT
    # ═══════════════════════════════════════════════════════════
    current_turn_id: int                 # Compteur turns
    session_id: str                      # Thread ID persistance
    user_timezone: str                   # IANA (ex: "Europe/Paris")
    user_language: str                   # Code langue (fr, en, es)
    oauth_scopes: list[str]              # Scopes connecteurs actifs
```

---

## 5. Exécution Parallèle (parallel_executor)

**Fichier**: `orchestration/parallel_executor.py`

### Architecture

```
┌─────────────────────────────────────────────────────────────────────┐
│                    execute_plan_parallel()                          │
│                                                                     │
│   ExecutionPlan                                                     │
│        │                                                            │
│        ▼                                                            │
│   ┌─────────────────────────────────────────────────────────────┐  │
│   │              DependencyGraph.calculate_waves()               │  │
│   │                                                              │  │
│   │   Step 0 ──────┬──────── Step 1                             │  │
│   │                │                                             │  │
│   │   Step 2 ──────┴──────── Step 3 ──────── Step 4             │  │
│   │                                                              │  │
│   │   Wave 0: [Step 0, Step 2]  (parallèle)                     │  │
│   │   Wave 1: [Step 1, Step 3]  (parallèle, après Wave 0)       │  │
│   │   Wave 2: [Step 4]          (après Wave 1)                  │  │
│   └─────────────────────────────────────────────────────────────┘  │
│        │                                                            │
│        ▼                                                            │
│   ┌─────────────────────────────────────────────────────────────┐  │
│   │                Pour chaque Wave                              │  │
│   │                                                              │  │
│   │   asyncio.gather(                                            │  │
│   │       _execute_single_step_async(step_0),                    │  │
│   │       _execute_single_step_async(step_2),                    │  │
│   │   )                                                          │  │
│   │                     │                                        │  │
│   │                     ▼                                        │  │
│   │   ┌─────────────────────────────────────────────────────┐   │  │
│   │   │         _execute_single_step_async(step)            │   │  │
│   │   │                                                     │   │  │
│   │   │  1. Resolve parameters ($steps.X.field → values)    │   │  │
│   │   │  2. Route to agent (contacts/emails/calendar)       │   │  │
│   │   │  3. Strip hallucinated params (inspect.signature)   │   │  │
│   │   │  4. Execute tool via agent                          │   │  │
│   │   │  5. Capture result + registry items                 │   │  │
│   │   │  6. Check requires_confirmation                     │   │  │
│   │   │  7. Return StepResult (frozen Pydantic)             │   │  │
│   │   └─────────────────────────────────────────────────────┘   │  │
│   │                     │                                        │  │
│   │                     ▼                                        │  │
│   │   Merge wave results → completed_steps                       │  │
│   └─────────────────────────────────────────────────────────────┘  │
│        │                                                            │
│        ▼                                                            │
│   ┌─────────────────────────────────────────────────────────────┐  │
│   │              ParallelExecutionResult                         │  │
│   │                                                              │  │
│   │   • completed_steps: {step_id → StepResult}                  │  │
│   │   • registry: {item_id → RegistryItem}                       │  │
│   │   • pending_draft: PendingDraftInfo | None                   │  │
│   └─────────────────────────────────────────────────────────────┘  │
└─────────────────────────────────────────────────────────────────────┘
```

**Hallucinated parameter stripping** (v1.14.5): The `_execute_tool()` method now uses `inspect.signature()` to introspect the tool's `coroutine` callable and strip any parameters not present in the function signature before calling `tool.coroutine(**args)`. This prevents `TypeError` crashes caused by the planner LLM hallucinating extra parameters that do not exist on the target tool function.

### Résolution des Références

```python
# Dans les paramètres du plan:
"contact_id": "$steps.0.contacts[0].resource_name"

# Résolution via ReferenceResolver:
1. Parser "$steps.0.contacts[0].resource_name"
2. Lookup completed_steps["0"].result
3. Navigate: result["contacts"][0]["resource_name"]
4. Retourner valeur réelle: "people/c123456"
```

---

## 6. HITL (Human-in-the-Loop)

> ⚠️ **Note (2026-07-11)** : le contrat actuel est le **contrat unifié ADR-106** —
> un `action_requests` **typé** (`draft_critique`, `tool_confirmation`,
> `for_each_confirmation`, `entity_disambiguation`, `plan_approval`, `clarification`),
> partagé par le pipeline et ReAct, avec interrupts **replay-safe** (ADR-092 : un
> interrupt par exécution de node, self-loop après EDIT, providers FOR_EACH
> pré-exécutés une fois). Les « 3 niveaux » ci-dessous restent une bonne intuition
> pédagogique mais : le **Niveau 2 est bypassé** (approval gate = pass-through
> auto-approve, cf. §2.5) et il manque `for_each_confirmation` (node dédié
> `for_each_confirm_node`) et `tool_confirmation` (gate pré-exécution ReAct).
> Référence complète : [HITL.md](technical/HITL.md) et
> [hitl-flow.mmd](architecture/hitl-flow.mmd).

### 3 Niveaux d'Interaction (vue historique simplifiée)

```
┌─────────────────────────────────────────────────────────────────────┐
│                        NIVEAU 1                                      │
│                 Clarification Sémantique                            │
│                   (Phase 2 OPTIMPLAN)                               │
├─────────────────────────────────────────────────────────────────────┤
│                                                                      │
│   Trigger: semantic_validation.requires_clarification = True         │
│   Node: clarification_node                                          │
│   Interaction: ClarificationInteraction                             │
│                                                                      │
│   Flux:                                                             │
│   planner → semantic_validator → clarification → planner            │
│                                     ↑                               │
│                            interrupt()                              │
│                            User répond                              │
│                                                                      │
│   Questions générées automatiquement:                               │
│   • "Voulez-vous envoyer à tous les contacts ou un seul?"           │
│   • "Quel type de réunion créer: call ou présentiel?"               │
│                                                                      │
└─────────────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────────────┐
│                        NIVEAU 2                                      │
│                    Approbation du Plan                              │
│                       (Phase 8)                                     │
├─────────────────────────────────────────────────────────────────────┤
│                                                                      │
│   Trigger: validation_result.requires_hitl = True                    │
│   Node: approval_gate_node — ⚠️ BYPASSÉ depuis v1.14.5              │
│   (auto-approve pass-through, cf. §2.5 — le HITL tool-level prime)  │
│   Interaction: PlanApprovalInteraction                              │
│                                                                      │
│   Flux:                                                             │
│   planner → approval_gate → task_orchestrator                       │
│                  ↑                                                  │
│             interrupt()                                             │
│             User: APPROVE/REJECT/EDIT/REPLAN                        │
│                                                                      │
│   Décisions:                                                        │
│   • APPROVE → Exécuter le plan                                      │
│   • REJECT  → Expliquer pourquoi, fin                               │
│   • EDIT    → Modifier paramètres, re-valider                       │
│   • REPLAN  → Nouvelles instructions, re-générer                    │
│                                                                      │
└─────────────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────────────┐
│                        NIVEAU 3                                      │
│                   Confirmation Draft                                │
│                       (Phase 8.1)                                   │
├─────────────────────────────────────────────────────────────────────┤
│                                                                      │
│   Trigger: tool.requires_confirmation = True                         │
│   Node: hitl_dispatch_node → DRAFT_CRITIQUE interaction             │
│   Interaction: DraftCritiqueInteraction                             │
│                                                                      │
│   Flux:                                                             │
│   task_orchestrator → hitl_dispatch_node → initiative → response    │
│   (self-loop tant qu'un draft est pendant — ADR-092)                │
│                           ↑                                         │
│                      interrupt()                                    │
│                      User: CONFIRM/EDIT/CANCEL                      │
│                                                                      │
│   Types de drafts:                                                  │
│   • Email a envoyer                                                 │
│   • Evenement a creer                                               │
│   • Contact a ajouter                                               │
│                                                                      │
│   EDIT flow (v1.11.4):                                              │
│   DraftModificationService + recipient override post-processing     │
│   (extracts emails from instructions when LLM ignores changes)      │
│                                                                      │
└─────────────────────────────────────────────────────────────────────┘
```

### Pattern interrupt()

```python
# Dans un node HITL:
async def node_function(state: MessagesState) -> dict:
    # Preparer payload
    payload = {
        "action_requests": [{
            "type": "clarification",  # ou "draft_critique", "for_each_confirmation"
            "questions": [...],
            "metadata": {...}
        }]
    }

    # PAUSE: LangGraph sauvegarde checkpoint
    decision = interrupt(payload)

    # RESUME: Après Command(resume={...}) du frontend
    # decision contient la réponse user

    return {"state_key": decision["value"]}
```

---

## 7. Data Registry (Rendu Frontend)

**Fichiers**: `data_registry/models.py`, `data_registry/state.py`

### Structure

```
┌─────────────────────────────────────────────────────────────────────┐
│                         RegistryItem                                 │
├─────────────────────────────────────────────────────────────────────┤
│                                                                      │
│   {                                                                  │
│     "id": "contact_abc123",                                         │
│     "type": "CONTACT",           # CONTACT|EMAIL|EVENT|DRAFT|...    │
│     "payload": {                                                    │
│       "resourceName": "people/c123",                                │
│       "names": [{"displayName": "Jean Dupont"}],                    │
│       "emailAddresses": [{"value": "jean@example.com"}],            │
│       ...                                                           │
│     },                                                              │
│     "meta": {                                                       │
│       "source": "google_contacts",                                  │
│       "domain": "contacts",                                         │
│       "timestamp": "2025-11-27T10:30:00Z",                          │
│       "ttl": 300,                                                   │
│       "from_cache": true,                                           │
│       "cached_at": "2025-11-27T10:25:00Z"                           │
│     }                                                               │
│   }                                                                  │
│                                                                      │
└─────────────────────────────────────────────────────────────────────┘
```

### Flux Données (INTELLIA v10)

```
┌─────────────────────────────────────────────────────────────────────┐
│                                                                      │
│   Tool Execution                                                     │
│        │                                                            │
│        ▼                                                            │
│   ToolOutput.registry_items: [RegistryItem, ...]                    │
│        │                                                            │
│        ▼                                                            │
│   parallel_executor accumule                                        │
│        │                                                            │
│        ▼                                                            │
│   ParallelExecutionResult.registry: {id → RegistryItem}             │
│        │                                                            │
│        ▼                                                            │
│   state.registry (merge_registry reducer)                           │
│        │                                                            │
│        ├────────────────────────┬───────────────────────┐           │
│        │                        │                       │           │
│        ▼                        ▼                       ▼           │
│   SSE: registry_update     response_node           Frontend        │
│   (AVANT réponse LLM)      (INTELLIA v10)         pré-render       │
│        │                        │                  composants       │
│        │                        │                                   │
│        │                        ▼                                   │
│        │            _format_registry_mode_results()                 │
│        │                        │                                   │
│        │                        ▼                                   │
│        │            JSON blocks pour LLM                            │
│        │                        │                                   │
│        │                        ▼                                   │
│        │            LLM formate via few-shots                       │
│        │                        │                                   │
│        ▼                        ▼                                   │
│   Frontend affiche         Réponse Markdown                         │
│   composants riches        conversationnelle                        │
│                                                                      │
└─────────────────────────────────────────────────────────────────────┘
```

---

## 8. Streaming SSE

**Fichier**: `services/streaming/service.py`

### Types d'Événements

| Event Type | Source | Contenu |
|-----------|--------|---------|
| `token` | response_node | Token LLM pour streaming |
| `router_decision` | router_node | Décision routing + confidence |
| `execution_step` | graph transitions | Entrée/sortie node |
| `registry_update` | tools | Data Registry items |
| `hitl_interrupt_metadata` | HITL nodes | Payload interrupt |
| `content_replacement` | response_node | Contenu post-traité (rare) |
| `error` | Any node | Message exception |
| `done` | Graph completion | Chunk final |

### Flux Streaming

```
┌─────────────────────────────────────────────────────────────────────┐
│                                                                      │
│   OrchestrationService.async_stream()                               │
│        │                                                            │
│        ▼                                                            │
│   graph.astream(input, config, stream_mode=["values", "messages", "updates"]) │
│        │                                                            │
│        ▼                                                            │
│   yield (mode, chunk) tuples                                        │
│        │                                                            │
│        ▼                                                            │
│   StreamingService._process_chunk()                                 │
│        │                                                            │
│        ├─── mode="messages" ───► Extraire tokens → SSE token        │
│        │                                                            │
│        ├─── mode="updates" ────► Extraire metadata:                 │
│        │                         • router_decision                  │
│        │                         • registry_update                  │
│        │                         • execution_step                   │
│        │                         • hitl_interrupt_metadata          │
│        │                                                            │
│        ▼                                                            │
│   yield ChatStreamChunk(type=..., content=...)                      │
│        │                                                            │
│        ▼                                                            │
│   Frontend SSE EventSource                                          │
│                                                                      │
└─────────────────────────────────────────────────────────────────────┘
```

### Progressive Execution Step Display (v1.16.2)

The graph uses `stream_mode=["values", "messages", "updates"]`:
- **"values"**: Full state snapshot after each node (including router decision extraction)
- **"messages"**: Token-by-token streaming from response node only
- **"updates"**: Node completion events `{node_name: state_delta}` — enables execution_step SSE emission for ALL nodes

The "updates" mode solved a fundamental visibility gap: pipeline nodes (planner, semantic_validator, approval_gate, task_orchestrator) don't update the `messages` state key, so "messages" mode never fires for them. With "updates", every node completion triggers an execution_step SSE event.

**Pipeline tool visibility**: When task_orchestrator completes, tool names are extracted from the ExecutionPlan (set by planner) and emitted as individual execution_step events.

**ReAct tool visibility**: When react_call_model produces an AIMessage with tool_calls, per-tool execution_step events are emitted using the catalogue's DisplayMetadata. Reasoning content is extracted and included as a `detail` field.

### Detached transport (ADR-117)

Optional [execution diagnostics](technical/DEBUG_PANEL_ARCHITECTURE.md) have a separate
visibility-owned SSE feed. Their producers observe actual updates through a lazy core
port and do not add diagnostic checkpoint fields, provider calls or end-of-stream waits.
Closing diagnostics never cancels the independently owned conversation execution.

With `BACKGROUND_RUNS_ENABLED=true`, the `ChatStreamChunk` flow above no longer terminates in the HTTP response generator: a detached producer consumes `stream_chat_response` and publishes each chunk to a per-run Redis Stream, and the SSE endpoint merely subscribes to that stream. Generation therefore survives client disconnects, reattaches live on return (full replay + live tail), and can be cancelled cross-worker. The chunk contract is unchanged — the broker envelope is transport-level only. See [ADR-117](architecture/ADR-117-Background-Chat-Runs.md) and [BACKGROUND_RUNS.md](technical/BACKGROUND_RUNS.md).

---

## 9. Configuration Clé

Le modèle d'un nœud n'est pas un réglage : chaque nœud lit son poste LLM (`LLM_DEFAULTS` + overrides, Settings > Administration > LLM Configuration).

### Router

| Setting | Default | Description |
|---------|---------|-------------|
| `router_confidence_high` | 0.85 | Seuil haute confiance |
| `router_confidence_medium` | 0.65 | Seuil moyenne confiance |
| `router_confidence_low` | 0.45 | Seuil basse confiance |
| `llm_cache_enabled` | True | Cache des réponses LLM (le pivot sémantique ; le routeur n'est pas mis en cache) |

### Planner

| Setting | Default | Description |
|---------|---------|-------------|
| `planner_max_retries` | 2 | Retries validation échec |
| `planner_max_replans` | 2 | Max itérations clarification |

### HITL

| Setting | Default | Description |
|---------|---------|-------------|
| `tool_approval_enabled` | True | Activer approval gate |
| `hitl_plan_approval_enabled` | True | Activer approbation plan |
| `semantic_validation_enabled` | True | Activer validation sémantique |

### Messages

| Setting | Default | Description |
|---------|---------|-------------|
| `max_tokens_history` | 100000 | Max tokens historique |
| `max_messages_history` | 50 | Max messages fallback |

---

## 10. Métriques Prometheus

### Nodes

```
agent_node_executions_total{node_name, status}
agent_node_duration_seconds{node_name}
langgraph_stage_duration_seconds{stage, execution_mode, turn_kind}
```

`agent_node_duration_seconds` times the node body (decorator) — now including
`router_v3`, `planner_v3` and the four `react_*` nodes (latency lot, 2026-07).
`langgraph_stage_duration_seconds` times each stage wall-clock between
consecutive LangGraph `updates` events (includes checkpoint writes), segmented
by `execution_mode` (pipeline/react) and `turn_kind`
(conversation/action/hitl_resume). Each turn also emits one
`graph_stage_durations` structured log line (Loki source when Prometheus
histograms are unavailable). See
`docs/superpowers/plans/2026-07-10-latency-optimization-plan.md`.

### Router

```
router_decisions_total{confidence_tier}
router_confidence_score
router_fallback_total
```

### Planner

```
planner_plans_created_total{execution_mode}
planner_errors_total{error_type}
planner_catalogue_size_tools{filtering_applied}
```

### HITL

```
hitl_plan_approval_requests{strategy}
hitl_plan_decisions{decision}
hitl_plan_approval_latency
semantic_validation_clarification_requests
```

### Streaming

```
sse_time_to_first_token_seconds
sse_tokens_generated_total
sse_streaming_duration_seconds
```

---

## 11. Tools & Agents

### 11.1 Architecture des Connecteurs (Dual-Mode)

**Fichier**: `tools/base.py`

L'architecture supporte **deux types de connecteurs** avec des patterns distincts:

```
┌─────────────────────────────────────────────────────────────────────┐
│                    ARCHITECTURE DES CONNECTEURS                      │
├─────────────────────────────────────────────────────────────────────┤
│                                                                      │
│   ┌───────────────────────────────────────────────────────────────┐ │
│   │                    ToolDependencies (DI)                       │ │
│   │                                                                │ │
│   │   • db_session: AsyncSession                                  │ │
│   │   • get_connector_service() → ConcurrencySafeConnectorService │ │
│   │   • get_or_create_client() → Cached client                    │ │
│   └───────────────────────────────────────────────────────────────┘ │
│                              │                                       │
│                              ▼                                       │
│   ┌───────────────────────────────────────────────────────────────┐ │
│   │              ConcurrencySafeConnectorService                   │ │
│   │                                                                │ │
│   │   Thread-safe wrapper avec asyncio.Lock pour:                 │ │
│   │                                                                │ │
│   │   ├── get_connector_credentials(user_id, type)                │ │
│   │   │   → OAuth tokens (Google)                                 │ │
│   │   │                                                           │ │
│   │   └── get_api_key_credentials(user_id, type)                  │ │
│   │       → API keys chiffrées (Weather, Perplexity)              │ │
│   └───────────────────────────────────────────────────────────────┘ │
│                              │                                       │
│              ┌───────────────┴───────────────┐                      │
│              │                               │                      │
│              ▼                               ▼                      │
│   ┌──────────────────┐            ┌──────────────────┐             │
│   │  ConnectorTool   │            │ APIKeyConnector  │             │
│   │     (OAuth)      │            │      Tool        │             │
│   ├──────────────────┤            ├──────────────────┤             │
│   │ • Google Contacts│            │ • OpenWeatherMap │             │
│   │ • Google Gmail   │            │ • Perplexity AI  │             │
│   │ • Google Calendar│            │ • (futurs...)    │             │
│   │ • Google Drive   │            └──────────────────┘             │
│   │ • Google Tasks   │                                              │
│   │ • Google Places  │                                              │
│   └──────────────────┘                                              │
│                                                                      │
└─────────────────────────────────────────────────────────────────────┘
```

### 11.2 ConnectorTool (OAuth)

**Classe abstraite pour les connecteurs OAuth** (Google, Microsoft, etc.)

```python
class ConnectorTool[ClientType](ABC):
    """Base class for OAuth-based connector tools."""

    # Subclasses must define:
    connector_type: ConnectorType       # e.g., GOOGLE_CONTACTS
    client_class: type[ClientType]      # e.g., GooglePeopleClient

    # Optional:
    registry_enabled: bool = False      # Enable Data Registry mode

    async def execute(self, runtime: ToolRuntime, **kwargs) -> str:
        # 1. Validate runtime, extract user_id
        # 2. Get dependencies (DI)
        # 3. Get OAuth credentials from DB
        # 4. Get or create cached client
        # 5. Execute API call (subclass)
        # 6. Format response

    @abstractmethod
    async def execute_api_call(self, client, user_id, **kwargs) -> dict:
        """Subclass implements business logic only."""
        pass
```

**Flux OAuth:**
```
User Request → ConnectorTool.execute()
                    │
                    ▼
    get_connector_credentials(user_id, GOOGLE_*)
                    │
                    ▼
    DB: connectors table (encrypted tokens)
                    │
                    ▼
    ConnectorCredentials {
        access_token: str
        refresh_token: str
        expires_at: datetime
    }
                    │
                    ▼
    Create/Cache API Client → Execute API Call
```

### 11.3 APIKeyConnectorTool (API Keys)

**Classe abstraite pour les connecteurs à clé API** (Weather, Perplexity, etc.)

```python
class APIKeyConnectorTool[ClientType](ABC):
    """Base class for API key-based connector tools."""

    # Subclasses must define:
    connector_type: ConnectorType       # e.g., OPENWEATHERMAP
    client_class: type[ClientType]      # e.g., OpenWeatherMapClient

    # Optional:
    registry_enabled: bool = False      # Enable Data Registry mode

    async def execute(self, runtime: ToolRuntime, **kwargs) -> str:
        # 1. Validate runtime, extract user_id
        # 2. Get dependencies (DI)
        # 3. Get API key credentials from DB
        # 4. Create client with user's key
        # 5. Execute API call (subclass)
        # 6. Format response

    @abstractmethod
    def create_client(self, credentials: APIKeyCredentials, user_id: UUID) -> ClientType:
        """Create client instance from API key."""
        pass

    @abstractmethod
    async def execute_api_call(self, client, user_id, **kwargs) -> dict:
        """Subclass implements business logic only."""
        pass
```

**Flux API Key:**
```
User Request → APIKeyConnectorTool.execute()
                    │
                    ▼
    get_api_key_credentials(user_id, OPENWEATHERMAP)
                    │
                    ▼
    DB: connectors table (Fernet encrypted)
                    │
                    ▼
    APIKeyCredentials {
        api_key: str          # Clé déchiffrée
        key_name: str | None  # Nom optionnel
    }
                    │
                    ▼
    create_client(credentials, user_id) → Execute API Call
```

### 11.4 Différences Clés OAuth vs API Key

| Aspect | ConnectorTool (OAuth) | APIKeyConnectorTool (API Key) |
|--------|----------------------|------------------------------|
| **Auth Type** | OAuth 2.0 tokens | API Key simple |
| **DB Storage** | access_token, refresh_token, expires_at | api_key (Fernet encrypted) |
| **Token Refresh** | Automatique via ConnectorService | N/A |
| **Client Caching** | Via `get_or_create_client()` | Non (création à chaque appel) |
| **Exemples** | Google Contacts, Gmail, Calendar, Drive, Tasks, Places | OpenWeatherMap, Perplexity |
| **User Setup** | OAuth flow (redirect) | Saisie clé API dans settings |

### 11.5 Tool Registry Architecture

**Fichier**: `orchestration/parallel_executor.py` (ToolRegistry)

```
┌─────────────────────────────────────────────────────────────────────┐
│                         ToolRegistry                                  │
├─────────────────────────────────────────────────────────────────────┤
│                                                                      │
│   Initialisation au démarrage de parallel_executor:                  │
│                                                                      │
│   _tools = {                                                         │
│     # Contacts (OAuth)                                               │
│     "search_contacts_tool", "list_contacts_tool",                    │
│     "get_contact_details_tool",                                      │
│     # Emails (OAuth)                                                 │
│     "get_emails_tool", "send_email_tool", "reply_email_tool"         │
│     # Calendar (OAuth)                                               │
│     "search_events_tool", "get_event_details_tool",                  │
│     "create_event_tool", "update_event_tool", "delete_event_tool",   │
│     # Drive (OAuth)                                                  │
│     "search_files_tool", "list_files_tool", "get_file_content_tool", │
│     # Tasks (OAuth)                                                  │
│     "list_tasks_tool", "create_task_tool", "complete_task_tool",     │
│     "list_task_lists_tool",                                          │
│     # Weather (API Key)                                              │
│     "get_current_weather_tool", "get_weather_forecast_tool",         │
│     "get_hourly_forecast_tool",                                      │
│     # Wikipedia (Public API - no auth)                               │
│     "search_wikipedia_tool", "get_wikipedia_summary_tool",           │
│     "get_wikipedia_article_tool", "get_wikipedia_related_tool",      │
│     # Perplexity (API Key)                                           │
│     "perplexity_search_tool", "perplexity_ask_tool",                 │
│     # Places (OAuth)                                                 │
│     "search_places_tool", "get_place_details_tool",                  │
│     # Context & Query                                                │
│     "resolve_reference", "get_context_list", "set_current_item",     │
│     "get_context_state", "list_active_domains",                      │
│     "local_query_engine_tool",                                       │
│   }                                                                  │
│                                                                      │
│   Lookup: registry.get_tool(step.tool_name) → Tool instance          │
│   Invocation: tool.ainvoke({params}, config)                         │
│                                                                      │
└─────────────────────────────────────────────────────────────────────┘
```

### 11.6 Domain Tools (par type de connecteur)

#### OAuth Connectors (Google)

##### Contacts Agent
**Fichier**: `tools/google_contacts_tools.py`

| Tool | Description | Catégorie |
|------|-------------|-----------|
| `search_contacts_tool` | Recherche contacts (query fuzzy) | READ |
| `list_contacts_tool` | Liste paginée (pageSize, pageToken) | READ |
| `get_contact_details_tool` | Détails complet d'un contact | READ |

##### Emails Agent
**Fichier**: `tools/emails_tools.py`

| Tool | Description | Catégorie |
|------|-------------|-----------|
| `get_emails_tool` | Recherche (query syntax) ou lecture par id ; `detail=metadata\|summary\|full` (ADR-287) | READ |
| `send_email_tool` | Envoi email (→ Draft HITL) | WRITE |

##### Calendar Agent
**Fichier**: `tools/calendar_tools.py`

| Tool | Description | Catégorie | HITL |
|------|-------------|-----------|------|
| `search_events_tool` | Recherche events (query, time_range) | READ | — |
| `get_event_details_tool` | Détails event complet | READ | — |
| `create_event_tool` | Création event | WRITE | Draft |
| `update_event_tool` | Modification event | WRITE | Draft |
| `delete_event_tool` | Suppression event | WRITE | Draft |

##### File Agent (Google Drive ou OneDrive)
**Fichiers**: `tools/drive_tools.py`, `tools/file_organize_tools.py`, `tools/file_share_tools.py`

| Tool | Description | Catégorie |
|------|-------------|-----------|
| `get_files_tool` | Recherche, liste et détail des fichiers | READ |
| `read_spreadsheet_tool`, `read_document_tool` | Contenu d'un tableur ou d'un document | READ |
| `manage_files_tool` | Dossiers, renommer, déplacer, copier, restaurer | WRITE |
| `share_file_tool` | Partage d'un fichier | WRITE | Draft |
| `write_spreadsheet_tool`, `append_document_text_tool`, `replace_document_text_tool` | Écriture dans un tableur ou un document | WRITE | Draft |

##### Tasks Agent
**Fichier**: `tools/tasks_tools.py`

| Tool | Description | Catégorie | HITL |
|------|-------------|-----------|------|
| `list_tasks_tool` | Liste tâches d'une liste | READ | — |
| `list_task_lists_tool` | Liste des listes de tâches | READ | — |
| `create_task_tool` | Création tâche | WRITE | Draft |
| `complete_task_tool` | Marquer tâche complète | WRITE | — |

##### Places Agent
**Fichier**: `tools/places_tools.py`

| Tool | Description | Catégorie |
|------|-------------|-----------|
| `search_places_tool` | Recherche lieux (query texte ou proximité) | READ |
| `get_place_details_tool` | Détails d'un lieu | READ |

#### API Key Connectors

##### Weather Agent
**Fichier**: `tools/weather_tools.py`
**Connecteur**: OpenWeatherMap (API Key)

| Tool | Description | Catégorie |
|------|-------------|-----------|
| `get_current_weather_tool` | Météo actuelle (ville/coords) | READ |
| `get_weather_forecast_tool` | Prévisions 5 jours | READ |
| `get_hourly_forecast_tool` | Prévisions horaires | READ |

**Architecture**:
```python
class GetCurrentWeatherTool(APIKeyConnectorTool[OpenWeatherMapClient]):
    connector_type = ConnectorType.OPENWEATHERMAP
    client_class = OpenWeatherMapClient

    def create_client(self, credentials: APIKeyCredentials, user_id: UUID):
        return OpenWeatherMapClient(
            api_key=credentials.api_key,
            user_id=user_id
        )

    async def execute_api_call(self, client, user_id, **kwargs):
        return await client.get_current_weather(
            location=kwargs["location"],
            units=kwargs.get("units", "metric")
        )
```

##### Perplexity Agent
**Fichier**: `tools/perplexity_tools.py`
**Connecteur**: Perplexity AI (API Key)

| Tool | Description | Catégorie |
|------|-------------|-----------|
| `perplexity_search_tool` | Recherche web via Perplexity | READ |
| `perplexity_ask_tool` | Question/réponse via Perplexity | READ |

**Architecture**:
```python
class PerplexitySearchTool(APIKeyConnectorTool[PerplexityClient]):
    connector_type = ConnectorType.PERPLEXITY
    client_class = PerplexityClient

    def create_client(self, credentials: APIKeyCredentials, user_id: UUID):
        return PerplexityClient(
            api_key=credentials.api_key,
            user_id=user_id
        )

    async def execute_api_call(self, client, user_id, **kwargs):
        return await client.search(
            query=kwargs["query"],
            search_recency_filter=kwargs.get("recency")
        )
```

#### Public API (No Auth)

##### Wikipedia Agent
**Fichier**: `tools/wikipedia_tools.py`
**Connecteur**: Wikipedia (API publique)

| Tool | Description | Catégorie |
|------|-------------|-----------|
| `search_wikipedia_tool` | Recherche articles Wikipedia | READ |
| `get_wikipedia_summary_tool` | Résumé d'un article | READ |
| `get_wikipedia_article_tool` | Article complet | READ |
| `get_wikipedia_related_tool` | Articles connexes | READ |

### 11.7 Tool Output Standards

Tous les tools retournent `StandardToolOutput` (défini dans `tools/output.py`):

```python
class StandardToolOutput(BaseModel):
    summary_for_llm: str          # Résumé textuel pour LLM (compact)
    registry_updates: dict[str, RegistryItem]  # Items pour frontend + INTELLIA v10
    tool_metadata: dict[str, Any] # Stats, pagination, etc.
    requires_confirmation: bool = False  # Trigger draft HITL
```

### 11.8 Ajouter un Nouveau Connecteur

#### Pour un connecteur OAuth (ex: Microsoft)

```python
# 1. Ajouter le type dans ConnectorType (models.py)
class ConnectorType(str, Enum):
    MICROSOFT_OUTLOOK = "microsoft_outlook"

# 2. Créer le client (connectors/clients/microsoft_outlook_client.py)
class MicrosoftOutlookClient:
    def __init__(self, user_id: UUID, credentials: ConnectorCredentials, connector_service):
        self.credentials = credentials
        # ...

# 3. Créer les tools (tools/microsoft_outlook_tools.py)
class SearchOutlookTool(ConnectorTool[MicrosoftOutlookClient]):
    connector_type = ConnectorType.MICROSOFT_OUTLOOK
    client_class = MicrosoftOutlookClient

    async def execute_api_call(self, client, user_id, **kwargs):
        return await client.search_emails(kwargs["query"])
```

#### Pour un connecteur API Key (ex: OpenAI)

```python
# 1. Ajouter le type dans ConnectorType (models.py)
class ConnectorType(str, Enum):
    OPENAI = "openai"

# 2. Créer le client (connectors/clients/openai_client.py)
class OpenAIClient:
    def __init__(self, api_key: str, user_id: UUID):
        self.api_key = api_key
        self.user_id = user_id

# 3. Créer les tools (tools/openai_tools.py)
class OpenAICompletionTool(APIKeyConnectorTool[OpenAIClient]):
    connector_type = ConnectorType.OPENAI
    client_class = OpenAIClient

    def create_client(self, credentials: APIKeyCredentials, user_id: UUID):
        return OpenAIClient(api_key=credentials.api_key, user_id=user_id)

    async def execute_api_call(self, client, user_id, **kwargs):
        return await client.complete(kwargs["prompt"])
```

---

## 12. Fichiers Clés

| Catégorie | Fichier | Description |
|-----------|---------|-------------|
| **Graph** | `graph.py` | Définition principale graph |
| **State** | `models.py` | MessagesState schema |
| **Nodes** | `nodes/router_node_v3.py` | Classification intent (Architecture v3) |
| | `nodes/planner_node_v3.py` | Génération plan LLM (SmartPlannerService) |
| | `nodes/semantic_validator_node.py` | Validation sémantique |
| | `nodes/clarification_node.py` | HITL clarification |
| | `nodes/approval_gate_node.py` | HITL approbation |
| | `nodes/task_orchestrator_node.py` | Dispatch parallèle |
| | `nodes/hitl_dispatch_node.py` | HITL interactions (Phase 8.1) |
| | `nodes/response_node.py` | Synthèse réponse (INTELLIA v10) |
| | `nodes/routing.py` | Fonctions routing |
| **Orchestration** | `orchestration/parallel_executor.py` | Exécution asyncio + ToolRegistry |
| | `orchestration/plan_schemas.py` | DSL ExecutionPlan |
| | `orchestration/dependency_graph.py` | Calcul waves |
| | `orchestration/condition_evaluator.py` | Résolution refs |
| **Tools Base** | `tools/base.py` | **ConnectorTool + APIKeyConnectorTool** |
| | `tools/output.py` | StandardToolOutput |
| | `tools/mixins.py` | ToolOutputMixin |
| | `tools/decorators.py` | @connector_tool |
| **Tools OAuth** | `tools/google_contacts_tools.py` | Contacts tools |
| | `tools/emails_tools.py` | Gmail tools |
| | `tools/calendar_tools.py` | Calendar tools |
| | `tools/drive_tools.py` | Drive tools |
| | `tools/tasks_tools.py` | Tasks tools |
| | `tools/places_tools.py` | Places tools |
| **Tools API Key** | `tools/weather_tools.py` | Weather tools (OpenWeatherMap) |
| | `tools/perplexity_tools.py` | Perplexity tools |
| **Tools Public** | `tools/wikipedia_tools.py` | Wikipedia tools |
| **Dependencies** | `dependencies.py` | ToolDependencies + get_dependencies() |
| **Data Registry** | `data_registry/models.py` | RegistryItem, RegistryItemType |
| | `data_registry/state.py` | merge_registry reducer |
| **Prompts** | `prompts/v1/response_system_prompt_base.txt` | Base du prompt response LLM (assemblé par `get_response_prompt`) |
| | *(pas de `prompts/v1/fewshot/*.txt`)* | Few-shot intégrés au formatage — voir note §3.3 |
| | `prompts/prompt_loader.py` | Chargement dynamique prompts (dans `prompts/`, pas `prompts/v1/`) |
| **Drafts** | `drafts/models.py` | Draft types & lifecycle |
| | `drafts/preview_renderer.py` | Detailed-preview dispatch table (ADR-125) |
| | `drafts/service.py` | create_*_draft functions |
| **Streaming** | `services/streaming/service.py` | SSE formatting |
| **HITL** | `services/hitl/registry.py` | Types interactions |
| **Connectors** | `connectors/service.py` | ConnectorService |
| | `connectors/schemas.py` | ConnectorCredentials, APIKeyCredentials |

---

## 13. INTELLIPLANNER - Orchestration Avancée

**Version**: 1.2 (2026-10-14)
**Status**: Phase B+ ✅ Production Ready | Phase E retirée ([ADR-346](architecture/ADR-346-Advisory-Replanner-Retired-A-Pipeline-Failure-Is-Said-Never-Replayed.md))

INTELLIPLANNER est un ensemble d'améliorations architecturales pour le système d'orchestration multi-agents : les étapes d'un plan se transmettent des données structurées (Phase B+).

> **Note** : la Phase E, un analyseur consultatif des échecs d'exécution (`AdaptiveRePlanner`), n'existe plus ([ADR-346](architecture/ADR-346-Advisory-Replanner-Retired-A-Pipeline-Failure-Is-Said-Never-Replayed.md)). Ce que devient une étape en échec est décrit en 13.2.

### 13.1 Phase B+: Flux de Données Structurées

#### Problème Résolu

Les templates Jinja2 comme `{{ steps.list_all_calendars.calendars }}` échouaient car seul `summary_for_llm` (texte) était stocké dans `completed_steps`, pas les données structurées provenant de `registry_updates`.

#### Architecture du Flux

```
StandardToolOutput (tool)
    ↓ get_step_output()
ToolExecutionResult.structured_data
    ↓ _build_step_result()
StepResult.structured_data
    ↓ _merge_single_step_result()
completed_steps[step_id]
    ↓ Jinja2 context
{{ steps.step_id.field }}
```

#### Composants Modifiés

| Fichier | Modification |
|---------|--------------|
| `tools/output.py` | Ajout `structured_data`, `get_step_output()`, `REGISTRY_TYPE_TO_KEY` |
| `orchestration/parallel_executor.py` | `StepResult.structured_data` + `_merge_single_step_result()` |
| `orchestration/schemas.py` | `StepResult` export pour orchestration |
| `orchestration/jinja_evaluator.py` | `JinjaEvaluator` pour évaluation templates sécurisée |
| `query_engine/models.py` | Source "steps" acceptée dans `validate_source()` |

#### API: StandardToolOutput

```python
from src.domains.agents.data_registry.card_keys import REGISTRY_TYPE_TO_KEY
from src.domains.agents.tools.output import StandardToolOutput

output = StandardToolOutput(
    summary_for_llm="Found 3 calendars",
    registry_updates={...},  # RegistryItems pour SSE
    structured_data={        # NOUVEAU - Pour Jinja2
        "calendars": [{"id": "cal1"}, {"id": "cal2"}],
        "count": 2,
        "primary_id": "cal1",
    },
)

# Accès aux données pour Jinja2
step_output = output.get_step_output()
# → {"calendars": [...], "count": 2, "primary_id": "cal1"}
```

#### Fallback Automatique

Si `structured_data` n'est pas peuplé, `get_step_output()` extrait automatiquement les payloads depuis `registry_updates` groupés par type:

```python
output = StandardToolOutput(
    summary_for_llm="Found 2 contacts",
    registry_updates={
        "contact_abc": RegistryItem(type=CONTACT, payload={"name": "John"}),
        "contact_def": RegistryItem(type=CONTACT, payload={"name": "Jane"}),
    },
)

output.get_step_output()
# → {"contacts": [{"name": "John"}, {"name": "Jane"}], "count": 2}
```

#### Mapping Type → Clé

```python
# data_registry/card_keys.py (depuis le 2026-12-06)
REGISTRY_TYPE_TO_KEY = {
    CONTACT: "contacts",
    EMAIL: "emails",
    EVENT: "events",
    TASK: "tasks",
    FILE: "files",
    CALENDAR: "calendars",
    PLACE: "places",
    WEATHER: "weather",      # Singulier pour météo
    WIKIPEDIA_ARTICLE: "articles",
    SEARCH_RESULT: "results",
    DRAFT: "drafts",
    CHART: "charts",
    NOTE: "notes",
    CALENDAR_SLOT: "slots",
}
```

### 13.2 Ce que devient une étape en échec

L'orchestrateur ne rejoue jamais une étape en échec ([ADR-346](architecture/ADR-346-Advisory-Replanner-Retired-A-Pipeline-Failure-Is-Said-Never-Replayed.md)) : il la transmet à la réponse, qui la dit.

```
parallel_executor
    ↓ completed_steps[step_id] = {success: false, error, error_code}
record_pipeline_step_failures()      # pipeline_step_failures_total{error_code}
    ↓
response_node
    ↓ directive des échecs (ADR-303) : l'outil, la cause, le total exact
Réponse
```

| Échec | Où il est traité |
|-------|------------------|
| Passager (`TIMEOUT`, `EXTERNAL_API_ERROR`, `RATE_LIMIT_EXCEEDED`) | Retenté dans le client qui a appelé le fournisseur (backoff, disjoncteur), dans la limite de temps de l'étape, puis dit comme l'échec du fournisseur |
| Refus d'un compte ou d'un site (`CONNECTOR_NOT_ACTIVATED`, `UNAUTHORIZED`, `FORBIDDEN`) | Dit, avec ce qui le corrige quand la directive le sait |
| Causé par le plan | Rattrapé avant l'exécution quand c'est possible : le validateur sémantique renvoie le plan au planificateur, dans la limite de `PLANNER_MAX_REPLANS` ; le mode ReAct, au choix de la personne, reste celui qui se corrige lui-même ([ADR-310](architecture/ADR-310-ReAct-Turn-Judged-On-Its-Result.md)) |
| Résultat vide | Une réponse |

Deux règles tiennent ce compte exact :

- **Un seul prédicat d'échec** : `failed_step_codes` (`diagnostics/failure_context.py`) est lu par la directive et par le compteur, qui comptent donc la même chose.
- **Un agrégat FOR_EACH n'est pas un échec de plus** : `_aggregate_for_each_results` le marque `FIELD_FOR_EACH_AGGREGATE`, et l'échec d'un élément est compté une fois, sur l'élément. Sans cette marque, l'agrégat hériterait du `success: false` de l'élément et la directive annoncerait un échec de trop.

Un acte en échec n'est pas rejoué sous sa clé non plus : le registre des effets sert sa revendication, « non relancé automatiquement » ([ADR-263](architecture/ADR-263-Execution-Authority-Chain-And-Effect-Register.md)).

### 13.3 Configuration

Dans `.env` ou `core/config/advanced.py` (la borne de re-planification avant exécution, `PLANNER_MAX_REPLANS`, est dans `core/config/agents.py`) :

```env
# INTELLIPLANNER Phase B+ Configuration (advanced.py)
JINJA_MAX_RECURSION_DEPTH=10              # Profondeur max évaluation Jinja2 (5-50)
```

### 13.4 Métriques Prometheus

```prometheus
# Étapes en échec des plans exécutés, par code typé
# Labels: un membre de ToolErrorCode (CONNECTOR_NOT_ACTIVATED, INVALID_INPUT, TIMEOUT…), sinon unclassified
# Usage: la seule vue Prometheus d'un échec survenu AVANT l'appel d'un outil
#        (une référence $steps non résolue) — aucune métrique d'outil ni aucun registre ne le voit
pipeline_step_failures_total{error_code="CONNECTOR_NOT_ACTIVATED|INVALID_INPUT|...|unclassified"}
```

Tableau de bord 07, rangée « Pipeline Step Failures ».

### 13.5 Fichiers Clés

| Catégorie | Fichier | Description |
|-----------|---------|-------------|
| **Phase B+** | `tools/output.py` | `StandardToolOutput.structured_data` + `get_step_output()` + `REGISTRY_TYPE_TO_KEY` |
| | `orchestration/parallel_executor.py` | `StepResult.structured_data` + `_merge_single_step_result()` |
| | `orchestration/schemas.py` | `StepResult` export pour orchestration |
| | `orchestration/jinja_evaluator.py` | `JinjaEvaluator` pour évaluation templates sécurisée |
| | `orchestration/query_engine/models.py` | Source "steps" dans `validate_source()` |
| | `core/config/advanced.py` | `jinja_max_recursion_depth` setting |
| **Étapes en échec** | `nodes/task_orchestrator_node.py` | Transmet les étapes en échec à la réponse, sans les rejouer |
| | `orchestration/step_failure_metrics.py` | `record_pipeline_step_failures()` |
| | `diagnostics/failure_context.py` | `failed_step_codes()`, le prédicat partagé avec la directive des échecs |
| | `core/config/agents.py` | `planner_max_replans` setting |
| **Tests** | `tests/unit/domains/agents/nodes/test_task_orchestrator_failure_restitution.py` | Les formes d'échec mesurées en production, transmises entières et comptées |
| | `tests/unit/.../test_standard_tool_output_structured_data.py` | Tests structured_data |

### 13.6 Backward Compatibility

- Tools existants sans `structured_data` → fallback automatique via `registry_updates`
- Tools legacy retournant `str` ou `dict` → comportement inchangé
- Aucun breaking change pour les API existantes
- `get_step_output()` gère gracieusement les cas edge (empty, None, etc.)

### 13.7 Exemples d'Accès Templates Jinja2

Une fois les tools exécutés, les données sont accessibles via `{{ steps.step_id.field }}`:

```jinja2
{# Accès au premier calendrier #}
{{ steps.list_calendars.calendars[0].id }}

{# Condition sur le nombre de résultats #}
{% if steps.search_contacts.contacts | length >= 2 %}
    Plusieurs contacts trouvés
{% endif %}

{# Itération sur les emails #}
{% for email in steps.search_emails.emails %}
    - {{ email.subject }}
{% endfor %}

{# Accès conditionnel avec fallback #}
{{ steps.get_details.contact.name | default("Inconnu") }}
```

**Note**: Le `JinjaEvaluator` utilise `SandboxedEnvironment` pour la sécurité et supporte la conversion automatique `.length` → `| length` pour compatibilité JavaScript.

---

## 14. Évolution Versions

| Phase | Feature | Status |
|-------|---------|--------|
| Core | Routing & Response basiques | ✓ |
| Phase 5 | Génération plan LLM | ✓ |
| Phase 5.2B-asyncio | Exécution parallèle asyncio | ✓ |
| Phase 2 OPTIMPLAN | Validation sémantique | ✓ |
| Phase 3 | Filtrage domaines | ✓ |
| Phase 8 | Approbation plan HITL | ✓ |
| LOT 6 | Draft critique HITL | ✓ |
| Data Registry | Rendu frontend riche | ✓ |
| LOT 5.4 | Calendar tools | ✓ |
| LOT 9 | Drive tools + Tasks tools | ✓ |
| LOT 10 | Weather tools + Wikipedia tools | ✓ |
| LOT 11 | Perplexity tools + Places tools | ✓ |
| **INTELLIA v10** | **JSON + Few-Shot Architecture** | ✓ |
| **INTELLIA v10.1** | **Détection dynamique search/details** | ✓ |
| **v4.2** | **APIKeyConnectorTool (Weather, Perplexity)** | ✓ |
| **INTELLIPLANNER B+** | **Flux données structurées (Jinja2 templates)** | ✓ |
| **INTELLIPLANNER E** | **Analyseur consultatif des échecs** | Retiré (ADR-346) |

---

## 15. Migration Notes

### v4.2 - APIKeyConnectorTool

**Nouveaux fichiers/classes**:
- `tools/base.py`: Ajout de `APIKeyConnectorTool[ClientType]`
- `dependencies.py`: Ajout de `get_api_key_credentials()` dans `ConcurrencySafeConnectorService`

**Outils migrés**:
- `weather_tools.py`: Utilise maintenant `APIKeyConnectorTool` au lieu d'un singleton global
- `perplexity_tools.py`: Idem

**Avantages**:
- **Clés per-user**: Chaque utilisateur utilise sa propre clé API (pas de clé partagée)
- **Sécurité**: Clés stockées chiffrées en DB (Fernet)
- **Maintenabilité**: Architecture générique pour futurs connecteurs API Key

**Breaking changes**: Aucun pour les utilisateurs finaux. Les tests doivent utiliser le pattern:
```python
with patch("src.domains.agents.tools.base.get_dependencies", return_value=mock_deps):
    result = await tool.execute(runtime, **kwargs)
```

### INTELLIA v10/v10.1

**Code supprimé**:
- `data_registry/formatters.py` - FormatterRegistry et BaseRegistryFormatter
- `data_registry/formatters_impl.py` - Toutes les implémentations de formatters

**Fonctions supprimées de response_node.py**:
- `_is_contacts_result_data()` - Détection par structure
- `_is_emails_result_data()` - Détection par structure
- `_format_unknown_type()` - Formatage Markdown fallback
- `_format_non_domain_results()` - Remplacé par `_format_status_messages()`
- `_detect_result_domains()` - Remplacé par `_detect_result_domains_from_registry()`

**Nouveau flux**:
1. Les données passent par le Data Registry (inchangé)
2. `_format_registry_mode_results()` génère des blocs JSON
3. `load_fewshot_examples()` charge les exemples pertinents
4. Le LLM formate les données en Markdown conversationnel

**Avantages**:
- **Formatage contextuel**: Le LLM adapte le format à la conversation
- **Maintenance simplifiée**: Un seul point de formatage (few-shots)
- **Extensibilité**: Ajouter un domaine = ajouter un fichier few-shot
- **Cohérence**: Tous les domaines utilisent le même pattern

**Nouveautés v10.1**:
- `_detect_action_from_items()` - Détection automatique search vs details
- Fichiers few-shot `*_details.txt` pour contacts, emails, calendar, tasks, places
- `_detect_domain_operations()` retourne maintenant des tuples `(domain, action)` dynamiques

### INTELLIPLANNER v1.0

**Phase B+ - Flux de Données Structurées**:

**Nouvelles API**:
```python
# tools/output.py
StandardToolOutput.structured_data  # Dict pour Jinja2
StandardToolOutput.get_step_output()  # Récupère données structurées
REGISTRY_TYPE_TO_KEY  # Mapping type → clé plurielle

# step_executor_node.py & parallel_executor.py
StepResult.structured_data  # Propagation données structurées
ToolExecutionResult.structured_data  # Résultat intermédiaire
```

**Comportement modifié**:
- `completed_steps[step_id]` contient maintenant `structured_data` (dict) au lieu de `summary_for_llm` (str)
- Templates Jinja2 `{{ steps.X.field }}` fonctionnent avec les données complètes

**Backward Compatibility**:
- Tools sans `structured_data` → fallback automatique depuis `registry_updates`
- Tools legacy retournant `str` → comportement inchangé

**Phase E - AdaptiveRePlanner**: retirée le 2026-10-14 par [ADR-346](architecture/ADR-346-Advisory-Replanner-Retired-A-Pipeline-Failure-Is-Said-Never-Replayed.md) — le module, ses deux dernières métriques (l'audit F017 avait déjà retiré les deux autres, [ADR-128](architecture/ADR-128-Adaptive-Replanner-Advisory-Only.md)) et ses deux réglages `ADAPTIVE_REPLANNING_*` ont été supprimés. Ce que devient une étape en échec : section 13.2.
