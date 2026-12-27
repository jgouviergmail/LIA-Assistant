# 3D companions

A 3D companion is a real model: a body made of rigid parts, a face drawn on it, garments and weather
with volume. It plays the same performance as the drawn companions, because it reads the same rig, and
it has a life of its own on top: little scenes, and answers to the person's hand. The decisions and
their reasons are in
[ADR-425](../architecture/ADR-425-A-Companion-Can-Be-A-Real-3D-Model-Read-From-The-Same-Rig.md) (the
model) and
[ADR-426](../architecture/ADR-426-The-3D-Companions-Play-A-Theatre-Written-Once-For-Every-Body.md) (the
theatre). The drawn companions are described in [SPIRIT_AVATAR.md](SPIRIT_AVATAR.md) and the relief of
their artwork in [NATIVE_AVATAR_VOLUME.md](NATIVE_AVATAR_VOLUME.md).

## Who they are

| Style ids                                                                | Body                                                         |
| ------------------------------------------------------------------------ | ------------------------------------------------------------ |
| `bip3d`, `boulon3d`                                                      | Robots, with arms and legs                                   |
| `oscar3d`                                                                | A butler, with gloves and a bow tie                          |
| `moss3d`, `lumen3d`, `spirit3d`                                          | Round spirits: soft, two buds for arms, the head is the body |
| `nimbo3d`, `orbit3d`                                                     | They float, without limbs; Orbit has a ring                  |
| `cozmo3d`, `capsules3d`, `billes3d`, `amande3d`, `traits3d`, `anneaux3d` | One screen on its stand, with six faces                      |

Each character has a feminine and a masculine body; the screens share one. The body follows LIA's
gender, the one the dashboard switches (`useLiaGender`). Nothing was replaced: the drawn companions stay
in the catalogue and a saved choice is kept. `bip3d` is the companion the public pages present, and the
default of a browser that has saved no preference (ADR-425, amendment of 2026-12-19). An operator can
select a style once for every browser of one deployment, through an avatar campaign
([ADR-342](../architecture/ADR-342-Opt-In-Runtime-Avatar-Preference-Campaigns.md)).

## One frame

```mermaid
flowchart LR
    S[Shared clock<br/>rig/scheduler.ts] --> R[The rig<br/>moods, speech, weather, breath]
    R --> W{Who reads the channels}
    W --> D[Drawn companions<br/>rig/apply.ts writes the page]
    W --> M[3D companions<br/>model/writer.ts]
    M --> C[composer.ts]
    C --> T[theatre/<br/>a scene and the hand add numbers]
    T --> B[actor.ts<br/>one matrix a bone]
    C --> F[faces.ts<br/>what the face shows]
    C --> X[scene/<br/>weather, garments, signs]
    B --> G[gpu.ts<br/>one picture]
    F --> G
    X --> G
    M --> P[The page keeps three things<br/>a long way across, the shadow, the moon]
```

1. The rig ([`rig/runtime.ts`](../../apps/web/src/components/eyes/rig/runtime.ts)) computes its
   channels. It does not know who reads them.
2. A **writer** ([`rig/writer.ts`](../../apps/web/src/components/eyes/rig/writer.ts)) shows them. The
   drawn companions have one (`rig/apply.ts`), the 3D companions another (`model/writer.ts`).
3. The writer answers whether something is travelling, a falling drop or a scene. The shared clock then
   gives it every frame; otherwise it keeps its calm rhythm. There is no second clock and no second
   loop.

## The code

Everything is under [`components/eyes/model/`](../../apps/web/src/components/eyes/model).

| File                                           | What it owns                                                                                       |
| ---------------------------------------------- | -------------------------------------------------------------------------------------------------- |
| `catalogue.ts`                                 | The characters, the drawn one each is made from, their bodies, the version and the paths of files  |
| `cast/`                                        | What each is painted with, and the measures of its face                                            |
| `ModelCompanion.tsx`                           | The few boxes on the page and the `data-*` every companion carries                                 |
| `writer.ts`, `painter.ts`                      | The frame: what the page keeps, what goes to the painter; code and shapes fetched on demand        |
| `live-painter.ts`, `portrait-painter.ts`       | One living canvas; every still portrait of a page through one graphics context                     |
| `composer.ts`                                  | From channels to a picture; says when nothing visible moved, so nothing is drawn                   |
| `faces.ts`, `panel.ts`, `lips.ts`, `lashes.ts` | The three kinds of face, read from the channels as numbers                                         |
| `scene/`                                       | What surrounds the companion: garments, sky, rain, signs, and where each body wears them           |
| `gpu.ts`, `shaders/`, `*-paints.ts`            | Two small WebGL 1 programs, one for the body and one for what surrounds it; the light, the matter  |
| `geometry-file.ts`                             | The published files, read as the card reads them                                                   |
| `theatre/`                                     | The second engine, below                                                                           |
| `life.ts`, `touch.ts`, `stage-door.ts`         | The adapter to the page: what happens in LIA, the pointer, what one page leaves to the next        |

## The theatre

It is stepped once for each picture and decides nothing about the clock. From the body up:

- **The puppet** ([`theatre/puppet.ts`](../../apps/web/src/components/eyes/model/theatre/puppet.ts)).
  Every part is a frame that turns and moves, so nothing can stretch; every joint is one point shared by
  two parts, so nothing can open. The figure stands on its own soles: to lean it rocks over one foot, to
  lift a foot it shifts its weight first. Once it has left the floor neither foot carries it, it is
  between the two: carried by the higher of two soles that touch nothing, a body that turned in the air
  with its legs spread went from one to the other in a picture. A leg and a neck may sink a little into
  the body, never out.
- **The arms** (`theatre/arm.ts`): two directions of constant length, posed by angles or aiming at a
  place. The elbow turns around the arm until nothing is in its way; when nothing helps, the arm stops.
- **The volumes** (`theatre/volume.ts`): the distance to the head, the trunk and the feet, measured when
  the model is exported, on a coarse grid in the body's own file. The arms, the things one holds, Puce
  and the weather all ask the same question.
- **Puce** (`theatre/puce.ts`): the companion's tiny partner, who brings what a body cannot reach and
  does what a body without hands cannot.
- **The card** (`theatre/anatomy.ts`, `theatre/manners.ts`): what this body is. Everything that can be
  read on the model is measured; the manners say the rest (how far its head turns alone, whether it is
  soft, where it puts a message away, how it meets a hand).
- **The stage** (`theatre/stage.ts`, `theatre/fit.ts`): a scene names a place on BIP and gets the same
  place of whoever plays it. Near the edge of the window it is played in a mirror.
- **The player** (`theatre/player.ts`, `theatre/tracks.ts`): one scene at a time. What is cut melts into
  what follows within a third of a second.
- **The weight** (`theatre/weight.ts`): a body does not jump to what a scene writes. Every number a
  muscle gives (a trunk that leans, bows or turns, the head, the arms, the legs: `MASSES`) is a mass on a
  damped spring that follows what it is asked. No part changes speed at once, what is heavy answers later
  than what is light, and what is stopped dead goes a little past its mark. A scene is written in
  advance, so each mass is asked a little ahead of time, by its own lateness: a written beat still falls
  on its beat. A step (`h`) is taken at once, a turn counts by what is left of it, and who makes an
  entrance is where it comes from already. Where the body stands is not weighed (a hop is a throw, and
  the floor stops it), nor is its face. What a scene moves by itself asks the stage for the same
  (`weighed`): Puce turns, leans and blinks as a small thing does.
- **The actor** (`theatre/actor.ts`): adds what trails behind (`theatre/inertia.ts`: the arms and the
  head are left behind by a trunk that begins to bend, and thrown out a little by one that turns), then
  writes one matrix a bone. What goes or turns on the floor does it one foot after the other
  (`createStride`), and its steps are counted by the second, never by the picture: a body that turned
  faster than feet can step was on one foot in a picture and on the other in the next.
- **The director** (`theatre/director.ts`): which scene, when, facing which side. Its table of odds is
  the meaning of the three levels of liveliness.
- **The hand** (`theatre/hand.ts`): stroke, poke, lift, shake, land, high five.

### Writing a scene

A scene is a record in [`theatre/scenes/`](../../apps/web/src/components/eyes/model/theatre/scenes): its
length, the expressions its face wears, numbers as tracks, and the things around it.

```ts
body: {
  // at 0.2 s nothing, at 0.5 s leaning 8 degrees to the left a little past its mark, back at 1.4 s
  lean: '0.2:0 0.5:-8s 1.2:-8 1.4:0',
  raiseR: '0.35:0 0.7:112s 1.95:112 2.35:0',
},
```

The numbers a track may give are listed once, in `theatre/numbers.ts`; the letter after a value says how
it is arrived at (`theatre/tracks.ts`). `moves.ts` writes the common ones: a hop, a run, a rocking.
Rules learnt on the mock-ups:

- A limb plays in the plane of the picture: one that points at the viewer looks detached even when it is
  not. A raised arm is on the side the head leans away from.
- Nothing begins at once: a gesture gathers, goes, settles.
- A body has weight, so what no body could do is lost: a beat faster than a mass can follow is
  swallowed. Measured on 2026-12-22, an arm gives two thirds of a swing at five a second and a fifth at
  ten; a trunk a little over half at four. A limb shakes with an `each` of 0.09 s or more, a trunk rocks
  with 0.16 s or more, and what must still read is written wider.
- Where the body stands (`x`, `y`, `z`) is not weighed. What moves it from rest is arrived at gently (no
  letter, or `s`); `o`, `p`, `l` and `b` leave at full speed, and are for what is thrown or hit: a hop
  of `moves.ts`, a forehead that meets a hand.
- A place is fitted to each body by its relief (`theatre/fit.ts`), so what travels across a body is not
  fitted point by point: it would follow that relief and jump at its edges. What is drawn on one flat
  thing is placed from ONE fitted place, as the breath, the heart and Puce's way along it are on the
  glass (`scenes/glass.ts`, `paneOf`).
- A scene is read on every family that plays it, never on BIP alone: an `instead` has tracks of its own,
  and a broader head is another room.
- What a body cannot reach is a joke, never a stretch.
- A thing is read at the companion's real size from one and a half times its « right » size.

Then declare it in `theatre/repertoire.ts`, and run the gate below: it plays the scene on every body,
in both directions.

### When it plays

| Occasion                                           | What is played                                                       |
| -------------------------------------------------- | -------------------------------------------------------------------- |
| A quiet moment (the rig's own clock)               | One of the shared scenes, or the one of this body                    |
| A message leaves                                   | It follows it round and puts it away                                 |
| An action was really accomplished                  | A leap and confetti, never for a plan, a draft or an unknown outcome |
| The person comes back to the tab after a while     | Caught dancing                                                       |
| First sight of the day's page, or just chosen      | It waves, or it comes in from the side                               |
| The hand: one poke too many, the hand it holds out | It sulks, then forgives; a high five                                 |

It is cut as soon as the face is needed: the person types, LIA works, an answer is written or spoken.
Reduced motion plays nothing. The page says what is played in `data-plays` on the companion's root, as
the rig says its own little scenes in `data-scene`.

The person sets the level in **Settings › Features › Avatar style › Its life**. It is the device's, like
the style ([`liveliness.ts`](../../apps/web/src/components/eyes/liveliness.ts),
`stores/eyesWidgetStore.ts`), and so is the only thing it remembers: how many times the hand was kind.

## What stands on the page

Three pictures stand one behind the other, at the same place and size:

- a **still picture** of the model, in the first HTML: it is there before any code, and stays where no
  graphics card answers;
- a **portrait**, painted once on a flat canvas, for a card, a message, a person who asked for less
  motion in a preview;
- the **living model**, on its own canvas.

`data-model` on the root says which one shows (`picture`, `portrait`, `live`, or `awaited` for the
instant before it comes in by itself). A lost graphics context goes back one step and comes forward
again when the browser gives it back. While the graphics card makes the programs of a body, the still
picture stays; the model replaces it as soon as they are made, with the last face the rig gave.

The body leans and hops inside its picture. The page keeps what is really the page's: a long way across
the window ([`travel.ts`](../../apps/web/src/components/eyes/model/travel.ts)), the shadow under the
feet, and the night's moon, which stands behind and stays a 2D picture (owner decision).

## The faces

Every feature is a formula evaluated on the surface, not a texture and not HTML: it stays sharp at any
size and turns with the head. BIP wears light behind dark glass, the others a living face on their skin,
the screens the six drawings of the page's own screens.

- **A brow never touches its eye** (owner rule, 2026-11-12). `placeBrow` lifts the whole stroke where the
  eye, its lid and its lashes would reach it, and keeps it under whatever ends above. A suite measures the
  gap apart from the rule.
- **BIP's mouth is one stroke and never opens** (owner rule, 2026-12-19). What the rig parts, the stroke
  bends further the way it already goes. The others keep the sculpted mouth of their drawings
  (`lips.ts`), teeth and tongue included.
- **A cheek never takes the look away** (owner rule, 2026-12-20). However high a smile raises it, the
  iris and the pupil stay whole in what the lids leave, never a ghost nor a blank: a cheek alone never
  closes an eye. Only an upper lid almost down takes them away, so that a closed eye is a line. One
  rule for the glass and the skin (`lookShown`, `shaders/body.ts`).
- **The lashes of the feminine faces** are said once (`lashes.ts`), drawn by the shaders and read by the
  rule of the brows.
- **A face on skin is drawn, never sculpted** (owner, 2026-12-22: a realistic, sculpted face was refused
  on sight). An eye is a ball of colour and light whose pupil never swallows its iris, and a lid is skin
  that comes down over it. A mouth closes on a point at each corner; its teeth are one band that follows
  the upper lip, and a mouth rounder than it is wide shows none (`shaders/skin-face.ts`).
- **A formula stays inside what every graphics card defines.** A square is written as a product: `pow`
  of a number that may be negative is undefined, and what one card draws another leaves black.

## Weather, garments and signs

Each one reads a channel the rig already published for the drawn companions
([`scene/index.ts`](../../apps/web/src/components/eyes/model/scene/index.ts) holds the table, the room it
needs and whether it needs every frame). Where each body wears, weeps and sweats is measured on its model
(`scene/places.ts`).

| Condition         | What is drawn                                                                                                            |
| ----------------- | ------------------------------------------------------------------------------------------------------------------------ |
| Rain              | Out of a robot's lid, or planted behind the others, an umbrella opens; drops land on the cloth, run to its ribs and fall |
| Storm             | A dark cloud, two bolts, short double flashes, never three in a second                                                   |
| Snow              | A cloud and flakes of six arms, some of which land on the head                                                           |
| Cold, freezing    | A knitted scarf with two free ends and a crown of frost, both cut to this body; a breath                                 |
| Heat              | A fan, held, or floating beside who has no hand; beads of sweat                                                          |
| Wind              | Lines of wind that draw themselves, a leaf carried by the gust                                                           |
| Fog, ordinary day | Banks of mist at the feet; a sun with turning rays, and a cloud that veils it                                            |
| Signs             | `?`, `!`, the dots of a thought and the letters of a nap, as objects; a tear, a bead of sweat, a spark                   |

## The files

[`public/avatars/`](../../apps/web/public/avatars) holds one folder a model and a version (`bip3d/v2`,
`boulon3d/v2`…), and `props3d/v1` for what they all share.

| File                                     | Fetched                                                                                |
| ---------------------------------------- | -------------------------------------------------------------------------------------- |
| `<gender>.webp`                          | In the first HTML                                                                      |
| `<gender>.bin`, the body and its volumes | By the first page that shows the model alive, or as a portrait                         |
| `<gender>-garments.bin`                  | When it is cold enough                                                                 |
| `props3d/…/weather.bin`                  | When a sky or a sign first needs it                                                    |
| `props3d/…/theatre.bin`                  | A few seconds after the page when it plays scenes by itself, or when a hand touches it |

A published version never changes: a new shape takes a new version, and the server marks the folder as
immutable (`next.config.ts`). `manifest.json` records the size and fingerprint of each file.

A geometry file starts with the letters `LIA3` and the length of a JSON header; then come the vertices,
the triangles and, for a body, its volumes, all read as they are. The header names the bones, the joints,
the materials and the parts. Every file of props is drawn by the same program, which holds the paints of
`MOST_PROP_MATERIALS` materials (`gpu.ts`); a suite holds every published file to it.

The shapes are written by scripts run in Blender, outside the application and its images:

```bash
cd scripts/assets
blender --background --factory-startup --python-exit-code 3 --python export_companion.py -- \
  --output <folder> boulon:female boulon:male
blender --background --factory-startup --python-exit-code 3 --python export_props.py -- \
  --output <folder> weather theatre
```

[`scripts/assets/companions/`](../../scripts/assets/companions) holds one module a body and what they
share (parts, fields, hair, cloth, ribbons, the joints);
[`scripts/assets/props/`](../../scripts/assets/props) the weather and the things of the scenes. Once the
files are in their folder, the application paints the still pictures itself, and the manifests follow:

```bash
node apps/web/e2e/capture/avatars-film/render.mjs --stills
node scripts/assets/package_model_art.mjs apps/web/public/avatars/boulon3d/v2
```

`--draft <folder>` paints them elsewhere, to be compared before anything published is touched. The
still pictures are reproducible: painted again on 2026-12-20, all twenty-two came out identical, to
the byte, to the published ones. On 2026-12-22 the faces on skin were redrawn: the fourteen pictures of
the seven characters who wear one changed, so each took a new version (Oscar's with a new shape), and
the eight others came out identical once more.

## Resources

- The code of the painters and the shapes are fetched by the first page that shows a 3D companion, by
  no other. A companion gone before that code arrives builds no painter, so it reads no file
  (`model/painter.ts`). Its life is a chunk apart, fetched by the floating companion alone.
- A conversation shows as many faces as it has answers, and a browser keeps about sixteen graphics
  contexts: every still portrait of a page goes through **one** hidden context, over several frames.
- A graphics card takes its time to make a program, up to half a second for the richest body. Where the
  browser can (`KHR_parallel_shader_compile`, asked for before the program is made, or the browser
  ignores it), the card makes it beside the page and is asked each frame whether it is done (`whenMade`
  in `gpu.ts`), never waited for. A scene does not begin before what it brings can be drawn.
- A companion off screen, or in a hidden tab, draws nothing. A frame in which nothing visible moved is
  not drawn either.
- A file that does not come is asked for again after `RETRY_MS`, never at every frame.
- No scene calls a model, and nothing here is sent to the server.

Measured on 2026-12-20 in headless Chrome on one desktop with a powerful graphics card, the companion at
its largest size on the chat page, as milliseconds of main-thread work per second (pictures a second in
brackets where they fell short of 60):

| Situation                                     | Drawn Bip | Bip 3D   | Oscar 3D | Nimbo 3D |
| --------------------------------------------- | --------- | -------- | -------- | -------- |
| At rest                                       | 322       | 88       | 99       |          |
| Playing the coffee scene                      |           | 125      | 130      | 114      |
| Processor four times slower, at rest          | 981 (30)  | 465 (59) |          |          |
| Processor four times slower, the coffee scene |           | 668 (59) | 713 (59) |          |

Before a companion first shows, the page used to wait for the graphics card from 144 to 598 ms, one
long task for each of the five companions measured. Since the programs are made beside the page, no
call to the card lasts more than 3 ms. The first graphics context a browser opens costs it about half a
second once, whoever opens it.

Measured again on 2026-12-22 for the weight of the bodies and the faces drawn again, the floating
companion alone on a page, the code of the day before and the new one played twice each in turn. On the
graphics card nothing changes that two runs do not already differ by: sixty pictures a second, and the
same main-thread work. Where the processor draws alone (the browser's software renderer), Oscar goes from
about 17 pictures a second to about 15; BIP, whose glass was not drawn again, does not change.

These are one machine's figures. A phone has not been measured yet.

## Adding a companion

1. Model it: a module in `scripts/assets/companions/` whose `build(variant)` answers with its parts, its
   joints and the volumes its limbs go around. Export it, paint its still pictures, write its manifest.
2. Declare it in `catalogue.ts` (its body, the drawn character whose moods it plays, its version) and its
   looks in `cast/`: without them the code does not compile.
3. Say how it carries itself in `theatre/manners.ts`, and which scene is its own in
   `theatre/repertoire.ts`.
4. Declare the style in [`eye-styles.ts`](../../apps/web/src/components/eyes/eye-styles.ts) with the
   `model` renderer, and its name and description in the six languages.
5. Run the gate, then look at it: every scene in dense sheets, every mood, every weather, from the front
   and from the back.

## Proof

- `model/theatre/__tests__/performances.test.ts`: **the gate.** Every scene, its mirror and a session of
  the hand, on every published body: no joint opens, no limb changes its length, nothing goes through
  anything beyond what the head hides, nothing under the floor, no jerk. `inspection.ts` holds what is
  measured and its thresholds.
- `model/theatre/__tests__/{engine,director,hand}.test.ts`: the tracks and the melting, what is played
  and when, what each gesture does.
- `model/theatre/__tests__/weight.test.ts`: what a mass answers, against a damped spring's own figures;
  what is read ahead, a step taken at once, an entrance; what a scene moves by itself, Puce's hops, and
  what a trunk leaves behind.
- `model/theatre/__tests__/footing.test.ts`: where a body stands. All the way round in the air between
  its two feet, from the floor to the air without a start, still on the foot it leans over; and its steps
  on the floor, as many at thirty, sixty and a hundred and twenty pictures a second.
- `model/__tests__/every-channel.test.ts`: every channel of the rig changes the picture of every body, or
  is declared unread with its reason. A new channel cannot be forgotten.
- `model/__tests__/{faces,scene,painters,life,gpu,geometry-file}.test.ts`: the brows over every
  expression, the canvas that holds every weather, who paints and when (a card that takes its time
  included), the page read by its life, what reaches the card, the published files themselves.
- `rig/__tests__/lent-face.test.ts`: the face that is lent and given back, the turn that is taken.
- `lib/__tests__/public-assets.test.ts`: each manifest against its files.
- [`e2e/smoke/companion-3d.spec.ts`](../../apps/web/e2e/smoke/companion-3d.spec.ts) and
  [`e2e/smoke/companion-life.spec.ts`](../../apps/web/e2e/smoke/companion-life.spec.ts): the choice from
  the keyboard, seven skies in a real browser, twelve messages for one more context, no graphics card,
  reduced motion; then the scenes, the hand, the levels and what is remembered.

## The film of the presentation page

`apps/web/e2e/capture/avatars-film/` shoots it from the published models, picture by picture, at a fixed
step: the same sources give the same film.

```bash
node apps/web/e2e/capture/avatars-film/render.mjs                 # writes public/landing/avatars
node apps/web/e2e/capture/avatars-film/render.mjs --draft <dir>   # keeps it elsewhere
node apps/web/e2e/capture/avatars-film/render.mjs --master <file> # also keeps the lossless film
```

No word is drawn in it, so one film serves the six languages: the page says what is played
([`lib/landing/avatars-film.ts`](../../apps/web/src/lib/landing/avatars-film.ts)), part by part, from the
record written beside it. Each part begins on a key picture, so a jump to it shows at once.

The WebM is made at constant quality and the MP4 at an average rate. Before anything is published,
the renderer measures each part of both against the lossless film and refuses one whose mean SSIM
falls under `LEAST_SSIM`: at an average rate, the WebM had spent its budget before the end, and its
last scene came out in blocks (2026-12-20).
