# ADR-330 — Landing media served without runtime work: pre-generated illustrations, and a video the operator declares

**Status:** Accepted — 2026-10-01, owner request: a looping, AI-generated video
between the hero and the promise section, with play/pause and sound controls and
a credit line; the section titles pulsing on the music while the sound is on;
and blog illustrations that « take a long time to load ». Owner arbitrations on
the way: the video is hosted on a server of the owner's (not committed, not
linked from X), under the host's default name; the sound keeps playing while
the reader scrolls; a copy is hosted only with the author's accord.

**Amends:** ADR-215 / B03 (the host-neutral image gains a RUNTIME media origin,
never a build-time one), ADR-136 (CSP: `media-src` gains `https:`, the posture
`img-src` already had), `docs/technical/LANDING_PAGE.md` (structure, blog
illustrations, the video section).

## Context

Measured before anything changed (2026-10-01):

1. **The blog illustrations were 28 PNG masters of 2752×1536 RGBA, 6 to 9 MB
   each (194 MB in `public/`, copied into the production image).** The image
   optimizer on the Raspberry Pi decoded one per variant per cache expiry:
   0.4–0.6 s per cold variant, up to 4.8 s of time-to-first-byte when the 14
   cards of a page arrived together, and the cache is emptied by every deploy.
   Its `/_next/image?…` responses carry no file extension, so Cloudflare marks
   them `DYNAMIC` and never caches them — every visitor's every variant reached
   the Pi, while a plain file under `public/` is cached at the edge by
   extension (`MISS` then `REVALIDATED`, a 304 per request). The social image
   (`og:image`, `twitter:image`, JSON-LD) pointed at the raw 8 MB PNG, declared
   as 1200×675; X refuses images above 5 MB, so no card preview. And the 29th
   article (`tabular-administration`, v2.2.0) had no illustration at all —
   a broken image nothing noticed.
2. **The video is 306 s of 1080p24 whose picture is a halftone dither — noise
   for every encoder.** The master is X's own 10.4 Mbit/s encode (the variant
   list of the tweet, measured). A CRF sweep with VMAF against it: AV1 1080p
   gives 83 at 3.9 Mbit/s, H.264 1080p 85.5 at 5.8 Mbit/s, and **720p loses
   the dither at any bitrate** (VMAF ≤ 76 at 4–6 Mbit/s; visually, the dots
   turn to mush). Full length at 1080p is therefore 150 MB (AV1) to 220 MB
   (H.264) per file: past GitHub's 100 MB limit, and `public/` ships in the
   image. **X's video CDN refuses a third-party `Referer`** (`403` for
   `https://lia.jeyswork.com/`, `206` for `https://x.com/` and for none) —
   stripping the referer would circumvent a protection the rights holder set —
   and the official embed widget allows neither autoplay-loop-muted with our
   controls, nor the sound at our button, nor any reading of the frame clock,
   and loads X's scripts and cookies on every visit.
3. **The public pages are prebuilt and host-neutral** (B03, `generateStaticParams`):
   nothing deployment-specific may be in the build, which also rules out a
   `NEXT_PUBLIC_*` URL — it would put the owner's media origin into the image
   every self-hoster downloads. The CSP is serialised at build time too.
4. **Where a video can live**: the owner's VPS runs Caddy as its only listener
   on 443 (Let's Encrypt, HTTP/3, 20 TB/month) and serves static files with
   `sendfile`, Range and ETags; no CDN eviction, no third party.
5. **Synchronising titles with music**: the browser keeps the picture aligned
   with the sound it outputs, output latency included (Bluetooth: 150–250 ms),
   so a title driven by the presented frame's `mediaTime` is as synchronous as
   the picture; a FFT of the output would follow the loudness — the voice
   included — a frame late. The soundtrack has a steady pulse (129–134 BPM over
   the whole piece, measured by autocorrelation per 10 s window).

## Decision

1. **Blog illustrations are pre-generated static variants.** For every
   article, `apps/web/scripts/build-article-images.mjs` (sharp, the encoder
   Next ships) writes four WebP widths (`480, 768, 1024, 1536`) and a 1200×675
   JPEG for the social cards into `public/articles/`; `lib/blog/article-images.ts`
   is the ONE place that spells the names and the `sizes` of each surface
   (index cards, landing grid, article hero), `components/blog/ArticleIllustration.tsx`
   draws a plain `<img srcset sizes>` with `loading`/`fetchpriority` by
   position, and the article page announces its hero through React 19's
   `preload`. Nothing is resized at request time, ever; the masters are not
   versioned (git history keeps the 28 shipped before). A guard
   (`data/__tests__/blog-article-images.guard.test.ts`) refuses a slug without
   its full set, with a shrink-only list of articles still pending an
   illustration — it holds `tabular-administration`, whose illustration is
   the owner's decision.
2. **The landing video is the operator's, declared at run time.**
   `LANDING_MEDIA_BASE_URL` names the absolute URL of a directory holding
   `manifest.json` — the renditions, a poster, optionally a beat map, a
   credit, an AI-generated flag (schema: `lib/landing/media.ts`; every file is
   a BARE NAME resolved under that directory and nowhere else, the credit link
   is https or absent). `GET /api/landing-media` reads the variable at request
   time, fetches the manifest behind a 3 s timeout and a per-process cache
   (5 min, 60 s for a failure), and answers `{ video: null }` on anything but a
   valid manifest — a malformed variable is logged, never fatal. The section
   mounts in the browser only on a descriptor: without one, the page is
   exactly what it was. The renditions, the poster, the beat map, the manifest
   and a `PROVENANCE.json` are written by `scripts/assets/encode_landing_video.py`
   from a master kept outside the repository: AV1 and H.264, 1080p for
   viewports of 900 px and more, 720p for phones (`minWidth` in the manifest),
   AAC audio, names carrying the master's content hash so a year-long
   immutable cache is safe. Nothing owner-specific is in the code; the same
   files, attached to a release, let any operator host the video anywhere.
3. **Playback follows the reader.** Looping; the sources attach within 600 px
   of the viewport and the browser fetches ahead; playback starts when the
   frame is IN VIEW (not merely near — the first draft started early and
   paused at once), never under `prefers-reduced-motion` or `Save-Data` (the
   poster and the play button remain); a refused `play()` leaves the poster.
   **The sound is wanted by default** (owner decision, 2026-10-01): the first
   start is attempted WITH sound, and where the browser refuses sound without
   a gesture (`NotAllowedError` — the common policy on a first visit) the
   start falls back to muted, the sound button saying so; a click turns it on.
   Only that error triggers the retry: an `AbortError` from a `load()` racing
   a `play()` must not mute a video the browser would have played. A muted
   video pauses when it leaves the view or the tab, and resumes when back; a
   video with sound keeps playing — its music is what the reader chose, or
   accepted — and a floating control (pause, sound, back to the video)
   follows them. A browser that can play no rendition fires `error` and the
   section removes itself. `media-src` gains `https:`; the media origin also
   sends `Cross-Origin-Resource-Policy: cross-origin`, so the strictest
   embedder policy accepts it; the two JSON documents go through the web
   server and need no CORS.
4. **The titles beat on a map, not on a microphone.** The encoder analyses the
   soundtrack offline — spectral-flux onsets over 40 log-spaced bands, a tempo
   per 10 s window folded onto the piece's median, dynamic-programming beat
   tracking (Ellis 2007; its `alpha` is 8 because at 4 a loud off-beat hat was
   taken twice in 40 s of a synthetic track), each beat snapped to its onset —
   into `[ms, weight, bar]` triples (`lib/landing/beats-schema.ts`, bounded,
   strictly ascending). **The published instant is calibrated, never read
   raw**: the spectral flux of a transient peaks while it ENTERS the analysis
   window, so every onset is reported early by a fixed amount for a given
   window and hop — measured 2026-10-01 on a synthetic click track through the
   encoder's own functions, detected − true = −72.9 ms (standard deviation
   0.5 ms over 86 beats), nearly two frames before the drum; `ONSET_LEAD_MS`
   adds it back (bias 0.0 ms after, two edge artefacts left). **The bar phase
   is voted locally**, over ±16 beats on the low band: a bar opens where a
   beat's class leads the runner-up by 10 % and its mean reaches a quarter of
   the piece's median, never within two beats of the previous bar
   (`bar_flags`, unit-tested). A global `i % 4` was measured wrong on the
   shipped video — the tracker inserts or drops a beat in a breakdown, so the
   count from the start accented phase 0 for 55 s, phase 3 to 253 s, phase 0
   again, with margins up to 64 % — and the first local draft SUMMED instead
   of averaging, which marked a bar on the piece's first beat and fifteen
   pairs one beat apart. A tie or a bar-less passage marks nothing: on the
   shipped soundtrack 117 bars over 682 beats, 93 gaps of exactly four, the
   rest long stretches where the kick is even (every refusal on the margin,
   median 4.9 %, none on the floor). **The map's name carries the analysis
   version beside the master's hash** (`-beats-v2.json`,
   `BEAT_ANALYSIS_VERSION`): the file changes when the ANALYSIS changes, and
   everything under the media directory is served immutable for a year.
   The page loads the map through `/api/landing-media/beats` once the video
   PLAYS with its sound on — not when sound is merely wanted, so a start the
   browser turned muted fetches nothing — and a driver
   (`lib/landing/beat-sync.ts`) reads the presented frame's time through
   `requestVideoFrameCallback`, anchored on the frame's `expectedDisplayTime`
   when the browser gives it (the callback runs BEFORE the frame is shown),
   extrapolates between frames on the monotonic clock (`currentTime` where
   the API is absent), computes the value one display frame AHEAD
   (`BEAT_PAINT_LEAD_MS`, 16 ms: what a frame callback writes is painted at
   the next vsync), and writes ONE custom property, `--beat`, on `<main>`,
   with `data-beat` while it runs. The hero's `h1` (its lines — the entrance
   animation, filled forwards, owns the h1's own transform) and every section
   `h2` read it with `transform` alone: 6 px of lift and 4.5 % of scale at a
   full-strength beat (`--beat-lift`, `--beat-scale`, one place to tune; 2 px /
   1.8 % read as a tremor, the owner asked for a pulse, then for a more marked
   one), a **12 ms attack** (40 ms read late against the drum: a percussive
   visual wants a hit and a release, not a swell), a 180 ms release, a bar's
   first beat a quarter stronger — and **every beat pulses at least 60 % of
   the amplitude** (`BEAT_WEIGHT_FLOOR`): the map's weights are onset
   strengths scaled to their 95th percentile, so most beats sit at 0.3–0.7
   and, driven raw, the titles trembled on the loud hits and barely moved
   otherwise (measured: peaks of 1.6 % where 4 % was allowed); the weight now
   grades the beats, it no longer hides them. The origin follows the title's
   alignment (left from `lg` on the hero, centre below); nothing under reduced
   motion. Measured on the real soundtrack: 682 beats, median interval 451 ms
   (MAD 4 ms), 99.6 % of them on an onset stronger than the second around it
   — a figure the summary read on the PUBLISHED instant for a while and
   answered 9 % for a map that was right; it reads the analysis domain now.
   And the whole chain measured in a real Chromium against the dev server
   and the real 1080p video (a `MutationObserver` on the `--beat` writes, the
   presented frames through `requestVideoFrameCallback`, 15 s): 34 pulses for
   34 beats, every peak written between −6.7 and +27.5 ms of its beat's
   instant on the frame clock (median +9.6 ms — the attack's own 12 ms, one
   paint lead early), none farther than a display frame.
5. **The use-cases intro spans its column.** Its 48 rem cap put the title on two
   lines above a 1088 px grid at every desktop width; the cap and the 65 ch
   cap on the lead are gone, `text-pretty` keeps the last line whole.

## Amendment 2026-11-16 — priority belongs to the page being opened

React Flight emits image preload hints for server-rendered eager images, including
while Next prefetches a link. The blog index's first four cards and each article's
explicit server preload therefore downloaded illustrations on the landing before
navigation. `ArticleIllustration` is now a client boundary and owns the priority
preload: HTML SSR still emits the responsive head hint, and client navigation
emits it when the illustration renders; route prefetch emits neither. The maps
links in the public header and both footers alone set `prefetch={false}`, keeping
that route's dedicated stylesheet for a visit. Other links keep Next's defaults.
The hermetic `blog-illustration-loading` and `public-maps-prefetch` browser specs
exercise Flight hints, initial HTML without JavaScript, and styled navigation.

## Consequences

- The host serves no image resize and no video byte: the illustrations are
  9.5 MB of files cached at the edge (194 MB of PNG left `public/` and the
  image), the video's cost is the media origin's. A page that never scrolls to
  the section downloads nothing of it; a reader who never unmutes never
  downloads the beat map.
- **Hosting a copy of someone's video is a reproduction: a credit is not a
  licence.** The directory is uploaded only with the author's accord, the
  manifest carries the credit and the AI-generated disclosure, and emptying
  the directory removes the section on the next cache expiry — no deploy.
- An operator shows their own video by hosting a manifest; a self-hoster
  without one sees no section. Captions are not modelled: the first clip
  carries music and no speech; a media that carries speech needs a manifest
  field for a caption track before it is published.
- The hermetic proof (`e2e/smoke/landing-video.spec.ts`) emulates the
  autoplay policy on a REAL input event: under Playwright every `evaluate` —
  every `expect` evaluates — is a user gesture to Chromium (measured:
  `navigator.userActivation.isActive` false from load until the first
  `page.evaluate`, true for about five seconds after each one), so the
  activation flag cannot stand for a gesture; and the axe scan waits for the
  entrance animations to end — scanned mid-fade, axe composites a translucent
  text over the background and reported 61 contrast violations no reader ever
  sees.
- `media-src https:` lets a page load media from any https origin, as
  `img-src https:` already let images; the threat (exfiltration through a
  media URL) was already open through images.
- Left open, in writing: an HEVC rendition for Apple devices without AV1
  hardware (a 30–40 % smaller fallback than H.264); the illustration of
  `tabular-administration`; a measurement of the 1080p/720p choice on real
  phones.

## Amendment 2026-10-01 — the element belongs to the visit, and the beat reaches every page

Owner request the same evening: the video and its music keep playing while the
visitor moves between the public pages, every visited page's titles beat with
it, it stops by itself at sign-in; six beat-driven effects on top; and the hero's
planetarium switched off (`LANDING_PLANETARIUM_ENABLED`, the component kept).

1. **One `<video>` element for the whole visit.** `LandingVideoHost`
   (`components/landing/video/LandingVideoHost.tsx`) is mounted by the root
   `[lng]` layout around every page: it owns the element and a context through
   which the landing's section REGISTERS its frame. The section keeps its request
   (`/api/landing-media`), draws an EMPTY frame at the clip's ratio — the slot —
   and the caption; no page but the landing ever asks the server, and the player
   exists only once a frame has been registered. The element is never
   re-parented: React keeps it across `Link` navigations, and its three places
   are attributes of its container (`data-mode`): FRAMED over the slot, placed in
   DOCUMENT coordinates (`lib/landing/frame-placement.ts`: the rect plus the
   scroll offsets, written on the container, re-measured by a `ResizeObserver`
   of the slot and of the body, on resize and on load — it scrolls with the page
   natively, no per-scroll work); DOCKED bottom-left (the eyes keep the right)
   while its music plays with the frame off-screen or no frame at all — a small
   thumbnail of the same element with pause, sound, « back to the video » (a
   `Link` to `/{lng}#video`, client-side, so the element survives) and close;
   HIDDEN when muted or paused with no frame. The playback policy is unchanged:
   its observers watch the SLOT (`useIntersects` remembers which element it
   measured, so a new slot starts unmeasured rather than with the last one's
   answer, while « near » stays sticky across slots — the sources are never
   detached), and no slot reads as out of view. Close is the visitor's pause.
2. **The route decides where the player may live** (`lib/landing/player-routes.ts`):
   a declared list of public pages, the `(auth)` pages, the dashboard, `/share`
   and `/account-inactive` as stops, and a test demanding that every route under
   `app/[lng]` be named on one side — a page added later chooses in writing. On a
   stop route the element is paused, then unmounted.
3. **A language switch remounts the host** (`router.push` to another `[lng]`),
   as a full reload does: the player records `{ time, sound }` in the session on
   unmount and on `pagehide` (`lib/landing/player-session.ts`, never throwing),
   and a fresh host resumes from a record younger than two minutes once its slot
   comes — muted if the sound was off, with the sound otherwise (the visitor had
   clicked for it, and the browser remembers the gesture on the origin).
4. **The driver writes on the document** (`:root`): `--beat`, `--beat-bar` (the
   bar beats alone) and `--beat-hue` (±8° on a four-bar cycle, locked on the
   bars so the colour breathes with the phrase, never with the clock), and
   `data-beat` while it runs; the stylesheet reads `:root[data-beat] .cosmos …`,
   on every page wearing the skin.
5. **Six effects, sound on, `transform`/`opacity` only, none under reduced
   motion** (`globals.css`, under the beat block): C — the frame's glow ring, a
   pre-painted shadow whose opacity follows the beat and the bar; D — the header
   logo's heartbeat (`.landing-logo`, 8 %); E — the ghost words breathe on their
   FRAME (the word's own transform is the scroll drift's); G — the chat mockup's
   active step dot (`.cosmos-demo-step-dot`); H — the chapter rail's active
   numeral (`.cosmos-chapter-rail`); J — the signature gradient's hue drift
   (`filter: hue-rotate(var(--beat-hue))` on `.cosmos-grad-text`); K — LIA's
   eyes JUMP between two beats and land, squashed, on the next: the driver's
   fourth property, `--beat-progress` (0 on a beat, 1 just before the next),
   draws the arc in `sin(π·progress)`, the beat's own envelope squashes the
   face from its feet on landing (`scale(1 + 0.12·beat, 1 − 0.12·beat)`), a
   bar adds height — on the face's root (`.lia-eyes`), which neither the drag
   (placed by `left`/`top`) nor the rig (the parts) transforms. Proposed and
   refused by the owner: a breathing nebula, an equaliser glyph in the dock, a
   CTA ring, twinkling stars.
6. Not done, in writing: an animated transition between the frame and the dock
   (a FLIP across two positioning schemes) — the swap is instant, as the pill
   was; a caption track; the native shells measure nothing new (the WebView
   loads the same pages).

## Amendment 2026-10-03 — several videos, one after the other

Owner request: a second video (`StopShipping`, by @vikktorrrre, AI-generated —
the clip announces its generator itself), the two playing in turn, for ever.

1. **The manifest stays version 1 and gains `next`** (`lib/landing/media.ts`):
   the top level is the first video, `next` the ones that follow in playing
   order (at most `LANDING_MEDIA_MAX_NEXT`), every entry under the first one's
   rules (bare file names, https credit). Version 2 was rejected: the manifest
   is read at RUN time by whatever build a deployment runs, and a reader that
   predates `next` drops the unknown key (Zod strips it) and keeps playing the
   first video alone — so one directory serves the old build and the new one,
   and publishing the second video required no coordinated deployment.
   `/api/landing-media` answers `{ video, next }`; the page reads an answer with
   no `next` (cached before) as a single video. The beat map is asked by rank,
   `/api/landing-media/beats?video=N`, the first when absent.
2. **One element still, handed the next video** (`LandingVideoHost`): the host
   keeps the RANK of the video the player holds and the list it received; a
   single video loops as before, one of several ends, and `ended` moves the
   rank (back to the first after the last). The new sources load on the same
   element, which carries on from the first frame with the sound it had — the
   end of a non-looping element fires `pause` then `ended`, so nothing reads it
   as the visitor's pause. The caption under the frame credits the video
   playing (the registry publishes the rank); the beat map is the playing
   video's, and the driver never runs one video's map against another's clock.
   A re-fetched list equal to the one held is the one held: returning to the
   landing no longer hands the player new descriptors that reloaded what played.
3. **The resume record names the video** (`{ video, time, sound }`; a record
   from before reads as the first video, a rank the list does not hold as the
   first video at its first frame), and the position is applied ONCE per mount
   — the next video loads metadata too, and must start at its beginning.
4. **The encoder appends** (`scripts/assets/encode_landing_video.py`):
   `--append` adds the video after the ones the manifest in `--out` names
   (replacing an earlier encoding of the same `--name`), and its provenance
   beside theirs in `PROVENANCE.json`; no rendition is taller than the master
   (a 720p master feeds the 720p pair, offered to every viewport); and
   `--copy-h264` serves a web H.264 master itself, remuxed, as its own
   rendition — measured on this one (1.04 Mbit/s): re-encoding lost seven VMAF
   points at the same rate (CRF 27, 93.2), AV1 at CRF 42 kept 94.0 at 0.78
   Mbit/s.
5. Effect C is no longer the ring this ADR first described: since v2.4.0 the
   framed video's edges fade and a shapeless radial halo swells on the beat
   (`docs/technical/LANDING_PAGE.md` § 4 and § 10). Not done: a transition
   between two videos (the cut is the clip's own).
6. **A skip button, the same move on request** (owner request, same day): with
   several videos the player offers « play the next video » (`SkipForward`,
   `landing.video.next` in the six languages) in the frame and in the dock; a
   single video offers nothing. It is the host's end-of-video move — the next
   rank, the first after the last — and a skip is a request to WATCH: the next
   video plays even after a pause the visitor asked for
   (`useVideoPlayback.continueWithNext`). Measured on the way: a source change
   resets a PLAYING element without a `pause` event (the media load algorithm
   rejects the pending play and fires `emptied`), so the player reads `emptied`
   as paused — otherwise the button said « pause » over a stopped element until
   the next video started.

## Amendment 2026-10-28 — what the landing downloads before the first scroll

A visitor measured the production landing at 119 requests and 7.48 MB
transferred (14.86 MB decoded) before any scroll. Re-measured the same day (one Chromium visit, cache disabled,
1920×1080, every request counted through the DevTools protocol): 121 requests,
16.18 MB transferred. Three entries made 13 MB of it, and none was a choice:

| Entry | Transferred | Cause |
|---|---|---|
| Images | 9.19 MB | The gallery's thumbnails (80-96 CSS px), its ambient band (32 px) and its stage drew the capture ORIGINALS — PNG of 0.35 to 0.8 MB — because the carousel set `unoptimized` on application captures to share one file between the preview and the lightbox. |
| Icon font | 4.01 MB | The root layout loads Material Symbols Outlined from Google Fonts with its four axes and every icon; the landing's demo draws five. |
| HTML + RSC prefetch | 0.78 + 1.10 MB (3.36 + 3.49 MB decoded) | The root layout handed its client `TranslationsProvider` the whole catalogue (2.2 MB of French), serialised into every page — see [ADR-024's amendment of the same day](ADR-024-i18n-Architecture.md#amendment-2026-10-28--the-browser-receives-the-catalogue-its-route-reads). |

1. **The captures follow the illustrations' rule (decision 1 above).**
   `apps/web/src/lib/landing/captures.ts` declares the views, their campaigns
   and the widths — a thumbnail candidate and three stage candidates — and
   `apps/web/scripts/build-capture-variants.mjs` writes the WebP variants
   (sharp, the article settings: compared at 1:1 on a 1600-px capture, the
   interface text is indistinguishable from the PNG at a tenth of its weight)
   with a record of each original's SHA-256. The carousel draws a slide's
   variants with a plain `<img srcset>`; only the full-screen view fetches the
   original. A candidate is announced at the width it HAS (an original is never
   enlarged), so a 1100-px capture's largest file is `1100w`. The guard
   `captures.guard.test.ts` refuses a missing, orphan or stale variant — stale
   meaning written from an original that has since been replaced. The module
   imports nothing, so the script loads it through Node's type stripping and
   cannot write names the page does not read. Measured on dev: every image the
   landing requests is a variant, 3 to 10 KB a thumbnail, the 35 thumbnails
   160 KB in all.
2. **Public pages draw their icons from a subset of the same font.**
   `publicSymbols` (`apps/web/src/lib/fonts.ts`, `next/font/local`, no
   preload, `display: block` so a ligature name never shows) is a cut of
   Material Symbols holding the icons public pages draw, on the axes the icon
   rules of `lia-components.css` actually set; `.landing-page
   .material-symbols-outlined` maps to it, so no element of a public page names
   the full family and the browser never requests it. The application keeps
   the full font: the cards the model writes may name any icon.
   `apps/web/scripts/build-public-icon-font.mjs` fetches the cut from Google
   Fonts by hand (the build fetches nothing) and records the request and the
   file's SHA-256; `public-icon-font.guard.test.ts` refuses an icon a public
   page can draw that the cut lacks — read from the six locales' HTML strings
   and from the two modules that write an icon span, whose icons are tables
   (`SHOWROOM_DECISION_ICONS`, `CARD_ACTION_ICONS`) — and any NEW module
   writing one. Measured on dev: the icons render as glyphs (16 px wide at a
   16-px size), the subset is the only icon font loaded.

Not done, in writing: the application's own 4 MB. Every icon rule of the
application pins `wght` 400, `GRAD` 0 and an `opsz` of 20 or 24, so a cut on
those axes (all icons kept) would weigh 1.1 MB with no visible change — a
measured option, not taken here. The video (decisions 2-3) is unchanged: its
cost follows the time spent on the page, not the scroll. Not measured yet: the
production figures after deployment.

## Amendment 2026-12-05 — the chapters wear their infographics, and the monitoring proofs are white

Owner requests: « utilise les images dans … Illustrations pour remplacer les illustrations des
chapitres de la landing page » (one per chapter, « LIA, votre agent IA personnel » for « Au-delà des
agents »; « les illustrations pour les autres langues sont dans les sous répertoires »), then
« refaire les captures d'écran grafana avec un fond blanc ».

1. **Pre-generated, like the blog's illustrations**: `apps/web/scripts/build-chapter-illustrations.mjs`
   reads the owner's masters (a French PNG at the root, a WebP per language in its directory, names
   in NFC), refuses a missing one, writes WebP 640, 1024 and 1600 px under
   `public/landing/chapters/<language>/` and a `manifest.json` recording each master's SHA-256,
   pruning what no master names. The page asks `?v=` the first 12 hex of its master's hash
   (`lib/landing/chapter-illustrations.ts`, the chapter ids and the six languages, English for any
   other); `ChapterIllustration` is a plain `img` (`srcset`, `sizes`, lazy, the infographic's own
   1672×941 ratio), never the runtime optimizer. 72 masters, 216 variants, 21 MB in the repository.
2. **What they replace is gone**: the chapters' application captures and product scenes
   (`CHAPTER_VIEWS`, the world campaign and its four variants), the home chapter's interactive
   approval (`ProductApproval`, `product-result-html.ts`, `HOME_PRODUCT_DEMO_KEY`,
   `landing.home_product_demo`) and `ProductScene`'s home result; the world capture stays the proof
   of the pages still showing it.
3. **The monitoring proofs are captured in Grafana's light theme on a white ground**: the captures
   of 2026-11-28 came out dark under a « Grafana light » label — the script never asked a theme, so
   the account's preference won. `e2e/capture/run-landing-grafana.mjs` now asks `theme=light`, then
   paints the theme's grey canvas white wherever it is drawn (panels keep their white and their
   edge), and its manifest says « Grafana light, white ground ». Captured on the local Grafana with
   fictional frames (`LANDING_GRAFANA_DEMO=1`), published, then `build-capture-variants.mjs`.

Evidence: `chapter-illustrations.guard.test.ts` (every width of every chapter in every language
on disk, the manifest naming each master and nothing else, no stray file),
`ChapterIllustration.test.tsx`, `EditorialChapters.test.tsx`,
`gallery-sections.test.tsx` (the Grafana revision read from its manifest).

## Amendment 2026-12-13 — the services LIA works with, and five duels, wear their own marks

Owner requests: « un nouveau chapitre qui soit dédié à la mise en avant des services les plus connus
avec lesquels LIA peut s'interfacer soit directement (connecteurs) soit via Composio (+2000 MCP) et
bien entendu mentionner Composio », and « ajouter Dot de OpenAI dans le comparatif et Duet de Claude ».

1. **A section, not a numbered chapter**: the integrations come right after the comparison
   (`components/landing/integrations/`, anchor `#integrations`), because every numbered chapter wears
   the owner's infographic in six languages (amendment 2026-12-05), which cannot be produced for a
   new one. A decorative constellation (`aria-hidden`) carries the marks on three orbits — native
   connectors, MCP servers, Composio — moved by transform and opacity alone and still under reduced
   motion or `data-motion="paused"`; what a reader or a screen reader gets is three cards naming
   every service in words, the person's devices, the open standards and a note on the marks.
2. **The marks are served by the application, never fetched from a vendor at display time**: copied
   once on 2026-12-13 from Composio's logo service or each vendor's own site into
   `public/integrations/v1/`, with `manifest.json` recording each file's source, size and SHA-256.
   Composio answers a generic grid for an app it has no logo for: that answer is refused, and the
   vendor's own mark is taken instead. An SVG carries no active content (an empty `<script>` in the
   Google Maps mark was removed and the change noted); the guard refuses any element or attribute
   that would run if the file were opened on its own, and every digest is checked against the file.
3. **A figure is a sourced floor**: Composio's catalogue is shown as `LANDING_STATS.composioApps`
   (2,000), the floor of what Composio publishes (2,183 to 2,225 apps counted on 2026-12-13, 2,177
   measured on 2026-12-09 under ADR-413), never a count typed into the copy.
4. **The comparison faces five products**: OpenAI dots and Claude Duet join OpenClaw, Hermes Agent
   and Meta Muse, still one duel at a time; on a phone the five tiles stand three then two. Every
   claim of the table was read again in each product's own documentation on 2026-12-13
   (`COMPARISON_SOURCES_READ_ON`). Duet's mark is its publisher's app icon; dots has none of its
   own, so its tile shows OpenAI's favicon (NOTICE.md).

Evidence: `integrations-data.test.ts` (every mark served and listed in the manifest with its
digest, no active content, every family with services and an orbit, every chip inside its stage,
the words in six locales), `IntegrationsSection.test.tsx`, `ComparisonExplorer.test.tsx`,
`comparison-data.test.ts`, `pitch-sections.test.tsx`; the section looked at on a computer in the
light theme and on a phone in the dark one.

## Amendment 2026-12-19 — a beat is told to what beats, never to the document

The page had just been given a 3D companion
([ADR-425](ADR-425-A-Companion-Can-Be-A-Real-3D-Model-Read-From-The-Same-Rig.md)), and the owner
wrote: « animation de BIP 3D qui saute en rythme sur la musique n'est pas fluide du tout ». It was
not the model. Measured the same night at 1920 × 1080 with the music on: **ten pictures a second**,
with the drawn companion as with the 3D one, for the titles and the scroll as well.

The driver wrote its values on the document (amendment 2026-10-01, point 4). A custom property is
inherited, so each write restyled every element of the page: 9,379 of them, some 70 ms, at a moment
that lasts 16. Muted, the same page showed its sixty pictures.

1. **The driver writes on each element that beats**, and only the values its rule reads. They are
   declared in `BEATING` (`lib/landing/beat-sync.ts`); a test reads `globals.css` and requires every
   rule a beat moves to be there. The document keeps `data-beat` alone, which changes when the music
   starts and when it stops.
2. The page is read again four times a second for what beats on it, so a navigation or a step that moved
   on is followed. What stops beating is left as it was found.
3. **What draws reads a number** (`lib/landing/beat-level.ts`): the canvas behind the page no longer
   looks for a style.

Same page, same music, afterwards: **sixty pictures a second**, the longest gap 17 ms, at 1920 as at
5120 pixels wide. The height of the companion at each picture is within a millisecond of its arc nine
times in ten. The choreography is unchanged, rule for rule.

Not retained: registering the properties as not inherited (the elements that beat would no longer see a
value written on the root), and one browser animation per beat (a second description of nine effects,
for a gain the measure does not show).

## Amendment 2026-12-19 (b) — a chapter may wear a film of its own

Owner request: « sur la landing, un nouveau chapitre pour l'ESP32-S3 avec un titre qui va bien et comme
illustration une vidéo de l'ensemble des expressions et scène du compagnon ». The rule of the amendment
of 2026-10-01 was one `<video>` element for the whole visit, and a chapter wore an infographic.

1. **The visit keeps one video with sound, the operator's.** A chapter may be shown by a film instead of
   its infographic (`film` in `chapters-data.ts`): MUTED, looped, a file of the repository, never handed
   to `LandingVideoHost`, never docked, never beating. It plays only while a quarter of it is in view and
   the reader has not asked for less motion (its poster then stands still); its own button pauses it or
   plays it, whatever that preference (`CompanionFilm`).
2. **Filmed, never captured**: `devices/companion/tools/sim/render-video.mjs` runs the device's eye
   engine (the simulator's WebAssembly, `build.sh` writes it) frame by frame at a fixed step, reads the
   panel's memory, dims it by the panel's own brightness and pipes it to ffmpeg: every conversation
   state, gesture, mood and scene the engine plays, its notices in each language of the site. One film
   per language, WebM (VP9) and MP4 (H.264) and a poster: 3 min 51 s, about 0.73 MB in WebM (the screen
   is black around two eyes), 9.7 MB for the six languages in the repository. `render-video.ps1` builds
   the engine and films them; the same seed gives the same film.
3. **Each address carries its file's revision** (`?v=`, the first characters of its SHA-256, recorded
   in `companion-eyes.json`, read by `lib/landing/companion-film.ts`); `preload="none"`, so a reader who
   never reaches the chapter downloads nothing but the poster.

Evidence: `companion-film.guard.test.ts` (every language of the site on disk, each revision the hash of
its file, no stray file), `CompanionFilm.test.tsx` (in view, out of view, less motion, the reader's
pause), `EditorialChapters.test.tsx`; the frames read at 1, 6, 20, 35, 70, 130 and 200 s and the notice
in French, German and Chinese.

Not retained: a live engine in the page (it is runtime work, the thing this ADR removed, and the
companion's sixty pictures a second would beat on a landing that measured its own); an animated image
(nothing a reader can pause, and several times the weight of the same frames in VP9); the operator's
playlist (it plays in the presentation's place, with its sound, not in the chapter).

## Amendment 2026-12-20 — the avatars' film, one film for the six languages

Owner requests: « Garde le petit film, on le mettra pour la landing en illustration d'un nouveau chapitre
sur les animations dans LIA », then « faire une nouvelle version complète […] C'est cette nouvelle version
qu'il faudra publier ».

1. **A chapter of its own** (`avatars`, before the companion's): the film of the 3D companions
   ([ADR-426](ADR-426-The-3D-Companions-Play-A-Theatre-Written-Once-For-Every-Body.md)), drawn by
   `apps/web/e2e/capture/avatars-film/render.mjs` from the published models, picture by picture at a
   fixed step: BIP's little theatre, each companion in a scene of its own, then the whole company, in
   sixteen parts. The same sources give the same film.
2. **No word is drawn in it, so ONE film serves the six languages.** The record the renderer writes
   beside it (`avatars-film.json`) says when each part begins, and the page shows the title and the
   line of the part being played, in the reader's language (`lib/landing/avatars-film.ts`,
   `landing.chapters.c13.parts`). A button goes to the next part; every part begins on a key picture in
   both encodings, so the jump shows at once.
3. **The rules of the amendment of 2026-12-19 (b) hold**: muted, looped, played while a quarter of it is
   in view, still under reduced motion, the reader's button first, `preload="none"`, each address
   carrying its file's revision. The playing rule is now one hook for both films
   (`useChapterFilm`). The H.264 file is level 4.0, which phones decode in hardware.
4. **The WebM is made at constant quality, and no part is published below a measured quality.** At an
   average rate of 380 kbit/s, libvpx had spent its budget before the end: the whole company, the
   richest part, got 157 kbit/s and came out in blocks (owner: « vers la fin la qualité est
   dégradée »), a mean SSIM of 0.885 against the lossless film where the MP4 kept 0.975. At constant
   quality every part keeps 0.98 or more, in about 7 MB. The renderer now measures each part of both
   encodings against the lossless film and publishes nothing when one falls under `LEAST_SSIM`
   (`render.mjs`).
5. **A crossing is read whole** (`lib/in-view.ts`). An `IntersectionObserver` may report several
   crossings at once, the oldest first, and the page's readers took the first one: a reader who landed
   in the middle of the page found a block left invisible, or a film still, in two visits of sixty
   measured that day. Every reader now takes the last crossing (`isInView`), or any of them for what is
   shown once (`wasSeen`): the landing's fades, counters, films and cards, the companion's visibility,
   the chat's list and the connectors' settings. Afterwards: two hundred jumps, no failure.

Evidence: `avatars-film.guard.test.ts` (each revision the hash of its file, nothing else in the folder,
a weight a page can carry, a title and a line for every part in every language), `AvatarsFilm.test.tsx`,
`EditorialChapters.test.tsx`, `in-view.test.ts` and the readers' own tests; the chapter looked at in
French, English, German and Chinese, on a phone and a desktop, light and dark, its height the same over
the sixteen parts.

Not retained: one film per language (six times the weight, for pictures that say nothing in words);
words drawn into the pictures (a translation would take a new film).

## Alternatives rejected

- **Committing the renditions.** 150–220 MB per 1080p file, past GitHub's
  limit; a 720p-only set fits but loses the halftone the video is made of.
- **Linking X's file, or its widget.** The CDN refuses our referer and
  stripping it circumvents a protection; the widget controls nothing and
  tracks everyone.
- **A build-time URL.** It bakes the owner's origin into the public image.
- **Lighter sources under the image optimizer, with a persistent cache
  volume.** Still one resize per variant per expiry on the host, and still
  never cached at the edge.
- **A live audio analysis for the beat.** Follows loudness, voice included, a
  frame late, and depends on output latency.
- **An IP or a dedicated subdomain for the media origin.** The IP serves
  Caddy's internal CA (a subresource is blocked in silence); a subdomain needs
  a DNS record the owner preferred not to add. The host's own name serves.

## Implementation references

- `apps/web/src/components/landing/integrations/` (data, section, constellation, tests),
  `apps/web/public/integrations/v1/` and its `manifest.json`, `apps/web/public/comparison-icons/`
- `apps/web/scripts/build-article-images.mjs`, `apps/web/src/lib/blog/article-images.ts`,
  `apps/web/src/components/blog/ArticleIllustration.tsx`,
  `apps/web/src/data/__tests__/blog-article-images.guard.test.ts`
- `apps/web/src/lib/landing/media.ts`, `media-origin.ts`, `beats-schema.ts`, `beat-sync.ts`
- `apps/web/src/app/api/landing-media/route.ts`, `beats/route.ts`
- `apps/web/src/components/landing/video/LandingVideo.tsx`, `use-landing-video.ts`,
  `LandingVideoSection.tsx`; the choreography in `apps/web/src/styles/globals.css`
- `apps/web/src/lib/csp.ts` (`media-src`), `apps/web/e2e/smoke/landing-video.spec.ts`
- `scripts/assets/encode_landing_video.py`, `apps/api/tests/unit/scripts/test_encode_landing_video_*.py`
- `LANDING_MEDIA_BASE_URL` in `.env.example`, `.env.prod.example`, the demonstrator's
  env files, `docker-compose.prod.yml`, `docker-compose.demo-instance.yml`
