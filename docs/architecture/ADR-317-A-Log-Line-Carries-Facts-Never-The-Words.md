# ADR-317 — A log line carries facts, never the person's words

**Status**: accepted — 2026-09-24 (owner request: « il faut traiter les deux sujets car nous devons être conforme RGPD » — the repository's SQL error logging, and every log line above DEBUG that carried personal content)
**Amends**: [ADR-027](ADR-027-Structured-Logging.md) (structured logging), [ADR-095](ADR-095-Systemic-Guards-Wave2-Audit.md) (the level-sensitive content net), SEC-012 (credentials in URLs), [ADR-303](ADR-303-Tool-Failure-Restitution.md) (classify by structure, never by words), [ADR-266](ADR-266-Diagnosis-Evidence-At-Diagnosis-Time-And-Exact-Str-Embedding-Inputs.md) (the evidence pack is sanitised)

## Context

CLAUDE.md has always said « no PII at INFO level: names, emails, GPS coordinates,
memory/journal content, message bodies ». The PII filter enforced it by field NAME
(`CONTENT_FIELD_NAMES`), and a name is a convention. Everything below was measured
before anything changed.

**Every log call of `src` above DEBUG, read value by value (2026-09-24)**: 438 values
carried the person's words or text cut from them — search queries (`query=` alone on
43 lines), interest topics on 35 (health included), a conversation excerpt of 500
characters, a draft's modification instructions, the typed answer to a clarification,
the model's reasoning about the person's context, a script's stdout and stderr, the
names of contacts, labels, files, folders and knowledge spaces, the URLs the person
browsed, GPS coordinates (`geocoded_lat`/`geocoded_lon` at INFO), CardDAV responses
logged up to 2,000 characters (address-book XML), a merged memory's content.

**Database errors (dev database, a temporary table, the value « Jean Dupont »)**:
`BaseRepository` logged `error=str(e)` at ERROR in six methods, and `str(e)` of a
PostgreSQL failure quotes the row:

- SQLAlchemy appends `[parameters: ('Jean Dupont', 'jean.dupont@example.org')]`;
- `hide_parameters=True` removes that line and NOTHING else;
- PostgreSQL's `DETAIL` names the duplicated key (`Key (name)=(Jean Dupont) already
  exists.`) or prints the whole failing row (`Failing row contains (Marie Curie, null).`);
- asyncpg quotes a parameter it cannot encode (`invalid input for query argument $1:
  'Jean Dupont'`), a refused cast quotes its input, psycopg (the LangGraph checkpointer
  and store) adds `CONTEXT:  JSON data, line 1: {"a": "Jean Dupont"`;
- every traceback of such an error carries all of it: `format_exc_info` renders the
  traceback before the PII filter runs.

The metric label `db_query_errors_total{error_type}` was decided by words of the
message (`"deadlock" in str(e).lower()`), which also filed every data or syntax error
as a CONNECTION error. And Pydantic's `str(ValidationError)` carries `input_value=`.

**Two holes in the filter itself**: `filename` sat in `STRUCTLOG_META_FIELDS` (the
bypass list for the log envelope) although no processor of the chain adds call-site
parameters — so an attachment's name, and an address inside it, escaped every rule; and
provider keys carried in a query string (`?key=AIza…` for Google Maps Platform,
`?appid=…` for OpenWeatherMap) were not masked while an httpx status error renders the
full request URL.

## Decision

1. **At the source, a database failure is reported by its facts.** Every engine is
   built with `hide_parameters=True` (guard `test_sql_parameters_hidden_guard.py`, which
   reads the literal at each construction). `infrastructure/database/errors.py` reads
   the driver's ATTRIBUTES — asyncpg's `constraint_name`/`table_name`/`column_name`,
   psycopg's `diag` — into `database_error_fields` (driver class, SQLSTATE, constraint,
   table, column) and decides the metric label by SQLSTATE in
   `classify_database_error` (a message never decides). `BaseRepository` reports through
   ONE helper (`_report_query_error`, six copies before) and `database_session_error`
   logs the same facts.
2. **The net withholds what a line QUOTES, above DEBUG.** `observability/quoted_content.py`
   recognises the fixed layouts of the texts that quote rejected data — PostgreSQL's
   `DETAIL` and `CONTEXT` fields (to the next field — a failing row can span lines — or
   to the junction Python writes between chained exceptions, whose frames must survive),
   SQLAlchemy's `[parameters: …]`, asyncpg's query-argument message, the PostgreSQL
   message families that end by quoting their input, Pydantic's `input_value=` (to the
   LAST marker of the line: a value can forge one) — and replaces the quotation alone:
   the constraint, the table, the statement and the error class stay. It also
   recognises jsonschema's `Failed validating` / `On instance` layout used by
   MCP: the header, schema dump (examples/defaults included), instance dump and
   dynamic paths are withheld. The standard validator keyword and exception class
   remain, including inside decorated `ExceptionGroup` tracebacks. User MCP failures
   retain one operation-level `user_mcp_tool_error` warning; transport unwinding and
   the ReAct wrapper's duplicate diagnostics stay at DEBUG.
   The PII filter applies it to every string value, the rendered traceback included, and to foreign
   stdlib messages. Free-text query parameters (`q`, `query`, `$search`, `srsearch`,
   `input`, `address`, …) are withheld above DEBUG; provider keys (`key`, `appid`) are
   masked at every level, like any credential. The content names grew, but a name
   joins only when NO line used it for anything else; content SUFFIXES (`*_preview`,
   `*_query`, `*_content`, `*_text`, …) redact text and lists only, so a flag, a length
   or a configuration dict sharing the suffix survives. `STRUCTLOG_META_FIELDS` holds
   the four envelope fields the chain writes and no caller does (`event`, `logger`,
   `level`, `timestamp`).
3. **At the call sites, the 438 values became facts**: a length, a count, an
   identifier, a URL's host (security and navigation events — `url_host`, which never
   raises: several of those lines handle a URL that failed to parse), or the line moved
   to DEBUG. An output the code could not parse is reported by `log_unreadable_text`
   (`observability/log_facts.py`): its length at the caller's level, its words on
   a DEBUG line of their own. The plan validator's debug context no longer holds the
   value it refused, and five exception messages stopped quoting the value the model
   had sent (it knows it): a filter value, an e-mail address, a date, an attachment's
   name, a location.
4. **The guard reads the value, not its name** (`test_log_content_guard.py`, AST over
   `src`): a value above DEBUG is refused when it is a PREVIEW (a slice of anything but
   an identifier) or DERIVED from content (its leaf names are content words; the LAST
   word decides — `query_length` is a length, `detection_query` a query); the field
   name counts only when the value is not already metadata, and a bare `name=` must say
   whose name it is. What an exception's text quotes is the net's (point 2), not the
   guard's. Twenty-six values are ALLOWED with a written reason — a numeric bound, the
   system FAQ space's code-constant name, an administrator's instance setting, an
   address the operator configured, a vendor's refusal text, a media type — and an
   allowance that no longer matches a line fails the build.

DEBUG keeps the words: « contents at DEBUG or redacted » is the policy (CLAUDE.md), and
a developer reproducing a failure needs them.

## Consequences

- Loki keeps what operates the system: counts, identifiers, codes, hosts, SQLSTATEs,
  constraint names. The diagnosis evidence pack (ADR-266) runs the same quotation rules
  over the lines it reads back.
- `db_query_errors_total{error_type}`: a data or syntax error is now `unknown`, a pool
  exhaustion `connection_error`.
- **What this does not cover, stated rather than implied**: our own exception messages
  in general (30 `raise` sites interpolate a value; the five personal ones were fixed,
  the others quote code identifiers or configuration); vendor error texts outside the
  recognised layouts; an operator raising `LOG_LEVEL` to DEBUG in production gets the
  words (the policy's own exception); and the lines already stored in Loki keep what
  they carried until the retention expires — this change purges nothing.

## Amendment — 2026-09-25: the history, the other containers, a fact under a content name

Owner request, the day after the decision shipped. Three gaps it left, each measured.

1. **The history.** Two delete requests on the production Loki's compactor
   (`deletion_mode: filter-and-delete`): every line of the API container written before
   the corrected image started (2026-09-25T03:42:17Z), and every line of the web
   container carrying `token=` (point 2). A deleted line leaves the query results as
   soon as the request is accepted — measured on a control window: the last hour before
   the fix went from 1,811 lines to 0, the hour after it kept its 2,548, the web lines
   went from 322 to 0 — and is erased physically after the 24-hour cancel period and the
   next compaction (the request's status turns `processed`). The deploy had recreated
   both containers, so Docker's own `json-file` logs of the old ones went with them. The
   development Loki was not purged; its seven-day retention ages it out. Procedure:
   `docs/technical/PII_LOGGING_SECURITY.md` § « Purge de l'historique Loki ».
2. **The other containers.** The filter protects the API's lines only. While the API
   restarted, Next.js logged « Failed to proxy <url> » with the proxied request's whole
   query string — the Pub/Sub webhook's `?token=` on 322 lines in a week, and an OAuth
   callback's `code`/`state` or a search's `q` would have followed the same road.
   Promtail now masks the SAME query parameters on every line before Loki: credentials
   and coordinates always, search text above DEBUG (a line with no level counts as
   above). Two lists in two languages drift, so
   `test_promtail_query_redaction_guard.py` holds the Promtail names equal to the
   filter's tuples and runs the expressions against `sanitize_url_query` over a corpus.
   One divergence is deliberate: Promtail reads the API's lines JSON-escaped, so its
   value also stops at a backslash — eating the `\` of an escaped quote broke the line's
   JSON in the first draft, caught before it shipped. The pipeline was run by
   Promtail 3.2.1 itself (`-dry-run -stdin`) before it was trusted.
3. **A fact under a content name.** The net withheld EVERYTHING under an exact content
   name. The semantic type registry's census (`by_category`) read its `location` and
   `content` counts as `[REDACTED]`, twelve voice-session lines lost the only identifier
   they carried (`origin=`, the name of a route's start), the push relay its bundle id
   (`topic=`). A count, a flag or an absence now passes under a content name — except a
   coordinate name, whose numbers ARE the content (`lng`, Google's spelling, joins
   them); a float, a text or a container stays withheld. The call sites name their facts
   (`origin_id=`, `bundle_id=`), and the reverse rule of the guard
   (`test_no_fact_is_logged_under_a_name_the_filter_withholds`) asks the filter itself
   whether it would withhold a fact a log call passes. It reads exact names only: a
   suffix withholds text alone, and whether a value is text is not something an AST says.

## Amendment — 2026-10-13: the deployment's own keys, a quoted credential, an Amex number

The free-text token pattern knew Stripe, GitHub and JWT. It did not know the
keys LIA itself runs on: an OpenAI key (`sk-`, `sk-proj-`), an Anthropic key
(`sk-ant-`), a Google API key (`AIza` + 35) or OAuth access token (`ya29.`)
quoted in a provider's error text reached the log whole. So did a `Bearer`
credential echoed with its request headers, and an `api_key` value inside a
JSON body quoted by an exception. They are now redacted, the bearer scheme
kept. The module docstring promised Luhn-checked Amex masking that did not
exist: 15 digits grouped 4-6-5 starting 34/37 are now masked **when the Luhn
check passes** (fifteen digits are also order numbers), while the 16-digit
masking stays unconditional. The docstring's « passport, driver license
detection », which never existed either, now says what does: SSN by field name.

The e-mail pattern is now linear too (ADR-326): its local part is bounded to 64
characters (RFC 5321). Unbounded, a try at every word boundary re-read the rest
of the run — 40 000 characters of `a.b+c-` took 4.5 s, on every log line.

Guards: `TestProviderKeysCardsAndTheirLookalikes` (`test_pii_filter.py`), a
false-positive corpus included — its key literals are split so that no full
key sits in the repository — and `test_the_filter_stays_linear_on_hostile_input`.

## Amendment — 2026-10-15: HTTP refusals carry facts, transport failures keep their category

Recorded HTTP transports reproduced provider prose in public failures from
API-key connectors, Places, reverse geocoding, Routes and telephony. Their
exceptions now retain HTTP status and structured refusal categories without
quoting the body. Geocoding JSON refusals accept only the
[documented status vocabulary](https://developers.google.com/maps/documentation/geocoding/guides-v3/requests-geocoding#StatusCodes);
an unknown or malformed status becomes `UNKNOWN_ERROR`. Original body and
transport details remain DEBUG diagnostics under the existing logging policy.

The nine excerpt allowances in `test_vendor_body_excerpt_guard.py` are gone.
The telephony operational-log exception is gone too: a declined call stores
`initiate_rejected`, never the provider's message. Retry exhaustion retains its
original exception for classification but publishes only its type. A telephony
read/write failure remains an HTTP transport failure, with one request attempt:
an absent response cannot become a synthetic HTTP refusal and close a call
whose outcome may be uncertain. These are simulated transport proofs, with no
paid provider request. The excerpt guard still does not detect whole-body
interpolation; it is one instrument alongside behavioral tests and source review.

## Amendment — 2026-12-09: a metric label keeps route words, by their shape

The `operation` label of `connector_api_requests_total` and `connector_api_duration_seconds`
(`connectors/clients/operation_label.py`) masked a resource only when it looked like one (an
address, a UUID, digits, hex, a long token). Prometheus showed what passed, read-only in
production on 2026-12-09: `GET /users/me/labels/Label_102` and fifteen siblings (one series per
Gmail label and per account) and `GET /files/0APwavCP9TCjVUk9PVA` (a 19-character Drive id). The
code also left the forms that glue a resource to its route: `c123:updateContact` (People), a
sheet's range (`values/Budget:append`), OneDrive's `search(q='…')` (the person's words) and its
path addressing `:/a/b:` (file names).

A segment is now kept only when it is a route word — letters alone, as an API names a
collection, an action or a well-known resource (`labels`, `batchModify`, `INBOX`, `$value`), and
the literal `@me` —, everything else being a resource (`{id}` beside the existing placeholders).
A resource glued to an action keeps the action, a call keeps its name (`search({args})`), path
addressing becomes `:/{path}:`, and the segment after `values` is always a name. No dashboard
or rule read the leaked values. Evidence: `test_operation_label.py` (each prod case and each
glued form; route words unchanged).

## Amendment — 2026-12-26: the web server withholds the query string itself

The mask of 2026-09-25 sits in the collector: Loki is clean, the container's own log is not.
Measured read-only in production on 2026-12-26: 45 lines of `docker logs lia-web-prod` carried
the Pub/Sub webhook's token in clear, all within 41 seconds of the container's first minute,
when the web answered and the API did not yet; over the seven days Loki keeps, 85 lines carried `token=`
and all 85 read `[REDACTED]`. Docker keeps the container's log until it is recreated, and
whoever reads it (an operator, the operations CLI) reads the secret.

The web server now withholds it where it is written: `src/instrumentation.ts`, which Next runs
before it accepts a request, wraps the process's two output streams with
`lib/server-log-redaction.ts`. The WHOLE query string of a URL becomes `?[REDACTED]`, with no
list of names: the filter and the collector already hold one each, a third would drift, and the
path is what a proxy failure is diagnosed with. The seam is the stream because Next, React and
Node all end there. What it does not cover: a crash report Node writes to the descriptor itself.
The collector's mask stays, for every other container.

Proof: `lib/__tests__/server-log-redaction.test.ts`, and the pinned Next in a standalone build
with the API down: one leaked line without the module, none with it.
