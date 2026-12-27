# Conversational application commands

LIA exposes reviewed application operations through the same agent catalogue,
confirmation and effect-accounting seams as its other native tools. The
[operation registry](../../apps/api/src/domains/agents/application/registry.py)
and [native declarations](../../apps/api/src/domains/agents/application/native_operations.py)
are the authority for available operations; the design inventory describes scope
and is not an independent runtime permission list.

See [ADR-339](../architecture/ADR-339-Application-Commands-With-Current-Authority-And-Secure-Continuations.md)
for the architectural decision and
the [source-based design](../superpowers/specs/2026-10-06-lia-application-tools-design.md)
for the feature matrix and integration history.

## Reviewed capabilities

`ApplicationOperationSpec` declares an operation ID, model-facing tool name,
settings/resource sections, strict input/output models, operation kind and
required capabilities. Kinds are read, action, device and secure handoff.
Administrative operations require fresh administrator authority. The current
actor is loaded from the database; identifiers supplied by a model never grant
another person's authority.

The [preference vocabulary](../../apps/api/src/domains/agents/application/preference_fields.py)
declares each shared user-schema field's reviewed surface and writability.
Adding a user field requires declaring its owner. Private authentication input
belongs in its secure form, not a widened model-visible preference schema.

Knowledge-space metadata includes the owner's favorite preference. The existing
space update command previews and writes its absolute state through the same
source service as the space list. Favoriting does not activate retrieval; an
intervening preference change invalidates a pending exact approval.

## MCP confirmation settings

The conversational write path can strengthen MCP confirmations only: the account
preference accepts `true`, while the personal-server card may require confirmation
or mark named tools as “always ask”. Both proposal and execution compare the
candidate against the current effective behavior; a driver change that removes
questions is refused too. The behavior computation is shared with the settings
page, rather than inferred from one stored field.

Reducing confirmations, including a per-tool “never ask”, belongs to **Settings ›
MCP Servers**, where the person sees which questions the candidate removes. The
assistant cannot set or widen a routine's pre-approved servers. See
[ADR-368](../architecture/ADR-368-The-Person-Decides-When-LIA-Asks-Before-An-MCP-Tool.md)
and [MCP integration](MCP_INTEGRATION.md) for the resolution and suspension rules.

## Preparation, execution and continuation

```mermaid
flowchart LR
    A[Reviewed request operation] --> B[Fresh authority and capability checks]
    B --> C[Canonical before and after draft]
    C --> D[Human approval of exact draft]
    D --> E[Strict effect gate and fenced command claim]
    E --> F[Source service with current authority]
    F --> G[Explicit committed outcome]
    F --> H[Waiting browser interaction]
    H --> I[Bound authenticated continuation]
    I --> F
```

The [draft contract](../../apps/api/src/domains/agents/application/draft_models.py)
binds command/actor/operation, schema version/fingerprint, canonical intent,
before/after values, expected digest and expiry. Execution validates that exact
approved content against the persisted command and current declaration.

How long an approval holds is written in ONE place, the
[draft's preparation](../../apps/api/src/domains/agents/application/action_preparation.py):
`APPLICATION_COMMAND_TTL_SECONDS`, or at least the wait of the question that asks for it when the
person answers by e-mail (an act a reply can finish, never a private form or an upload). An act
that loses its meaning earlier lowers that end where it is prepared, so that its card says it: a
reminder created or moved ends with its first occurrence, a download with its archive. An answer
that comes later is refused as `EXPIRED`, never as a change nobody made.

What the person approves is read on the card its operation declares
([ADR-410](../architecture/ADR-410-Every-Application-Operation-Declares-Its-Card.md),
[`application/cards/`](../../apps/api/src/domains/agents/application/cards/)): the facts in the
screens' own words, a short note for what no row shows, the approval's validity as its foot —
never the envelope itself. The boot refuses an operation that can ask with no card
([`completeness.py`](../../apps/api/src/domains/agents/application/cards/completeness.py)); the
result is the same card closed by its outcome, with what a successful act returned as its view
declares it.
The [availability guard](../../apps/api/src/domains/agents/application/availability.py)
reads the persisted platform capability rather than an outage-tolerant default.
An operator switch or authority failure cannot be bypassed by a cached draft.

[Command storage](../../apps/api/src/domains/agents/application/command_models.py)
keeps encrypted content, result and origin binding, plus finite phases, digest,
expiry and claim token. The repository conditions reads and changes on owner
and phase. Claim-token fencing prevents stale completion from closing a different
attempt. It does not make an external provider's outcome knowable after a lost
response.

The [authenticated router](../../apps/api/src/domains/agents/application/command_router.py)
uses the `/application-commands` prefix below the API version prefix. Browser
origin comes from the actual session cookie and trusted addressed-device header.
Private form, OAuth, upload/download and device operations use their declared
continuation family. The model does not receive credentials or microphone
permission. A recording command requires the browser's own explicit device path.
The [secure continuation](../../apps/api/src/domains/agents/application/secure_continuation.py)
retains original approval, current permission checks and bounded expiry.
Completion uncertainty is observed, not automatically retried as a new mutation.

## Outcome and UI synchronization

The [outcome model](../../apps/api/src/domains/agents/application/outcomes.py)
permits completed success only for `phase=committed` with `committed=true`.
`waiting` carries a pending interaction; `pending`, `claimed` and `resuming`
are command states rather than completed execution results. A form being opened,
a proposed change or a successful request submission is not sufficient evidence
that its awaiting operation committed.

The [state-change publisher](../../apps/api/src/domains/agents/application/state_changes.py)
addresses versioned invalidation hints to the owning account. It publishes
resource names and changed-field identities, not new preference values.
The [frontend schema](../../apps/web/src/types/application-state.ts) validates
the envelope, and
[resource synchronization](../../apps/web/src/hooks/useApplicationResourceSync.ts)
refreshes existing authenticated queries. Source setters and write receipts
retain their own compare-and-set, consent and cache behavior.

## Extension and verification

Add a reviewed declaration and typed schemas, source-service reads/writes,
canonical preparation, authority and continuation contracts, finite outcomes,
and relevant resource invalidation. Do not infer permissions from route
discovery or from decrypted payloads. Do not add a second unconfirmed tool path
to the same conversational mutation.

Test absent/changed approval, role/owner changes, disabled capability, expiry,
schema drift, canonical digest mismatch, replay/claim races and conflicts.
For browser interactions, also test origin/device mismatch, cancellation, late
completion and command observation after a lost response. Frontend tests must
exercise hydration and source-query refresh rather than announcing a local
optimistic value as committed state.

The application suites are under
[`tests/unit/domains/agents/application`](../../apps/api/tests/unit/domains/agents/application).
Strict claim and explicit outcome tests establish local boundaries; device,
provider and real-browser qualification remains separately reported. This guide
does not assert regulatory certification or universal external exactly-once
execution.
