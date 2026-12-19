# ADR-423: Every agent domain is decided on every surface

**Status:** Accepted, 2026-12-15. Owner requests of 2026-12-15: « nous avons ajouté de nouveaux
domaines et tools associés, peux-tu vérifier que ces fonctionnalités soient à jour sur les domaines
disponibles : "Mon téléphone", Live et Live direct, les réglages de la radio, et toute autre
fonctionnalité qui fait appel aux domaines et tools » ; then « pour des raisons d'homogénéité je pense
qu'il faut tout mettre à jour : voix, radio, discussion, heartbeat. Également prévoir toutes les
gardes nécessaires pour éviter ces oublis dans le futur ».

Applies [ADR-085](ADR-085-Draft-Display-Registry.md) (a registry keyed by a vocabulary is asserted
complete at boot),
[ADR-184](ADR-184-Published-Bounds-And-Non-Prescriptive-Verdicts.md) (a bound enforced is a bound
published), [ADR-263](ADR-263-Execution-Authority-Chain-And-Effect-Register.md) (the consultation
register), [ADR-280](ADR-280-Complete-Capability-Control.md) (a switch removes the capability, never
the record), [ADR-284](ADR-284-Prompt-States-What-The-Code-Enforces.md) (a prompt states what the code
enforces), [ADR-292](ADR-292-Portrait-Reads-Four-Sources.md) (a source says why it has nothing),
[ADR-304](ADR-304-No-Transaction-Across-A-Network-Call.md) (no session across a wait),
[ADR-401](ADR-401-Media-Reads-Declared-Sources-And-Tells-A-Kept-Film-Once-A-TV-Day.md) (a kept film's
airing is the alert's to tell) and
[ADR-414](ADR-414-A-Provider-Call-Is-Spent-On-What-Changed.md) (what a trigger costs in provider calls).
Amends [ADR-290](ADR-290-Phone-As-A-Channel-Owner-Calls.md),
[ADR-313](ADR-313-Long-Term-Memory-As-An-Active-Lookup.md),
[ADR-324](ADR-324-A-Personal-Radio-A-Grid-Decides-Models-Only-Write.md),
[ADR-197](ADR-197-Interrupt-Permission-Is-Not-Connection.md) and
[ADR-358](ADR-358-Independent-Proactive-Discussions-And-Native-Delivery.md).

Technical document: [GUIDE_AGENT_CREATION.md](../guides/GUIDE_AGENT_CREATION.md), step « 2 bis »
(deciding a new domain on every surface); the voice rule is in
[GUIDE_TOOL_CREATION.md](../guides/GUIDE_TOOL_CREATION.md).

## Context

A domain of the agents' registry is read by more than the chat. Four surfaces serve it WITHOUT anyone
asking — the personal radio, the heartbeat, the proactive discussions, the home briefing — and the
voice (an owner call in direct mode, a Live direct session) offers its read tools to a spoken
conversation. Each of them kept its own list, by hand, in its own file. Media (`broadcast`, `film`,
`series`) and News (`news_article`) were added to the registry in November and December 2026; measured
on 2026-12-15, none of those lists knew them:

- the voice allowlist (`PHONE_DOMAINS`) was a literal of 26 names, and its completeness guard ran only
  when telephony was switched on — a Live-only instance never checked it;
- the search of News takes ONE request object as its parameter, and the voice rule dropped every tool
  whose required parameter is not a scalar: the tool left the voice in silence;
- the radio, the heartbeat and the discussions each declared their sources in their own tables, and
  nothing related those tables to the domain registry.

Reading the surfaces to measure the gap surfaced defects that were nobody's, because no list was
anybody's:

- the voice offered two tools the chat turn withholds from the same person (the inbox analysis while
  the analysis is switched off, the SMS reads without the person's consent): the turn's conditions
  were written inline in the turn, and the voice never learnt them;
- the heartbeat's anti-redundancy window asked for an archived type, `proactive_reminder`, that
  nothing writes — a fired reminder is archived under the scheduler's own stamp — so it never saw a
  reminder it was meant not to repeat (development database: 7 fired reminders, 0 row of the asked
  type), and it knew none of the notifications added since;
- the radio filed a briefing section that is not configured as « opened and failed », where the
  briefing files nothing;
- three source labels of the heartbeat's history were shown raw: the screen kept a list of its own,
  three labels behind the decision's vocabulary.

## Decision

1. **One row per domain, checked at boot.** `domains/shared/domain_surfaces.py` holds
   `DOMAIN_SURFACES`: for every domain of `DOMAIN_REGISTRY`, what the voice does with it (`OFFERED`,
   or `withheld(reason)`), which key of each telling surface tells it (`told`: the briefing's
   section, the feed's kind, the radio's source, the heartbeat's source, the discussions' source, a
   routine's condition type), and why the others do not (`untold`). `assert_domain_surfaces_complete`
   runs first in the agents' boot step (`infrastructure/startup/domain_surfaces.py` hands it the
   registry and each surface's own vocabulary): a domain with no row, a row for no domain, a key its
   surface does not hold, a row that tells nothing and says nothing of why — each refuses the boot.
   The module imports nothing: it is a table, read by whoever needs it.
2. **The domains older than the table are a NAMED, frozen baseline** (`PREDATES_THE_TABLE`): their
   voice decision is written (its reasons existed), their telling columns are not required — nobody
   ever decided them, and a reason invented afterwards is worse than none. The baseline only shrinks,
   and it is a literal on purpose: derived from the rows, a domain created tomorrow with no `told`
   would have joined it by itself.
3. **The voice allowlist is derived.** `PHONE_DOMAINS = voice_domains()`: no second list. What a
   deployment actually SERVES is published at boot (`publish_served_phone_domains`) and the settings
   screen, like the assistant's own reader, offers only those (`served_phone_domains`) — a switch for
   a domain this instance does not mount would command nothing. A choice already stored for a domain
   not served today is kept, on the server and on the screen.
4. **The voice rule reads what a voice can fill** (`agents/telephony/voice_parameters.py`):
   - a tool whose only required parameter is a request OBJECT is offered by that object's speakable
     fields and called back re-nested (`LiveToolSpec.nested_under`); no adapter per tool;
   - an identifier is recognised by its name OR by the ontology (`TypeCategory.RESOURCE_ID`, nested
     `x-semantic-type` included), so a typed identifier added tomorrow is hidden without a regex;
   - every bound the tool enforces is published to the voice model (a range or either side of it
     alone, a length, the form of an instant);
   - the arguments reach the tool as its schema validated them (`model_fields_set`), so a request
     object arrives as the model its tool declares.
5. **A native lookup stands for the catalogue tools it replaces** (`LiveToolSpec.stands_for`): the
   rule never derives them beside it, and the native exists only while one of them is mounted.
   `recall_memories` stands for `search_memories_tool`; the SMS adapter for the catalogue's SMS reads.
   This is what lets `memory` be offered for what was SAID (`search_conversations_tool`, ADR-417)
   while what LIA remembers keeps its one spoken door.
6. **The person's own withdrawals have ONE door**, `turn_catalogue.without_person_withdrawals`: an
   administration family, a connector the person has not connected, the SMS conditions, an inbox
   analysis switched off, the application operations. The chat turn and the voice both call it.
7. **A voice lookup carries its host's execution identity**: the synthetic runtime's
   `metadata.run_id` is the id its spend is filed under, where the one reader of a run id looks for
   it.
8. **The voice guard runs at every boot**, outside the telephony flag, and holds the register
   sections of both surfaces (the call, the Live session); every voice line of
   `telephony_live_tools.txt` is held to an existing tool.
9. **Media and News on the voice**: `broadcast`, `film`, `series`, `news_article` and `memory` are
   offered. A detail read (a programme, a film, a series, an article) stays out: it needs an
   identifier, which no voice can say.
10. **The radio tells two more sources**, read from the briefing's own sections and cache: `media`
    (what the listener keeps and that airs tonight first, then one of each screen — titles, channels,
    hours on the guide's clock, the clock said) and `news_feed` (ONE count of unread articles, never
    an article: the newsroom's isolation holds for the listener's own News too). A source the
    deployment does not mount is not offered (`SOURCE_FEATURE_FLAGS`). A briefing section that is not
    configured opened nothing: one function says so for the briefing and for the radio
    (`briefing/consultations.read_outcome`).
11. **The heartbeat tells two more sources**, on every table of the surface:
    - `media`: tonight's picks, through the section's door for ONE person
      (`media/person_tonight.read_person_tonight`, which the home card reads too). Never a kept film's
      airing: the airings door is not asked, so no read of the guide is noted;
    - `news`: the unread articles the person's sources published in the last hours, through News' own
      window (`news/window.read_window`, shared with the feed: the person's curation and favourite
      categories are written once);
    - both are BACKGROUND, like Focus and Theatre: there is some for everyone every day. One
      declaration (`BACKGROUND_SOURCE_LABELS`) holds the rule at both levels — alone they buy no
      decision (`has_meaningful_context`), and a notification citing nothing else, centred on
      none of the interests the decision was shown (`interest_topic`), is withheld
      (`withhold_background_alone`, outcome `background_only_withheld`). The decision prompt states
      the rule, as it states every floor the code holds;
    - their titles are third parties' words: rendered inside an external-content block.
12. **The anti-redundancy window is decided by EVENT** (`heartbeat/other_surfaces.py`): every
    `NotificationEvent` is read under its own name or left out for a written reason, an
    administration notice is out by the registry's own group, and a task type inherits the decision
    of its event. An event with no decision refuses the boot; so does one read from no archived
    message.
13. **The decision's floors are ONE chain** (`heartbeat/prompts.held_to_the_floors`), applied by the
    decision door and by the bench that measures it.
14. **The discussions may start from two more sources**, each a consent like every other, off until
    the person switches it on, and offered no switch on an instance that does not mount its
    section (`SourceDefinition.feature_flag`; a consent already stored stays):
    `watchlist` (the films and series they keep — an intention, never a
    viewing; native SQL, exact total, cursor) and `news` (the articles they SAVED, through News' own
    doors, in their language; never their feed). A News refusal is read by what it declares:
    a 404 is an article gone, the code News gives a moved selection (`NEWS_STALE_CURSOR`) a
    stale continuation, and any other refusal is said as it is — News answers 409 for
    several things, and a status alone would guess.
15. **Every published source has a name and a mark**: the heartbeat's history reads each cited
    source's name from the locale (no list of its own; the API holds the six locales to the
    decision's vocabulary), and a guard holds each screen's icon table to the sources its API
    publishes.

## Consequences

- Creating a domain now means writing its row: the boot refuses otherwise, and the row is where the
  five surfaces are decided — offered, told by which key, or not, and why.
- The voice gains ten tools on an instance that mounts Media and News; the declarations a Live direct
  session re-reads at each turn grow accordingly, on the person's own Live key. Each domain has its
  switch in « Mon téléphone ». The set reaches every wire that carries tools, and none was measured
  with it: ElevenLabs accepted sixty tools on one agent (the phone), Fish Audio sixty-three (Live,
  from the API, ADR-393), Gemini fifty-five declarations (a Live direct session, 2026-09-19, where
  they were 35 864 of the setup's 40 312 characters); GPT-Live carries none, its delegation is
  native, and a delegated session declares the delegation tool alone. A set a vendor refuses
  refuses the conversation (ADR-373 amendment 2026-11-11). **Measured 2026-12-16 with the full set
  (74 tools, throwaway agents removed after):** ElevenLabs held 74 on one agent; Fish Audio first
  refused the set whole over ONE parameter description of 529 characters (the films' origin; its
  limit is 500), then held 74 once it was shortened — every description the voice sends is now
  held to that limit (`test_every_description_the_voice_sends_fits_the_strictest_vendor`); Gemini
  accepted 74 declarations, the first direct turn billing 19 581 prompt tokens against 15 123 with
  the set before this lot (+29.5 %). The phone's webhook tools could not be measured: the dev
  instance's telephony key is refused on tool operations, whatever their number.
- Provider calls (ADR-414): the radio's two sources are the home card's reads, nothing more. The
  heartbeat's News is a local read; its Media reads the guide and the Stream picks locally and the
  cinema's ranking from the instance's shared cache — a tick refreshes that cache when it has
  expired, where only an opened home card did before.
- The heartbeat tightens for Focus and Theatre: a notification citing only background sources is now
  withheld, which is the rule written for them on 2026-11-18, held at the decision as well.
- The effect of the decision prompt's three new lines is deduced, not measured: the bench is sized
  (`task heartbeat:decisions:measure -- --dry-run`) and its paid run is the owner's to launch.
- No migration, no new setting, no new model call, no new spend road.

## Rejected

- **A second native adapter for the News search.** One more special case; the flattening covers every
  future tool that takes a request object.
- **A per-tool voice declaration on the manifests.** One more list to keep, on four hundred manifests.
- **Deriving each surface's coverage from the consultation register.** The register says what a
  surface read, not what it should read; a missing source has no row to be found by.
- **A heartbeat that tells a kept film's airing when the airing alert is switched off.** It would tie
  the heartbeat to another feature's setting and say what the person asked not to hear.
- **Articles of the feed as a discussion source.** Every new article would be a fact to interpret at
  every pass, on top of the interest notifications; a saved article is the person's gesture.
- **The window's decision keyed by task type.** A line per type, and a line to write for every new
  type of an event already decided.
- **Background sources that buy a decision call.** There are picks every evening and articles every
  day: every tick would pay a model call for an account holding nothing else.
