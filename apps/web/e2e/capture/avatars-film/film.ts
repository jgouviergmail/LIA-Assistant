/**
 * The film of the 3D avatars, picture by picture (owner request, 2026-12-20): BIP's little
 * theatre, every other companion in a scene of its own, hers and his side by side, then the whole
 * company together.
 *
 * Nothing is filmed off a screen: each picture is the application's own composer, advanced by a
 * fixed step, on the published models. `render.mjs` pipes them to ffmpeg. No word is drawn in
 * them: the page says them, in the reader's language (`src/lib/landing/avatars-film.ts`).
 */
import { castOf, type Wearer } from '@/components/eyes/model/cast';
import {
  MODEL_CHARACTERS,
  modelAssets,
  MODELS,
  type ModelCharacter,
} from '@/components/eyes/model/catalogue';
import { createComposer, type Composer } from '@/components/eyes/model/composer';
import {
  BODY_FRAMING,
  EM_PER_UNIT,
  GROUND_EM,
  type Framing,
} from '@/components/eyes/model/framing';
import { readBody, readProps } from '@/components/eyes/model/geometry-file';
import { createModelGpu, whenMade, type ModelGpu } from '@/components/eyes/model/gpu';
import { SCENES, type SceneName } from '@/components/eyes/model/theatre/repertoire';
import { createEyeRig, type EyeRig } from '@/components/eyes/rig/runtime';
import { AVATARS_FILM_SIZE, type FilmPart } from '@/lib/landing/avatars-film';

const { width: WIDTH, height: HEIGHT } = AVATARS_FILM_SIZE;
export const FPS = 60;
const STEP = 1 / FPS;
/** A companion stands there for a moment before its scene: its springs are at rest. */
const SETTLES = 0.6;
/** The light that closes one shot and opens the next, in seconds. */
const OPENS = 0.22,
  CLOSES = 0.14;

/** One companion in a shot: where its feet are, how big it is, which side it faces. */
interface Place {
  readonly who: Wearer;
  readonly x: number;
  readonly floor: number;
  readonly em: number;
  readonly mirrored?: boolean;
}
interface Shot {
  readonly part: FilmPart;
  readonly scene: SceneName;
  readonly from: number;
  readonly until: number;
  readonly places: readonly Place[];
  /** Height of the horizon of each row, from the top one: the floor begins there. */
  readonly rows: readonly {
    readonly top: number;
    readonly horizon: number;
    readonly end: number;
  }[];
}

const her = (character: ModelCharacter): Wearer => ({ character, variant: 'female' });
const him = (character: ModelCharacter): Wearer => ({ character, variant: 'male' });

/** One companion, large, in the middle of the room. */
function alone(who: Wearer): Pick<Shot, 'places' | 'rows'> {
  return {
    places: [{ who, x: WIDTH / 2, floor: 652, em: 184 }],
    rows: [{ top: 0, horizon: 558, end: HEIGHT }],
  };
}
/**
 * Hers and his, side by side. Each has its own side of the room: `turned` says which of the two
 * plays the scene facing the other way. What a body has on one side only cannot be turned over.
 */
function both(
  character: ModelCharacter,
  turned: 'her' | 'him' | 'nobody' = 'her',
  [left, right, em]: readonly [number, number, number] = [0.29, 0.71, 148]
): Pick<Shot, 'places' | 'rows'> {
  const floor = 622;
  return {
    places: [
      { who: her(character), x: WIDTH * left, floor, em, mirrored: turned === 'her' },
      { who: him(character), x: WIDTH * right, floor, em, mirrored: turned === 'him' },
    ],
    rows: [{ top: 0, horizon: 546, end: HEIGHT }],
  };
}
/** Rows of companions, each on a floor of its own. */
function rowsOf(
  rows: readonly (readonly Wearer[])[],
  em: number,
  aside = 0
): Pick<Shot, 'places' | 'rows'> {
  const tall = HEIGHT / rows.length;
  return {
    places: rows.flatMap((row, i) =>
      row.map((who, k) => ({
        who,
        x: ((k + 0.5) * WIDTH) / row.length + aside * em,
        floor: (i + 1) * tall - 0.42 * em,
        em,
      }))
    ),
    rows: rows.map((_, i) => ({
      top: i * tall,
      horizon: (i + 1) * tall - 0.98 * em,
      end: (i + 1) * tall,
    })),
  };
}

const CHARACTERS = [
  'bip3d',
  'boulon3d',
  'oscar3d',
  'moss3d',
  'lumen3d',
  'spirit3d',
  'nimbo3d',
  'orbit3d',
] as const satisfies readonly ModelCharacter[];
const SCREENS = [
  'cozmo3d',
  'capsules3d',
  'billes3d',
  'amande3d',
  'traits3d',
  'anneaux3d',
] as const satisfies readonly ModelCharacter[];
/** Everyone with a coffee: one shelf each for her, for him and for the screens. */
const COMPANY = rowsOf([CHARACTERS.map(her), CHARACTERS.map(him), SCREENS.map(him)], 50, -0.34);
/** The family portrait: three rows on one floor, the nearest the largest, nobody hidden. */
const PORTRAIT: Pick<Shot, 'places' | 'rows'> = {
  places: [
    { row: SCREENS.map(him), floor: 234, em: 54, span: 0.64 },
    { row: CHARACTERS.map(him), floor: 428, em: 69, span: 0.9 },
    { row: CHARACTERS.map(her), floor: 642, em: 78, span: 0.96 },
  ].flatMap(({ row, floor, em, span }) =>
    row.map((who, k) => ({
      who,
      // they lean to the left as they wave
      x: WIDTH * (0.5 + span * ((k + 0.5) / row.length - 0.5)) + 0.2 * em,
      floor,
      em,
    }))
  ),
  rows: [{ top: 0, horizon: 186, end: HEIGHT }],
};

const SHOTS: readonly Shot[] = [
  { part: 'itch', scene: 'itch', from: 0, until: 10.6, ...alone(him('bip3d')) },
  { part: 'coffee', scene: 'coffee', from: 0.2, until: 11.8, ...alone(her('bip3d')) },
  { part: 'barbell', scene: 'barbell', from: 0.1, until: 12.2, ...alone(him('bip3d')) },
  { part: 'caught', scene: 'caught', from: 0, until: 8.6, ...alone(her('bip3d')) },
  { part: 'glass', scene: 'glass', from: 0.2, until: 10.5, ...alone(him('bip3d')) },
  { part: 'battery', scene: 'battery', from: 0.2, until: 10.6, ...alone(her('bip3d')) },
  { part: 'message', scene: 'message', from: 0, until: 5.2, ...alone(him('bip3d')) },
  {
    part: 'rewind',
    scene: 'rewind',
    from: 1,
    until: 9.4,
    ...both('boulon3d', 'nobody', [0.22, 0.71, 142]),
  },
  { part: 'bowtie', scene: 'bowtie', from: 1.2, until: 9.6, ...both('oscar3d') },
  { part: 'thirsty', scene: 'thirsty', from: 0.9, until: 8.9, ...both('moss3d') },
  { part: 'triumphs', scene: 'triumphs', from: 0, until: 4.4, ...both('lumen3d') },
  { part: 'arrives', scene: 'arrives', from: 0, until: 4.4, ...both('spirit3d', 'him') },
  {
    part: 'downpour',
    scene: 'downpour',
    from: 1,
    until: 9.2,
    ...both('nimbo3d', 'her', [0.27, 0.73, 140]),
  },
  { part: 'carousel', scene: 'carousel', from: 1.4, until: 9.2, ...both('orbit3d') },
  {
    part: 'saver',
    scene: 'saver',
    from: 0.7,
    until: 9.3,
    ...rowsOf([SCREENS.slice(0, 3).map(him), SCREENS.slice(3).map(him)], 84, -0.3),
  },
  { part: 'everyone', scene: 'coffee', from: 1.9, until: 8, ...COMPANY },
  { part: 'everyone', scene: 'waves', from: 0, until: 2.86, ...PORTRAIT },
];

/** One companion, ready to play on the shared graphics context. */
interface Actor {
  readonly composer: Composer;
  readonly gpu: ModelGpu;
  readonly who: Wearer;
  rig: EyeRig;
}

const canvas = document.createElement('canvas');
const gl = canvas.getContext('webgl', {
  alpha: true,
  antialias: true,
  premultipliedAlpha: true,
  preserveDrawingBuffer: true,
});
const files = new Map<string, Promise<ArrayBuffer>>();
function file(url: string): Promise<ArrayBuffer> {
  const known = files.get(url);
  if (known) return known;
  const asked = fetch(url).then(answer => {
    if (!answer.ok) throw new Error(`${url}: ${answer.status}`);
    return answer.arrayBuffer();
  });
  files.set(url, asked);
  return asked;
}

/** A repeatable source of draws: two companions never blink together, and every film is the same. */
function draws(seed: number) {
  let state = seed;
  return () => ((state = (state * 16807) % 2147483647) - 1) / 2147483646;
}

async function open(who: Wearer): Promise<Actor> {
  if (!gl) throw new Error('no graphics');
  const assets = modelAssets(who.character, who.variant);
  const { name, look } = castOf(who);
  const body = readBody(await file(assets.body));
  const composer = createComposer(body, { name, look });
  const gpu = createModelGpu(gl, body, look);
  if (!gpu) throw new Error(`${who.character} has no room on this card`);
  for (const props of [assets.weather, assets.theatre, assets.garments])
    gpu.addProps(readProps(await file(props)));
  await new Promise<void>(made => whenMade(gpu, () => true, made));
  if (!gpu.drawable) throw new Error(`${who.character} does not compile`);
  return { composer, gpu, who, rig: rigOf(who, 1) };
}

function rigOf({ character, variant }: Wearer, seed: number, reducedMotion = false): EyeRig {
  const { acting, faceStyle } = MODELS[character];
  return createEyeRig({
    initial: { expression: 'neutral', styleId: faceStyle, family: 'calm' },
    characterId: acting,
    reducedMotion,
    random: draws(seed * 7919 + character.length * 131 + (variant === 'male' ? 17 : 0)),
  });
}

/** Side of a still picture, in pixels, and how much of it WebP keeps. */
const STILL = { side: 512, quality: 0.92 } as const;
/** A companion standing still on nothing: what the page shows until its model lives. */
async function still(who: Wearer): Promise<string> {
  const { composer, gpu } = await open(who);
  const rig = rigOf(who, 1, true);
  rig.settle();
  composer.compose(
    {
      values: rig.values(),
      travel: { x: 0, y: 0, roll: 0, sx: 1, sy: 1 },
      mark: null,
      accessory: null,
      elapsed: 0,
    },
    false
  );
  canvas.width = canvas.height = STILL.side;
  gpu.draw(composer.picture(STILL.side, STILL.side, BODY_FRAMING));
  const picture = canvas.toDataURL('image/webp', STILL.quality);
  gpu.dispose();
  return picture;
}
/** The one of every body, under the public path its page names. */
export async function paintStills(): Promise<[path: string, picture: string][]> {
  const painted: [string, string][] = [];
  for (const character of MODEL_CHARACTERS)
    for (const who of MODELS[character].bodies === 'one'
      ? [him(character)]
      : [her(character), him(character)])
      painted.push([modelAssets(who.character, who.variant).still, await still(who)]);
  return painted;
}

function advance({ composer, rig, who }: Actor) {
  rig.setPose({
    expression: composer.theatre.face ?? 'neutral',
    styleId: MODELS[who.character].faceStyle,
    family: 'calm',
  });
  rig.step(STEP * 1000);
  const values = rig.values();
  composer.compose(
    {
      values,
      travel: {
        x: values.bodyX,
        y: values.bodyY,
        roll: values.bodyRoll,
        sx: values.bodySx,
        sy: values.bodySy,
      },
      mark: null,
      accessory: null,
      elapsed: STEP * 1000,
    },
    true
  );
}

/** The room: a light sky, and the floor each row stands on. */
function room(page: CanvasRenderingContext2D, rows: Shot['rows']) {
  for (const { top, horizon, end } of rows) {
    const sky = page.createLinearGradient(0, top, 0, horizon);
    sky.addColorStop(0, '#eaf5fd');
    sky.addColorStop(1, '#dfe9f5');
    page.fillStyle = sky;
    page.fillRect(0, top, WIDTH, horizon - top);
    const ground = page.createLinearGradient(0, horizon, 0, end);
    ground.addColorStop(0, '#d6deec');
    ground.addColorStop(1, '#e3e8f3');
    page.fillStyle = ground;
    page.fillRect(0, horizon, WIDTH, end - horizon);
  }
}

/** The shade under the feet, as the page draws it (`.lia-head-shadow`). */
function shade(page: CanvasRenderingContext2D, { x, floor, em }: Place, { composer }: Actor) {
  const { x: across, high, wide } = composer.theatre.actor.footing;
  const close = Math.max(1 - Math.max(high, 0) * 0.28, 0.3);
  page.save();
  page.translate(x + across * EM_PER_UNIT * em, floor + 0.03 * em);
  page.scale(0.98 * em * wide * (0.75 + 0.25 * close), 0.125 * em);
  const soft = page.createRadialGradient(0, 0, 0, 0, 0, 1);
  soft.addColorStop(0, `rgba(30,42,70,${0.3 * close})`);
  soft.addColorStop(0.55, `rgba(30,42,70,${0.15 * close})`);
  soft.addColorStop(1, 'rgba(30,42,70,0)');
  page.fillStyle = soft;
  page.beginPath();
  page.arc(0, 0, 1, 0, Math.PI * 2);
  page.fill();
  page.restore();
}

/** The whole picture is one window on the companion's own frame: nothing it does is cut. */
function windowOn({ x, floor, em }: Place): Framing {
  const middle = floor - GROUND_EM * em;
  return {
    left: -x / em,
    right: (WIDTH - x) / em,
    top: -middle / em,
    bottom: (HEIGHT - middle) / em,
  };
}

/** Every picture of the film, in order. */
export async function openFilm() {
  const company = new Map<string, Actor>();
  const named = ({ character, variant }: Wearer) => `${character}/${variant}`;
  for (const { places } of SHOTS)
    for (const { who } of places)
      if (!company.has(named(who))) company.set(named(who), await open(who));
  canvas.width = WIDTH;
  canvas.height = HEIGHT;
  const sheet = document.createElement('canvas');
  sheet.width = WIDTH;
  sheet.height = HEIGHT;
  const page = sheet.getContext('2d');
  if (!page) throw new Error('no sheet to draw on');

  let at = -1,
    time = 0;
  const actorsOf = (shot: Shot) =>
    shot.places.map(place => ({ place, actor: company.get(named(place.who))! }));
  const begin = () => {
    at += 1;
    const shot = SHOTS[at];
    if (!shot) return;
    actorsOf(shot).forEach(({ place, actor }, i) => {
      actor.composer.theatre.stop();
      actor.rig = rigOf(actor.who, at * 31 + i + 1);
      for (let t = 0; t < SETTLES; t += STEP) advance(actor);
      actor.composer.theatre.play(SCENES[shot.scene], place.mirrored);
      for (let t = 0; t < shot.from; t += STEP) advance(actor);
    });
    time = shot.from;
  };
  begin();

  return {
    width: WIDTH,
    height: HEIGHT,
    fps: FPS,
    /** Which part is on screen: the page's words follow it. */
    get part(): FilmPart | null {
      return SHOTS[at]?.part ?? null;
    },
    /** Draws the next picture, lossless, or answers `null` when the film is over. */
    next(): string | null {
      if (SHOTS[at] && time >= SHOTS[at].until) begin();
      const shot = SHOTS[at];
      if (!shot) return null;
      room(page, shot.rows);
      const actors = actorsOf(shot);
      for (const { actor } of actors) advance(actor);
      for (const { place, actor } of actors) shade(page, place, actor);
      for (const { place, actor } of actors) {
        actor.gpu.draw(actor.composer.picture(WIDTH, HEIGHT, windowOn(place)));
        page.drawImage(canvas, 0, 0);
      }
      time += STEP;
      const veil = Math.max(1 - (time - shot.from) / OPENS, 1 - (shot.until - time) / CLOSES, 0);
      if (veil > 0) {
        page.fillStyle = `rgba(234,245,253,${Math.min(veil, 1)})`;
        page.fillRect(0, 0, WIDTH, HEIGHT);
      }
      return sheet.toDataURL('image/png');
    },
  };
}
export type Film = Awaited<ReturnType<typeof openFilm>>;

declare global {
  interface Window {
    film?: Film;
    paintStills?: typeof paintStills;
  }
}
window.paintStills = paintStills;
void openFilm().then(
  film => {
    window.film = film;
    document.title = 'ready';
  },
  (error: unknown) => {
    document.title = error instanceof Error ? (error.stack ?? error.message) : String(error);
  }
);
