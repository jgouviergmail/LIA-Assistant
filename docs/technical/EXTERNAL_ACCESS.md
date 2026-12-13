# External access — the person's own devices, in plain text

The person's own devices and programs talk to their assistant from outside the app: an iPhone
Shortcut started by Siri, an Android automation app, an ESP32, the server side of a website. A
request is the person's chat message; the answer comes back as plain text. Decision:
[ADR-420](../architecture/ADR-420-External-Access-Speaks-As-The-Person-In-Plain-Text.md). The
integration guides, in six languages, are in the app (Settings › External access › guide), with
this instance's address and waits written in from the server's view, and in
`apps/web/src/data/guides/external-access.*.md`.

## Switches

- `EXTERNAL_ACCESS_ENABLED` (off by default) mounts the routes; the operator's capability
  `external_access` (Administration › capabilities, ADR-280) opens or closes the door at run time,
  and the person's own switch (Settings › External access) is off until they turn it on.
- A closed door keeps the keys: they stay listed, and can be revoked.
- `ACT_AUTHORIZATIONS_ENABLED` also governs the `full` level: off, a Complete key asks as a Standard
  one does.

The limits are settings, read from `apps/api/src/core/config/external_access.py` and documented in
`.env.example`: the waits (`EXTERNAL_ACCESS_DEFAULT_WAIT_SECONDS`, `EXTERNAL_ACCESS_MAX_WAIT_SECONDS`),
the rate windows (`EXTERNAL_ACCESS_REQUESTS_PER_MINUTE_PER_KEY`, `…_PER_DAY_PER_KEY`,
`…_PER_MINUTE_PER_USER`), the keys per account (`EXTERNAL_ACCESS_MAX_KEYS_PER_USER`), the body size
(`EXTERNAL_ACCESS_MAX_BODY_BYTES`) and the lifetimes of a handle and an idempotency key.

## The device door

Routes under `{API_URL}{API_PREFIX}/assistant` (`domains/external_access/router.py`):

| Route | What it does |
|---|---|
| `POST /messages` | sends the body as the person's message |
| `GET /requests/{handle}?wait=` | where a request stands, waiting while it runs |
| `GET /requests/latest?wait=` | the same, for the latest request of this key (a device that cannot read headers) |
| `DELETE /requests/{handle}` | stops a request, as the app's Stop does |

- **Authentication**: `Authorization: Bearer lak_…`, or the bare key. Any bad key answers the same
  401 with `WWW-Authenticate: Bearer` (`authentication.py`); the last use is stamped at most once a
  minute.
- **Body**: plain text (`Content-Type: text/plain`, or none); JSON and forms answer 415. The body is
  read bounded.
- **Query**: `discussion`, `create`, `wait`, `mode`, `lat`, `lon`, `accuracy` on `POST`, `wait` on
  `GET`; any other parameter answers 422 naming it.
- **Answer**: always `text/plain; charset=utf-8`, in the person's language. The status in
  `X-LIA-Status`, the handle in `X-LIA-Request`, a failure's code in `X-LIA-Error`, and
  `Retry-After` / `Location` where useful (`text_rendering.py`).

| Status | HTTP | Meaning |
|---|---|---|
| `answered` | 200 | the answer |
| `question` | 200 | LIA asks; for a confirmation, the last line is the app's link |
| `failed`, `unknown` | 200 | what happened, with its code |
| `running` | 202 | still working: ask again with the handle or `latest` |
| `busy`, `question_pending` | 409 | another turn runs, or a confirmation waits in the app |
| `refused` | 429 | a ceiling: `usage_limit_exceeded` or `instance_budget_exhausted` |
| `error` | 4xx, 503 | a refusal before any turn, by its code (`errors.py`) |

The failure vocabulary is closed (`observation.py`): `interrupted`, `not_started`,
`discussion_reset`, `recovering`, `no_answer_recorded`, `end_not_declared`, `not_found`, `failed`,
and the two ceiling codes. An engine's exception name never reaches a device.
`apps/api/tests/unit/domains/external_access/test_integration_guide.py` holds the six guides to
every code, status, parameter, header and route the door has.

## How a request runs

1. `authenticate_key` → `ExternalPrincipal` (account, key, level, « concise answers », language,
   zone).
2. `require_external_admission` (`admission.py`): the per-key and per-account rate windows in Redis,
   which fail closed (503, `Retry-After`), then the account's and the instance's ceilings.
3. `discussions.py` resolves the discussion: Main, an id, an exact name (NFKC + casefold; an
   ambiguous name answers 409 with the candidates), or a new annex with `create=1`.
4. `ExternalTurnService.submit` (`turns.py`) runs the turn as the person's own
   (`infrastructure/scheduler/external_turn_run.py`: `spoken_by_person`, one attempt, cancellable),
   waits up to `wait`, and answers from the run's result, or `running` with a sealed handle
   (`handles.py`: Fernet, bound to the key, with a lifetime). The latest admitted handle of each
   key is kept for `GET /requests/latest` (`latest.py`).
5. An `Idempotency-Key` (`idempotency.py`) makes a retry with the same message observe the first
   request; another message under the same key answers 409.
6. `observe` derives the status from the execution and the archive (`observation.py`), never from
   a copy.

The turn's surface: `answer_surface_ctx` is `EXTERNAL`, so no card is drawn, and the response
prompt carries the `AnswerSurface` section (`prompts/v1/response_context_sections.txt`), whose value
is the surface's line (`prompts/v1/answer_surface_lines.txt`): `external`, or `external_concise`
for a key whose « concise answers » option is on. The chat and Telegram are unchanged.

« Concise answers » reach the acts too (ADR-420 amendment 2026-12-11 (b)), whose words are the
renderer's, never the response model's:

- A confirmation waiting in the app reads as one line: « À confirmer dans LIA : » followed by each
  act's draft summary (`external_access/concise.py`, the drafts from `core/hitl_question.drafts_asked`),
  up to `EXTERNAL_ACCESS_CONCISE_DRAFTS_NAMED`, then their count. The text carries no card and no
  link; the view keeps `confirm_url`. The question archived for the app keeps its whole card.
- When an act's card is the answer, the result is one line: « Fait : » and the act's summary
  (`CardSurface.CONCISE`, from `access_scope.concise_answers`). The model reads the whole account
  through the message's model view.
- A clarification is said whole. An act confirmed in the app answers in the app's form: a device that
  asks for the rest afterwards reads that card flattened.

## Levels

- `read`: the turn's catalogue offers no tool that acts (`services/turn_catalogue.py`,
  `access_scope.reads_only`).
- `standard`: acts as in the app; every confirmation waits in the app. A device's words never
  waive a card (`nodes/draft_standing.py`).
- `full`: a dispensable draft is answered before its card by the key (`authority/standing.py`,
  `_key_approval`), for the acts `authority/external_keys.py` names, and filed in the register
  under `external_key_authorization`. Everything the act registry never dispenses still asks in the
  app. The settings screen lists what a Complete key dispenses on this instance
  (`ExternalAccessView.full_dispenses`) in a second step before a key is made or raised to it.

## Data

- `external_access_grants`: one row per key (its encrypted label, level, « concise answers »,
  last use, revocation), owned by the account (`ON DELETE CASCADE`).
- `external_access_tokens`: the SHA-256 digest of each secret and its first characters; a rotation
  revokes the previous one.
- `users.external_access_preferences`: the person's switch.
- The archive: every row a device's turn writes carries `{"external_access": {"grant_id", "kind"}}`.

The account deletion purges tokens then grants; the account export lists the keys, never a secret.

## Observability

- Metrics (`infrastructure/observability/metrics_external_access.py`), exported at zero:
  `external_access_requests_total{route,status}`, `external_access_refusals_total{code}`,
  `external_access_keys_total{event}`, `external_access_dispensed_total{act}`.
- Dashboard: the « External access » row of `12-channels.json`.
- Alert `ExternalAccessAuthRefusalsHigh` (`alerts-core.yml.template`), its runbook
  `docs/runbooks/alerts/ExternalAccessAuthRefusalsHigh.md` and its evidence recipe (ADR-266).
- Logs carry ids, codes and counts; never a key, a label, a message or an answer (ADR-317).

## Provider calls (ADR-414)

A request costs the chat turn it starts. An observation, `latest`, the settings screen and the key
lifecycle call no provider.

## Tests

- Unit: `apps/api/tests/unit/domains/external_access/` (door, statuses, handles, guides),
  `tests/unit/domains/agents/authority/test_external_key_approval.py` (the `full` level).
- Integration (PostgreSQL, Redis): `apps/api/tests/integration/domains/external_access/` (keys,
  entry door, discussions, idempotency, turn flow, run rows, the register's kind).
- Web: `apps/web/src/components/settings/__tests__/ExternalAccess*.test.tsx`, the guide's route.

## S5 — plain text keeps the facts

The bench `apps/api/scripts/external_access/measure_plain_surface.py` runs the corpus
`apps/api/tests/fixtures/external_access/plain_surface_corpus.json` through the real path on dev,
in five surface variants, and reports the share of asked facts the device's text states and the
response node's output tokens.

Measured on 2026-12-11 on the dev stack, with the proof account (65 real turns, about 0.003 € each;
`scripts/external_access/measure_plain_surface.py`, corpus of 13 requests and 22 facts: seeded
reminders, calculations, dates):

| Variant | Facts stated | Answered | Response tokens | Characters |
|---|---|---|---|---|
| the chat's cards, stripped to text | 22/22 | 13/13 | 1,866 | 3,445 |
| plain text, no `AnswerSurface` section | 22/22 | 13/13 | 2,250 | 3,492 |
| the section before `user_query` | 22/22 | 13/13 | 2,182 | 3,057 |
| **the section after `user_query` (shipped)** | **22/22** | **13/13** | **2,208** | **3,435** |
| shipped, with « concise answers » | 22/22 | 13/13 | 1,861 | about 1,790 |

- Every variant states every fact: the placement of the section changes neither completeness nor
  tokens beyond noise (under 3 % on 13 requests), so it stays where it ships, last.
- « Concise answers » halves the text (about −48 % characters, −16 % response tokens against the
  shipped variant) and drops no fact asked for; the personality's voice stays.
- One concise turn first failed on the model provider's connection (`APIConnectionError`); the
  device read `failed` from the closed vocabulary, and the turn replayed alone answered 2/2. The
  table counts the replay.
- Limit of the corpus: no calendar or mail data (the proof account has no such connector), so the
  « cards stripped » variant was not stressed where a card carries what the prose omits; the
  shipped design draws no card for a device at all.
