# Language Quarter v2 — implementation plan

**19 November 2026.** Design: [language-quarter-v2-design](../specs/2026-11-19-language-quarter-v2-design.md).
Owner mode: inline, every lot in sequence, TDD, cold adversarial review at each lot's end,
stop only for a blocking arbitration. Nothing is committed (owner handles git).

Each lot ends with: its targeted tests green, `ruff`/`black`/`mypy` (backend) or
`eslint`/`tsc` (frontend) clean on touched files, the cold review written below.

**Craft (owner directive, restated 19 November during this programme).** Every interface
touched is looked at in a real browser, light, dark and OLED, desktop and phone, and the
review names what was looked at; every World lot finishes the modelling, the animations AND
the sound ambience, inside the measured resource budget (no new texture when avoidable, an
idle frame pays nothing, figures in the review).
A model change is followed at once by the dev migration (`docker exec lia-api-dev alembic
upgrade head`): the dev API reloads the model before the schema otherwise.

## L1 — Foundations: languages, learner profiles, one session per language — DONE

- [x] `PracticeLanguage` = the six LIA languages; CEFR levels and variants (`core/language_learning.py`,
      `LANGUAGE_VARIANTS`).
- [x] Domain `language_learning`: `LanguageLearner` (encrypted goals), repository, service, router
      `/language/learners`, registries (models, user data map, export, deletion, demo routes).
- [x] Migration `3d7a9c4e1b62`: `practice_language`, per-feature/per-language unique indexes,
      `training_command_receipts.feature`, `language_learners`; replay check green; dev migrated.
- [x] One open session per language, Theatre independent; workspace `active_attempts`;
      per-feature creation allowance (`LANGUAGE_CREATIONS_PER_DAY`); session start marks the
      language practised.
- [x] Live: operator cells, device families and per-target offer removed; the empty rehearsal
      agent is written in the practised language at every start and read back before any
      credential (`language_live_agent_language` only when the vendor did not keep it).
      Corrected 20 November: copying the person's agent's language refused every English
      session of a French agent in production (8 refusals, 16:34-16:55 UTC).

## L2 — Catalogue and cast — DONE

- [x] `catalog.py`: 18 venues (each with the culture its storefront borrows), 28 situations
      (theme, entry level), 8 residents; `language_situations.txt`, `language_levels.txt`,
      `language_variants.txt`, `language_cast.txt` (personas, names, greetings, signs × 6);
      boot completeness assert (through the language policy's `assert_complete`).
- [x] `GET /language/catalog` (identities only), `GET /language/quarter?language=`.
- [x] Tests: completeness, every greeting in its own language (offline classifier), names
      unique per language, an incomplete cast refuses to boot, cookie journey.

## L3 — Notebook, FSRS, review log, progress (backend) — DONE

- [x] `fsrs.py`: FSRS-6 port of py-fsrs (MIT), no fuzz; five golden sequences produced by the
      reference implementation reproduced exactly (`fsrs_golden.json`).
- [x] Tables `language_notebook_entries`, `language_review_log`, `language_session_metrics`
      (migration `5e8b1f3a9c27`, downgrade refused while a notebook holds words; export
      decrypts the words and omits the keyed fingerprint; deletion and data map).
- [x] Notebook service/routes: list/search/filter, add, edit, known, delete, bulk delete, review
      (idempotent on its command), queue (due first, then 15 new per local day), harvest
      (completes an existing entry's example/note, never its words), in-context reuse
      (idempotent); `answers.py` grading held equal to the browser by shared vectors.
- [x] Progress: notebook counts, reviews (7/30 days, recall rate), 8 local weeks, sessions
      (SQL aggregates over every session), correction trend (10 latest vs 10 before), level
      advice (three sessions at the declared level that agree).

## L4 — Pedagogical engine (backend) — DONE

- [x] Profile v2 (language, variant, level, explanation, activity, situation, custom, npc,
      corrections, review targets) with tolerant decoding of prototype rows; review targets
      frozen from the notebook's own words at creation and edit (`resolve_preparation`).
- [x] Schemas and validators: situation card, partner reply + inline note, help kinds, debrief v2,
      drill set and results; acoustic patterns ×6; every bound named once in `constants.py` and
      read by the JSON schema, the prompt's words (placeholders) and the checks.
- [x] Prompts in `prompts/v1` rewritten (card, partner, live, help, debrief, drill, drill grading);
      `language_quarter_prompt_version` removed (owner rule of 11 November: no `*_prompt_version`).
- [x] Policy wiring through policy hooks (`admit`, `begin`, `resolve_preparation`,
      `read_answer`): `prepare` purpose (migration `7c2d4e6f8a10`), publication
      (`language_publication.py`: card, note, help, debrief, drill grading); debrief side effects
      in one transaction (notebook harvest, in-context reuse once per session and entry, metrics
      upsert); free drill answers (`POST /training/attempts/{id}/drill-answers`); encounter opens
      on its authored greeting; v1 saved targets, revisits, phrase pack and review list removed.
- [x] Tests: prompt rendering per activity, validators and checks (unit, mutation-checked),
      four journeys on real PostgreSQL with a deterministic provider (`test_language_journey.py`).

## L5 — Workspace UI: languages, catalogue, session, debrief, history — DONE

- [x] Types and hooks; language switcher and onboarding; tabs; refusals said in the person's words
      (`lib/language-quarter/refusal.ts`, the store's codes worded in six languages and held by
      `test_frontend_error_keys.py`); failed reads said with « try again » (`LanguageReadFailure`).
- [x] Catalogue, custom situation (kept per language across departures), encounters (keepers by
      venue, residents by role: `QuarterResident.role`), review sessions.
- [x] Preparation and card; practice (inline notes, help menu, listen); debrief; history; the
      Theatre's shared components worded for a session through one door (`TrainingWords`).
- [x] i18n (six locales, tutoiement), vitest, browser journeys (`smoke/language-quarter.spec.ts`,
      the quarter's Live journey in `smoke/theatre-live.spec.ts`).
- [x] Looked at in the browser: every screen of the lot, light/dark/OLED, desktop and phone.

## L6 — Notebook, reviews, drills, progress UI — DONE

- [x] The notebook page publishes the bounds its doors enforce (`NotebookPage.bounds`, held to the
      request schema by `test_notebook_schemas.py`); the workspace publishes the exercise answer's
      (`language_answer_chars`, held to the enforcing models by `test_language_bounds.py`).
- [x] Browser twin of `answers.py` (`lib/language-quarter/answers.ts`) graded by the same
      `answer-vectors.json`; review rules (mode per entry, cloze from the example, choice options,
      rating from a typed grade) and drill outcomes (`lib/language-quarter/drill.ts`) as pure
      functions.
- [x] Hooks: notebook page and its doors (refusals said, never thrown), review, progress.
- [x] Notebook tab (search, kind and status filters, add/edit/known/delete, bulk delete, listen,
      pagination, exact counts) and the review runner (flashcard, typing, cloze, choice;
      self-grade; summary), each review idempotent on its command, kept in place while another
      tab is looked at; each language's space its own.
- [x] Exercise sets: catalogue tile, preparation (focus, due words), the set written on request,
      answered (cloze, choice, reorder, translate; kept across tabs until sent; blanks asked
      about), graded free, translations graded by the coach on request, « not graded » once closed.
- [x] Progress tab (notebook by state, reviews and recall, eight weeks, sessions and objectives,
      correction trend, level advice).
- [x] i18n (six locales), tests; every screen looked at in the browser (light/dark/OLED, desktop
      and phone).

## L7 — The quarter in the World (map and art) — DONE

Owner feedback 2026-11-19/20 reshaped the lot (first draft of open stalls in rows rejected as
« campement de magasins »): a real town with a square, cultural codes, the right scale against
people and furniture, the 2.5D camera taken into account yet a logical plan, no bench facing the
void, a welcoming decorated entrance, street lamps, a « marché populaire » ambience by day, the
theatre moved east of the private studio and turned 90° (stage west, door east), the outdoor
sound fixed on the old walk to the theatre.

- [x] Layout v4 (`language-quarter.ts`): zone x 74..128 × y 30..84 on the theatre's old land;
      rue Haute (clinic, agency, coworking, noodles), grand-rue from the gate (station + clock
      tower, post office, hotel, bookshop, boutique, bakery, pharmacy), the cafés' row on the
      Grand-Place (café, trattoria, tapas, pub, tea house) with terraces and parasols, market
      stalls, fountain, bandstand, entrance plaza with the tourist office, park along the edge
      (benches look back at the town); every street wider than the houses across it are tall
      (sight-line test: no door hidden from the camera, proven by mutation); scene version 25;
      catalogue regenerated (`--check` parity).
- [x] Theatre moved to x 74..88 × y 66..82 and turned (`theatre-pavilion.ts`), its pieces drawn
      through their own frame (`art/oriented.ts`: axis exchange for pieces lying along y); stage
      lights and tumbleweed oriented; theatre tests rewritten for the west-facing stage.
- [x] Houses at 1.6× (`HOUSE_SCALE`): one recipe per culture (`art/quarter-houses.ts`) over a
      facade frame (`art/quarter-facade.ts`: facade plane, end wall, blades, roofs drawn by
      visible faces: gable, front gable, hip, mansard, flat with parapet, sawtooth); gate as a
      stone-and-iron archway with pennants and lanterns; street lamps (`streetLamp`, night
      fixture), a lantern at every door at night; cobbles (`cobble` ground).
- [x] Defects found on the way, fixed at the root: fractional ground patches shifted the water
      map by half a row (`navigation.waterCells`, regression test); the social approach chose
      a spot beside LIA with no walkable way to her (`social-approach.ts`); points outside every
      zone were « the atrium » (sound and HUD) → `grounds` zone, outdoor ambience.
- [x] Sound: `market` ambience generated once (ElevenLabs, 330 credits, receipt in the
      manifest, `scripts/world-market-audio.py`), played in the quarter by day.
- [x] Texture envelope: houses bake at ≤ 1.5 texels/pixel (`bakeRatio`); town view 106.7 →
      88.2 MiB in the bench.
- [x] The square at play: fountain water (jet, sheets spilling from the bowl, droplets, rings)
      and pigeons by day, drawn per frame by `object-motion.ts`, no texture; the plaza's welcome:
      alphabet blocks of the six languages (`alphabetBlocks`) on a bed of flowers.
- [x] Frame cost (bench, 120 synchronous renders, CPU side): garden P50 2.1 / P95 4.1 ms, town
      P50 0.4–0.7 / P95 1.0–1.3 ms.
- [x] Browser proof on a production build (before the last batch): 22/23 — the 8 quarter
      journeys, `world-art` budget day and night (≤ 128 MiB), districts, night details, sound;
      the one failure (« clipped storefront »: eaves past the frame's 20 px margin) fixed at the
      frame (`propSpread`: houses 40 px), edge check of every quarter and theatre sprite clean.
      Final proof with L8's on one production build: 97/97 (see L8).
- [x] Cold review: east-facing branches with no caller left deleted (houses open south), light
      helpers no longer take a frame they ignored, gates: World suite 182 files / 1 058 tests,
      backend World 446, `tsc`, ESLint, Prettier, CC and double-cast ratchets.

## L8 — Keepers and residents — DONE

- [x] The quarter's people (`quarter-folk.ts`, presentation only, like LIA's day): 18 keepers
      (one per venue, declared as a `Record<VenueId, …>` so none is missing) and 8 residents
      (`Record<ResidentId, …>`), under the server's cast ids. Keepers a step west of their door,
      just out from the facade, facing the street (never on a door's cell); the market's keeper
      out before her counter (behind it, the canvas hid her: seen on the bench); the tourist
      office's beside the kiosk. Residents at what the cast says they do: the painter at an easel
      south of the fountain (`quarter-easel`, his canvas paints the fountain), the retiree on
      the fountain's west bench (the pigeons moved to her feet), the student at the café's
      terrace with a laptop, the musician south-east of the fountain, the chess player at a stone
      table (`chessTable`, north-east corner, an empty stool across), the dog walker round the
      stalls, the fountain and the bandstand, the tourist about the plaza looking at her map and
      about her, the neighbour from the market to the rue Haute with his shopping. Strollers walk
      routes found on the World's own grid (a round the World cannot walk refuses to start).
- [x] Each lives by its own clock (seeded per visit), which stops while it attends to the person:
      greets within 2.2 tiles (turns, waves when its hands are free), one voice at a time
      (2.5 s), the same character again after 60 s, attends at most 20 s within 3 tiles; nobody
      greets behind a private panel, with bubbles off, or before the quarter has words. A shared
      seat is given up to whoever sits there; the person is never offered a seat a character sits
      on (`SceneInteractions.resolve`). Characters block nobody's way.
- [x] What they say: the server's cast (`GET /language/quarter`) in the quarter's language,
      which is the practised language the workspace shows (`LanguageDraftProvider` now
      observable: one value followed by the workspace and the World), else the interface's. The
      toolbar's « quarter language » (`WorldQuarterLanguage`, in the quarter, with two learned
      languages or more) changes it there and in the workspace alike. Signs, names and greetings
      follow it; signs repaint through `setQuarter` (only the venues' sprites go), never a new
      scene. Greetings show in a passing bubble (`kind: 'folk'`, never announced).
- [x] Drawn through the actor pipeline (`folk-view.ts`, `art/quarter-folk.ts`,
      `art/folk-arms.ts`): the avatar vocabulary plus kits in the same mesh (apron, guitar,
      brush and palette, map, book, laptop, shopping bags); gestures of two frames at most
      (tend, wave, strum, paint, hold, carry, lead, the coin toss for feeding and chess); the dog
      drawn per frame with its lead. A click on a keeper opens its venue, as its door does;
      a resident's own conversation comes with L9's encounters. Name plates only within 3 tiles.
- [x] Sound: a keeper's greeting rings a shop bell (1.8 s), the musician's a few guitar bars
      (2.95 s: a cue, three seconds at most like every cue of the World) — original procedural
      compositions (`scripts/world-quarter-audio.py`: no provider, deterministic, Nyquist-safe),
      manifest revision 10; the greeting itself read by the device's own voice for the language
      at the World's volume, when the World's sound is on.
- [x] Cost, measured on the bench (Grand-Place view, 120 synchronous renders, GPU raster):
      render P50 0.4 → 0.9 ms, P95 0.8–1.3 → 2.2 ms (first bakes); the people's own sprites
      1.6 MiB, cut analytically to what each mesh covers (`ActorMesh.sprite(…, tight)`: a pixel
      readback to trim them stalled the GPU, P95 ~9 ms), in their own LRU (6 MiB / 96) so they
      never evict the person's. Occlusion masks: bounding frames made the keepers bake a mask of
      every house whose roof frame brushed them (18.5 MiB at far zoom) while, measured pixel by
      pixel, none of those cut a single pixel. The trim now keeps each sprite's cover (first
      and last painted row of every column, read in the readback it already made) and a prop
      whose art paints nothing where an actor is drawn bakes no mask for it
      (`paintsInside`, every actor): 18.5 → 2.1 MiB, the pixels actually cut unchanged for
      every character; the far view 83.5 MiB without the people, 86.7 with them.
- [x] Browser proof on one production build (L7 + L8): 97/97 — world art (silhouettes,
      masks, every place day and night), districts, night details, sound (decoding, cue
      lengths), touch, seated dashboard, interface, photo, weather, LIA, the quarter's eight
      journeys, the theatre. Art tour texture budget: day 102.7 MiB, night 117.9 MiB (ceiling
      128; 118.6 / 132.7 before the cover). The World's admission fixture now answers the
      quarter's two reads from the server's own cast file (`quarterFromCast`), the sound
      journey counts the quarter's cues among the scene's.
- [x] Cold review: a cast avoided (`quarterVenues()`), an unused parameter removed, no
      allocation per step (gesture frames and facings as constants, positions copied only when
      they move), working hands brought out over the apron; mutation batches 11/11 (people) and
      10/10 (wiring) killed; World suite 3 144 tests green, backend World 446, catalogue parity,
      `tsc`, ESLint, Prettier, the four frontend ratchets, i18n parity.

## L9 — Encounters end to end — DONE

- [x] Encounter activity: the server side came with the session engine and is held by its
      tests (unit and PostgreSQL journeys): `begin` opens an encounter on the character's
      authored greeting (`provenance="authored"`, never quoted back), `_character` gives the
      actor its name, persona and what it is doing now, `npc` is admitted for the eighteen keepers
      and the eight residents alike (`character_ids`).
- [x] From the World: a resident of the square is a target like a person (`SceneTarget`
      `folk`): offered by the action button when near (`nearest`), by a click on them
      (`FolkView.target`), approached to where one meets them (a seat's approach, else where they
      stand), opening the quarter on a conversation with them (`encounterActivity` → `npc`
      through the activity chain → `LanguageWorkspace`: practise tab, the preparation on that
      character). A keeper still opens its venue by its door. The action names them, « Talk
      with Marco » in the quarter's language once its words are read, else their role; the
      residents' roles now agree with their characters' gender (fr, de, es, it).
- [x] Dashboard flows: the catalogue's encounter card, entered at a venue, starts on its keeper;
      the preparation never sends a character its list does not show (none before the cast is
      read, then the one asked for).
- [x] Open-session conflict per language: a language holds one open session, practising or
      paused as the server counts it. Met beside a character while one is open, that session
      comes first and a status line says the character waits for the next one
      (`languageQuarter.encounterWaits`, six languages); the next « New session » opens on them,
      once (`useEncounterEntry`), and any choice of the person lets them go. The browser double
      of the workspace now counts an open session as the server does (a session under review
      is not). One lookup of a character's name (`lib/language-quarter/cast.ts`), the session
      panel's copy removed.
- [x] World panel framing: one visible title per panel, decided once in `world.css` for every
      hosted page — a page showing its own `h1` titles the panel and the panel's title stays for
      assistive technology; the private notice and the close keep their row (the dialog header
      reserves the close's width). Looked at: a meeting (desktop, phone), the dashboard, the
      quarter at its doors, beside a resident and behind an open session.
- [x] Proof on production builds: 99/99 journeys on the lot's first build (the World's whole
      subset, the quarter's doors and residents by keyboard and touch), then 89/89 on
      the final one (the quarter with the open-session conflict, its notebook, the seven Theatre
      files, private practice, and in the World: focus, meetings, the seated dashboard, the
      interface, touch, compact social, the art tour); unit 208 files / 1302 tests. Art tour
      texture budget over three runs: day 103.1–109.7 MiB, night 119.4–121.3 MiB (ceiling
      128); alone 103.1 / 119.4, as in L8: the figure rises with the machine's load, by up to
      6.6 MiB.
- [x] Cold review, file by file: a character asked for in the World could be sent before the
      quarter's cast was read, the list showing nobody (red, then fixed: only a listed
      character); the conversation asked for behind an open session was lost at « New
      session », the comment promising otherwise (`useEncounterEntry` and the status line);
      the browser double counted a session under review as open, unlike the server; the session
      panel kept its own copy of the cast lookup; the World's pictures of the quarter were
      attachments the list reporter never writes (now files, looked at); a click on a resident
      had no test (`folk-view.test.ts`); `choose` crossed CC 15 with the residents' branch (the
      person-target guard extracted, ratchet back to 33). Mutations 14/14 killed (the encounter
      chain, the waiting rule, the preparation, the cast). Not proven red: the framing rule
      (CSS, held by the journeys' one-title assertions on the build). tsc, ESLint, Prettier, the
      four ratchets, i18n parity clean.

## L9b — The owner's review of the quarter (20 November, morning)

Seen in the running World: the quarter sat against the theatre. Asked, and done:

- [x] The town moved north (a red arrow on a picture) until it keeps the border the house keeps
      along the World's north edge (`TOWN_TOP` = the house's first row, 6): the rue Haute at y 6,
      the grand-rue at 26.5, the Grand-Place at 41.5; the theatre stands apart, in line with the
      private studio (its north wall on the studio's, y 62). A test holds both
      (`language-quarter.test.ts`).
- [x] The streets re-dealt: the station, the post office and the hotel up the rue Haute, west of
      the clinic; the tapas bar, the pub and the tea house on the grand-rue where they stood, an
      alley between each, their terraces out on the street (barrels kept off the gate's line);
      the café and the trattoria alone on the Grand-Place where the three bars were, their
      terraces before them, the fountain a step south of the tables. Held by a test of the rows.
- [x] The red bandstand in the middle of the little green at the entrance (between the walk, the
      plaza and the lane), a bench either side looking at it; the plaza's south bench, which its
      roof would have hidden, frames the welcome from the west. The green-striped stall removed.
- [x] Ways: the walk leaves the terrace north along the house to the gate, and east to a lane
      that runs from the plaza down to the theatre's door (lamps along it); the decor the town now
      covers is gone or moved with its meadow (orchard, hives clear of every crown, the great oak
      and its squirrels, the birch stand, pines on the far rim) south-east of the town; LIA's
      orchard and cloud-watching visits followed it. Version 26, catalogue regenerated, dev API
      reloaded.
- [x] The characters' greetings are no longer read aloud by the device's voice (asked): the
      greeting shows in its bubble, the shop bell or the guitar rings; `onGreeting` carries the
      speaker alone, `audible()` and the voice's `volume` parameter removed with their tests.
- [x] Proof of the re-laid town on a production build: 106/106 journeys (the World's whole
      subset, the quarter, its notebook, the theatre), art tour texture budget day 103.8 MiB,
      night 116.7 MiB (ceiling 128).
- [x] Later the same morning, asked one by one: one paving under the whole town instead of the
      cobbles (the `cobble` ground deleted with its painter), running round it and along its west
      side up past the station; the gate a step clear of the tapas bar (the bars re-spaced); the
      café's and the trattoria's parasols removed; the chess player moved into the bandstand, his
      board drawn on its floor (`chessSet`), met from its steps — the bandstand is his pose prop,
      so it never masks him — and the `chessTable` kind deleted.
- [x] The polish pass (asked: details, animations, little scenes, placement, coherence, with
      humour): the musician plays to an audience only, and alone tunes now and then; the tourist
      reads her map the wrong way up now and then (her own work, `lost`; the tourist office's
      keeper keeps hers the right way up); the bandstand's string of bulbs, drawn but never lit,
      now lights at night with a pool on the chessboard (`bandstandBulbs`, one door for the
      drawing and the light); the gnome tours the town — under the station's clock, before the
      pub's bench, at the tourist office's timetable, at the bandstand's foot, at the café's
      terrace (13 stations, prime to its stride, each held clear of the crowns in front); LIA
      stops in town, with lines in six languages and descriptions on the server's list (a bench
      before the bandstand where the only concert is a game of chess, the station's clock, the
      café's terrace where it orders nothing); a lime in the rue Haute's gap, a plane over a new
      bench at the square's east end, lanterns along the west walk; a cherry planned by the gate
      dropped once seen to stand hidden behind the tapas bar.
- [x] Proof: World and quarter suites 208 files / 1 312 tests, backend World 446, tsc, Prettier,
      ESLint, the four ratchets, i18n parity; pictures of each part, day and night
      (`scratchpad/bench/l9b`). The final build's journeys follow.

## L9c — The owner's review of the quarter (20 November, afternoon)

- [x] What the characters hold was glued to their bellies, unreadable: it is now held out before
      them at arms' length, larger, read from above — a street map unfolded wider than its
      reader (its folds, two parks, a lake, two roads), a book open on two printed pages, a
      laptop open with its keyboard and its silver lid, on the knees of whoever sits (her hands
      on its keys, `type`), a guitar with its soundhole, its neck out past the side to its
      headstock. The arms reach them (`hold`, `strum`). Oracle: `folk-held-objects.test.ts`
      reads the kit and the arms as boxes — clear of the torso's front, as wide as the body,
      below the face, both hands at the object.
- [x] The chess player read as a man beside a table: in this projection a board south of him
      shows at his side. The set is turned square to the camera (`CHESS`, `chessPoint`, one
      geometry for the art and the seat): he sits up the stage facing us, the board straight
      before him, the empty stool in front; the table, the one part of the bandstand that
      stands before him, cuts his knees as a mask (`paintSeatFront`, the renderer's
      `seatFront`); he ponders chin in hand and never reaches over the board (its mask would
      cut his hand). A seat may face a diagonal (`PoseSlot.heading`).
- [x] Then the roof sat on his head: from the camera his crown stood 14 px above the front of
      the eaves. The bandstand stands taller (`BANDSTAND_HEIGHT` 6.4, slender columns) and
      the set a step forward of the stage's centre (`CHESS.forward`, `chessCentre`): his
      crown is now 27 px under the eaves, a test holding it 12 px clear at least.
- [x] Proof again on a production build after the roof: 106/106 journeys, texture budget day
      102.5 MiB, night 117.7 MiB (ceiling 128).
- [x] A tree in front of the striped stall tangled its crown with the awning: removed, and a
      guard reads every tree's crown and every stall's and kiosk's box as the camera sees them.
- [x] The tourist office moved halfway from the plaza to the café; the square's lamp beside it
      stepped east, clear of its door; the gnome's station at its timetable follows it.
- [x] The street musician plays whole songs everybody knows where the quarter's language is
      spoken, three per language (two in Mandarin: none other both known to all and surely in
      the public domain): Frère Jacques, Au clair de la lune, Sur le pont d'Avignon; Greensleeves,
      Drunken Sailor, When the Saints; La Cucaracha, Jarabe tapatío, the anonymous Romance; Ode an
      die Freude, Für Elise, Alle meine Entchen; Santa Lucia, Funiculì funiculà, La donna è
      mobile; Mo Li Hua, Song Bie. Public-domain melodies only (traditional, or composers dead
      for more than seventy years: Beethoven, Verdi, Denza, Cottrau, Weckerlin, Ordway; O sole mio
      refused, protected until 2042), checked against published scores, in original arrangements
      rendered offline by plucked-string synthesis tuned to a cent (`world-quarter-audio.py`, 15
      to 34 seconds each, 3.1 MB in all). While the person is within earshot he plays them one
      after another, a breath between, never the same twice running, louder nearer, fading out
      of earshot (`Soundscape.busk`, `sim.audience`, `audienceLevel`, `StreetRepertoire`); the
      former guitar cue, never shipped, is gone.
- [x] Proof on a production build: 106/106 journeys (the World's subset, the quarter, its
      notebook, the theatre; every sound decoded, the 17 pieces among them), art tour texture
      budget day 101.6 MiB, night 113.6 MiB (ceiling 128); World suite 188 files / 1 124 tests,
      backend World 446, tsc, Prettier, ESLint, the four ratchets.
- [x] (21 Nov) Strings of lights « comme sur le bord de la terrasse »: along every house's roof
      (16 houses, 9 or 12 bulbs each), in swags under the three sides of the bandstand's roof
      turned to the camera, down the four visible ribs of the tourist office's dome (none before
      its « i »), and one bulb between each two of the gate's pennants; each lit at night by its
      halo. One string module for the terrace and the quarter (`art/festoon.ts`); every roof
      declared once (`art/quarter-roofs.ts`) and read by its recipe, its string and its glow. The
      refactor proven to draw every house, the bandstand, the gate, the kiosk and the terrace
      stroke for stroke as before, the strings apart (a recording of every canvas call). Oracle:
      `quarter-festoons.test.ts`, three mutants killed. Night cost measured (WORLD_PROTOTYPE.md).
- [x] (21 Nov) Five names the street could not read, found while looking at the strings: the
      hotel's, hidden whole behind its balcony and marquise (now an enamel plate on the balcony's
      railing); the tea house's and the noodle bar's, under their canopy (now a board hung from
      its edge); the tapas bar's, its letters' tops under the balcony's slab (a shallower balcony,
      the board a little lower); the clinic's, under its cornice's lip (the board a little lower).
- [x] (21 Nov) The quarter's FAQ section, which was missing: 11 questions in the six languages
      (`faq.sections.language_quarter`, icon and place after the Theatre), its English mirror in
      `docs/knowledge/46_language_quarter.md`; the Spanish name aligned on « Barrio de idiomas ».
- [x] (24-25 Nov) The keepers walk a little about their shops and come back to their door from
      time to time (`round` posts, `KEEPER_ROUND_RADIUS`, stops along their own front, hands off
      the counter while walking); when it rains, the quarter's people and LIA open a small umbrella
      out under the sky, never the person's avatar nor a visitor's (`art/umbrella.ts`, the
      bandstand keeping its chess player dry), each umbrella's colour apart from its holder's hair
      and hat, the colours shared out evenly. Oracles: `quarter-folk.test.ts`,
      `umbrellas.test.ts`, eight mutants killed. FAQ (world q17, quarter q10) in six languages.
- [ ] Proof on a production build of the strings, the names, the rounds, the umbrellas and the FAQ.

## L10 — Documentation, FAQ, maps, configuration, final gates

- [ ] `LANGUAGE_QUARTER.md`, `WORLD_PROTOTYPE.md`, knowledge corpus, ADR-396 + indexes + living
      maps (six languages, `language_learning` brick), CLAUDE.md pointer + AGENTS sync, FAQ
      (six languages) + `release:sync-counts`, env templates and the four live files.
- [ ] `task lint`, backend fast unit + targeted integration, frontend tests + coverage, browser
      journeys, migration replay; final cold review.

## L11 — Long texts everywhere, back to preparation, duplicate (owner request, 24 November)

Owner, 24 Nov: every field a person types may hold a large text (a vocabulary list, a written text
pasted to set a conversation's context); make sure no other refusal of the card kind waits, in
writing or aloud; let a prepared session go back to its preparation; duplicate any session from the
history to replay it with the same settings, or a little changed, without typing everything again.
Inventory (24 Nov, measured in code and production): the inputs were bounded far below a pasted text
(setting 4 000, focus 200, goals 600, help question 300, objective 1 000); many model fields were bounded
only in their JSON schema while their prompt asked for prose (the card's brief, a help translation of a
4 000-character partner line in 1 200, a debrief summary of « three to five sentences » in 1 200, an
exercise set's focus in 300); one broken optional part (an inline note, a debrief item) refused a whole
paid answer; the coach slot's default output cap (3 000 tokens) is below what a debrief holds; the
written context guard counts bytes × 2 (4-6 × the real tokens, a refusal on a small-window model); the
Live instruction carries the whole scene with no budget (OpenAI Realtime caps instructions and tools at
16 384 tokens); a paste past a field's limit is cut by the browser in silence. Production: no language
debrief ever ran; Claude Sonnet 5.5 (1 M window) on both language slots.

- [x] L11a: input bounds for pasted text (one constant per kind, published, enforced, no migration:
      encrypted text columns); the person's words apart from the partner's line.
- [x] L11b: every model field a long input reaches: its bound stated in the prompt from its constant,
      sized to what it transforms; an optional part or a list item outside its bound dropped (logged),
      never the whole paid answer; default output caps sized to the schema; the context guard through
      `count_external_tokens`.
- [x] L11c: Live: one instruction budget for every provider, the oldest turns dropped first and said,
      a scene too long for the voice refused before any provider call (six languages).
- [x] L11d: back to preparation while preparing (modality editable before the start; a paid card kept
      while what it was written from is unchanged); duplicate from the history at every phase, and
      « practise again », open the prepared form; Theatre aligned (modality, duplicate).
- [x] L11e: a counter and a stated cut on every long field; long descriptions clamped; FAQ ×6,
      knowledge corpus, tests (unit, PostgreSQL, vitest, e2e), gates, cold review.

## Review log

**L11 (24 November, evening).** Measured on Claude Sonnet 5.5 through the new code (dev container,
fictional content, nothing stored): a custom scene of 10 663 pasted characters gave a valid card
(17.7 s, brief 2 451 of 3 000), two partner turns with their inline note (3.5 and 4.8 s), a
translation help (864 characters) and a checked debrief (26.6 s, 3 520 output tokens: 5
corrections, 8 entries, a grammar point), no part dropped, 0.134 EUR; an earlier run of the same
journey was cut by a recreation of the dev stack after about 0.13 EUR, its results lost. The same
measure found a defect of the lot: Claude counted 1.56 times the reference encoding (6 070 against
3 880), so the context guard's margin went from 1.5 to 2 (test pins the ratio). Remaining limits:
a model call is held inside its HTTP request (slot timeout at most 65 s under the proxy's 85 s
ceiling), so a much longer debrief on a slower model could still time out; the brief lands at
73-90 % of its stated bound (three samples); Live was not heard (owner's key).
Gates: backend unit 62 320 passed (10 red, all from other lots' uncommitted work), PostgreSQL
training 116, MyPy src clean, frontend 24 223 of 24 224 (the Tailwind scan cap, crossed by 21
untracked sources of other lots: this lot folds its two modules into `ui/textarea.tsx` and
`lib/language-quarter/preparation.ts`, adding none), e2e 14/14 with the new journey looked at
in three themes and two sizes.

**L11 robustness review (24 November, night).** A defect of the lot, fixed: « Edit the
preparation » (new on the card screen) and the Theatre's edit stayed clickable while a card or a
search was being written, and a save revoked that paid run (the revision fence keeps a stale card
out, the money is spent); a start or a resume was clickable too and refused by the server
(`training_producer_busy`). `TheatreControls.runBusy`, read from `trainingRunBusy`, now holds
those three until the run ends, never a pause or a stop (three tests). Checked and kept: an edit
keeps exactly what the card reads (`keeps_preparation` compares every profile field the card
prompt renders); production's training slots set `max_tokens` 5 000 to 10 000, above the debrief
measured (3 520). Open, each for a decision: the written exchange has no history window (32 turns
of up to 12 000 characters can outgrow a slot's window: the next turn and the debrief are refused
before any spend, `training_context_limit`, and the debrief is lost); no training call carries a
cache marker (a provider whose cache is explicit re-bills the pasted scene every turn); a
required prose field past its bound still refuses the whole answer; the Live envelope is one
fixed number for every provider; the bounds tests list each field by hand (no generic guard);
proofs cover one model family, not the exercise set from a pasted list, the Theatre's long
documents, nor a Live session heard.

**Those open points, decided and done (25 November).** The owner's decisions and the lots T0-T12
live in `docs/superpowers/plans/2026-11-24-training-long-texts-robustness-analysis.md` (§8): a
history window that leaves out only what a slot cannot hold and says so (to the model and on
screen), a scene refused when it is saved, the sentence cut of a required prose field a quarter
past its bound, the session's scene above the cache marker for the repeated calls, a compression
target above a long voice instruction, a log that recalibrates the estimator, and one guard for
every bound of every answer schema. For ADR-396: cite that section rather than restating it.

**Production fix (24 November).** « Ma propre situation » in Spanish answered « Le modèle n'a pas
renvoyé de réponse exploitable » five times in a row (17:31-17:38 UTC, `language_coach` slot):
each card was valid JSON but its `partner_brief` ran 1 724 to 1 904 characters against a bound of
1 200, written as a bare number and carried by the JSON schema alone, while the prompt asked for a
rich brief without saying its length (proven by replaying the exact call three times, 3/3). The
card's free-text bounds are now constants (`LANGUAGE_CARD_*_MAX_CHARS`), the setting and the brief
state theirs in the prompt from the same constant (test « the bounds a prompt states »), the brief
cap is 3 000 (2/2 cards valid with a stated bound, 1 755 and 2 161 characters), and a refused
answer logs `training_answer_invalid` with its broken fields and error types, never its words, in
both the Language and the Theatre policies (`training/errors.invalid_answer`). For ADR-396: a long
prose field's bound is stated in the words of its prompt, a schema's `maxLength` is not read.

**L6 (19-20 November).** Checked, file by file and line by line, the notebook, the review runner,
the progress, the exercise set (answering, results, coach grading), their hooks, rules and wiring
in the workspace and the session panel, then looked at every new screen in a production build
(Chromium, 1280 px and 390 px), light, dark and OLED, axe-clean in each: the notebook, its add
dialog, a review card, the progress, a set's preparation, the set ready, being answered, graded
and corrected by the coach. Found and fixed on the way: the server bounded an exercise answer
(400 letters) without publishing it (`language_answer_chars`, every language bound now proven
equal to its enforcing model); a closed set's translation read « awaiting the coach » though the
coach is admitted under review only (« not graded », grey: inactive); a long objective or focus
was cut by `slice` in UTF-16 units, mid-word, unmarked, able to split an emoji (`lib/fit-text.ts`:
letters as Python counts them, a cut at a word, marked); a custom situation and a set repeated one
line as title and goal (the scene under the objective; a sentence saying how a set goes); a set's
preparation promised « the situation card », its notes were kept from « your partner »
(`DRILL_WORDS`); the deletion notices said the review history goes with an entry, while the server
keeps it, wordless, for the progress (six languages); the gap's name would have been read in the
practised language's voice (`lang` of the reader); a search typed in one language followed the
person into another (each language's space is keyed); the review rating and the correction trend
chose their tones in the component (`reviewRatingTone`, `correctionTrendTone`); the progress
thresholds lived in their module (`core/constants.py`); a radio group was named by its translated
label (`useId`); the notebook crossed CC 15 (toolbar and pager extracted, ratchet back to 33) and
an option radio lacked an explicit label (a11y ratchet back to 0). From the pictures: the weekly
chart clipped its two-digit ticks (a −24 px margin; the axis now as wide as its widest number,
written in the app's language), the memory bars' tracks varied with their count's width, a
correction's category collapsed onto its count on a phone. The mutation bench rewrote files in
Windows text mode, turning LF into CRLF in the working copy: it now reads and writes bytes.
Proven: 74 UI mutations — 71 caught (ten by tests added for them: the due day in the person's
timezone, a search as a filter, an entry brought back, a dismissed deletion of one or many, the
selection let go after a removal or a page turn, no level advice without a suggestion, the
bring-back door, the score), two guards removed as unreachable (the send's busy guard behind
`isLoading` and the command runner; the pager's, which the primitive owns), one equivalent
(an unanswered item's grade, never rendered); hermetic journeys 10/10 on the final build (the new
`smoke/language-notebook.spec.ts` and the quarter's first file, both on the shared
`e2e/fixtures/language-journey.ts`); the whole frontend suite on the final state (1 712 files,
23 445 tests); tsc, ESLint and the four ratchets clean;
backend 60 901 unit tests, the two documentation guards red for the known reason (ADR-395 and
`LANGUAGE_QUARTER.md` outside the git index, not this lot's). Not proven red: the per-language
space key, green in the browser journey only (a red proof costs a rebuild per mutant).

**L5 (19 November).** Checked, file by file and line by line, every component, hook and rule of
the workspace, then looked at every screen in a production build (Chromium, 1280 px and 390 px,
reflow at 320 px), light, dark and OLED, axe-clean in each theme at each of the seven stages
(learner setup, catalogue, the four preparations, card, practice, debrief, history), plus a
refused profile change, a failed read and the World's counters. Found and fixed on the way: a
refused profile save or removal rejected an unhandled promise and said nothing (the hook answers
`null`/`false` and keeps the refusal; the store's eight codes are worded in six languages and held
by a backend guard); a failed read left a blank screen (an alert whose « try again » keeps the
focus while it reads, then hands it to the heading); six new functions crossed CC 15 (decomposed,
ratchet back to 33), among them the « is a run under way » expression the Theatre copied seven
times (`trainingRunBusy`, `exchangeSettled`, now shared); the draft's `dirty` flag was never
written and `selection` never read (a per-language draft of the person's own situation, guarded
by the words actually typed); a resident's role was cut out of its cast identity
(`QuarterResident.role`); a replay sent `piece.sequence` where the server counts retained turns
(`index + 1`); the debrief jumped from h2 to h4; the Theatre's words leaked into the quarter
(« rehearsal », « actor », « repetition », « Start rehearsal »): one door, `TrainingWords`, for
every shared component. From the pictures: two catalogue headings and every choice-card legend
had no icon (the legend icon is now required, the MCP settings included); « All » read as clearing
the venue filter (« All themes », the group named « Filter the situations »); the language badge
repeated itself; a catalogue situation's preparation left half its card empty (it now presents
the place, the theme, the entry level and what the card will hold); an encounter promised a card
it never has. Proven: 59 UI mutations caught (strict runner: a suite that does not compile is never
a kill, after three false kills under the first runner), hermetic journeys 57/57 (the quarter, the
seven Theatre files, private practice entry, MCP confirmation and configuration), the whole
frontend suite on the final state (1 702 files, 23 317 tests), tsc, ESLint and the four ratchets
clean, backend 250 unit tests and the route integration test. Left for L9 (its
scope): the World panel's title above every hosted workspace's own (Workboard, Theatre, Focus, the
quarter), fixed there once for all.

**L4 (19 November).** Checked, file by file and line by line: every language call admitted by
its policy before capacity, published once under the same authority, its answer checked
locally and never rescued; the learning fence taken after the training one (the only order any
path takes both); a debrief's notebook upserts, reuses and summary in its transaction; reuse and
drill reviews keyed on (session, mode, entry) so a second debrief reviews nothing twice; an
entry linked to a waiting translation is rated only once graded. Proven by eight unit mutations
and seven wiring mutations, each caught. Found and fixed on the way: an edit changing a
session's language left `practice_language` behind, so the one-open-session-per-language rule
could be slipped past (mine, L1; regression test proven red without the fix); session summaries
were erased with their session (now `SET NULL`, like notebook entries); a checkpoint retry lost
its paid card and could not start (now inherited); `check_drill` kept sets of 4 items that the
stored schema (min 6) could not read back; a reuse required the entry's article and exact form,
so « attempted » could never count (`holds_term`: articles aside, inflections, CJK as written);
help read the partner's private brief and could give away the information gap (help now sees the
learner's card); a spoken exercise set could be created (refused, written only); a keeper's
activity was English prose built in Python (now in `language_cast.txt`, boot-checked); prompt
words restated schema bounds (now placeholders from one constant each); `run_reads` kept its own
copy of the producer purposes (now `PRODUCER_OPERATIONS`); four `publish_*` repeated their seal
(one `_seal`). Ratchets: CC back to 238 (`check_debrief` and `reserve` decomposed), mypy clean on
404 files, migration replay green. Left for L5: the v1 language components still call the removed
routes (rewritten there); not mine: the doc audits read untracked ADR-395 and
`LANGUAGE_QUARTER.md` as missing (git index).

**L1 (19 November).** Checked: per-language uniqueness held twice (service check NULL-safe with
`is_not_distinct_from`, partial unique indexes as the authority, proven by an `IntegrityError`
test); creation receipts counted per feature (backfilled from attempts on upgrade, a deleted
attempt's receipt stays uncounted once); profile writes revision-checked under the account
fence and the learning lock, goals encrypted, reads and deletion outside the capability; no
import cycle (`language_learning` never imports `training`); stale `LANGUAGE_QUARTER_LIVE_CELLS`
in a live env file is ignored (`extra="ignore"`) and was removed from `.env`/`.env.prod`.
Found and fixed on the way: `training.invoke` had crossed CC 15 with the prototype's partner
check (extracted `_held_to_target`); `TrainingService.create` crossed it with mine (extracted
`_practised`); three copies of the private response/refusal helpers unified
(`core/private_http.py`, `raise_private_refusal`); the dev API served a 500 on the language
workspace between the model reload and the dev migration (migrated, healthy). Not mine, left
for their owners: `lint:docs` reads untracked ADR-395 and `LANGUAGE_QUARTER.md` as missing (git
index), the FAQ count moved to 595 elsewhere (sync at L10), `theatre_prompt_version` exists
against the 11 November rule (reported).
