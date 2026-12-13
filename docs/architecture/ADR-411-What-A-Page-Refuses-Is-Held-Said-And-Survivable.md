# ADR-411: What a page refuses of its server's answer is held, said and survivable

**Status:** Accepted, 2026-12-08. Owner request of 2026-12-08: a production defect read in the
logs, then « is this generic, and where else can the same thing happen? ».

Runbook: [WebAnswerRefused](../runbooks/alerts/WebAnswerRefused.md).
Applies [ADR-184](ADR-184-Published-Bounds-And-Non-Prescriptive-Verdicts.md) to the page (a
constraint enforced on a value is held to whoever produces the value) and
[ADR-303](ADR-303-Tool-Failure-Restitution.md) to a failure only a browser sees. Amends
[ADR-206](ADR-206-A-Primitive-Owns-Its-Contract.md) (the read door decodes),
[ADR-320](ADR-320-The-Chat-Follows-The-Server-Without-A-Reload.md) (the channel's notices have
one vocabulary) and [ADR-185](ADR-185-Exact-CRM-Counts-And-Readable-Relayed-Messages.md) (the
display page keeps its count column to itself).

## Context

The web application validates what the API sends with zod. Three of its forms are CLOSED: a
`z.enum` refuses a member it does not list, a `z.discriminatedUnion` a variant it does not
know, a strict object a key it does not list. Each refuses the WHOLE answer it rides in. The
request then answers 2xx, the server logs nothing, and the person sees a failure sentence, or
nothing at all.

Read in production on 2026-12-08:

- **The discussion settings had been unreadable for ten days.** The source catalogue had gained
  two entries on the server (`focus`, `theatre`); the page's own list still held 22 of the 24.
  Every `GET /proactive-discussions/settings` answered 200 and was refused in the browser, behind
  a sentence that spoke of an operation nobody had made.
- **No document could be uploaded from a card since v4.6.0.** `SpaceUpdateTarget` had gained
  `is_favorite`; the upload scope embeds that model, and the page read it with a strict object
  that did not list the field. Found by the census below, proven by feeding the server's real
  payload to the page's real schema.
- **The default view of the discussions list answered 500.** The shared paging door adds a
  private count column to every row; a strict response model was built from the whole row.

Nothing could see the first two. TypeScript cannot import a Python vocabulary, so each closed
form exists twice by construction; the web tests fabricate their payloads, so each side was
checked against itself. Measured that day: 88 `z.enum`, 7 discriminated unions and 93 strict
objects in the web's source; no test read 76 of the lists, and none read a strict object.

## Decision

**1. A closed form is declared against the server shape it mirrors, and two guards hold every
one.** `apps/api/tests/unit/test_web_closed_lists_guard.py` reads every `z.enum` and every
`z.discriminatedUnion` of `apps/web/src`; `apps/api/tests/unit/test_web_strict_objects_guard.py`
reads every strict object. Each web module names its sources in a registry: an Enum, a
`Literal`, a model's field, a union of models, a Pydantic model, a `TypedDict`. The guards
refuse a form they cannot read (never skipped), a form in an undeclared module, a form no
declared source accepts, and a declaration nothing uses. A list wider or narrower than its
source, an object that reads several shapes, or part of one, says so with its reason. Names
are compared as they travel (the serialization schema); a field that may be `null` on the wire
needs a key that accepts null, and one the model leaves out when it holds None (`exclude_if`)
is absent, never null; two shapes with the same fields are told apart by the constant each
holds. A payload the page reads strictly has a server model: decision 6.

**2. An answer is read at one door, and a refusal is said twice.** `readAnswer`
(`apps/web/src/lib/server-answer.ts`) is the door, and `useApiQuery` takes the schema as
`decode`. A refused answer is a typed failure for the caller (`AnswerRefused`, never a
half-read value) and a report to the server through the product telemetry route: the method,
the path and the validator's issue code, never a value. The server files it under ITS route
template, counts `product_answer_refusals_total` (no label: the series exists from boot, so the
first refusal is counted) and the alert `WebAnswerRefused` fires on the first one.

The door has the forms its readers need: `readAnswer` throws, `tryReadAnswer` gives a caller
that can fall back a null, `tryReadPart` reads a part an answer may not carry (absent is no
refusal), `jsonText` hands it a part carried as JSON text in a card's attribute,
`useAnswerItems` reads a list item by item (an item it cannot read is said and left out, the
others drawn), and
`useAnswerPart` (`apps/web/src/hooks/useAnswerPart.ts`) serves a component that draws a part:
the render reads and stays pure, an effect says the refusal. A refusal names its reader
(`part`, a bounded token the server files beside the route), so one of the several readers of
the chat's stream or of a command's status is told apart. A key whose meaning changes with the
phase (a command's values name the file it asks for, then, once committed, what was imported)
is read only where it holds what the reader expects: read after the commit, it was a false
refusal of every successful upload, which the card's test caught.

Every validation left outside the door is declared in `server-answer.guard.test.ts`, by module,
with its count and its kind: a value the browser produced, a shape tried among others (an
error's body), a part drawn by a reader several surfaces share, content of the web origin, the
Next server's own read, a protocol that says its refusals in place. The guard counts every
`parse` and `safeParse` of `apps/web/src` and refuses any other, and still refuses the two
spellings of an answer parsed where it returns, `schema.parse(await …)` and
`schema.safeParse(….data)`, whatever a module declares.

**3. A page behind its server says so, and is not counted.** A tab left open across a
deployment keeps its bundle; Next reloads it at its next navigation, never while it only talks
to the API. `Dockerfile.prod` stamps every build (`NEXT_PUBLIC_BUILD_STAMP`, computed by the
instruction that builds); Next inlines the stamp in the page's bundle and the server's alike;
`GET /api/build-stamp` names the one being served. The page asks when the person comes back to the
tab and before it reports a refusal (`apps/web/src/lib/page-freshness.ts`). Another build makes
the page stale for good: it shows a notice that stays, offers the reload and never reloads by
itself, and its refusals are not reported, since a reload reads them; a screen that fails for
that reason brings a closed notice back once, never at each refusal of a polled read. Anything
short of that proof (an unstamped side, no answer) is unknown, and unknown is never stale. The
route is not named `build`: the root `.gitignore` hides every folder of that name, and the
first version of this route existed on one workstation only.
`apps/web/src/__tests__/ignored-sources.guard.test.ts` now refuses any source file, of either
application, that git hides.

**4. The notices of the person's channel have one vocabulary.** `ChannelNotice`
(`apps/api/src/infrastructure/cache/user_channel.py`) names them; no module types one by hand,
on the channel or in the push that carries the same notice; the page's list is held to it. A
notice the page cannot read is refused whole and reported as a refused answer of the stream.
Two kinds the page routed were sent by nobody (`oauth_health_warning`, `message`): they are
deleted, not kept for later. The signals the page routes itself before any notice (the
thread's sync, the news, the banner, the companion's weather, the inbox analysis, a received
SMS) are declared in `ChannelSignal`: every spelling the server keeps beside a member and
every page constant that routes one are held equal to it, and every member is both published
and routed.

**5. The display page keeps its count column to itself.** A decoder reads a row through
`display_fields` (`apps/api/src/domains/shared/display_queries.py`), never the raw mapping
(`test_display_page_decoders_guard.py`).

**6. Both ends of a strict contract are typed: the server builds from a model, the page reads
with a schema.** A `dict` the server wrote by hand was held by nothing: a key added or renamed
there passed every test and refused the page's whole answer in production. Every payload the
page reads strictly is now a Pydantic model, built from it or read through it on the server
before it leaves (a receipt assembled in two steps is validated where it is accepted: one the
page could not read fails there, committed, and reads as partial): the upload receipts, the
selection stream's frames, a configuration's « after », an answer's interaction references,
the route map and place photo attributes, the takeover card and the live view's four
messages. The guard has no way left to declare a hand-built payload. The page's hand-written
readers became schemas read through the door: the structure is refused and said, a secondary
field stays flexible (a route's unreadable measure is unknown, an unsafe photo address no
photo, a nameless author no credit). A socket's message is filed under the request that opens
it, a `GET` (`served_template_reader` reads WebSocket routes too). The former `data-photo-urls`
was the model's own markup, not the server's contract: read as it always was, never reported.

## What it does not hold

- **What a key's type accepts.** The guards compare names, nullability and constants; a field
  that turns from a number into a string is not seen before the page refuses it. That refusal
  is then said (decision 2).
- **A reader that validates by hand.** The census counts a schema's `parse`, `safeParse` and the
  door's silent reads; a check written with `typeof` and `in` is invisible to it. None is left
  on the server's contracts (decision 6); the lenient reader of the model's former photo markup
  and the vendors' own protocols (the Live transports) remain.
- **An answer cast to a type, read by no schema.** `useApiMutation<…, T>` or `apiClient.get<T>`
  without a schema trusts the answer: nothing refuses it, so nothing is said until a reader
  stumbles on it.
- **A card attribute a model imitates.** The sanitiser lets `data-*` attributes through and the
  answer normaliser keeps a model's attributes: a model that wrote a malformed card attribute
  would be reported like a server's. The per-page dedupe bounds it.
- **What the declared kinds leave unsaid.** A part a shared reader draws (a badge's
  classification, a mail's reply state, a card's kind hint) draws nothing when it cannot be
  read, and nobody is told: the shape guards hold it equal to the server's, so only a stale page
  meets that refusal. An error's body, a protocol's frame and the Next server's read are not
  reported either; each says its failure where it happens.
- **A build that stamps nothing** (`next dev`, a build made outside `Dockerfile.prod`): nothing
  is compared, and only the dates tell a stale page from a defect.
- **An operator who builds with client telemetry off**: the page reports nothing, the alert
  never fires.

## Measurements

- Guards, on the tree of 2026-12-08: 95 closed lists and 93 strict objects read, none unread.
  Each declared server source made to grow by one member or one field, one at a time: 85 of 85
  shapes and 88 of 89 vocabularies refused, the one unseen being the list declared narrower
  than its source. Each page form made to lose one entry: 95 of 95 and 93 of 93 refused.
- The build stamp, proven three ways: the Dockerfile's own instruction run in its own builder
  image with the build stubbed (both architectures' branches), Next's own `getDefineEnv` asked
  for each compiler of this application, and a real production build whose server answered
  `{"build":"e2e"}` with `no-store`.
- `apps/web/e2e/smoke/stale-page.spec.ts`, in Chromium against that build: a fresh page says
  nothing; made stale, it shows the notice, keeps it ten minutes, fits 320 px, reloads on the
  keyboard act alone, and says nothing once reloaded.
- The census, on the same tree: 90 validations outside the door in 53 modules. 36 remain,
  declared in 24 modules (15 of the browser's own values, 6 error bodies, 6 protocol checks, 4
  of the web origin, 3 shared drawn parts, 2 of the Next server); the others read at the door,
  and two error bodies through the error helpers that already existed. Four mutations, one at a
  time (a check added to a declared module, an answer parsed where it returns, a read's data
  validated in place, a declared check removed): four refused.
- Decision 6, on the same evening's tree. Server builders before and after their model: the
  route map attribute 612 of 612 cases written identically, the place photos 96 of 96; the
  upload, configuration and interaction paths by their 97 integration tests on PostgreSQL, the
  live view by its 24 tests in a real Chromium. The page's readers, hand-written against zod,
  on a combinatorial corpus: the route map 153 of 155 read alike, the server's place photos 232
  of 259, the takeover cards 20 of 21, the live messages 15 of 16, the model's former photo
  markup 259 of 259; every difference is a refusal now said, of a key the server never sends
  or of a credit the server's model never writes, and nothing is accepted that was refused. The
  corpus found one unintended difference, a route with no measure refused whole, corrected and
  pinned by a test. On the production archives, read-only (counts only, the extract deleted):
  4 route maps, 25 place photo lists, 2 location maps and 7 position maps, all read alike and
  none refused. Three mutations (a model gaining a field, a page object losing a key, a server
  list gaining a member): three refused by the guards.
