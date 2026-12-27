# Human-in-the-Loop (HITL) - Architecture Phase 8

> Système d'approbation plan-level avant exécution avec génération de questions LLM multilingues
>
> Version: 8.7 (July 2026 - One-click interactive layer over the resume contract: structured `hitl_decision` (classifier bypassed), `GET /agents/hitl/pending` rehydration, execution trace, actionable connector notices — ADR-132/133/134)
> Date: 2026-07-19

## 📋 Table des Matières

- [Vue d'Ensemble](#-vue-densemble)
- [Architecture 6 Couches](#-architecture-6-couches)
- [Schemas & Structures](#-schemas--structures)
- [Nouveaux Composants Phase 8.1](#-nouveaux-composants-phase-81)
  - [Unified Schemas (schemas.py)](#unified-schemas-schemaspy)
  - [Scope Detector (scope_detector.py)](#scope-detector-scope_detectorpy)
  - [Destructive Confirm (destructive_confirm.py)](#destructive-confirm-destructive_confirmpy)
  - [FOR_EACH Confirmation (for_each_confirmation.py)](#for_each-confirmation-for_each_confirmationpy)
- [Question Generation](#-question-generation)
- [Approval Strategies (removed)](#-approval-strategies-removed-in-v12116)
- [Approval Gate Node](#-approval-gate-node)
- [HITL Orchestrator (removed)](#-hitl-orchestrator-removed-in-v12116)
- [Configuration & Storage](#-configuration--storage)
- [Métriques](#-métriques)
- [Migration Phase 7 → Phase 8](#-migration-phase-7--phase-8)

---

## 🎯 Vue d'Ensemble

Le système HITL (Human-in-the-Loop) de LIA permet d'**interrompre l'exécution pour demander l'approbation utilisateur** avant d'effectuer des actions à risque.

### Contrat HITL unifié (ADR-106)

Toute interruption HITL suit **un seul contrat** : un `action_requests` **typé**
(`draft_critique`, `tool_confirmation`, `for_each_confirmation`,
`entity_disambiguation`, `plan_approval`, `clarification`) → rendu par son
interaction (couche streaming) → résumé par sa branche dans
`OrchestrationService._parse_approval_decision`. **Le pipeline et ReAct partagent
ce contrat** — ReAct n'a plus de dialecte propre (l'ancien interrupt
`react_tool_approval`, sans `action_requests`, était non rendu → hang silencieux).

Deux mécanismes de déclenchement, complémentaires :

| Mécanisme | Déclencheur | Portée |
|-----------|-------------|--------|
| **Output-driven** (post-exécution) | le tool renvoie `requires_confirmation=True` + un `draft_type` | drafts (`email`, `event`, `*_delete`, …) → `draft_critique` ; ou `draft_type="tool_confirmation"` |
| **Flag-driven** (pré-exécution) | `manifest.permissions.hitl_required=True` | mutations **non-draft** uniquement ; en ReAct → interaction `tool_confirmation` |

**Invariant `hitl_required`** : le flag signifie *« confirmation pré-exécution
d'une mutation **sans draft** »* — et rien d'autre. Un tool **draft-based** (qui
produit un draft, ex. `delete_email_tool`, `cancel_reminder_tool`) DOIT être
`hitl_required=False` : le draft **est** sa confirmation (via `draft_critique`),
exactement comme `send_email`/`create_event`/`delete_contact`. Verrouillé par
`tests/unit/domains/agents/tools/test_hitl_required_consistency.py` (allowlist :
`delegate_to_sub_agent_tool` + tools MCP utilisateur). En pipeline, `hitl_required`
n'est **pas** un gate (`approval_gate_node` = pass-through, la confirmation y est
entièrement output-driven) ; le flag pilote donc surtout le gate **pré-exécution
ReAct** (`react_execute_tools_node` → `tool_confirmation`).

> **Conséquence mesurée (2026-09-03, ADR-263)** : un outil **sans brouillon**
> dont le manifeste ou le serveur MCP exige la confirmation (`hitl_required`)
> s'exécute donc **sans carte** en mode pipeline — `parallel_executor` appelle
> `tool.coroutine(**args)` directement et ne lit ni `hitl_required` ni le
> verdict du validateur. Le manifeste dit désormais ce que chaque outil doit
> (`mutation_policy`, voir [AGENT_MANIFEST.md](AGENT_MANIFEST.md)) ; la porte
> qui l'applique dans les deux modes est le lot 2 d'ADR-263. Depuis ADR-263,
> `approval_gate_node` sans verdict écrit `plan_approved=None` (« personne n'a
> regardé ») au lieu de `True`.

### Évolution : Phase 7 → Phase 8

| Aspect | Phase 7 (Ancien) | Phase 8 (Actuel) |
|--------|------------------|-------------------|
| **Interrupts** | Mid-execution | **Before execution** |
| **UX** | Pauses inattendues | **Plan complet présenté** |
| **User Control** | Limité | **Peut éditer paramètres** |
| **Validation** | Tool-by-tool | **Plan-level centralisé** |
| **Performance** | Overhead par tool | **Single approval overhead** |

### Principes Clés

1. **Plan-Level** : Approbation AVANT exécution (pas mid-execution)
2. **Transparent** : Plan complet présenté à l'utilisateur
3. **Editable** : Utilisateur peut modifier paramètres
4. **Strategy-Driven** : 5 stratégies d'approbation composables
5. **Multilingue** : Questions générées en 6 langues

### Une seule grammaire, avant ET après (ADR-276 lot 13, étendu 2026-09-10)

Un brouillon est montré **deux fois** : la carte qui demande, puis le résultat
de ce qui a été approuvé. Le lot 13 avait donné une grammaire unique à la
première — des items de liste Markdown, un séparateur porté par la LANGUE,
aucun `<br/>` — et laissé la seconde en HTML : elle ouvrait chaque champ par
`<br/>` **et** joignait les champs par `\n`, si bien que le chat, qui rend le
Markdown sans greffon de saut dur et conserve les retours à la ligne, affichait
une ligne vide entre chaque champ (mesuré en production le 2026-09-09), et
toute surface qui ne rend aucun des deux vocabulaires — un commentaire de
ticket est du texte échappé — lisait la balise telle quelle.

La grammaire vit donc dans `agents/drafts/markdown_grammar.py`, partagée par
`preview_renderer.py` (la carte) et `result_renderer.py` (le résultat). Quatre
règles, chacune payée par un défaut :

| Règle | Pourquoi |
|---|---|
| Un champ = un item de liste | garde un champ par ligne sans balisage propre |
| Une valeur qui porte ses propres paragraphes = un BLOC | dans un item, le 2ᵉ paragraphe s'échappe et clôt la liste |
| Une séquence passe par `readable` | le résultat affichait `['paul@example.org']` là où la carte épelait le destinataire |
| Le rendu possède ses propres bords | il ouvrait sur `\n\n` et comptait sur le `.strip()` de son appelant |

Le message d'en-tête est mis en emphase **sauf s'il en porte déjà** :
`phone_call` embarque son propre `**nom**`, qu'une seconde paire aurait rendu
en astérisques littéraux.

### Couche interactive one-click (ADR-132/133/134)

Au-dessus du contrat de resume conversationnel décrit ci-dessous, une couche
interface rend l'approbation tangible sans jamais fermer le canal texte/voix :

- **Cartes d'approbation (ADR-132)** — un interrupt en attente (tool
  confirmation, draft, destructive/FOR_EACH) s'affiche en carte avec des
  boutons pilotés par le backend (`available_actions`). Le clic envoie un
  `hitl_decision` structuré `{message_id, action[, modification_instructions]}`
  sur le send normal ; `build_structured_decision` le mappe **déterministiquement**
  vers le payload de resume — **sans appel classifier** (`classifier_bypassed`),
  parité octet-pour-octet avec le chemin langage naturel, **fail-closed**
  (`hitl_decision_stale`) sur tout clic périmé/désaligné. Le bouton *Modifier*
  d'un draft route la boucle `draft_modifier` vivante (édition structurée).
- **Réhydratation** — `GET /agents/hitl/pending` (lecture autoritaire no-store)
  reconstruit la carte après un rechargement de page ; le canal texte/voix
  reste pleinement fonctionnel en parallèle (règle : la conversation gagne
  toujours). Cache de détection en `utils/hitl_cache`, invalidé au chokepoint
  `HITLStore` save/delete.
- **Coulisses (ADR-133)** — les étapes agentiques et le raisonnement, jadis
  effacés au flip progress→answer, survivent désormais attachés au message
  (ligne repliée « ⚙ N étapes · X s ») — et, depuis v1.25.12 (ADR-133 V2),
  persistés dans `message_metadata` : la trace se relit après rechargement,
  sur tous les appareils (clés i18n uniquement, jamais le raisonnement).
- **Erreurs connecteurs actionnables (ADR-134)** — un échec d'outil sur OAuth
  expiré (typé, jamais par string) affiche un encart « Reconnecter » dans le
  chat ; depuis v1.25.12 (ADR-134 V2), l'encart revient aussi aux runs
  suivants, quand le connecteur requis est détecté en `status=ERROR` à la
  résolution du provider.

---

## 🏗️ Architecture 6 Couches

> ⚠️ **Note de lecture (2026-07-11)** : ce schéma en couches est **partiellement
> historique**. Les couches 3–4 (Approval Strategies, Approval Evaluator) et 6
> (HITL Orchestrator) ont été **supprimées en v1.21.16** (voir les sections
> « removed » plus bas), et la couche 5 (`approval_gate_node`) est aujourd'hui un
> **pass-through auto-approve** — la confirmation est entièrement output-driven /
> tool-level. Le contrat normatif actuel est la section
> [« Contrat HITL unifié (ADR-106) »](#contrat-hitl-unifié-adr-106) ci-dessus et le
> schéma [hitl-flow.mmd](../architecture/hitl-flow.mmd).

```
┌─────────────────────────────────────────────────────────────┐
│ Layer 1: QUESTION GENERATION                                 │
│ - hitl_question_generator (tool-level, deprecated)          │
│ - hitl_plan_approval_question_generator (plan-level)        │
│ - Streaming support, markdown normalization                 │
└────────────────────┬────────────────────────────────────────┘
                     │
┌────────────────────┴────────────────────────────────────────┐
│ Layer 2: VALIDATION FRAMEWORK                                │
│ - extract_tool_name() - 3 fallbacks                         │
│ - extract_tool_args() - 4 fallbacks                         │
│ - validate_action_count() - DoS protection (max 10)         │
│ - format_validation_errors() - i18n error messages          │
└────────────────────┬────────────────────────────────────────┘
                     │
┌────────────────────┴────────────────────────────────────────┐
│ Layer 3: APPROVAL STRATEGIES                                 │
│ - ManifestBasedStrategy (main)                              │
│ - CostThresholdStrategy                                     │
│ - DataSensitivityStrategy                                   │
│ - RoleBasedStrategy                                         │
│ - CompositeStrategy (AND/OR combination)                    │
└────────────────────┬────────────────────────────────────────┘
                     │
┌────────────────────┴────────────────────────────────────────┐
│ Layer 4: APPROVAL EVALUATOR                                  │
│ - Evaluate all strategies                                   │
│ - Aggregate reasons                                         │
│ - Return ApprovalEvaluation                                 │
└────────────────────┬────────────────────────────────────────┘
                     │
┌────────────────────┴────────────────────────────────────────┐
│ Layer 5: APPROVAL GATE NODE                                  │
│ - Build PlanSummary                                         │
│ - Generate LLM question                                     │
│ - Interrupt user (LangGraph NodeInterrupt)                  │
│ - Process decision (APPROVE/REJECT/EDIT/REPLAN)             │
└────────────────────┬────────────────────────────────────────┘
                     │
┌────────────────────┴────────────────────────────────────────┐
│ Layer 6: HITL ORCHESTRATOR                                   │
│ - Classify user responses (APPROVE/REJECT/EDIT/AMBIGUOUS)   │
│ - Build structured decisions for LangChain                  │
│ - Store tool_call_id mappings (for REJECT handling)         │
│ - Error handling + clarification questions                  │
└─────────────────────────────────────────────────────────────┘
```

---

## 📦 Schemas & Structures

### Approval Schemas

```python
# apps/api/src/domains/agents/orchestration/approval_schemas.py

class StepSummary(BaseModel):
    """Résumé d'une step pour présentation utilisateur."""
    step_id: str
    tool_name: str
    description: str
    parameters: dict[str, Any]
    estimated_cost_usd: float
    hitl_required: bool
    data_classification: str | None  # "sensitive", "public"
    required_scopes: list[str]

class PlanSummary(BaseModel):
    """Résumé complet du plan pour HITL."""
    plan_id: str
    total_steps: int
    total_cost_usd: float
    hitl_steps_count: int
    steps: list[StepSummary]
    generated_at: datetime

```

> **v1.21.16 (ADR-107)**: `PlanApprovalRequest`, `PlanApprovalDecision`,
> `PlanModification`, `ApprovalEvaluation` and `PlanApprovalAudit` were removed
> with the dead plan-approval framework. `StepSummary` and `PlanSummary` (above)
> remain: they feed the HITL question streaming and the interaction registry's
> `PLAN_APPROVAL` fallback. EDIT resumption uses plain modification dicts built
> by `hitl/resumption_strategies.py`.

---

## 🆕 Nouveaux Composants Phase 8.1

> Ajouts Janvier 2026 : HITL Consolidation + Safety Enrichment

### Unified Schemas (schemas.py)

**Fichier** : `apps/api/src/domains/agents/services/hitl/schemas.py`

Schemas Pydantic V2 unifiés comme source de vérité pour :
- Payloads d'interruption HITL
- Réponses utilisateur
- Métadonnées SSE chunks

```python
class HitlSeverity(str, Enum):
    """Niveau de sévérité pour l'UI."""
    INFO = "info"        # Confirmation standard (bleu)
    WARNING = "warning"  # Attention conseillée (jaune/orange)
    CRITICAL = "critical"  # Action destructive (rouge)

class HitlAction(BaseModel):
    """Option d'action présentée à l'utilisateur."""
    action: str            # Identifiant machine
    label: str             # Clé i18n pour le texte du bouton
    style: HitlActionStyle # Style visuel (PRIMARY, DESTRUCTIVE, etc.)
    description: str | None

class HitlInterruptPayload(BaseModel):
    """Payload complet d'interruption HITL."""
    interaction_type: HitlInteractionType
    severity: HitlSeverity
    title: str
    message: str
    actions: list[HitlAction]
    context: dict[str, Any]
    registry_ids: list[str]  # IDs pour preview
```

### Scope Detector (scope_detector.py)

**Fichier** : `apps/api/src/domains/agents/services/hitl/scope_detector.py`

Détecte les opérations à scope dangereux nécessitant une confirmation renforcée.
`detect_for_each_scope` est lu par l'orchestrateur, sur le plafond de la boucle, puis par la
préparation FOR_EACH, sur ce que la boucle traitera vraiment ; dans `src/`,
`detect_dangerous_scope` n'est atteint que par `should_escalate_to_destructive_confirm`,
qu'aucun code de production n'appelle (voir le statut de Destructive Confirm ci-dessous).

**Critères de détection** :
- Opérations bulk (3+ items)
- Opérations destructives (delete, remove, clear)
- Indicateurs de scope large ("tous", "every", "entire")
- Suppressions par plage temporelle ("tous les emails de la semaine dernière")

```python
class ScopeRisk(str, Enum):
    LOW = "low"          # Single item, réversible
    MEDIUM = "medium"    # Few items ou semi-destructif
    HIGH = "high"        # Many items ou destructif
    CRITICAL = "critical"  # Bulk destructif ("delete all")

@dataclass
class DangerousScope:
    requires_confirmation: bool
    risk_level: ScopeRisk
    operation_type: str
    affected_count: int
    reason: str
    indicators: list[str]

# Utilisation
scope = detect_dangerous_scope(
    operation_type="delete_emails",
    query="supprime tous les emails de Jean",
    affected_count=15,
)
if scope.requires_confirmation:
    # Intention d'origine : déclencher DESTRUCTIVE_CONFIRM — jamais câblée
    ...
```

### Destructive Confirm (destructive_confirm.py)

**Fichier** : `apps/api/src/domains/agents/services/hitl/interactions/destructive_confirm.py`

> **Statut ([ADR-323](../architecture/ADR-323-Declared-Language-Complete-Tables-English-For-The-Model.md), 2026-09-26)** : l'interaction est enregistrée et **aucun nœud ne produit le type `destructive_confirm`**. Aucun code de production n'appelle `should_trigger_destructive_confirm` ni `should_escalate_to_destructive_confirm`, seul appelant de `detect_dangerous_scope` dans `src/`. Le flux ci-dessous décrit l'intention, pas le code : l'ADR-323 range la chaîne parmi celles, sans producteur, à supprimer ensemble. Seuls son titre et trois clés de sa table sont lus, par la critique de brouillon.

> **v1.21.9 Change — HITL localization, EDIT and REJECT branches ([ADR-103](../architecture/ADR-103-HITL-Backend-i18n.md))**: EDIT reformulations (`HitlMessages.get_reformulation`, keyed by a `ReformulationKind` StrEnum), the REJECT enriched message (`get_reject_enriched_message`) and the rejection-summary fallback (`get_user_refused_action`) are localized; the response classifier's few-shot examples were externalized to a versioned **English** prompt (`hitl_classifier_examples.txt`) to remove the French-only classification bias, and the draft-modifier prompt scaffolding is English (LLM-facing; output stays in the user's language). The user language is read from the checkpointed `MessagesState.user_language` via `resolve_user_language`.
>
> **Correction ([ADR-153](../architecture/ADR-153-HITL-Action-Taxonomy.md))**: this section previously claimed the *entire* resume path was language-clean. It was not — the **AMBIGUOUS branch** was missed. When the classifier returned no usable question (demoted EDIT, unclear answer), the resume mapper substituted a hardcoded French sentence, and `draft_critique.py` streams that text **verbatim** to the user. Those notices now go through `HitlResumeMessage` / `HitlMessages.get_resume_message()` in all 6 languages, and the classifier no longer invents a question at all — it does not know the user's language, so localization belongs to the mapper, which receives it from the checkpointed state.
>
> **v1.14.5 Change — Action-Specific Titles**: The generic "Confirmation requise" / "Confirmation required" title is now replaced with action-specific titles based on the `draft_type` of the operation. Titles are generated by `HitlMessages.get_destructive_confirm_title()` and localized in all 6 languages (fr, en, de, es, it, zh). Examples:
>
> | draft_type | FR | EN |
> |------------|----|----|
> | delete | Confirmation de suppression | Delete confirmation |
> | send | Confirmation d'envoi | Send confirmation |
> | update | Confirmation de modification | Update confirmation |
> | create | Confirmation de creation | Create confirmation |
>
> This provides clearer visual cues to the user about what kind of action they are confirming.

Interaction HITL pour les opérations bulk destructives avec confirmation renforcée.

**Cas d'usage** :
- "Supprime tous mes emails de Jean"
- "Efface tous les contacts du groupe X"
- "Annule tous mes rdv de la semaine"

**Architecture** :
```
ScopeDetector détecte scope dangereux
    → Planner déclenche DESTRUCTIVE_CONFIRM
    → DestructiveConfirmInteraction génère question d'avertissement
    → Utilisateur doit confirmer explicitement
    → Opération procède ou avorte
```

```python
@HitlInteractionRegistry.register(HitlInteractionType.DESTRUCTIVE_CONFIRM)
class DestructiveConfirmInteraction:
    """
    Génère des questions d'avertissement renforcées pour les opérations
    affectant plusieurs items ou ayant des conséquences irréversibles.

    Utilise la sévérité CRITICAL pour le styling UI.
    """
    async def generate_question_stream(
        self,
        context: DestructiveConfirmContext,
        config: dict[str, Any],
        callbacks: list[BaseCallbackHandler],
    ) -> AsyncGenerator[str, None]:
        ...
```

### FOR_EACH Confirmation (for_each_confirmation.py)

**Fichier** : `apps/api/src/domains/agents/services/hitl/interactions/for_each_confirmation.py`

Interaction HITL pour les opérations bulk itératives via le pattern FOR_EACH.

**Cas d'usage** :
- "Envoie un email à tous mes contacts du groupe Marketing"
- "Supprime tous les emails de ce contact"
- "Mets à jour l'entreprise de tous ces contacts"

**Thresholds HITL** (configurable via `.env`) :

| Setting | Default | Description |
|---------|---------|-------------|
| `FOR_EACH_MUTATION_THRESHOLD` | 1 | Mutations ≥N → HITL approval obligatoire |
| `FOR_EACH_APPROVAL_THRESHOLD` | 5 | Non-mutations ≥N → advisory |
| `FOR_EACH_WARNING_THRESHOLD` | 10 | Non-mutations ≥N → HITL approval |

**Architecture (replay-safe, 2026-07)** :
```
Planner génère ExecutionStep avec for_each
    → task_orchestrator détecte FOR_EACH pattern + évalue thresholds
    → Pré-exécute les providers UNE FOIS (for_each_hitl_prep.pre_execute_for_each_providers)
    → Relève au compte MESURÉ un plafond que personne n'a demandé (with_measured_caps) :
      ce qui est approuvé est ce qui s'exécute, dans la limite de
      settings.for_each_max_hard_limit ; un nombre donné par la personne reste
    → Réénonce les claims avec ce que la boucle traitera (refresh_for_each_scope_claims —
      les éléments trouvés, dans la limite de son plafond)
    → Re-décide avec ces comptes (still_requiring_approval, même règle) : une
      LECTURE mesurée sous FOR_EACH_WARNING_THRESHOLD ne demande plus rien
      (mesuré 2026-11-15, E13 : 5 tickets lus un à un demandaient une
      « opération en masse » décidée sur le plafond 10) ; une étape non mesurée
      garde la décision de son plafond ; rien à confirmer → exécution directe
    → Persiste for_each_hitl_ctx dans le state (return → checkpoint) ; à la
      reprise, la liste des plafonds est réduite aux étapes confirmées
      (confirmed_hitl_steps)
    → route_from_orchestrator → for_each_confirm (nœud dédié)
    → for_each_confirm : UN interrupt() par exécution de nœud
        ├── APPROVE → ctx.approved=True → retour task_orchestrator
        │             (reprend depuis le ctx persisté, AUCUN re-fetch)
        ├── EDIT    → ItemFilterService (LLM) UNE fois → indices cumulés
        │             persistés dans le ctx → self-loop → nouvel interrupt
        │             présente la liste filtrée
        └── REJECT / tous exclus / max itérations / décision inconnue
                    → cancel → draft_action_result action="cancel" → initiative
```

> **v1.21.x Change — Replay-safe FOR_EACH (nœud `for_each_confirm`)** : historiquement la
> confirmation vivait dans une boucle `while` + `interrupt()` à l'intérieur de
> `task_orchestrator`. Sémantique LangGraph : au resume, le **nœud entier se ré-exécute** —
> chaque décision utilisateur rejouait donc la pré-exécution des providers (appels API réels)
> et **tous** les filtres LLM passés (non déterministes) : la liste affichée pouvait diverger
> de la liste exécutée. La boucle vit désormais dans le nœud dédié
> `for_each_confirm_node.py` : un interrupt par exécution, tout état de boucle transite par le
> state (`for_each_hitl_ctx`, checkpointé AVANT l'interrupt suivant). Invariant garanti : **la
> liste que l'utilisateur a vue en dernier est exactement celle exécutée.** Le mapping
> `filtered_indices` est cumulatif et pointe toujours vers les items pré-exécutés d'origine ;
> le ctx est gardé par `plan_id` + `turn_id` (un ctx d'un turn abandonné ne matche jamais) et
> purgé au résultat final de l'orchestrateur.

**Ce que dit la question** (2026-12-25, `for_each_confirmation.py`) :

- **Une phrase entière par acte** (`core/i18n_hitl.py`, `act_send`, `act_create`, `act_update`,
  `act_delete`, `act_read`, `act_other`), chaque langue plaçant le compte où sa grammaire le met.
  Une boucle qui ne fait que lire le dit : c'est le catalogue qui le décide
  (`plan_predicates.tool_is_mutation`), et « Cette action va affecter 50 éléments » a été dit d'une
  lecture. Des étapes qui ne font pas la même chose ne reçoivent plus le verbe de la première.
- **Chaque élément est nommé par ce que l'étape source en a dit.** Une boucle parcourt souvent des
  identifiants seuls (`document_ids`) : `for_each_hitl_prep` retrouve dans le même résultat l'objet
  qui porte cette référence (`documents[].document_id`) et en montre les champs de
  `FOR_EACH_PREVIEW_FIELDS`. Une référence que nul objet ne porte, ou que deux portent, est
  comptée sans être nommée : rien ne l'est au jugé.
- **L'élément d'un autre domaine que l'acte est montré par ses propres valeurs** : un e-mail à
  chacun de N contacts listait N lignes identiques « 📧 Email » sans nommer personne.

> **v1.14.5 Change — Cancel Produces "OK, annule"**: When a user refuses a FOR_EACH HITL confirmation, the cancel result (now built by `for_each_confirm_node._cancel_result`, historically `_build_cancel_result()`) sets `draft_action_result` with `action: "cancel"` in the state. This triggers the response_node fast path (the same path used for draft cancellations), which produces a clean localized cancellation message (e.g., "OK, annule"). Previously, the cancel fell through to the initiative_node and response_node without proper context, producing broken or misleading error messages.

**Utilitaires FOR_EACH** :

```python
# apps/api/src/domains/agents/orchestration/for_each_utils.py

def parse_for_each_reference(for_each_ref: str) -> tuple[str | None, str | None]:
    """Extrait step_id et field_path depuis "$steps.get_contacts.contacts"."""
    ...

def get_for_each_provider_step_id(for_each_ref: str) -> str | None:
    """Extrait uniquement step_id depuis la référence FOR_EACH."""
    ...

def items_walked(
    for_each_ref: str, step_results: dict[str, dict[str, Any]]
) -> list[Any] | None:
    """Les éléments que la boucle parcourt : la même lecture pour la boucle qui s'exécute,
    pour le compte que la personne approuve et pour la coupe que la réponse énonce.
    None quand il n'y a rien à lire (source absente, en échec, champ non renvoyé)."""
    ...
```

**ExecutionStep DSL** :

```python
# Step qui itère sur les contacts trouvés
ExecutionStep(
    step_id="send_emails",
    tool_name="send_email_tool",
    for_each="$steps.get_contacts.contacts",  # Reference au provider
    for_each_max=10,  # Limite d'iterations
    parameters={
        "to": "$item.email",       # $item = current iteration item
        "subject": "Hello $item.name"
    }
)
```

**Severité HITL** :

| Situation | Sévérité | UI |
|-----------|----------|----|
| Mutation (send/update/delete) ≥1 item | CRITICAL | Rouge, confirmation explicite |
| Non-mutation ≥5 items | WARNING | Orange, advisory |
| Non-mutation ≥10 items | WARNING | Orange, HITL approval |

---

## 🚫 Never ask the same confirmation twice

The semantic validator runs **upstream** of the plan and may HALT on a dangerous
action. That rule and the HITL layers below it overlapped: every draft-producing
tool already shows a preview and waits for an explicit confirmation before
executing — nineteen `DraftType` members, from `EMAIL` to `PHONE_CALL` to
`DEVOPS_TASK`.

Halting upstream on "this is irreversible" therefore asked the same question
twice, and users had to **insist to be obeyed** (reported live on outbound
calls). `prompts/v1/semantic_validator_prompt.txt` now states the exception
explicitly: judge those plans on their STRUCTURE only — missing parameter, wrong
tool, cardinality — never on how consequential the action feels.

The list in the prompt is not decorative: it mirrors `DraftType` member for
member. An action with **no** downstream confirmation (a payment, say) is not in
it and still halts.

## 🔓 What the person stopped being asked about (ADR-418)

A grant lifts a card durably for one ACT toward one TARGET
(`domains/agents/authority/`):

- **The vocabulary** (`authority/acts.py`): every `DraftType` is declared,
  dispensable with the reader of its targets (an address, an E.164 line, or `own`
  when the act reaches nobody else; an event in a named calendar asks) or never
  dispensed with its reason (deletions, a form sent on a site — it may commit
  money —, a host command, MCP tools and a script's hosts — they keep their
  own durable choices —, the person's own act, an undeclared application
  operation). The boot refuses an undeclared type.
- **Before the card** (`nodes/draft_standing.py`): the FIRST showing of a
  dispensable draft reads the grants in a node execution of its own — covered,
  it is confirmed (`approval_kind="standing_authorization"`); not covered, it
  comes back `standing_checked` and the routing self-loops into the execution
  that raises the interrupt. A resume replays that execution, which never reads
  a grant: a grant typed while the card waits never overrides the answer.
- **On the card** (`services/hitl/action_requests.draft_card_controls`): a
  draft shown alone offers `confirm_always` with its `standing_offer` (the act
  and every target); the click maps to a confirmation carrying
  `standing_grant` (`structured_decision`), granted in `draft_preapproval`
  once the answer is in. No typed answer ever grants.
- **In the settings**: `/act-authorizations` lists, adds (typed, normalised by
  the readers' own functions, refused by code) and revokes; revoking stamps the
  row. `ACT_AUTHORIZATIONS_ENABLED` switches the whole off.
- **In a routine** (`effects/standing_unattended.py`): nobody can answer, so the
  effect gate refuses a draft tool before it runs — unless it is a declared
  builder of an act the account holds a grant of. Then it builds; every draft
  it built is read by the grants' reader: all covered, each is stamped and the
  dispatch confirms it from the stamp (honoured only where nobody can answer);
  one not covered, what was built is released and the refusal stands.
- **In the person's own message** (`authority/message_waiver.py`, C4): no
  grant covers the draft at its first showing, in a turn somebody answers —
  every target must be named in the message (C3: a target only external content
  named always asks), then a model reads the message alone and cites the words
  that waive this act's confirmation, checked against it. The words are kept
  (`act_message_waivers`) and shown in the register; `ACT_MESSAGE_WAIVER_ENABLED`.
- **What approves a draft** (`effects/draft_approval.py`): the card
  (`draft_critique`), the grants (`standing_authorization`) or the person's
  words (`message_waiver`), the draft as the reference every time, so the strict
  families (an application command, an SMS, a peer message) run on any of them
  bound to THIS draft and content.

## ✉️ What has nothing to confirm (ADR-314)

A confirmation protects a third party or a piece of data. `send_email_to_me_tool`
has neither to protect: its recipient is NOT a parameter — the connected
mailbox's own address as its provider states it
(`EmailClientProtocol.get_own_address`), else LIA's relay to the account's
VERIFIED address — so no model output and no text slipped into an e-mail LIA
reads can redirect it. It declares `mutation_policy="reversible"` with a written
reason, sends without a draft, and runs in a routine where a draft would be
refused (the `call_me_tool` precedent, ADR-290). An address the person TYPES
that happens to be their own still goes through `send_email_tool` and its
`EMAIL` draft: a recipient that sometimes skips confirmation is an injection
target (owner decision). See
[ADR-314](../architecture/ADR-314-An-E-Mail-To-Oneself-Needs-No-Confirmation.md).

## 📮 The person's mailbox drafts: kept freely, sent after one card (ADR-344)

A **mailbox draft** is the person's own unsent message in Gmail, Outlook or
iCloud — never the confirmation card this page describes. Saving one (new, a
reply, a forward), editing it and moving drafts to the trash reach nobody: the
five tools declare `mutation_policy="reversible"` with written reasons and ask
nothing, and the validator never halts for them. **Sending** one is the act
that reaches someone, so `send_mailbox_draft_tool` builds a
`DraftType.MAILBOX_DRAFT_SEND` card:

- the card shows the draft **as the mailbox holds it** — recipients, subject,
  the person's own words (the quoted message stays in the mailbox), its files —
  and carries a **digest** of it (recipients, subject, the whole text, the
  files' names);
- at the confirmation the executor reads the draft again: edited in the mailbox
  since → `DRAFT_CHANGED`, nothing sent; gone → `DRAFT_GONE`; left without any
  recipient → `NO_RECIPIENT`;
- a change asked through **Modify** (`CONTENT_FIELDS["mailbox_draft_send"]`:
  to, cc, bcc, subject, body) is written to the draft first — its quote kept,
  recipients compared by address — and only then does the draft leave;
- the send is one attempt, never retried; the result names no draft handle,
  and `draft_kept` says when IMAP sent the message but kept the draft.

Several drafts (« send all my drafts ») are one FOR_EACH over the listing: the
FOR_EACH confirmation approves the lot, which is then confirmed as one card
(the pre-approved lot of ADR-288).

**The reply card shows whom the reply reaches.** `reply_email_tool` reads the
provider-neutral message (ADR-287) and addresses its card by the clients' own
rule (`reply_recipients`): a reply to all lists every recipient but the person,
a reply to one's own message answers the people it was sent to, and exactly
those leave. It used to show the original sender alone and impose it — a reply
to all lost its other recipients, and on Outlook and iCloud the card named
nobody.

## 🎯 Which of the items shown? (ADR-367)

« Reply to Marc's e-mail » designates an item the person was SHOWN by what it is. The query
analyzer only says how (`reference_type="descriptive"`, a `descriptor`, `selection`); code
decides which shown items those words designate (`context/descriptor_match.py`, over the
turn-stamped registry). One fit is resolved and named in the action register; several are asked
about by the `reference_disambiguation` node, between the router and the planner, in both
execution modes:

- the question is a template in six languages (`EntityDisambiguationInteraction`): the person's
  words, numbered options told apart by `candidate_fields` (sender, subject, date), how to answer;
  third parties' words are drawn literally (ADR-316);
- a typed or spoken answer is read without a model (`context/choice_answer.py`): a position of the
  person's language, the words that tell ONE option apart, « none of them » (a new lookup), a
  refusal (cancel); an answer naming no single option is asked about once more, then the turn ends
  with nothing done (`CHOICE_DECLINED_REASON`);
- the web card lists the options as buttons; a click sends `select` with `selected_index` and a
  visible message naming the position — never the option's label, which quotes a third party.

Telegram answers by text (no keyboard: options do not fit two buttons).

## 🔢 Plusieurs brouillons dans un tour : un à la fois (ADR-288)

Un tour peut préparer plusieurs brouillons — deux e-mails à deux personnes, un
e-mail et un événement, plusieurs appels d'outil d'une itération ReAct. Le nœud
`hitl_dispatch` en présente **un par interruption** ; les règles de
`nodes/draft_sequence.py` disent ce qu'une décision sur celui-là fait aux autres.

| La file est… | Ce que voit la personne | Ce que fait `confirm` / `cancel` |
|---|---|---|
| une **suite** (deux étapes indépendantes, un FOR_EACH que personne n'a approuvé, deux types, ReAct) | la carte du brouillon courant, précédée de « Brouillon 2 sur 3 » | la décision est **banquée** (`confirmed_drafts`), le suivant devient `pending_draft_critique`, son compteur d'édition repart ; rien ne s'exécute avant la dernière réponse |
| un **lot pré-approuvé** (`pending_drafts_grouped`, `is_pre_approved_lot`) | la liste entière (`batch_total`, `batch_drafts`) | tout le lot, comme avant |

La dernière réponse règle tout d'un coup (`settle`) : un `confirm_batch`
ordonné dont chaque entrée porte **sa** décision et **son** type. Une sortie
terminale (plafond d'éditions, erreur de modification, verbe inconnu) annule le
brouillon à l'écran et **rapporte** les brouillons encore en file comme
annulés — ce qui avait été confirmé avant s'exécute quand même. L'exécuteur
saute une entrée annulée et la compte (`cancelled_count`), le rendu nomme chaque
ligne par son propre type et titre un lot mélangé en « actions ».

Mesuré le 2026-09-16 avant la correction : deux e-mails demandés, une question
sur le premier, « Valider » envoyait les deux — le second jamais montré, jamais
modifiable. Le mode est déclaré par le **producteur** (orchestrateur, nœud
ReAct), qui écrit toujours les deux clés pour qu'aucune valeur d'un tour
précédent ne fuie.

**La suite s'ouvre sur ce que le tour a préparé** (ADR-289) : la première
interruption porte `sequence_drafts`, et la question commence par « N brouillons
à relire » puis une ligne par brouillon dans le vocabulaire de son type, avant
« Brouillon 1 sur N » et la carte. Aucune interruption de plus.

### La carte et le résultat : une description, deux formes (ADR-289)

Les renderers par type (`drafts/preview_renderer.py`) **décrivent** la carte —
`Row`, `Note`, `Block` (`drafts/card_spec.py`) — et une surface la dessine :

| Surface | Comment elle est reconnue | Forme |
|---|---|---|
| le chat | ni origine hors-tour, ni `plain_surface_ctx`, ni affichage `markdown` (`card_surface()` → `CHAT`) | `lia-card` (`drafts/card_html.py`), les classes des cartes de données, valeurs échappées, une seule ligne |
| un ticket | origine hors-tour posée (`PLAIN`) | le Markdown du lot 13, au caractère près, aplati ensuite par `markdown_to_plain_text` |
| un canal externe | `plain_surface_ctx` déclaré par le gestionnaire autour du flux (`PLAIN`) | le même Markdown — le formateur Telegram coupe tout HTML dès le premier `<div` |
| l'affichage `markdown` choisi | `runtime_display_mode()` (`PLAIN`) | le même Markdown : la personne a demandé du texte |

Pour le modèle, `filter_for_llm_context` aplatit une carte `lia-draft*` en texte
(ce qui a été envoyé, à qui) là où une carte de donnée est réduite à sa prose.
Et un nouveau tour commence sans brouillon en relecture : le routeur étend
`draft_sequence.draft_turn_reset()` comme `react_turn_reset()` (une reprise
HITL ne passe jamais par le routeur).

Le résultat d'exécution suit la même règle (`describe_execution_result` →
`ResultSpec`, `to_html_result`) : chaque entrée d'un lot porte les champs clés
que le registre d'affichage déclare pour son type, le premier champ texte
réduit à un extrait d'une ligne (`DRAFT_RESULT_EXCERPT_MAX_CHARS`). Le
propriétaire lit, dans la réponse, à qui et quoi. Le résultat d'un brouillon seul
est sa carte de confirmation, fermée par son issue en dernière ligne (même tête, même
feuille, mêmes lignes : ADR-289, amendement du 2026-12-08).

Les 146 commandes de l'application (`application_action`) déclarent chacune leur
carte (ADR-410, `application/cards/`) : un moteur unique la lit dans les mots des
écrans, jamais l'enveloppe brute ; le démarrage refuse une commande qui peut demander
sans carte. Leur résultat lit aussi ce que l'acte a RENVOYÉ quand sa vue le déclare
(`View.returned`, sur un succès seulement : le résumé psychique écrit, le verdict d'un
test de connexion) — une valeur non déclarée, un jeton compris, n'est jamais lue.

## 💬 Question Generation

### hitl_plan_approval_question_generator

**Fichier** : `apps/api/src/domains/agents/services/hitl/question_generator.py`

**Features** :
- **Multi-Provider** : OpenAI, Anthropic, DeepSeek, Perplexity, Ollama
- **Streaming** : TTFT < 200ms vs 2-4s blocking
- **Multilingue** : 6 langues (FR, EN, ES, DE, IT, ZH-CN)
- **Emojis** : 🔴 delete (danger), ⚠️ irreversible

**Prompt Key Rules** :
1. **Utiliser _display_label** : "Marie Martin", pas "people/c123"
2. **Ne jamais mentionner coûts** : Éviter stress utilisateur
3. **Emojis pour danger** : 🔴 delete, ⚠️ send/update
4. **Concis** : 2-4 phrases max
5. **Multilingue** : Détecter langue utilisateur automatiquement
6. **VARY structure** : Éviter "Tu veux continuer?" répétitif

**Examples** :

```
Recherche simple :
"Je vais rechercher les contacts contenant 'jean' (max 10 résultats).
 Besoin approbation. Je lance ?"

Suppression destructive :
"🔴 ATTENTION: suppression définitive de Jean Dupont. Irréversible. Tu confirmes ?"

Multi-step modification :
"⚠️ 3 étapes: (1) recherche 'startup' (max 20), (2-3) modification
 entreprise Sophie Durand + Marc Lefebvre → 'NewCorp'.
 Modifications multiples, autorisation requise. Je valide ?"
```

**Implémentation** (schéma simplifié de `HitlQuestionGenerator.generate_plan_approval_question_stream`, qui rend les mots au fil de l'eau ; la variante non diffusée n'avait aucun appelant et a été retirée le 22/12/2026, ADR-107) :
```python
async def generate_plan_approval_question_stream(
    plan_summary: PlanSummary,
    approval_reasons: list[str],
    user_language: str | None = None,  # the declared language when absent (ADR-323)
) -> str:
    """
    Génère une question d'approbation avec LLM.

    Args:
        plan_summary : Résumé du plan
        approval_reasons : Raisons de l'approbation
        user_language : Langue cible

    Returns:
        Question formatée markdown

    Performance:
        - Streaming : TTFT ~150ms
        - Blocking : ~2s
        - Tokens : ~200-300 input, ~100 output
    """
    # Load prompt
    prompt = load_prompt("hitl_plan_approval_question_prompt", version="v1")

    # Format context
    context = {
        "plan": plan_summary.dict(),
        "reasons": approval_reasons,
        "language": user_language,
    }

    # Create LLM
    llm = create_llm(llm_type="hitl_plan_approval_question_generator")

    # Les mots seuls, puis le verdict du fournisseur (llm/answer_text)
    full_question = ""
    async for words in streamed_answer(llm.astream([
        SystemMessage(content=prompt),
        HumanMessage(content=json.dumps(context))
    ])):
        full_question += words

    # Markdown normalization (7 regex patterns)
    normalized = normalize_markdown(full_question)

    return normalized
```

**Une question est toujours posée** (2026-12-22). Si l'appel échoue, quelle que soit l'erreur du
fournisseur, ou si sa réponse est coupée, déclinée ou vide, `StreamingService` pose la question
écrite de l'interaction (`get_fallback_question`, six langues), à la suite de ce qui était déjà
affiché ; `hitl_streaming_fallback_total{type, error_type}` la compte. Seules les erreurs natives
de Python étaient rattrapées avant : une vraie panne de fournisseur cassait le tour, et une
réponse vide laissait une carte sans question. `hitl_question_ttft_seconds` se mesure au premier
mot, jamais au premier fragment d'un modèle qui réfléchit d'abord.

---

## 🎯 Approval Strategies (removed in v1.21.16)

> **ADR-107**: the strategy evaluator (`services/approval/` —
> `ManifestBasedStrategy`, `CostThresholdStrategy`, `DataSensitivityStrategy`,
> `RoleBasedStrategy`, `CompositeStrategy`, `ApprovalEvaluator`) was removed:
> it was imported by nothing once `approval_gate_node` became a pass-through.
> The single live source of plan-time HITL truth is
> `manifest.permissions.hitl_required` consumed by the **plan validator**
> (`validation_result.requires_hitl`), and confirmation itself happens at
> tool level (draft_critique / for_each_confirmation — see ADR-106).

---

## 🚪 Approval Gate Node

**Fichier** : `apps/api/src/domains/agents/nodes/approval_gate_node.py`

> **v1.14.5 Change — Passthrough Mode**: The approval_gate_node no longer interrupts for plan-level HITL approval. It never asks the person to approve a plan, because every mutation tool already has downstream HITL protection: FOR_EACH confirmation for bulk operations and draft_critique for individual actions (email sends, etc.). The plan-level approval was causing redundant double/triple confirmation prompts (plan approval + FOR_EACH + draft critique) which degraded UX. The node remains in the graph as a passthrough to preserve the architecture for future re-enablement if needed: it never interrupts and never refuses, sets `plan_approved=True` for a plan that carries a validation result, and leaves it `None` (« nobody looked », ADR-263) when there is no plan or no validation result — without evaluating strategies or generating LLM questions.

**Current Flow (pass-through)** :
```python
@track_metrics(node_name="approval_gate", ...)
async def approval_gate_node(state: MessagesState, config: RunnableConfig) -> dict[str, Any]:
    # 1. Already approved from clarification? -> return {"plan_approved": True}
    # 2. No execution_plan  -> {"plan_approved": None}  (nothing to approve is no refusal)
    # 3. No validation_result -> {"plan_approved": None}  (ADR-263: nobody looked)
    # 4. Otherwise: auto-approve (tool-level HITL supersedes plan-level)
    return {"plan_approved": True}
```

> **v1.21.16 (ADR-107)**: the dead plan-approval machinery this node used to
> carry (strategy evaluator, `PlanSummary` builder, LLM question generation,
> `PlanEditor` for EDIT decisions — none of it reachable since the node became
> a pass-through) was removed. The node file shrank from 626 to 130 lines.
> `PlanSummary`/`StepSummary` and `PlanApprovalInteraction` remain live: they
> are the HITL interaction registry's fallback for unknown `action_type`s.
> Re-enabling plan-level HITL means restoring an `interrupt()` here — the node
> is still wired in the graph, no rewiring needed.

---

## 🎭 HITL Orchestrator (removed in v1.21.16)

> **ADR-107**: `services/hitl_orchestrator.py` (987 lines) was a ghost service —
> instantiated during graph setup but never called afterwards (proven by running
> the full test suite with the module blocked at import time). It was removed
> together with its `hitl/policies/` package. The live equivalents are:
> - **Response classification / resumption**: `HitlResponseClassifier` +
>   `services/orchestration/service._parse_approval_decision()` +
>   `services/hitl/resumption_strategies.py` (replay-safe, ADR-092).
>   The person's words are read by the structured door alone, at most
>   `HITL_REPLY_READINGS_MAX` times; what cannot be read raises `UnreadReplyError`, and every
>   caller answers it with the decision that carries nothing out (ADR-153, amendment 2026-12-22).
> - **Question generation**: `services/hitl/question_generator.py` streamed by
>   `StreamingService` through the interaction registry (`services/hitl/registry.py`).

---

## 💾 Configuration & Storage

### Variables .env - HITL Thresholds

| Variable | Default | Description |
|----------|---------|-------------|
| `HITL_CLASSIFIER_CONFIDENCE_THRESHOLD` | 0.7 | Seuil confidence classifier |
| `HITL_FUZZY_MATCH_AMBIGUITY_THRESHOLD` | 0.05 | Seuil fuzzy match (scores dans 5% = ambigu) |
| `HITL_PENDING_DATA_TTL_SECONDS` | 3600 | TTL Redis des données d'interrupt en attente |
| `HITL_DETECTION_CACHE_TTL_SECONDS` | 5 | TTL du cache mémoire de détection pending-HITL (borne la staleness cross-worker — ADR-132) |

### LLM des services HITL

Le classifieur et les deux generateurs de questions sont les postes `hitl_classifier`, `hitl_question_generator` et `hitl_plan_approval_question_generator` : leurs valeurs par defaut sont dans `LLM_DEFAULTS` (`apps/api/src/domains/llm_config/constants.py`) et un administrateur les remplace dans Settings > Administration > LLM Configuration. Aucune variable d'environnement ne les configure.

### HITL Config

**Fichier** : `apps/api/src/domains/agents/utils/hitl_config.py`

```python
# Single source of truth : Tool manifests
def requires_approval(tool_name: str) -> bool:
    """Check if tool requires HITL approval."""
    manifest = get_tool_manifest(tool_name)
    return manifest.permissions.hitl_required if manifest else False

# No global kill switch: tool approval is always on.
```

### HITL Store (Redis)

**Fichier** : `apps/api/src/domains/agents/utils/hitl_store.py`

La question en attente vit sous `hitl_pending:{thread_id}`, dans la base Redis « cache »
(le client que le moteur lui passe), avec un TTL fixé à la construction :

```python
class HITLStore:
    def __init__(self, redis_client: HitlStoreClient, ttl_seconds: int) -> None: ...

    async def save_interrupt(self, thread_id: str, interrupt_data: dict[str, Any]) -> None:
        # {"schema_version": SCHEMA_VERSION (int), "interrupt_ts": ISO,
        #  "interrupt_data": interrupt_data} — SET … EX ttl_seconds

    async def get_interrupt(self, thread_id: str) -> dict[str, Any] | None:
        # l'enveloppe ; un enregistrement sans schema_version (ancien format, la
        # charge seule) est migré vers l'enveloppe et réécrit

    async def get_pending(self, thread_id: str) -> dict[str, Any] | None:
        # la charge à plat + interrupt_ts : la forme que le chat, la délégation
        # vocale et les canaux lisent (run_id compris)
```

`HitlStoreClient` est le `Protocol` des quatre commandes que le store envoie
(`get`, `set`, `delete`, `exists`) : le moteur lui passe le client « cache »
(`get_redis_cache`), un test un espace de clés d'un serveur en mémoire
(`tests/helpers/redis_databases`), qui épingle chaque porte à la base où le
moteur écrit.

### Database - plan_approvals Table

> **Note (v1.21.16)**: the table exists (migration 2025-11-09) but has never
> had a writer — the pass-through approval gate never audits. Kept as-is;
> candidate for a future migration cleanup.

```sql
CREATE TABLE plan_approvals (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    plan_id VARCHAR(255) NOT NULL,
    user_id UUID NOT NULL REFERENCES users(id),
    conversation_id UUID NOT NULL REFERENCES conversations(id),

    -- Plan details
    plan_summary JSONB NOT NULL,
    strategies_triggered TEXT[],

    -- Decision
    decision VARCHAR(20) NOT NULL,  -- APPROVE, REJECT, EDIT, REPLAN
    decision_timestamp TIMESTAMP NOT NULL DEFAULT NOW(),
    modifications JSONB,
    rejection_reason TEXT,

    -- Metrics
    approval_latency_seconds FLOAT,  -- Time to decision
    created_at TIMESTAMP NOT NULL DEFAULT NOW(),

    -- Indexes
    INDEX idx_user_id (user_id),
    INDEX idx_conversation_id (conversation_id),
    INDEX idx_decision (decision),
    INDEX idx_decision_timestamp (decision_timestamp),
    INDEX idx_user_decision_timestamp (user_id, decision, decision_timestamp)
);
```

---

## 📊 Métriques

### Plan-Level Metrics

```python
# apps/api/src/infrastructure/observability/metrics_agents.py

# Question generation (live — streamed by StreamingService)
hitl_plan_approval_question_duration = Histogram(
    "hitl_plan_approval_question_duration_seconds",
    "LLM question generation time",
    buckets=[0.1, 0.2, 0.5, 1, 2, 5, 10]
)


> **v1.21.16 (ADR-107)**: `hitl_plan_approval_requests_total`,
> `hitl_plan_decisions_total`, `hitl_plan_approval_latency_seconds` and
> `hitl_plan_approval_question_fallback_total` were removed (orphaned —
> only the deleted framework incremented them).

# Modifications
hitl_plan_modifications = Counter(
    "hitl_plan_modifications_total",
    "Plan modifications (EDIT)",
    ["modification_type"]  # parameter_change, step_removed, etc.
)
```

### Tool-Level Metrics (Legacy, Phase 7) — SUPPRIMÉES

> Vérifié le 2026-07-20 : **ces quatre métriques n'existent plus** dans le code.
> Elles étaient annoncées ici comme « conservées pour rétrocompatibilité », mais
> aucune n'est définie — un tableau Grafana ou une requête PromQL bâtis dessus
> restent vides sans erreur.
>
> ```python
> # N'EXISTENT PAS : hitl_user_response_time_seconds, hitl_tool_rejections_by_reason,
> #                 hitl_rejection_type_total, hitl_edit_actions_total
> ```
>
> Métriques HITL réellement définies (`metrics_agents.py`) : `hitl_clarification_requests_total`,
> `hitl_clarification_fallback_total`, `hitl_classification_duration_seconds`,
> `hitl_classification_method_total`, `hitl_classification_demoted_total`,
> `hitl_for_each_decisions_total`, `hitl_for_each_approval_latency_seconds`,
> `hitl_for_each_pre_execution_duration_seconds`.
> Liste à jour : `grep -rhoE '"hitl_[a-z_]*"' apps/api/src --include=*.py | sort -u`.

---

## 🔄 Migration Phase 7 → Phase 8

### Key Changes

| Aspect | Phase 7 | Phase 8 |
|--------|---------|---------|
| **Interrupt Timing** | Mid-execution (per tool) | Before execution (plan-level) |
| **User Visibility** | One tool at a time | Complete plan overview |
| **Edit Capability** | Limited | Full parameter editing |
| **Validation** | Tool-by-tool | Centralized plan validator |
| **Performance** | N interrupts | 1 interrupt |
| **UX** | Unexpected pauses | Transparent plan presentation |

### Backward Compatibility

- Tool-level HITL metadata preserved in manifests
- Legacy metrics still recorded
- Old interrupt format auto-migrated (v0→v1)
- Phase 7 code paths marked deprecated

### Migration Checklist

- [ ] Update all ToolManifests avec `permissions.hitl_required`
- [ ] Test EDIT flow avec PlanEditor
- [ ] Verify plan_approvals table created (Alembic migration)
- [ ] Update Grafana dashboard pour plan-level metrics
- [ ] Document new HITL flow pour users

---

## 📚 Références

### Documentation Interne
- [ARCHITECTURE_LANGRAPH.md](../ARCHITECTURE_LANGRAPH.md) - Approval Gate Node
- [AGENT_MANIFEST.md](./AGENT_MANIFEST.md) - ToolManifest permissions
- [OBSERVABILITY_AGENTS.md](./OBSERVABILITY_AGENTS.md) - HITL metrics

### Fichiers Clés
- `apps/api/src/domains/agents/nodes/approval_gate_node.py`
- `apps/api/src/domains/agents/services/hitl/question_generator.py`
- `apps/api/src/domains/agents/services/hitl/` (interactions, registry, resumption)

### Phase 8 Documents
- Documents Phase 8 historiques supprimés du repo — voir [ADR-008 dans ADR_INDEX.md](../architecture/ADR_INDEX.md#adr-008-hitl-plan-level-approval-phase-8)

---

---

## 🆕 HITL Dispatch Node (Phase 7 - Generic Dispatcher)

**Fichier** : `apps/api/src/domains/agents/nodes/hitl_dispatch_node.py` (852 lignes)

Le `hitl_dispatch_node` est un dispatcher HITL générique qui combine 3 types d'interactions en un seul point d'entrée avec priorité ordering.

### Architecture

```python
@node_with_metrics(node_name="hitl_dispatch")
async def hitl_dispatch_node(state: MessagesState) -> dict:
    """
    Generic HITL dispatcher combining 2 interaction types.

    Priority Order (highest first):
        1. draft_critique - User reviews generated content before send
        2. tool_confirmation - User confirms sensitive action

    Which of several shown items the person meant is asked BEFORE planning,
    by its own node (reference_disambiguation, ADR-367).

    This pattern replaces multiple individual HITL nodes with a single
    unified dispatcher that determines which type of HITL is needed.
    """
```

### Interaction Types

| Type | Priority | Use Case | Example |
|------|----------|----------|---------|
| **draft_critique** | 1 (highest) | Review content before send | "Voici l'email, tu veux que je l'envoie?" |
| **tool_confirmation** | 2 | Sensitive operation | "Supprimer ce contact?" |

`entity_disambiguation` is not dispatched here: the `reference_disambiguation` node asks it
before planning (ADR-367, section « Which of the items shown? » below).

### Boucle draft critique replay-safe (v1.21.x)

Historiquement `_handle_draft_critique` bouclait en interne autour de `interrupt()` : au resume,
LangGraph ré-exécute le **nœud entier**, donc chaque décision utilisateur rejouait toutes les
modifications LLM passées (`DraftModificationService.modify`, non déterministe) — le contenu
envoyé pouvait diverger de la dernière version affichée. La boucle est désormais **single-pass** :

- **UN `interrupt()` par exécution de nœud** ; toute continuation passe par le state
  (`pending_draft_critique`, `draft_edit_iteration`, `draft_clarification_question`) qui est
  **checkpointé avant l'interrupt suivant** ;
- `edit` → `modify()` s'exécute UNE fois, le draft modifié est persisté, puis **self-loop** via
  `route_from_hitl_dispatch` (le nœud se ré-exécute et présente le draft modifié dans un nouvel
  interrupt) ; idem `replan` (retypage du draft) et `clarify` (la question est persistée et
  affichée avec le draft au payload suivant) ;
- `confirm` / `cancel` → résultat terminal, les clés de boucle sont réinitialisées
  (`_loop_reset`) et le routage sort vers `initiative` ;
- `edit` sur un brouillon dont rien n'est modifiable (`draft_modifier.is_editable` : le type ne
  déclare aucun champ dans `CONTENT_FIELDS`) → aucun appel de modèle : la décision devient un
  `clarify` qui dit que la carte ne se modifie pas ici (`_answerable`,
  `HitlMessages.get_draft_not_editable`), la carte revient telle quelle. La carte de ces types
  n'offre d'ailleurs pas « Modifier » (`draft_available_actions`), et la question de repli sans
  modèle ne le promet pas (ADR-132, amendement du 10/12/2026) ;
- la branche `edit` vit dans `nodes/draft_edit.py` (`edited`) et DIT ce qu'une modification
  n'a pas pu faire, la carte restant telle quelle : un refus du brouillon
  (`DraftEditRefused` : trop long, texte qui ressemble à un secret, résultat que l'outil du
  brouillon refuse, réponse du modèle coupée, déclinée ou vide →
  `HitlMessages.get_draft_edit_refused`), ou une modification qui n'a rien changé
  (`get_draft_edit_changed_nothing`, avec ce que la carte permet de changer). Seule une panne
  du modificateur annule encore la carte ;
- les brouillons que leur outil a validés avant la carte (SMS, appel, routine, réponse
  automatique, filtre, texte d'un document, lignes d'un tableur) se modifient sous UN contrat
  par type (`services/hitl/draft_edit_rules.EDIT_CONTRACTS`) : ce que le modèle lit, et ce que
  sa réponse devient une fois repassée par les règles de l'outil (ADR-132, amendement (b) du
  10/12/2026). Ce qui se déduit d'un champ modifié le suit (la phrase d'horaire, le résumé d'un
  filtre) et rien de périmé ne reste : un objectif d'appel redit abandonne le créneau
  enregistré avec l'ancien. Des lignes que la plage de la carte ne tient pas sont refusées et
  dites, comme l'outil les refuse avant la carte, sur Google comme sur OneDrive (un lecteur A1
  pur, `domains/connectors/sheet_ranges.py`, lu par `agents/drive/write_checks.checked_write`) ;
- la carte d'un nouvel événement nomme son agenda, et une correction peut en nommer un autre
  (ADR-132, amendement du 25/12/2026) : le modèle écrit un NOM (`calendar`),
  `agents/draft_destination.settle_calendar` le cherche parmi les agendas lus à la préparation
  de la carte (`PendingDraftInfo.destinations`, à côté du contenu approuvé et publiés nulle
  part), et change ensemble l'adresse, le nom affiché et la preuve de source. Ce qui n'est pas
  fait est dit au-dessus de la carte (`edit_notice`, effacé par la réponse suivante) : agenda
  inconnu ou ambigu, événement qui existe déjà, lot approuvé d'avance ;
- garde de sécurité : `draft_edit_iteration >= settings.api_max_items_per_request` → cancel.

**Invariant garanti : le contenu exécuté est exactement le dernier contenu affiché à
l'utilisateur.** Le nœud `for_each_confirm` applique le même design pour les confirmations bulk
(voir la section FOR_EACH Confirmation).

### Fichiers HITL Interactions

```
services/hitl/interactions/
├── draft_critique.py (~900 lines) - Draft review logic
├── entity_disambiguation.py - « which of the items shown? » template (ADR-367)
├── tool_confirmation.py (~260 lines) - Sensitive action confirmation
├── plan_approval.py (~305 lines) - Plan-level approval
├── clarification.py (~300 lines) - Clarification questions
├── for_each_confirmation.py (~500 lines) - Bulk iteration confirmation
└── destructive_confirm.py (~430 lines) - Bulk destructive confirmation
```

### Unified per-item preview rendering (ADR-085 extension)

Both `DraftCritiqueInteraction._generate_batch_critique` (batch confirmation) and `ForEachConfirmationInteraction._build_item_previews_section` (FOR_EACH informed HITL) render the per-item bullet list via a single helper:

```python
from src.core.i18n_drafts import format_hitl_item_preview

row = format_hitl_item_preview(
    draft_type=draft_type,    # e.g. "reminder_delete"
    content=draft_content,    # the draft's typed content dict
    language=user_language,
    user_timezone=user_timezone,
)
# → "🔔 Rappel : Médecin - dimanche 17 mai 2026 à 19:00"
```

The helper consumes `DRAFT_DISPLAY_REGISTRY` (see ADR-085) for emoji, label-extraction fields, optional secondary datetime, and the localized capitalized noun. Output format is invariant across the two paths: `{emoji} {Noun_capitalized} : {label} - {datetime_with_day_name}`. For `ForEachConfirmationInteraction`, a static helper `_steps_to_draft_type(steps)` resolves the FOR_EACH `tool_name` to a canonical `DraftType` string (e.g. `cancel_reminder_tool` → `"reminder_delete"`); when the mapping fails (non-draft domains like places/weather/routes), a legacy generic renderer takes over.

An operation of LIA (`application_action`, one draft type for every operation) is named by its own declared card (ADR-410): `application/cards/door.operation_line` writes its emoji, its title, then its card's first facts under their labels (`🔔 Créer un rappel - Rappel : Appeler le dentiste - Prochain rappel : jeudi 15 janvier 2099 à 04:03`), an ellipsis marking those left out. What the cards of a lot warn of is said once each under the list (`lot_warnings`).

### Draft Modification Service (v1.11.4)

**File**: `apps/api/src/domains/agents/services/hitl/draft_modifier.py`

When a user requests changes during draft critique (e.g., "non envoi à user@example.com"), the `DraftModificationService` regenerates the draft content via LLM. The service uses a three-layer approach for recipient changes:

1. **LLM-based modification** — The `draft_modifier_prompt.txt` instructs the LLM to modify all content fields including `to`/`cc` when the user explicitly requests it.
2. **Explicit recipient override (post-processing)** — `_apply_explicit_recipient_override()` detects email addresses in user instructions via regex. If the LLM failed to change the `to` field, the extracted email is applied directly. This handles cases where the LLM ignores recipient change instructions.
3. **Contact name resolution (fallback)** — If no email is found in instructions, the service matches contact names against the `contact_context` (from the user's connected accounts) and resolves to the first email address.

**Observability** (debug level):
- `draft_modification_prompt_built` — System prompt preview sent to LLM
- `draft_modification_llm_raw_response` — Raw LLM output for diagnosis
- `draft_modification_completed` with `actual_changes` — Fields that truly changed (not just returned by LLM)

---

## 🔄 Resumption Strategies (Advanced HITL)

**Fichier** : `apps/api/src/domains/agents/services/hitl/resumption_strategies.py` (1,437 lignes)

Le système de resumption strategies gère la reprise du graphe après une interruption HITL avec plusieurs stratégies de fallback.

### Architecture

```python
class ResumptionStrategyManager:
    """
    Manages plan resumption after HITL interrupts.

    Strategies (in order of preference):
        1. DirectResumption - Continue from exact checkpoint
        2. StateReconstruction - Rebuild state from DB
        3. PartialReexecution - Re-run failed steps only
        4. FullReplan - Generate new plan entirely
    """
```

### Strategies

| Strategy | Use Case | Performance |
|----------|----------|-------------|
| **DirectResumption** | Checkpoint valid, state intact | ~50ms |
| **StateReconstruction** | Checkpoint corrupted, DB available | ~200ms |
| **PartialReexecution** | Some steps failed, retry needed | ~1-5s |
| **FullReplan** | Context changed significantly | ~3-8s |

### Context Preservation

```python
class ResumptionContext:
    """Context preserved across HITL interrupts."""

    checkpoint_id: str           # LangGraph checkpoint ID
    interrupt_timestamp: datetime
    pending_steps: list[str]     # Steps not yet executed
    completed_steps: dict        # Results from completed steps
    user_decision: str           # APPROVE/REJECT/EDIT
    modifications: list[dict]    # User edits to parameters

    def can_direct_resume(self) -> bool:
        """Check if direct resumption is possible."""
        return (
            self.checkpoint_valid() and
            self.state_not_expired() and
            not self.context_changed_significantly()
        )
```

---

## 🔍 Insufficient Content Detection (Early HITL)

**Fichier** : `apps/api/src/domains/agents/services/smart_planner_service.py`

Le système détecte **AVANT** la génération du plan si les paramètres obligatoires sont manquants, évitant ainsi un appel LLM inutile.

### Architecture

```
User: "envoie un email à ma femme"
    │
    ▼
SmartPlannerService.detect_early_insufficient_content()
    │
    ├──▶ Reference resolved? "ma femme" → "Marie Dupont" ✓
    │
    ├──▶ Email resolvable? "Marie Dupont" → email via Google Contacts
    │    (runtime_helpers.resolve_contact_to_email)
    │
    ├──▶ Missing required params?
    │    • to: ✓ (resolved)
    │    • subject: ✗ MISSING
    │    • body: ✗ MISSING
    │
    ▼
semantic_validation = {
    "requires_clarification": True,
    "clarification_questions": ["Quel est le sujet de l'email?"],
    "clarification_field": "subject",  # Field being asked
    "issues": ["missing_parameter"]
}
    │
    ▼
Route: planner → semantic_validator → clarification_node
    │
    ▼
User provides subject → Replan → Ask for body → Replan → Execute
```

### Détection des Champs Manquants

```python
async def detect_early_insufficient_content(
    self,
    intelligence: QueryIntelligence,
    config: RunnableConfig | None = None,
) -> SemanticValidationResult | None:
    """
    Détecte si des paramètres obligatoires sont manquants AVANT le LLM.

    Returns:
        SemanticValidationResult si clarification requise, None sinon.
    """
    # Email domain: check to, subject, body
    if "emails" in intelligence.domains:
        if intelligence.immediate_intent in ["send", "create"]:
            # Check if 'to' is resolvable
            recipient = intelligence.resolved_references.get("recipient")
            if recipient:
                # Resolve name → email via Google Contacts
                email = await resolve_contact_to_email(runtime, recipient)
                if not email:
                    return self._build_clarification_result(
                        field="to",
                        question="Je n'ai pas trouvé d'email pour ce contact."
                    )

            # Check subject
            if not self._has_subject_in_query(intelligence):
                return self._build_clarification_result(
                    field="subject",
                    question="Quel est le sujet de l'email?"
                )

            # Check body
            if not self._has_body_in_query(intelligence):
                return self._build_clarification_result(
                    field="body",
                    question="Quel est le contenu de l'email?"
                )

    return None  # No missing params, proceed to LLM planning
```

### Skill Guard Bypass

Early detection is **skipped** when `QueryAnalyzer` has semantically identified a skill (deterministic or non-deterministic). The guard function `_has_potential_skill_match()` in `planner_node_v3.py` simply checks the presence of `QueryIntelligence.detected_skill_name`. When set, the full planner pipeline decides — `SkillBypassStrategy` for deterministic skills, LLM planner for the rest — rather than short-circuiting to clarification.

See [Skills Integration Guide — Early Detection Guard](SKILLS_INTEGRATION.md#6-early-detection-guard) for details.

### Clarification Multi-Turn

Le système supporte des clarifications successives pour collecter tous les paramètres :

```
Turn 1: "envoie un email à ma femme"
        → Missing: subject, body
        → Ask: "Quel est le sujet?"

Turn 2: "pour son anniversaire"
        → subject ✓, Missing: body
        → Ask: "Quel est le contenu?"

Turn 3: "Joyeux anniversaire mon amour"
        → body ✓, All params complete
        → Generate plan → Execute
```

### State Keys

```python
# apps/api/src/domains/agents/constants.py

STATE_KEY_CLARIFICATION_RESPONSE = "clarification_response"  # User answer
STATE_KEY_CLARIFICATION_FIELD = "clarification_field"        # Field asked (subject, body, to)
STATE_KEY_NEEDS_REPLAN = "needs_replan"                      # Trigger replanning
STATE_KEY_SEMANTIC_VALIDATION = "semantic_validation"        # Validation result
```

### Iteration Protection

```python
# Bounds the validator <-> planner AUTO-REPLAN loop. A person's answer is
# always processed; the first lifts the counter from 0 to 1, so the plan it
# makes goes through the validator — one auto-replan of the budget
STATE_KEY_PLANNER_ITERATION = "planner_iteration"

# Max auto-replans (settings.planner_max_replans, env PLANNER_MAX_REPLANS,
# default PLANNER_MAX_REPLANS_DEFAULT in core/constants.py). At exhaustion
# a still-invalid READ-ONLY plan goes to the gate as it is; a still-invalid
# MUTATION plan is asked to the person as a clarification instead — never
# run wrong (semantic_validator_node's safety net).

# NOTE: the clarification node never increments planner_iteration; the
# planner raises it from 0 to 1 when it plans from an answer, and the
# semantic validator adds one per auto-replan
```

---

## 🔀 Clarification Node

**Fichier** : `apps/api/src/domains/agents/nodes/clarification_node.py`

Le `clarification_node` gère les interruptions HITL pour les clarifications sémantiques.

### Flow

```
semantic_validator_node
    │
    ├──▶ requires_clarification=True?
    │    ▼
    │    route_from_semantic_validator → "clarification"
    │
    ▼
clarification_node
    │
    ├──▶ Build interrupt payload
    │    • clarification_questions
    │    • semantic_issues
    │    • user_language
    │
    ├──▶ interrupt() ─────────────────────┐
    │                                      │
    │    [User sees question via SSE]      │
    │    [User responds]                   │
    │    [Frontend: Command(resume={...})] │
    │                                      │
    ◀──────────────────────────────────────┘
    │
    ├──▶ Extract clarification_response
    │
    ├──▶ Determine if confirmation-only or info clarification:
    │    • DANGEROUS_AMBIGUITY, IMPLICIT_ASSUMPTION → confirmation-only
    │    • missing_parameter, cardinality → info clarification
    │
    ▼
    Return state updates:
    • clarification_response: "user answer"
    • clarification_field: "subject"
    • needs_replan: True/False
    • plan_approved: True (if confirmation-only)
```

### Issue Type Handling

| Issue Type | Action | needs_replan | plan_approved |
|------------|--------|--------------|---------------|
| `DANGEROUS_AMBIGUITY` | User confirms | False | True |
| `IMPLICIT_ASSUMPTION` | User confirms | False | True |
| `missing_parameter` | User provides info | True | - |
| `cardinality_mismatch` | User clarifies | True | - |

### Implementation

```python
async def clarification_node(
    state: dict[str, Any],
    config: RunnableConfig | None = None,
) -> dict[str, Any]:
    """
    HITL node for semantic validation clarification.

    Interrupts execution when semantic validation detects issues
    requiring user clarification.
    """
    semantic_validation = state.get("semantic_validation")
    requires_clarification = validation_dict.get("requires_clarification", False)

    if not requires_clarification:
        return state  # No-op

    # Build interrupt payload
    interrupt_payload = {
        "action_requests": [{
            "type": "clarification",
            "clarification_questions": clarification_questions,
            "semantic_issues": semantic_issues,
        }],
        "user_language": user_language,
    }

    # Trigger interrupt - workflow pauses
    clarification_data = interrupt(interrupt_payload)

    # Extract response from Command(resume={...})
    clarification_response = clarification_data.get("clarification", "")

    # Determine if confirmation-only or needs replan
    CONFIRMATION_ONLY_ISSUES = {"dangerous_ambiguity", "implicit_assumption"}
    all_confirmation_only = all(
        issue_type in CONFIRMATION_ONLY_ISSUES
        for issue_type in [extract_issue_type(i) for i in issues]
    )

    if all_confirmation_only:
        # User confirmed, proceed to execution
        return {
            STATE_KEY_CLARIFICATION_RESPONSE: clarification_response,
            STATE_KEY_CLARIFICATION_FIELD: clarification_field,
            STATE_KEY_NEEDS_REPLAN: False,
            STATE_KEY_PLAN_APPROVED: True,
        }
    else:
        # User provided new info, regenerate plan
        return {
            STATE_KEY_CLARIFICATION_RESPONSE: clarification_response,
            STATE_KEY_CLARIFICATION_FIELD: clarification_field,
            STATE_KEY_NEEDS_REPLAN: True,
        }
```

### Routing Integration

```python
# apps/api/src/domains/agents/nodes/routing.py

def route_from_semantic_validator(state: dict) -> str:
    """Route after semantic validation (simplified: the replan budget is omitted)."""
    # Only the person's EXPLICIT confirmation skips the verdict: the router
    # resets plan_approved to None at every turn start, and None skips nothing.
    if state.get("plan_approved") is True:
        return "approval_gate"

    if state.get("needs_replan"):  # the person answered a clarification
        return "planner"

    validation = state.get("semantic_validation")

    if validation and validation.get("requires_clarification"):
        return "clarification"

    if validation and not validation.get("is_valid"):
        # Auto-replan for fixable issues
        return "planner"

    return "approval_gate"
```

> **Exécutions sans personne (routines, tickets — ADR-323)** : le
> `plan_approved=True` que `stream_chat_response(auto_approve_plan=True)`
> injecte est remis à `None` par le routeur au début du tour, avant tout
> lecteur — il est inerte depuis la v1.0.0. Une exécution sans personne en
> mode pipeline (le mode d'une exécution hors tour est ReAct par défaut)
> rencontre donc les clarifications du validateur comme un tour tapé.
> Une routine s'arrête sur la question (comptée en échec, et pour sa
> désactivation automatique) et la question attend dans la conversation,
> où la garde de l'exécuteur — qui lit l'enregistrement de la question dans
> Redis — reporte les routines suivantes tant que cet enregistrement vit
> (`HITL_PENDING_DATA_TTL_SECONDS`). Un ticket, lui, porte sa question : le
> run la déplace sur le ticket (ADR-276, lot 7). Depuis le 2026-09-05 (ADR-263)
> et jusqu'à ce changement (ADR-323), le routage ignorait le verdict pour tout
> le monde : aucune question n'était posée, à personne. Une politique propre aux exécutions
> sans personne reste à décider (proposition d'ADR-323).

---

## Telegram HITL (evolution F3)

> Depuis la phase evolution F3, les interactions HITL sont aussi disponibles via Telegram grâce à des **inline keyboards** avec boutons localisés en 6 langues.

### Types HITL et Inline Keyboards

Chaque type d'interaction HITL relève de l'une de deux catégories pour Telegram :

| Type HITL | Mode Telegram | Boutons |
|-----------|--------------|---------|
| `plan_approval` | Inline Keyboard | Approuver / Rejeter |
| `destructive_confirm` | Inline Keyboard | Confirmer / Annuler |
| `for_each_confirmation` | Inline Keyboard | Continuer / Arrêter |
| `draft_critique` | Inline Keyboard | Confirmer / Annuler |
| `tool_confirmation` | Inline Keyboard | Confirmer / Annuler |
| `clarification` | Texte libre | — (réponse texte) |
| `entity_disambiguation` | Texte libre | — (réponse texte) |
| `edit_confirmation` | Texte libre | — (déclaré, aucun producteur) |

Chaque type d'interaction déclare sa réponse — deux boutons ou du texte libre — dans `hitl_keyboard._HITL_TYPE_BUTTONS`, vérifié au démarrage (`assert_keyboard_completeness`) : un brouillon et une confirmation d'outil prennent [Confirmer] [Annuler], et un appui envoie la même décision structurée qu'un clic sur la carte du chat ; `plan_approval`, `destructive_confirm` et `edit_confirmation` n'ont aujourd'hui aucun producteur — déclarés, jamais dessinés.

Le type est celui qu'écrit l'interaction, `action_requests[0].type` de la métadonnée d'interruption (`inbound_handler.interaction_type_of`) : jusqu'à la revue 12 du lot ADR-323, une clé `type` qu'aucune interaction n'écrit était lue, et chaque question portait [Approuver] [Rejeter], une clarification comprise. La question en attente est lue là où le moteur l'écrit, la base Redis « cache » (`message_router.read_pending_question`) — les deux portes la lisaient dans la base « session » où elles prennent le verrou de tour, si bien que chaque appui répondait « question expirée » ; une réponse tapée reprenait bien le graphe (le checkpoint le décide), mais laissait la question enregistrée jusqu'à son expiration. Elle est lue à plat, comme le chat la lit (`HITLStore.get_pending`), et la réponse reprend le run où la question a été posée (`run_id`) : le canal cherchait une clé `original_run_id` que personne n'écrit, et chaque réponse repartait sous un run neuf — ses jetons, sa ligne du registre des décisions et les marqueurs de son archive séparés du tour auquel elle répondait.

La question envoyée est celle que le moteur diffuse — les morceaux `hitl_question_token`, et le `generated_question` de `hitl_interrupt_complete`, qui l'emporte — et le flux est lu jusqu'à son terme : sa queue enregistre la question en attente et commite les jetons du tour. Jusqu'à la revue 14 du lot ADR-323, le canal cherchait la question dans les morceaux `token` (elle partait vide, refusée par Telegram) et quittait le flux avant l'enregistrement : aucune question posée sur Telegram n'était enregistrée, aucun appui ne pouvait y répondre.

### Callback Data Format

```
hitl:{action}:{conversation_id}:{empreinte}
```

L'empreinte nomme la question à laquelle répond le bouton : les huit premiers chiffres hexadécimaux du SHA-256 de son `message_id` (`hitl_keyboard.question_fingerprint`) — le `message_id` entier ne tient pas dans les 64 octets d'un `callback_data` à côté de l'identifiant de conversation. Un appui ne reprend la question en attente que si l'empreinte est la sienne : un clavier resté sous une question précédente répondait à celle qui attend. Un bouton dessiné avant les empreintes (`hitl:{action}:{conversation_id}`) se lit avec une empreinte vide et reçoit « question expirée ».

Exemples :
- `hitl:confirm:550e8400-e29b-41d4-a716-446655440000:0a1b2c3d`
- `hitl:cancel:550e8400-e29b-41d4-a716-446655440000:0a1b2c3d`

### Boutons Localisés (6 langues)

```python
# infrastructure/channels/telegram/hitl_keyboard.py
HITL_BUTTON_LABELS = {
    "approve":  {"fr": "Approuver",  "en": "Approve",  "es": "Aprobar",  ...},
    "reject":   {"fr": "Rejeter",    "en": "Reject",   "es": "Rechazar", ...},
    "confirm":  {"fr": "Confirmer",  "en": "Confirm",  "es": "Confirmar", ...},
    "cancel":   {"fr": "Annuler",    "en": "Cancel",   "es": "Cancelar", ...},
    "continue": {"fr": "Continuer",  "en": "Continue", "es": "Continuar", ...},
    "stop":     {"fr": "Arrêter",    "en": "Stop",     "es": "Detener",  ...},
}
```

### Flow Telegram HITL

```
1. Une interaction interrompt le graphe (brouillon, confirmation d'outil,
   boucle FOR_EACH, clarification…)
2. Le moteur diffuse hitl_interrupt_metadata, la question (hitl_question_token),
   puis hitl_interrupt_complete ; la queue du flux enregistre la question en
   attente (HITLStore, base « cache »)
3. InboundMessageHandler lit le flux jusqu'à son terme, puis envoie la question
   avec le clavier de son type (build_hitl_keyboard, empreinte dans chaque bouton)
4. L'utilisateur appuie → Telegram envoie callback_query
5. parse_hitl_callback_data() → HitlPress(action, conversation_id, empreinte)
6. Sous le verrou de tour, la question en attente doit être celle du bouton
   (conversation de la personne + empreinte), sinon « question expirée »
7. Clavier retiré, texte conservé (remove_keyboard) ; reprise par
   InboundMessageHandler.handle(hitl_decision={message_id, action}) →
   build_structured_decision, sans modèle, comme un clic sur la carte du chat
8. Le graphe reprend depuis le checkpoint ; la réponse du tour dit ce que la
   décision a fait
```

> Voir [CHANNELS_INTEGRATION.md](./CHANNELS_INTEGRATION.md) pour l'architecture complète du module channels.

---

## 📊 HITL Services Summary

| Service | Purpose |
|---------|---------|
| ~~hitl_orchestrator.py~~ | **SUPPRIMÉ (ADR-107)** — ghost service jamais câblé (cf. §ADR-107 plus haut). La coordination HITL passe par `hitl_classifier.py` + le contrat de resume, pas par un orchestrateur central. |
| hitl_classifier.py | User response classification (action-type derivation extracted to `hitl/action_taxonomy.py` — ADR-153) |
| hitl/action_taxonomy.py | Tool name → action type announced to the classifier, + few-shot coverage assert |
| question_generator.py | LLM question generation |
| resumption_strategies.py | **Plan resumption logic** |
| draft_modifier.py | Draft editing during HITL (v1.11.4: recipient override post-processing, debug logging) |
| validator.py | HITL security validation |
| schema_validator.py | Schema compliance |
| parameter_enrichment.py | Parameter enrichment |
| registry.py | HITL interaction registry |
| hitl_keyboard.py | Telegram inline keyboards (evolution F3) |

---

**HITL.md** - Version 2.3 - v1.14.5 - April 2026

*Human-in-the-Loop Plan-Level Approval System with Destructive Confirm + Unified Schemas + Telegram Inline Keyboards + Approval Gate Passthrough + Action-Specific Titles*
