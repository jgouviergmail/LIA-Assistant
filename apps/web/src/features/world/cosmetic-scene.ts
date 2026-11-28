import { project, worldToScreen } from './geometry';
import { ambientLifeAt, catAt, gnomeAt, gnomeStation, type AmbientAgent } from './world-life';
import { CosmeticEffects, type CosmeticFrame } from './cosmetic-effects';
import {
  cosmeticPropTarget,
  type CosmeticAuthor,
  type CosmeticTarget,
} from './cosmetic-interactions';
import { BRUSHES } from './prop-antics';
import { reactionAmount } from './art/reactive-decor';
import {
  nextScreen,
  NO_DECOR,
  pressLift,
  pressReach,
  type DecorPresentation,
} from './decor-presentation';
import type { Atmosphere } from './atmosphere';
import { nightStrength } from './art/lighting';
import type { Camera, Point, Quality, WorldDefinition, WorldProp } from './types';
import { projectPhotoDecor, type PhotoDecor } from './photo-decor';

function inView(target: CosmeticTarget, camera: Camera): boolean {
  const screen = worldToScreen(target.point, camera);
  screen.y -= target.elevation * 32 * camera.zoom;
  return screen.x >= 0 && screen.x <= camera.width && screen.y >= 0 && screen.y <= camera.height;
}
const NO_FRAMES: ReadonlyMap<string, CosmeticFrame> = new Map();
const NO_SWAY: ReadonlyMap<string, number> = new Map();
/** How close a passer-by must come for the grass to bend, in tiles. */
const BRUSH_REACH = 0.8;
const cell = (point: Point) => Math.floor(point.x) + ':' + Math.floor(point.y);
const NOBODY = (): readonly Point[] => [];
/** Owner-local presentation; never writes the simulation or authored world. */
export class CosmeticScene {
  readonly effects = new CosmeticEffects();
  /** What bends as somebody walks through it: a pool of its own, so that a meadow in
   * motion never keeps a poked object from answering. */
  private readonly brushes = new CosmeticEffects();
  private readonly brushable = new Map<string, CosmeticTarget[]>();
  /** Phase of the sway of each object being brushed past, by its id. */
  brushed: ReadonlyMap<string, number> = NO_SWAY;
  private readonly staticById: ReadonlyMap<string, CosmeticTarget>;
  /** The molehills, in a stable order: the mole answers from another one each time. */
  private readonly hills: readonly CosmeticTarget[];
  /** The hill beside the sign: whoever reads the sign aloud is answered from there. */
  private readonly signHill: CosmeticTarget | undefined;
  private moleTurn = 0;
  private night = 0;
  private near = new Set<string>();
  private nextApproach = 0;
  private decor = new Map<string, DecorPresentation>();
  private naturalLights = false;
  readonly light = (id: string): boolean | undefined => this.decor.get(id)?.light;
  hasLight(): boolean {
    for (const value of this.decor.values()) if (value.light === true) return true;
    return false;
  }
  life: readonly AmbientAgent[] = [];
  cat: WorldProp | null = null;
  gnome: WorldProp | null = null;
  private gnomeStation = -1;
  /**
   * Moving decorations in depth order, for insertion among the authored props: ordered
   * once when the scene is sampled, and read as often as the frame needs.
   */
  roaming: readonly WorldProp[] = [];
  private orderRoaming(): void {
    this.roaming = [this.cat, this.gnome]
      .filter((prop): prop is WorldProp => prop !== null)
      .sort((a, b) => a.x + a.y + a.width + a.depth - (b.x + b.y + b.width + b.depth));
  }
  /** The gnome changes station only while neither place is on screen. */
  private placeGnome(time: number, camera: Camera): void {
    const wanted = gnomeStation(time);
    const unseen = (prop: WorldProp | null) => {
      if (!prop) return false;
      const at = worldToScreen({ x: prop.x, y: prop.y }, camera);
      return at.x < -70 || at.x > camera.width + 70 || at.y < -40 || at.y > camera.height + 110;
    };
    if (
      this.gnomeStation < 0 ||
      (wanted !== this.gnomeStation &&
        unseen(gnomeAt(this.world, time, this.gnomeStation)) &&
        unseen(gnomeAt(this.world, time, wanted)))
    )
      this.gnomeStation = wanted;
    this.gnome = gnomeAt(this.world, time, this.gnomeStation);
  }
  frames: ReadonlyMap<string, CosmeticFrame> = NO_FRAMES;
  constructor(
    private world: WorldDefinition,
    decor: readonly PhotoDecor[] = []
  ) {
    for (const value of projectPhotoDecor(decor)) this.decor.set(value.id, value);
    this.staticById = new Map(
      world.props.flatMap(prop => {
        const target = cosmeticPropTarget(prop);
        return target ? [[target.id, target] as const] : [];
      })
    );
    const hillIds = new Set(
      world.props.filter(prop => prop.kind === 'molehill').map(prop => prop.id)
    );
    this.hills = [...this.staticById.values()]
      .filter(target => hillIds.has(target.id))
      .sort((a, b) => a.id.localeCompare(b.id));
    const sign = world.props.find(prop => prop.kind === 'nomolesign') ?? { x: 0, y: 0 };
    this.signHill = [...this.hills].sort(
      (a, b) =>
        Math.hypot(a.point.x - sign.x, a.point.y - sign.y) -
        Math.hypot(b.point.x - sign.x, b.point.y - sign.y)
    )[0];
    for (const prop of world.props) {
      if (!BRUSHES[prop.kind]) continue;
      const point = { x: prop.x + prop.width / 2, y: prop.y + prop.depth / 2 };
      const key = cell(point);
      this.brushable.set(key, [
        ...(this.brushable.get(key) ?? []),
        { id: prop.id, action: 'nudge', point, elevation: prop.height * 0.5 },
      ]);
    }
  }
  /** Start the sway of whatever a walker passes within reach of. */
  private brush(walkers: readonly Point[], now: number, camera: Camera, quality: Quality): void {
    for (const walker of walkers)
      for (let dx = -1; dx <= 1; dx++)
        for (let dy = -1; dy <= 1; dy++)
          for (const target of this.brushable.get(cell({ x: walker.x + dx, y: walker.y + dy })) ??
            [])
            if (
              Math.hypot(target.point.x - walker.x, target.point.y - walker.y) <= BRUSH_REACH &&
              inView(target, camera)
            )
              this.brushes.activate(target, now, true, quality);
  }
  /**
   * What actually answers a poke. The mole never comes up where it was called: another
   * hill answers. After dark the flamingo does not spin: something comes for it.
   */
  private answering(id: string): CosmeticTarget | null {
    const target = this.target(id);
    if (target?.action === 'mole') {
      const others = this.hills.filter(item => item.id !== id);
      // What was poked is no hill at all: the sign, answered from the hill beside it.
      const sign = others.length === this.hills.length;
      const answer = sign ? this.signHill : others[this.moleTurn++ % Math.max(1, others.length)];
      // A garden with a single hill has nowhere else to answer from.
      return answer ?? target;
    }
    if (target?.action === 'flamingo' && this.night >= 0.5) return { ...target, action: 'saucer' };
    return target;
  }
  photoDecor(): readonly PhotoDecor[] {
    return projectPhotoDecor([...this.decor].map(([id, value]) => ({ id, ...value })));
  }
  target(id: string): CosmeticTarget | null {
    const prop = this.staticById.get(id);
    if (prop) return prop;
    if (this.cat?.id === id) return cosmeticPropTarget(this.cat);
    if (this.gnome?.id === id) return cosmeticPropTarget(this.gnome);
    return this.life.find(target => target.id === id && target.action !== 'bird') ?? null;
  }
  /** Which response a poke of this object would get now; null when none would. */
  responseTo(id: string): CosmeticTarget['action'] | null {
    const action = this.target(id)?.action;
    return action === 'flamingo' && this.night >= 0.5 ? 'saucer' : (action ?? null);
  }
  cancel(id: string): void {
    this.effects.cancel(id);
    const frames = new Map(this.frames);
    frames.delete(id);
    this.frames = frames;
  }
  presentation(id: string, reduced: boolean): DecorPresentation {
    const value = this.decor.get(id) ?? NO_DECOR;
    const frame = this.frames.get(id);
    if (frame?.action === 'machine')
      return { ...value, machine: reduced ? 0.5 : Math.round(frame.phase * 24) / 24 };
    if (frame?.action === 'workout')
      return {
        ...value,
        press: reduced ? 0.5 : Math.round(pressLift(frame.phase) * 16) / 16,
        barReach: reduced ? 1 : Math.round(pressReach(frame.phase) * 16) / 16,
      };
    return value;
  }
  sample(
    time: number,
    atmosphere: Atmosphere,
    quality: Quality,
    reduced: boolean,
    now: number,
    camera: Camera,
    player: Point,
    /** Where each actor on the move stands; asked only when the brush is due. */
    walkers: () => readonly Point[] = NOBODY
  ): void {
    this.night = nightStrength(atmosphere.phase);
    this.naturalLights = this.night > 0;
    this.cat = catAt(this.world, reduced ? 0 : time);
    this.placeGnome(time, camera);
    this.life = ambientLifeAt(this.world, atmosphere, time, quality, reduced);
    if (now >= this.nextApproach) {
      this.nextApproach = now + 250;
      const near = new Set<string>();
      for (const agent of this.life) {
        if (
          Math.hypot(agent.point.x - player.x, agent.point.y - player.y) > 1.6 ||
          !inView(agent, camera)
        )
          continue;
        near.add(agent.id);
        if (!this.near.has(agent.id)) this.effects.activate(agent, now, true, quality);
      }
      this.near = near;
      if (!reduced) this.brush(walkers(), now, camera, quality);
    }
    const swaying = this.brushes.frames(now, quality);
    this.brushed = swaying.length
      ? new Map(swaying.map(frame => [frame.id, frame.phase] as const))
      : NO_SWAY;
    this.frames = this.playing(now, quality, camera);
    this.turnCat(reduced);
    this.orderRoaming();
  }
  /** The responses under way, each where its object now is; one shared map when none is. */
  private playing(
    now: number,
    quality: Quality,
    camera: Camera
  ): ReadonlyMap<string, CosmeticFrame> {
    const beats = this.effects.frames(now, quality);
    if (!beats.length) return NO_FRAMES;
    const roaming = [this.cat, this.gnome].flatMap(prop => {
      const target = prop && cosmeticPropTarget(prop);
      return target ? [target] : [];
    });
    const current = new Map([...roaming, ...this.life].map(target => [target.id, target]));
    return new Map(
      beats.flatMap(frame => {
        const target = current.get(frame.id) ?? this.staticById.get(frame.id);
        // A moving target carries its response with it; what the response is stays its own.
        return target && inView(target, camera)
          ? [[frame.id, { ...frame, point: target.point, elevation: target.elevation }]]
          : [];
      })
    );
  }
  private turnCat(reduced: boolean): void {
    const cat = this.cat;
    const phase = this.frames.get('ambient-cat')?.phase;
    if (!cat || reduced || phase === undefined || phase < 0.1 || phase > 0.75) return;
    const next = ([1, 2, 3, 0] as const)[cat.facing ?? 0];
    this.cat = {
      ...cat,
      facing: next,
      width: cat.depth,
      depth: cat.width,
      x: cat.x + (cat.width - cat.depth) / 2,
      y: cat.y + (cat.depth - cat.width) / 2,
    };
  }
  activate(
    id: string,
    camera: Camera,
    now: number,
    quality: Quality,
    origin?: Point,
    by: CosmeticAuthor = 'player'
  ): boolean {
    const target = this.answering(id);
    if (!target || !inView(target, camera)) return false;
    const previous = this.decor.get(id) ?? NO_DECOR;
    if (target.action === 'lamp') {
      this.decor.set(id, { light: !(previous.light ?? this.naturalLights) });
      return true;
    }
    if (target.action === 'screen') {
      this.decor.set(id, { screen: nextScreen(previous.screen ?? 0) });
      return true;
    }
    return this.effects.activate(
      { ...target, origin: origin ? { ...origin } : undefined, by },
      now,
      true,
      quality
    );
  }
  pickLife(pixel: Point): string | null {
    for (const agent of [...this.life].reverse()) {
      if (agent.action === 'bird') continue;
      const at = project(agent.point, agent.elevation);
      const beat = this.frames.get(agent.id);
      if (beat) {
        const amount = Math.sin(beat.phase * Math.PI);
        at.x += agent.action === 'butterfly' ? amount * 15 : 0;
        at.y -= amount * (agent.action === 'butterfly' ? 4 : 9);
      }
      if (Math.abs(pixel.x - at.x) <= 8 && Math.abs(pixel.y - at.y) <= 6) return agent.id;
    }
    return null;
  }
  reaction(id: string, reduced: boolean): number {
    const frame = this.frames.get(id);
    if (!frame || frame.action !== 'plant') return 0;
    return reduced ? 0 : Math.round(reactionAmount(frame.phase) * 8) / 8;
  }
  clear(): void {
    this.naturalLights = false;
    this.decor.clear();
    this.effects.clear();
    this.brushes.clear();
    this.brushed = NO_SWAY;
    this.moleTurn = 0;
    this.night = 0;
    this.frames = NO_FRAMES;
    this.roaming = [];
    this.near.clear();
    this.life = [];
    this.cat = null;
    this.gnome = null;
    this.gnomeStation = -1;
  }
}
