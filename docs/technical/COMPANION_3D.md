# 3D companions

A 3D companion is a real model: a body made of bones, a face drawn on its glass, garments and
weather with volume. It plays the same performance as the drawn companions, because it reads the
same rig. The decision and its reasons are in
[ADR-425](../architecture/ADR-425-A-Companion-Can-Be-A-Real-3D-Model-Read-From-The-Same-Rig.md).
The drawn companions are described in [SPIRIT_AVATAR.md](SPIRIT_AVATAR.md) and the relief of their
artwork in [NATIVE_AVATAR_VOLUME.md](NATIVE_AVATAR_VOLUME.md).

**Bip 3D** (`bip3d`) is the first one. It is a choice of its own in Settings › Avatar style, the same
for both genders, and the companion the public home page presents. Nothing was replaced: the drawn
Bip stays, and stays the default of the application. An operator can still select Bip 3D once for
every browser of one deployment, through an avatar campaign
([ADR-342](../architecture/ADR-342-Opt-In-Runtime-Avatar-Preference-Campaigns.md), amendment of
2026-12-19).

## One frame

```mermaid
flowchart LR
    S[Shared clock<br/>rig/scheduler.ts] --> R[The rig<br/>moods, gestures, speech, weather]
    R --> W{Who reads the channels}
    W --> D[Drawn companions<br/>rig/apply.ts writes the page]
    W --> M[3D companions<br/>model/writer.ts]
    M --> C[composer.ts<br/>bones, face, things around]
    C --> G[gpu.ts<br/>one picture]
    M --> P[The page keeps three things<br/>the hop of the body, its shadow, the moon]
```

1. The rig ([`rig/runtime.ts`](../../apps/web/src/components/eyes/rig/runtime.ts)) computes its
   channels. It does not know who reads them.
2. A **writer** ([`rig/writer.ts`](../../apps/web/src/components/eyes/rig/writer.ts)) shows them. The
   drawn companions have one (`rig/apply.ts`), the 3D companions another (`model/writer.ts`).
3. The writer answers whether something is travelling, a falling drop for instance. The shared clock
   then gives it every frame; otherwise it keeps its calm rhythm. There is no second clock and no
   second loop.

## The code

Everything is under [`components/eyes/model/`](../../apps/web/src/components/eyes/model).

| File                                        | What it owns                                                                                           |
| ------------------------------------------- | ------------------------------------------------------------------------------------------------------ |
| `catalogue.ts`                              | The characters, the drawn one each is made from, the version of its files, where its soles stand        |
| `ModelCompanion.tsx`                        | The five boxes on the page and the `data-*` every companion carries                                     |
| `writer.ts`                                 | The frame: what the page keeps, what goes to the painter; the code and shapes fetched on demand          |
| `live-painter.ts`, `portrait-painter.ts`    | One living canvas; every still portrait of a page through one graphics context                          |
| `composer.ts`                               | From channels to a picture; says when nothing visible moved, so nothing is drawn                        |
| `bip-pose.ts`, `skeleton.ts`, `matrix.ts`   | The joints: what each channel turns, and by how much                                                    |
| `bip-face.ts`                               | The face: eyes, lids, brows, mouth, read from the channels as numbers                                    |
| `scene/`                                    | What surrounds the companion: garments, sky, rain, signs, and the room the canvas needs                  |
| `gpu.ts`, `shaders/`, `prop-paints.ts`      | Two small WebGL 1 programs, the light of the studio, the matter of each thing                            |
| `geometry-file.ts`                          | The published files, read as the card reads them                                                        |

## What stands on the page

Three pictures stand one behind the other, at the same place and size:

- a **still picture** of the model (`still.webp`), in the first HTML: it is there before any code, and
  stays where no graphics card answers;
- a **portrait**, painted once on a flat canvas, for a card, a message, a person who asked for less
  motion in a preview;
- the **living model**, on its own canvas.

`data-model` on the root says which one shows (`picture`, `portrait`, `live`). A lost graphics context
goes back one step and comes forward again when the browser gives it back.

The page itself keeps three things only: the transform that carries the whole body when it hops or
leans, the shadow on the ground, and the night's moon, which stands behind the companion and stays a
2D picture (owner decision). The sky is drawn through the inverse of that transform
([`scene/stage.ts`](../../apps/web/src/components/eyes/model/scene/stage.ts)), so a cloud does not hop
with the body.

## The face

The eyes, the brows and the mouth are formulas evaluated on the glass of the screen, not textures and
not HTML. They stay sharp at any size and turn with the head. Two rules of the owner hold them:

- **A brow never touches its eye.** `placeBrow` lifts the whole stroke where the eye, lid included,
  would reach it, and keeps it under the edge of the glass. A suite measures the gap apart from the rule
  for every expression, through a blink, and for thousands of impossible requests.
- **The mouth is one stroke and never opens** (2026-12-19). It curves, folds on one side, lengthens,
  shortens. What the rig parts, the stroke bends further the way it already goes: a laugh is a deeper
  smile, a syllable a flex of the line, a surprise a short straight stroke.

## Weather, garments and signs

Each one reads a channel the rig already published for the drawn companions
([`scene/index.ts`](../../apps/web/src/components/eyes/model/scene/index.ts) holds the table, its
framing and whether it needs every frame).

| Condition        | What is drawn                                                                              |
| ---------------- | ------------------------------------------------------------------------------------------ |
| Rain             | A port opens in the blue lid, a mast rises, the umbrella opens; drops land on the cloth, run to its ribs and fall |
| Storm            | A dark cloud, two bolts, short double flashes, never three in a second                      |
| Snow             | A cloud and flakes of six arms, some of which land on the head                              |
| Cold, freezing   | A knitted scarf with two free ends; a crown of frost; a breath that leaves the mouth        |
| Heat             | A fan held in the hand, beads of sweat that slide along the frame of the glass              |
| Wind             | Lines of wind that draw themselves, a leaf carried by the gust                              |
| Fog, ordinary day | Banks of mist at the feet; a sun with turning rays, and a cloud that veils it              |
| Signs            | `?`, `!`, the dots of a thought and the letters of a nap, as objects; a tear, a bead of sweat, a spark |

BIP is a robot: its umbrella comes out of its lid, so its arms keep every movement of the rig.
A canvas takes the room a weather needs and gives it back; no drawn companion's picture is fetched.

## The files

[`public/avatars/bip3d/v1/`](../../apps/web/public/avatars/bip3d/v1) holds the body
(`model.bin`), everything that surrounds it (`props.bin`, fetched only when a sky or a sign asks), the
still picture and a manifest with the size and fingerprint of each. A published version never
changes: a new shape takes a new version.

A geometry file starts with the letters `LIA3` and the length of a JSON header; then come the vertices
and the triangles, uploaded as they are. The header names the bones, the materials and the parts.

The shapes are written by scripts run in Blender, outside the application and its images:

```bash
blender --background --factory-startup --python-exit-code 3 \
  --python scripts/assets/export_bip3d.py -- --output apps/web/public/avatars/bip3d/v1
node scripts/assets/package_model_art.mjs bip3d apps/web/public/avatars/bip3d/v1
```

[`scripts/assets/bip3d/`](../../scripts/assets/bip3d) holds the body, the accessories and the
skeleton; `--only body` or `--only props` writes one file. The still picture is the neutral portrait the
application itself paints, saved as WebP. The packaging step must follow any change of a file.

## Resources

- The code of the painters and the shapes are fetched by the first page that shows a 3D companion, by
  no other.
- A conversation shows as many faces as it has answers, and a browser keeps about sixteen graphics
  contexts: every still portrait of a page goes through **one** hidden context, over several frames.
- A companion off screen, or in a hidden tab, draws nothing. A frame in which nothing visible moved is
  not drawn either.
- With reduced motion the model keeps one pose, its umbrella open, with no drop in the air.
- A file that does not come is asked for again after `RETRY_MS`, never at every frame.

Measured on 2026-12-19 in headless Chrome, at the largest size and twice the pixel density, as
milliseconds of main-thread work per second:

| Situation                         | Drawn Bip | Bip 3D |
| --------------------------------- | --------- | ------ |
| At rest                           | 123       | 24     |
| Under the rain                    | 206       | 39     |
| Under the rain, four times slower | 978 (31 images a second) | 249 (60 images a second) |

These are one machine's figures, with a powerful graphics card. A phone has not been measured yet.

## Adding another companion

1. Add its scripts beside `scripts/assets/bip3d/` and publish its files under a new character name.
2. Declare it in `catalogue.ts`: the drawn character it plays, that character's native face, its soles.
3. Give it its pose and face readers, as `bip-pose.ts` and `bip-face.ts` do for BIP: the composer reads
   BIP's today, and takes the character's when there is a second one.
4. Declare the style in [`eye-styles.ts`](../../apps/web/src/components/eyes/eye-styles.ts) with the
   `model` renderer, and its name and description in the six languages.

## Proof

- `model/__tests__/every-channel.test.ts`: every channel of the rig changes the picture, or is declared
  unread with its reason. A new channel cannot be forgotten.
- `model/__tests__/scene.test.ts`: the canvas holds everything a weather draws, whatever the hop.
- `model/__tests__/bip-face.test.ts`, `painters.test.ts`, `gpu.test.ts`, `geometry-file.test.ts`: the
  face, who paints and when, what reaches the card, the published files themselves.
- [`e2e/smoke/companion-3d.spec.ts`](../../apps/web/e2e/smoke/companion-3d.spec.ts): the choice from the
  keyboard, seven skies in a real browser, twelve messages for one more context, no graphics card,
  reduced motion.

## What comes next

The movements are still those of the drawn companions. The owner asked for a second engine, made for the
3D models, with more ambitious animations and interactions; the drawn companions will follow one by one,
and the old rendering will be removed when all have moved
([plan](../superpowers/plans/2026-12-19-avatars-3d-plan.md)).
