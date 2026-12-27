# ADR-424: Audio Direct — a device's own key opens the person's Live direct session

**Status:** Accepted, 2026-12-16. Owner decisions of 2026-12-15: « je ne veux pas de Live délégué,
mais bien du live direct : le device doit faire du live direct, réactif et pertinent comme si
j'étais dans LIA » (option C, « toute la logique reste dans LIA »), then « en complément de
réglages - Accès externe (API) on ajoute un Accès externe (Audio Direct). Permet juste de générer
la clé pour cette v1, tout se passe comme si c'était LIA qui fait du live direct. Pas de
spécificités pour l'instant. »

Amends [ADR-420](ADR-420-External-Access-Speaks-As-The-Person-In-Plain-Text.md): a second kind of
key, a second door. Applies [ADR-299](ADR-299-Live-Voice-Mode-Two-Intelligences-One-Seam.md) (the
Live mode), [ADR-300](ADR-300-A-Second-Live-Provider-One-Seam-Two-Wires.md) (one seam, the wire a
provider declares, the direct session's read tools),
[ADR-301](ADR-301-Voice-Sessions-One-Policy-Per-Mode.md) (a direct session's words become the
person's own turn), [ADR-393](ADR-393-Fish-Audio-Is-A-Second-Voice-Vendor-Behind-Two-Seams.md)
(Fish Audio), [ADR-280](ADR-280-Complete-Capability-Control.md) (a switch removes the capability,
never the record) and [ADR-304](ADR-304-No-Transaction-Across-A-Network-Call.md) (no transaction
across a wait).

Design: `docs/superpowers/specs/2026-12-15-companion-device-live-direct-design.md` § 5; plan beside
it in `docs/superpowers/plans/`, whose journal holds the rulings. Technical documents:
[EXTERNAL_ACCESS.md](../technical/EXTERNAL_ACCESS.md) (§ Audio Direct) and
[LIVE_MODE.md](../technical/LIVE_MODE.md).

## Context

The first device of LIA, the companion on an ESP32-S3 (`devices/companion/`), talks with the person
in real time. Its voice cannot be delegated: a delegated Live session hands every request to a chat
turn and waits for it, which a voice device cannot render at the pace of a conversation, and the
owner asked for Live direct, as in the app. A device cannot hold the person's session cookie, and
the plain-text door (ADR-420) answers text, not a voice session.

Read on the code on 2026-12-15: `LiveService` is driven by a `User` alone, and only its router binds
it to the cookie. The audio never transits LIA: the device and the provider exchange it directly (a
LiveKit room for Fish Audio); LIA mints the credential, prepares the person's agent, runs the
lookups and closes the books.

## Decision

**1. A kind of key of its own.** `external_access_grants.kind` gains `audio_direct_key` (migration
`df366dd4c359`): same secret format, same digest, same tables, no level and no answer option — one
check holds both kinds (`ck_external_access_grants_level`). Each door reads its own kind; a key of
the other kind answers as a key that never was (401). A key is made, rotated, revoked and listed by
its kind's own functions on one shared path (`domains/external_access/keys.py`), and the
per-account ceiling counts each kind apart.

**2. The section does one thing.** Settings › External access (Audio Direct) makes the key (shown
once, behind a re-authentication), lists it, gives it a new secret and revokes it. No switch of its
own: holding a key is the consent, revoking it withdraws it — and the section says that whoever
speaks to the device while it listens speaks as the person.

**3. One predicate offers it.** `external_access/audio_availability.audio_direct_deployed()` holds
`EXTERNAL_ACCESS_AUDIO_DIRECT_ENABLED`, `LIVE_ENABLED` and `EXTERNAL_ACCESS_ENABLED` together:
`/config` publishes it (`external_access_audio_direct_enabled`), the two acts that make a key (make,
rotate) ask it and refuse in the capability guard's own words while it is false, and the routes
module mounts the door on the same three flags, written as the capability route table guard reads a
mount (a test holds the two equal on every combination). The keys' settings routes are mounted with
the API keys' ones, wherever external access is deployed: a key made before the operator withdrew
Audio Direct stays listed and revocable through them (ADR-280), while the web shows the section
only where Audio Direct is offered. The external-access ceiling belongs to the
predicate because the key is an external-access key: the capability that guards making a key and
the door has that flag as its ceiling (`feature_switches/registry.py`). The person's plain-text
switch does not: the two accesses are independent.

**4. The door.** `/assistant/live` (`domains/external_access/live_router.py`): open a session, run a
lookup, keep a turn, extend, end. JSON in and out; a refusal leaves in the plain-text door's form (a
sentence in the person's language, its code in `X-LIA-Error`), and every answer carries
`X-LIA-Status`. The session always runs direct, on the provider the device names
(`LiveService.start(provider_id=…)`), among the providers a device joins from the opening's answer
alone (a token connection). The session's record remembers the key that opened it
(`LiveSessionRecord.external_grant_id`), and that key alone drives it
(`LiveService.require_key_session`): another key, a browser's session or another session reads
`session_not_found`. Every duration it answers is relative: a device does not always have the time.

**5. As LIA's own Live direct session.** The tools on the agent, the mandate, the lookup budget, the
closing card, the decision row and the relay of the words as the person's turn are the browser's,
unchanged. One voice session at a time ([ADR-301](ADR-301-Voice-Sessions-One-Policy-Per-Mode.md)
amendment 2026-12-16): a browser opening is refused while the device's session is awake, and the
reverse, as for two tabs; the person ends the other one on their word.

**6. Admission.** The key's rate windows and the spend ceilings answer at the opening only, the
account's window shared by both kinds of key; the lookups, turns, extension and end are bounded by
the session's ownership and its lookup budget, which a conversation would otherwise spend in a
minute. The operator's two capabilities, external access and Live, are asked in the key's reading,
before any secret is looked up (`authenticate_audio_key`), as the plain-text door asks its own, and
closing either closes the door; a closed external-access switch keeps the keys listed and revocable.

**7. Observability.** `external_access_requests_total` gains the `live_*` routes and the status
`ok`; the Live service's refusals reach `external_access_refusals_total` by their codes; key events
reach `external_access_keys_total`.

**Provider calls (ADR-414).** An opening costs what a browser opening costs (the agent's reads, at
most one publication on an agent-bound provider, one session created on the person's key); a lookup
costs its tool's calls; an end costs the vendor record read, the relay's synthesis and the relayed
turn; turns and extensions call no provider.

## Consequences

- Whoever speaks to the device while it listens is taken for the account holder, as whoever holds
  a phone running the person's shortcut is on the plain-text door. The section says so; a revoked
  key is refused at its next request.
- An abandoned device session (a power cut, a revoked key) is a browser tab closed without ending:
  its record expires at its cap and the next opening retires the idle reservation. Nothing is held
  for the device.
- A discussion the device named, reset or deleted before the reservation, answers
  `discussion_changed` on this door. A reservation revoked while the provider is prepared (the
  discussion reset, another opening retiring it) answers `session_not_found` on both doors, as any
  revoked request of a session does: until this decision, the browser's opening answered that case
  with a bare 500 (found while building this door, corrected with it).
- The flag is off by default and in the production template: an operator turns it on.

## Rejected

- **Delegated Live on the device**: every request a chat turn, the pace of a conversation lost. The
  owner refused it.
- **The person's cookie or an API key in the device**: a cookie is a whole session of the account,
  and an API key opens the plain-text door at its level. Each door has its kind of key, refused at
  the other.
- **Webhook tools**, the vendor calling LIA as the phone line does: an instance reachable from the
  Internet and a tool set of another kind on the agent. Kept for later, should the lookup hop prove
  too long on the device.
- **A level, an option or a switch on the key**: the session behaves as LIA's own Live direct
  session by the owner's decision; the authorizations granted in Settings › Permissions apply as to
  any of the person's turns, and nothing a voice heard waives a card.
- **A provider joined through an exchanged offer** on this door: the device would need the offer
  exchange route, which this version does not open.
- **The Audio Direct flag mounting routes a capability guard closes** (the first shape built): the
  capability route table (`apps/api/tests/unit/capability_route_table.json`, the web's map of what
  each switch closes) reads a flag that mounts such a route, and is not the ceiling of its
  capability, as a flag closing that capability WHOLE on the web. Off by default, it would have
  hidden the Live mode and the API keys of every deployment. Among the routes, the flag now mounts
  only the door, whose capabilities are asked in the key's reading; the two acts that make a key
  ask it at request time.

## Amendment 2026-12-17 — the device follows the account's Live choice, on the wires it declares

The owner, on finding that the companion spoke Fish Audio whatever the account chose: « je
souhaite que le device ne code pas le choix en dur mais s'aligne sur le paramétrage actif dans
LIA ». Design: `docs/superpowers/specs/2026-12-17-companion-follows-live-choice-design.md`.

1. **A wire is declared, never inferred.** Every Live provider names each audio transport it
   speaks (`LiveProvider.wires`: `fishaudio-agent`, `fishaudio-realtime`, `gemini-live`,
   `elevenlabs-agent-ws`, `elevenlabs-agent-rtc`, `openai-live-rtc`); a unit guard holds them
   complete and unique (`tests/unit/domains/live/test_live_wires.py`), and pins them: a name is a
   contract with firmware in the field.
2. **The device declares the wires it speaks.** `POST /assistant/live/sessions` takes `wires`, in
   the device's order of preference, and `provider` becomes optional: with `wires` the session
   opens on the account's Live choice (or on the provider also named), on the first of them the
   chosen model's provider declares (`live/session_start._device_audio_transport`); none answers
   `device_wire_unsupported` (409), counted by its own name. A name the door does not serve to a
   device (a newer firmware's wire, an exchanged offer's) is left aside, never refused: a device
   ahead of its server opens on the wires both speak. Without `wires` (a firmware of before)
   the rule of 2026-12-17 morning holds: the provider's own wire alone. The answer names the
   `wire`; `/config` publishes `external_access_audio_direct_contract`, so a device speaks the form
   its server knows.
3. **A reconnection asks its own credential**: `POST /assistant/live/sessions/{id}/credential`,
   the session proven the key's own, then the browser's renewal (`LiveService.renew_credential`) —
   the wire Gemini resumes on, after a `goAway` or any close but a normal one, three times in a row
   at most as the page does (`resumption_failed` beyond); the credential an extension answers
   renews the connection at once, before the one it replaces expires at the former cap.
4. **Who holds a credential is the record's fact** (`LiveSessionRecord.credential_holder`, from
   `external_grant_id`), read at every mint (start, reconnection, wake, rehearsal): a device's
   Realtime token names no page origin, staying single-use, short-lived and scoped.
5. **The device keeps the person's meter, as the page does** (ADR-300 wave 3 unchanged): the start
   answers the model's `rates` and the connector's `session_budget_eur`, the end the vendor's own
   bill (`vendor_bill`); the device prices the provider's usage reports, ends the session at the
   ceiling (`budget_reached`) and shows the cost. Nothing is recorded; nothing reaches the card.

`device_wire_unsupported` is the device door's alone (a browser session carries no key), so the web
declares no sentence for it (`_DEVICE_ONLY_CODES` in `test_vocabulary_crosses_the_stack.py`). The
browser's paths are unchanged.

Rejected: inferring a protocol from (provider, transport), unique only by coincidence of today's
catalogue; LIA relaying the sound (the Raspberry Pi would carry every conversation, the session
would no longer be direct); a silent fallback to another connector when the device cannot speak the
choice; the cost on the closing card, which ADR-300 keeps away from it.

## Amendment 2026-12-19 — the guided installer offers Audio Direct

The installer (ADR-215) asks `external_audio_direct` only when `external_access` and `live_mode` are
both answered yes, its default off; `EXTERNAL_ACCESS_AUDIO_DIRECT_ENABLED` is `true` only when the
three answers are, the same predicate the routes and `/config` read (decision 2), so a
self-hoster's companion device needs no hand edit of the `.env`. The key stays each person's to
make, in Settings › External access (Audio Direct). Held by `scripts/install/tests/test_envgen.py`
and the defaults-to-Settings guard (`test_installer_wizard_backend_alignment.py`).

## Amendment 2026-12-22 — a device's start takes the account's slot

The owner, the day a session the companion had opened and lost track of kept it out until they
ended it from LIA's page (the opening was granted, the device never ended it, and its next two
starts were refused `session_in_progress`): « je souhaite que le démarrage d'une écoute ferme
systématiquement toute session d'écoute en cours (sur le device ou ailleurs). Le device est
prioritaire. Sinon le risque est qu'une session mal fermée ne puisse être fermée que dans LIA, or
je n'y ai pas toujours accès. »

Decision 5 had a device's opening refused while another session of the account is awake, « as for
two tabs ». A tab that is refused offers « end this session »; a device has no page to offer it
on. A start that names an Audio Direct key now closes the session the account holds, awake or
asleep, wherever it runs (a browser's, another device's, one of its own it lost track of), then
opens its own: `live/session_start._retire_and_open` supersedes where it refused, through the
closing every end goes through (`LiveService._supersede`: the books closed with the outcome
`superseded`, the slot freed, the person's open pages told at once so that the one holding the
connection cuts it). A closing that fails still refuses the start `session_in_progress`: nothing
opens beside a session that could not be closed.

What it gives up: for a device's start, « a start is refused, never a running session cut »
([ADR-301](ADR-301-Voice-Sessions-One-Policy-Per-Mode.md) amendment 2026-12-16) no longer holds: a
Live session awake in a browser ends without a question when the device starts listening. What
stays: a browser's start is refused while a session is awake, whoever holds it; a phone call
dialing or under way still refuses the device's start (`phone_call_in_progress`): a call is no
listening session, and a knock on a device does not hang up on whoever was called.

Not covered: LIA closes its books and frees the slot; it does not hang up at the vendor, whose
connection the session's holder cuts (a page at once, a device at its next request or by its
silence). Held by `apps/api/tests/unit/domains/live/test_voice_exclusivity.py`.

## Amendment 2026-12-22 (b) — a session closing its books says so, and a device asks again

The owner, the same evening, after six presses in a row answered « already in a conversation »:
« il affiche "dejà en conversation" alors qu'il doit arrêter toute conversation en cours si je
le lance ! », then, of the three ways out offered: « option B ».

Measured on the production instance that evening (its logs, read-only). A session that ends
keeps the account's slot until its work has joined: a direct session's words leave as a turn of
the chat, 17 to 28 s of an agent's run, and the reservation stays in its closing phase
meanwhile. Five starts of the device were refused `session_in_progress` in those seconds,
twice. The rule above did not cover it, and failed in a case of its own: a device's start that
closes an awake direct session leaves that session's relay running, and the start itself was
then refused beside it (`binding.refuse_occupied` knew « a session » and « an opening kept for
checking », nothing else). The end it attempted on a session already closing was revoked, read
as « could not be closed ».

Decision. A start that meets a session closing its books is refused under a code of its own,
`session_closing` (409): there is no session left to end, nothing a start may take, and the slot
frees itself. Read where the truth is, the reservation's phase
(`ConversationReservationRepository.is_closing`), by the door before it tries anything
(`live/session_start._retire_and_open`, through `live_binding.live_session_closing`, a
transaction of its own) and by the reservation's own refusal (`binding.refuse_occupied`), for a
browser as for a device. The page says it (`live.error.session_closing`, six languages) where it
offered an end that answered « not found ». The device asks the door again by itself, soon the
first time then every ten seconds, four times at most, within what one key may ask in a minute
(`devices/companion/components/companion_app/src/listening.c`), saying « Finishing the last
one… »; it does the same of a plain « busy », which on a LIA of before is this same refusal.

What it gives up: a start no longer succeeds at once after a session that had words to relay;
it succeeds within the relay's time, without a second press.

Rejected. The door waiting for the relay, bounded: a request held for half a minute across an
agent's run, against the rule that nothing is held across a wait
([ADR-304](ADR-304-No-Transaction-Across-A-Network-Call.md)), and a device whose
call gives up after ten seconds. Cutting the relay short: the person's last request would be
lost.

Not covered: an opening LIA granted whose answer never reached the device is an awake session,
not a closing one; the rule above closes it at the device's next start, which this amendment
then lets through at its second try. Held by `test_voice_exclusivity.py` (the door, both
callers; the reservation's refusal, four cases) and, on PostgreSQL,
`apps/api/tests/integration/domains/conversations/test_live_reservation.py` (closing until the
last relay has joined).

**Provider calls (ADR-414).** A device's start that replaces a session costs that session's end
first (the vendor record read, the relay's synthesis and the relayed turn when words were said),
then its own opening; nothing more when the account held none.
