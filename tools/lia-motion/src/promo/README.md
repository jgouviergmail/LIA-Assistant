# LIA promotional film — « Ton quotidien. LIA garde le fil. »

A 194-second motion-design film in French, 1920 × 1080 at 60 fps, cut to the
measured beat grid of an original soundtrack. Since 2026-11-14 it is the
landing's presentation film and opens the repository's README (ADR-341
amendment). Its thread speaks to everyone: six chapters, each a strong scene and then an illustrated
enumeration of the capabilities behind it, before everything links up.

Unlike the earlier presentation film, the product screens here move: they are
rebuilt at 1.6× the application's scale from the current captures
(`apps/web/public/screenshots`), with the interface's French labels, the domain
colour code (`apps/web/src/lib/domain-tone.ts`), Lucide chrome, filled Material
Symbols in cards and the companions' real rig (`@/components/eyes`). All names
and data are fictitious; no account or provider is contacted.

The companions (`parts/Companion.tsx`) are drawn at their native size — the
skin is em-based, so a frame size is a font size, never a scaled bitmap — with
bodies taken from the reviewed originals at 1024 px (`public/promo/companions`,
hashes checked against the application's manifests, see its `PROVENANCE.json`)
instead of the 192 px the application ships for its widget. Their faces are
played by the product's rig runtime, stepped at 60 Hz from each script's origin
(deterministic and cached): expressions, gaze, nods, gestures, blinks.

## Story, on the beat grid (`timing.ts`)

| Beats | Seconds | Section | Message |
| --- | --- | --- | --- |
| 0-15 | 0-8 | `Opening` (hook) | Ten domains, one per beat: « Ton quotidien est éparpillé. » |
| 16-23 | 8-12 | `Opening` (reveal) | The thread links them on the drop: « LIA garde le fil. » |
| 24-47 | 12-24 | `Context` | The dashboard builds itself; the thread links its sources; memory |
| 48-63 | 24-32 | `Chapter` 1 | « Les autres répondent. LIA te connaît. » — memory, interests, habits, personal growth (rehearse, practise a language, focus), portrait, psyche, personalities and avatars |
| 64-95 | 32-48 | `Action` | One sentence, three specialists in parallel, one click on « Confirmer » |
| 96-111 | 48-56 | `Chapter` 2 | « Elle fait le travail. » — documents, images, skills, MCP and plugins, knowledge spaces, writing with tracked suggestions, interactive pages |
| 112-143 | 56-72 | `Inbox` | « Ta boîte, déjà triée. » — Tools › Mail's analysis: new mails classed once (Urgent, Action attendue, Important, Information, Facturation, Inutile), « À voir d'abord », the reply LIA prepared opened in one click, a promotion put back in its place « Toujours pour » its sender |
| 144-271 | 72-136 | `Spaces` | « Tes espaces à toi. » — five spaces at work, twelve seconds each, each on its own page beside a picture of the moment it serves: Writing (« Demander à LIA », the proposal in tracked changes, « Accepter »), Media (tonight's programmes, a film kept « À voir », « Me le rappeler », the cinema), the Theatre (LIA plays the other person, the written review and its « Formulation proposée »), the Language Quarter (an order in Italian, its correction, a word for the « Carnet ») and Focus (a timer shared with two connections, then « Mon bilan ») |
| 272-287 | 136-144 | `Anticipate` | On the phone, LIA writes first; one tap decides (the breakdown) |
| 288-303 | 144-152 | `Chapter` 3 | « Elle n'attend pas que tu demandes. » — proactive notifications and discussions, reminders, routines by time, condition or webhook, media (a listed film on the air), radio |
| 304-311 | 152-156 | `Simple` | Computer and phone, four settings in four clicks |
| 312-327 | 156-164 | `Chapter` 4 | « Partout avec toi. » — Live and Live direct, calls, Telegram, SMS, the mobile apps, the World, six languages |
| 328-339 | 164-170 | `Chapter` 5 | « Ton cercle, connecté. » — relayed messages, connections, read-only sharing, shared capabilities, access log |
| 340-355 | 170-178 | `Chapter` 6 | « Tout est tracé. » — registers, cost, human validation, export, security, dashboards, open source |
| 356-375 | 178-188 | `Linked` | Twenty-four capabilities around LIA: « Tout est relié. » (riser and build) |
| 376-387 | 188-194 | `Outro` | « Ton quotidien. LIA garde le fil. Tu gardes la main. » on the final hit |

The application windows wear the header of v6.0.0 (its sixteen destinations, `parts/Ui.tsx`)
and a chat answer its composed form (a kicker, then the lead). The inbox scene plays on one
more pass of the measured groove (`MUSIC_EDIT`), its riser opening the spaces on the full bars
of the recording; the groove follows, its riser lifts into the full bars once more, and the
groove again leads into the breakdown: every seam is measured
(`timing.ts`), and no new music was generated. The spaces' frames live in one module
(`scenes/spaces/timeline.ts`) read by the scenes and by the sound plan alike. The Media
space shows the stills generated for the public captures, copied by `npm run assets` from
`apps/web/e2e/capture/media-stills` with their `manifest.json` (model, prompts and hashes);
every title, channel and person is invented. Each space stands beside a picture generated for
the film (`public/promo/spaces`, whose `manifest.json` holds the model, the prompts and the
hashes); every person and place there is invented too.

Every word on screen lives in `copy.ts`; claims are the landing's own
(`landing.*` in `apps/web/locales/fr/translation.json`). Another language is
another copy object and another reviewed render.

## Render

From `tools/lia-motion`, with Node 24 and FFmpeg on the path:

```powershell
node scripts/render-promo.mjs stills 480 1770 4200   # review stills
node scripts/render-promo.mjs inspect 0 7799 20      # text overflow / edge / overlap audit
node scripts/render-promo.mjs render 0 719           # one section (repeat per range)
node scripts/render-promo.mjs audio                  # music + effects, ducked, -14 LUFS / -2 dBTP
node scripts/render-promo.mjs mux                    # master MP4 (CRF 14) + verification.json
node scripts/render-promo.mjs web                    # review/web MP4 (CRF 20), audio from the mix
node scripts/render-promo.mjs beats                  # the landing's beat map, from the film's clock
python scripts/package_promo_landing.py --label <name> --hosted-manifest <file> --hosted-sha256 <digest>
```

Outputs go to `exports/lia-motion/promo/` (ignored by Git). Sections are
rendered as separate chunks so one can be redone alone; `mux` concatenates the
chunks in order and adds the mix, and refuses a `chunks/` folder that does not
tile the film exactly (a chunk of another cut left there is named, never joined).
`package_promo_landing.py` builds the landing's renditions, the README's player and
alias and the manifest (from the one the release serves, checked by its digest): every
rendition takes its audio from the PCM mix, never from the master's AAC, and decodes at or
below -1.0 dBFS true peak, its audio alone encoded again with the trim it needs when AAC
overshoots ([publication](../../../../docs/technical/MOTION_DESIGN.md)).

## Sound

`sound.ts` places each effect so that its measured peak lands on its visual
event, and lists the four gestures under which the music dips briefly (send,
confirm, the reply opened in the inbox, the tap on « Oui, vas-y »). The music, the effects and the generated
image are recorded with their prompts, generation ids and hashes in
`public/audio/promo/PROVENANCE.json`.
