import { floorEdgeBounds, paintFloorCell } from './art/floor-boundary';
import { paintHoverFootprint } from './art/hover';
import type { Season } from './season';
import { SEASONAL_KINDS } from './art/seasonal-palette';
import { paintRoute } from './route-presentation';
import { hitsPrivateSignal, paintPrivateSignal } from './art/private-signals';
import type { PrivateSignalPresentation } from './private-signal-projection';
import { NEUTRAL_WORLD_ACTING, type WorldActingFrame } from './world-acting';
import { paintActingMark } from './art/acting-mark';
import { crystalAura, paintCrystalAura } from './art/crystal-aura';
import { paintStars } from './art/stars';
import { paintShootingStar } from './art/whimsy';
import { SpeechPainter } from './art/speech';
import type { WorldSpeech } from './speech';
import { SpriteCache, freeSprite, spriteBytes } from './art/sprite-cache';
import { SpriteLayoutCache } from './art/sprite-layout-cache';
import { paintsInside, trimSprite } from './art/sprite-trim';
import { paintPathVerge } from './art/terrain-edge';
import { paintLawnCell } from './art/lawn';
import { PLATEAU_SHADE, paintPlateauSkirt, paintPlateauStrip } from './art/plateau';
import { appearanceSignature } from './avatar-catalogue';
import { avatarLabelOffset } from './art/person-accessories';
import { isSheltered } from './shelter';
import {
  ambientStrength,
  bakedLight,
  nightColour,
  nightStrength,
  shadeSprite,
} from './art/lighting';
import { paintPondMotion } from './art/pond-motion';
import { sortProps } from './prop-sort';
import { WorldPropIndex, hasPickSurface } from './prop-index';
import { CosmeticScene } from './cosmetic-scene';
import type { CosmeticFrame } from './cosmetic-effects';
import { catRenderLayers } from './world-life';
import { paintCatMesh } from './art/cat-blend';
import { Painter } from './art/painter';
import {
  decorSignature,
  NO_DECOR,
  NO_DECOR_SIGNATURE,
  type DecorPresentation,
} from './decor-presentation';
import { cosmeticActor } from './art/cosmetic-actor';
import { heldBarbellOffset, paintHeldBarbell } from './art/barbell';
import type { PhotoDecor } from './photo-decor';
import { paintCosmeticResponse } from './art/reactive-decor';
import { paintAntic, paintAnticAir, paintAnticGround, type AnticScene } from './art/antics';
import { abductedMotion, paintPaperPlane, paintSaucer, saucerVisit } from './art/sky-visitors';
import {
  boatHeave,
  brushMotion,
  onTreeTrunk,
  reactionMotion,
  treeShake,
  type Motion,
} from './prop-antics';
import type { CosmeticAuthor } from './cosmetic-interactions';
import type { LiaFeeling } from './lia-feelings';
import { paintAmbientLife } from './art/ambient-life';
import { paintObjectMotion } from './art/object-motion';
import { boatRock, paintFireflies } from './art/garden-life';
import type { SceneTarget } from './scene-interactions';
import { groundAt } from './definition';
import { project } from './geometry';
import { hasSeatFront, paintProp, paintActor, paintSeatFront } from './art/props';
import { bakeRatio, propFrame, propSpread, usesDenseTextures } from './art/prop-frame';
import { paintTreeShade } from './art/trees';
import { treeSway, windAt } from './art/wind';
import { treeStature, treeStyleOf } from './tree-catalogue';
import { paintFloor } from './art/floors';
import { floorVariant, propTextureKey } from './art/prop-style';
import { actorOccluders } from './occlusion';
import type { Sprite } from './art/painter';
import type {
  Actor,
  Camera,
  Ground,
  Point,
  Quality,
  Rect,
  Tone,
  TreePresentation,
  WorldDefinition,
  WorldLabels,
  WorldProp,
} from './types';
import { venueOfProp } from './language-quarter';
import type { Simulation } from './simulation';
import { FolkView } from './folk-view';
import { isFolk, type Folk, type FolkId, type FolkWords } from './quarter-folk';
import { leashHand, paintDog } from './art/quarter-folk';
import { LiaAtlas, type LiaPresence } from './art/lia-atlas';
import { liaHeadroom } from './art/lia-stance';
import { LIA_UMBRELLA_RISE, plateOver, underRain } from './art/umbrella';
import { fitActorLabel } from './art/labels';
import { paintEmote } from './art/emotes';
import { projectPhotoScene } from './photo-projection';
import { preparePhotoAsset } from './photo-assets';
import { skinHomeProps, type HomeSkin } from './home-projection';
import { NEUTRAL_ATMOSPHERE, type Atmosphere } from './atmosphere';
import {
  paintAtmosphere,
  paintGroundShade,
  paintLampGlow,
  paintGroundLights,
} from './art/atmosphere';

interface Chunk {
  sprite: Sprite;
  x: number;
  y: number;
}
type SpriteLighting = 'ambient' | 'independent';
interface StaticSprite {
  readonly sprite: Sprite;
  readonly lighting: SpriteLighting;
}
const CHUNK = 8;
/** Bound only the chunks outside the viewport; every visible chunk stays drawable. */
const FLOOR_RESERVE_BYTES = 8 * 1024 * 1024;
const RATIO: Record<Quality, number> = { low: 1, balanced: 1.25, high: 1.75 };
function publicTint(alias: string): Tone {
  let seed = 0;
  for (const character of alias) seed = (seed * 31 + (character.codePointAt(0) ?? 0)) >>> 0;
  return (['violet', 'sage', 'clay', 'teal', 'amber'] as const)[seed % 5];
}
/**
 * Where a character of the quarter is drawn: its body from hat to feet, what it carries, and its
 * dog wherever the dog stands (the name plate, a label, stays whole above it). Only a prop whose
 * art reaches this box is cut out of it: a house whose frame merely brushes the layer bakes no
 * mask for it.
 */
function folkBody(folk: Folk, foot: Point): Rect {
  const left = foot.x - 30,
    top = foot.y - 80,
    right = foot.x + 30,
    bottom = foot.y + 6;
  if (!folk.dog) return { x: left, y: top, width: right - left, height: bottom - top };
  const dog = project(folk.dog.position);
  const x = Math.min(left, dog.x - 18),
    y = Math.min(top, dog.y - 20);
  return {
    x,
    y,
    width: Math.max(right, dog.x + 18) - x,
    height: Math.max(bottom, dog.y + 5) - y,
  };
}
/** A quarter venue's baked sprites carry its sign: they are painted again when the sign changes. */
const SIGNED = ':signed';
/** The name plate of a character of the quarter: the colour of its shop fronts' wood. */
const FOLK_PLATE = '#6b4a2e';
function sameSigns(a: WorldLabels['signs'], b: WorldLabels['signs']): boolean {
  return JSON.stringify(a ?? {}) === JSON.stringify(b ?? {});
}
/** A bench under a lift draws no bar of its own: the held bar is drawn with the body. */
const LIFTING: DecorPresentation = Object.freeze({ press: 0 });
/** Within this many tiles LIA's eyes follow its person about. */
const LIA_WATCHES = 6.5;
/** A bubble is being said for about this long: a breath, then so much per character. */
const SPEAKING_MS = [700, 55] as const;
export class WorldRenderer {
  private cosmetics: CosmeticScene;
  private ownActor: Actor | null = null;
  private reactiveSprites = new SpriteCache(3 * 1024 * 1024, 48);
  private readonly propLayouts = new SpriteLayoutCache();
  /** Static texture identity per authored prop object; dropped with the season or home skin. */
  private propKeys = new WeakMap<WorldProp, [color?: string, mask?: string]>();
  cosmeticTarget(id: string) {
    return this.disposed ? null : this.cosmetics.target(id);
  }
  /** Which response a poke of this object would get now; null when none would. */
  cosmeticResponse(id: string) {
    return this.disposed ? null : this.cosmetics.responseTo(id);
  }
  cancelCosmetic(id: string): void {
    this.cosmetics.cancel(id);
  }
  activateCosmetic(
    id: string,
    camera: Camera,
    sim: Simulation,
    origin: Point = sim.player.position,
    by: CosmeticAuthor = 'player'
  ): boolean {
    return (
      !this.disposed &&
      this.cosmetics.activate(id, camera, performance.now(), this.quality, origin, by)
    );
  }
  /** Show a feeling on LIA's visor for a while; real work always shows instead. */
  feelLia(feeling: LiaFeeling, time: number, seconds: number): void {
    if (!this.disposed) this.lia?.feel(feeling, time, seconds);
  }
  get activeCosmeticEffects(): number {
    return this.cosmetics.frames.size;
  }
  private season: Season = 'neutral';
  setSeason(value: Season): void {
    if (this.disposed || value === this.season) return;
    this.season = value;
    this.propKeys = new WeakMap();
    this.reactiveSprites.clear();
    this.releaseSprites(key => key.startsWith('season:'));
    this.propLayouts.invalidate(prop => SEASONAL_KINDS.has(prop.kind));
  }
  private ctx: CanvasRenderingContext2D;
  private speechPainter = new SpeechPainter();
  private actorLayer: HTMLCanvasElement;
  private catBlendPainter: Painter | null = null;
  private catLayers: ReturnType<typeof catRenderLayers> = [];
  private actorContext: CanvasRenderingContext2D;
  private sprites = new Map<string, StaticSprite>();
  private actorSprites = new SpriteCache(12 * 1024 * 1024, 96);
  private floorTiles = new Map<string, Sprite>();
  private chunks = new Map<string, Chunk>();
  private readonly recentFloor = new Map<string, Chunk>();
  private recentFloorBytes = 0;
  private floorEdges: Map<string, Rect>;
  private sorted: readonly WorldProp[];
  private propIndex: WorldPropIndex;
  private pondBeds: readonly WorldProp[];
  private trees: readonly WorldProp[];
  private flamingo: WorldProp | undefined;
  private propsById = new Map<string, WorldProp>();
  /** Where an uncalled saucer visit stands this frame, or null. */
  private visit: number | null = null;
  /** Crowns currently thinned so that the person behind them stays in view. */
  private thinned = new Map<string, number>();
  private frameTime = 0;
  private frameStep = 0;
  private privateProps = new Set<string>();
  private homeSignature = '';
  private homeSkin: HomeSkin | null = null;
  private atmosphere: Atmosphere = NEUTRAL_ATMOSPHERE;
  private quality: Quality;
  private ratio = 1;
  private disposed = false;
  private lia: LiaAtlas | null = null;
  private folkView: FolkView;
  private nameplates = new Map<string, { label: string; width: number }>();
  drawCount = 0;
  reducedMotion = false;
  showRoute = true;
  private acting: WorldActingFrame = NEUTRAL_WORLD_ACTING;
  private actingDirty = false;
  setActing(frame: WorldActingFrame): void {
    if (this.disposed) return;
    this.acting = frame;
    this.actingDirty = true;
  }
  private signals = new Map<string, PrivateSignalPresentation>();
  setPrivateSignals(signals: readonly PrivateSignalPresentation[]): void {
    if (this.disposed) return;
    this.signals = new Map(signals.slice(0, 32).map(signal => [signal.propId, signal]));
  }
  constructor(
    private canvas: HTMLCanvasElement,
    private world: WorldDefinition,
    quality: Quality,
    private labels: WorldLabels,
    private speech?: WorldSpeech,
    private purpose: 'interactive' | 'photo' = 'interactive',
    decor: readonly PhotoDecor[] = []
  ) {
    const ctx = canvas.getContext('2d', { alpha: false });
    if (!ctx) throw new Error('Canvas unavailable');
    this.ctx = ctx;
    this.actorLayer = document.createElement('canvas');
    this.actorLayer.width = 320;
    this.actorLayer.height = 320;
    const actorContext = this.actorLayer.getContext('2d');
    if (!actorContext) throw new Error('Canvas unavailable');
    this.actorContext = actorContext;
    this.quality = quality;
    this.cosmetics = new CosmeticScene(world, decor);
    this.sorted = sortProps(world.props);
    this.propIndex = new WorldPropIndex(this.sorted);
    this.floorEdges = floorEdgeBounds(world);
    this.pondBeds = world.props.filter(prop => prop.kind === 'pond');
    this.trees = world.props.filter(prop => prop.kind === 'tree');
    this.flamingo = world.props.find(prop => prop.kind === 'flamingo');
    this.propsById = new Map(this.sorted.map(prop => [prop.id, prop]));
    // A photograph is a still: it has no blink to be caught in.
    this.lia = new LiaAtlas({ alive: purpose === 'interactive' });
    this.folkView = new FolkView(world);
  }
  resize(width: number, height: number): void {
    // A photo is exactly the requested pixels, whatever the screen density.
    this.ratio =
      this.purpose === 'photo' ? 1 : Math.min(window.devicePixelRatio || 1, RATIO[this.quality]);
    this.canvas.width = Math.max(1, Math.round(width * this.ratio));
    this.canvas.height = Math.max(1, Math.round(height * this.ratio));
  }
  setQuality(quality: Quality): void {
    if (this.disposed || quality === this.quality) return;
    const densityChanged = usesDenseTextures(quality) !== usesDenseTextures(this.quality);
    this.quality = quality;
    if (!densityChanged) return;
    this.releaseSprites();
    this.reactiveSprites.clear();
    this.propLayouts.clear();
  }
  setHome(skin: HomeSkin | null): void {
    const signature = skin?.palette ?? '';
    if (this.disposed || signature === this.homeSignature) return;
    this.homeSignature = signature;
    this.homeSkin = skin ? { palette: skin.palette } : null;
    this.propKeys = new WeakMap();
    this.reactiveSprites.clear();
    this.releaseSprites(key => key.startsWith('private:') || key.includes(':private:'));
    this.propLayouts.invalidate(prop => this.privateProps.has(prop.id));
    const props = skinHomeProps(this.world, skin);
    this.privateProps = new Set(
      props.filter((prop, index) => prop !== this.world.props[index]).map(prop => prop.id)
    );
    this.sorted = sortProps(props);
    this.propsById = new Map(this.sorted.map(prop => [prop.id, prop]));
    this.propIndex.clear();
    this.propIndex = new WorldPropIndex(this.sorted);
  }
  photoScene(sim: Simulation, camera: Camera) {
    return this.disposed
      ? null
      : projectPhotoScene({
          player: sim.player,
          bip: sim.bip,
          camera,
          time: sim.time,
          season: this.season,
          atmosphere: this.atmosphere,
          home: this.homeSkin,
          decor: this.cosmetics.photoDecor(),
        });
  }
  preparePhoto(signal: AbortSignal): Promise<void> {
    return preparePhotoAsset(this.lia?.prepareImage(), signal);
  }
  setAtmosphere(value: Atmosphere): void {
    if (this.disposed) return;
    if (bakedLight(value.phase) !== bakedLight(this.atmosphere.phase))
      this.releaseSprites((_key, entry) => entry.lighting === 'ambient');
    this.atmosphere = value;
  }
  private propKey(prop: WorldProp, mask = false): string {
    let keys = this.propKeys.get(prop);
    if (!keys) this.propKeys.set(prop, (keys = []));
    const slot = mask ? 1 : 0;
    return (keys[slot] ??= this.composePropKey(prop, mask));
  }
  private composePropKey(prop: WorldProp, mask: boolean): string {
    const texture = propTextureKey(prop, this.privateProps.has(prop.id), mask);
    const base = venueOfProp(prop) ? texture + SIGNED : texture;
    return SEASONAL_KINDS.has(prop.kind) ? 'season:' + this.propSeason(prop) + ':' + base : base;
  }
  /**
   * The quarter as it speaks its language now: each venue's sign, painted again when it changes
   * (only the venues' sprites go), and the names its people show.
   */
  setQuarter(
    signs: WorldLabels['signs'],
    people: Readonly<Partial<Record<FolkId, FolkWords>>>
  ): void {
    if (this.disposed) return;
    this.folkView.setPeople(people);
    if (sameSigns(this.labels.signs, signs)) return;
    this.labels = { ...this.labels, signs };
    this.propKeys = new WeakMap();
    this.reactiveSprites.clear();
    this.releaseSprites(key => key.includes(SIGNED));
    this.propLayouts.invalidate(prop => venueOfProp(prop) !== null);
  }
  private propSeason(prop: WorldProp): Season {
    const foliage = prop.kind === 'plant' || prop.kind === 'planter';
    return foliage &&
      isSheltered(this.world, { x: prop.x + prop.width / 2, y: prop.y + prop.depth / 2 })
      ? 'neutral'
      : this.season;
  }
  private propLabel(prop: WorldProp): string | undefined {
    if (prop.kind === 'languageSign') return this.labels.quarter;
    if (prop.kind === 'theatreSign') return this.labels.theatre;
    const venue = venueOfProp(prop);
    return venue ? this.labels.signs?.[venue] : undefined;
  }
  private propSprite(prop: WorldProp, mask = false, strength = 0): Sprite {
    const reaction = this.cosmetics.reaction(prop.id, this.reducedMotion);
    const presentation = this.cosmetics.presentation(prop.id, this.reducedMotion);
    const decor =
      prop.kind === 'weightbench' && presentation.press !== undefined ? LIFTING : presentation;
    const key = this.propSpriteKey(prop, mask, strength, decor);
    const paint = (mode: 'trimmed' | 'raw') => {
      const ratio = bakeRatio(prop, this.quality);
      const season = this.propSeason(prop);
      const label = this.propLabel(prop);
      const sprite = shadeSprite(
        paintProp(prop, ratio, !mask, season, reaction, decor, label),
        strength,
        this.atmosphere.phase
      );
      if (mode === 'raw') return sprite;
      // Roaming poses are transient copies, which cannot reuse a per-object layout.
      if (mask || this.purpose === 'photo' || this.propsById.get(prop.id) !== prop)
        return trimSprite(sprite);
      return this.propLayouts.trim(
        prop,
        { ratio, season, label },
        sprite,
        strength ? 'tinted' : 'daylight'
      );
    };
    // What is kept for the visit holds what it paints and no more; the frames of a
    // reaction pass through, bounded by their own cache.
    return reaction || Object.keys(decor).length
      ? this.reactiveSprites.get(key + ':reaction:' + reaction, () => paint('raw'))
      : this.asset(key, mask ? 'independent' : 'ambient', () => paint('trimmed'));
  }

  private propSpriteKey(
    prop: WorldProp,
    mask: boolean,
    strength: number,
    decor: DecorPresentation
  ): string {
    return (
      this.propKey(prop, mask) +
      (strength ? ':night:' + this.atmosphere.phase + ':' + strength : '') +
      ':' +
      (decor === NO_DECOR ? NO_DECOR_SIGNATURE : decorSignature(decor))
    );
  }
  /** How dark a prop is drawn now: the night's strength, unless it stands under a roof. */
  private propStrength(prop: WorldProp): number {
    return ambientStrength(
      this.atmosphere.phase,
      isSheltered(this.world, { x: prop.x + prop.width / 2, y: prop.y + prop.depth / 2 })
    );
  }
  /**
   * Whether a prop's art, as it is drawn this frame, paints anything inside a rectangle of the
   * scene: what paints nothing where an actor is drawn hides nothing of it, and bakes no mask
   * for it. Art drawn its own way (a tree, the cat, the boat), moving, reacting or not yet kept
   * counts as reaching.
   */
  private reaches(prop: WorldProp, rect: Rect, time: number): boolean {
    if (prop.kind === 'tree' || prop.kind === 'cat' || prop.kind === 'rowboat') return true;
    if (this.moved(prop, time)) return true;
    const kept = this.sprites.get(
      this.propSpriteKey(prop, false, this.propStrength(prop), NO_DECOR)
    )?.sprite;
    return !kept || paintsInside(kept, project(prop), rect);
  }

  /** The mask of what of a seat's prop stands before its sitter; null for a prop with none. */
  private seatFront(prop: WorldProp): Sprite | null {
    if (!hasSeatFront(prop)) return null;
    return this.asset('seat-front:' + this.propKey(prop, true), 'independent', () =>
      trimSprite(paintSeatFront(prop, bakeRatio(prop, this.quality)))
    );
  }
  private releaseSprites(matches?: (key: string, entry: StaticSprite) => boolean): void {
    for (const [key, entry] of this.sprites) {
      if (matches && !matches(key, entry)) continue;
      freeSprite(entry.sprite);
      this.sprites.delete(key);
    }
  }
  private asset(key: string, lighting: SpriteLighting, factory: () => Sprite): Sprite {
    const kept = this.sprites.get(key);
    if (kept) return kept.sprite;
    const sprite = factory();
    this.sprites.set(key, { sprite, lighting });
    return sprite;
  }
  private draw(sprite: Sprite, x: number, y: number, context = this.ctx): void {
    context.drawImage(
      sprite.canvas,
      x - sprite.anchorX,
      y - sprite.anchorY,
      sprite.width,
      sprite.height
    );
    this.drawCount++;
  }
  private floorKind(x: number, y: number): Ground {
    const kind = groundAt(this.world, x, y);
    if (kind !== 'water') return kind;
    // Authored ponds own their curved water surface. Keep the physical water
    // cells for collision, but never bake rectangular blue edges underneath.
    return this.pondBeds.some(
      pond => x >= pond.x && x < pond.x + pond.width && y >= pond.y && y < pond.y + pond.depth
    )
      ? 'grass'
      : kind;
  }
  private floorTile(kind: Ground, variant: number): Sprite {
    const key = kind + variant;
    let tile = this.floorTiles.get(key);
    if (!tile) {
      tile = paintFloor(kind, variant);
      this.floorTiles.set(key, tile);
    }
    return tile;
  }
  private chunk(cx: number, cy: number): Chunk {
    const key = cx + ':' + cy;
    const cached = this.chunks.get(key);
    if (cached) {
      return cached;
    }
    const canvas = document.createElement('canvas');
    canvas.width = CHUNK * 64 + 4;
    canvas.height = CHUNK * 32 + 4;
    const ctx = canvas.getContext('2d');
    if (!ctx) throw new Error('Canvas unavailable');
    const anchorX = CHUNK * 32 + 2,
      anchorY = 2;
    for (let y = 0; y < CHUNK && cy + y < this.world.height; y++)
      for (let x = 0; x < CHUNK && cx + x < this.world.width; x++) {
        const kind = this.floorKind(cx + x, cy + y);
        const tile = this.floorTile(kind, floorVariant(kind, cx + x, cy + y));
        const p = project({ x, y }),
          edge = this.floorEdges.get(cx + x + ':' + (cy + y));
        const grass = edge
          ? this.floorTile('grass', floorVariant('grass', cx + x, cy + y))
          : undefined;
        paintFloorCell(ctx, tile, { x: p.x + anchorX, y: p.y + anchorY }, edge, grass);
        if (kind === 'grass' && !edge)
          paintLawnCell(ctx, cx + x, cy + y, { x: p.x + anchorX, y: p.y + anchorY });
        if (kind === 'path')
          paintPathVerge(ctx, this.world, cx + x, cy + y, { x: p.x + anchorX, y: p.y + anchorY });
      }
    const result = {
      x: cx,
      y: cy,
      sprite: { canvas, anchorX, anchorY, width: canvas.width, height: canvas.height },
    };
    this.chunks.set(key, result);
    return result;
  }
  private visible(x: number, y: number, width: number, height: number, camera: Camera): boolean {
    const halfW = camera.width / (2 * camera.zoom),
      halfH = camera.height / (2 * camera.zoom);
    return (
      x + width > camera.center.x - halfW &&
      x - width < camera.center.x + halfW &&
      y + 40 > camera.center.y - halfH &&
      y - height < camera.center.y + halfH
    );
  }
  private retainFloorChunks(camera: Camera): void {
    for (const [key, chunk] of this.chunks) {
      if (this.floorVisible(chunk.x, chunk.y, camera)) continue;
      this.chunks.delete(key);
      this.recentFloor.set(key, chunk);
      this.recentFloorBytes += spriteBytes(chunk.sprite);
    }
    for (const [key, chunk] of this.recentFloor) {
      if (!this.floorVisible(chunk.x, chunk.y, camera)) continue;
      this.recentFloor.delete(key);
      this.recentFloorBytes -= spriteBytes(chunk.sprite);
      this.chunks.set(key, chunk);
    }
    // Returning chunks have already rejoined the visible set. Evict only older, offscreen work.
    for (const [key, chunk] of this.recentFloor) {
      if (this.recentFloorBytes <= FLOOR_RESERVE_BYTES) break;
      this.recentFloor.delete(key);
      this.recentFloorBytes -= spriteBytes(chunk.sprite);
      freeSprite(chunk.sprite);
    }
  }
  private floors(camera: Camera): void {
    this.retainFloorChunks(camera);
    for (let y = 0; y < this.world.height; y += CHUNK)
      for (let x = 0; x < this.world.width; x += CHUNK) {
        if (!this.floorVisible(x, y, camera)) continue;
        const p = project({ x, y });
        const chunk = this.chunk(x, y);
        this.draw(chunk.sprite, p.x, p.y);
      }
  }
  private floorVisible(x: number, y: number, camera: Camera): boolean {
    const p = project({ x, y });
    return this.visible(p.x, p.y + CHUNK * 32, CHUNK * 32 + 2, CHUNK * 32 + 4, camera);
  }
  private prop(prop: WorldProp, camera: Camera, time: number): void {
    const p = project(prop);
    const projectedDepth = (prop.width + prop.depth) * 16;
    if (
      !this.visible(
        p.x,
        p.y + projectedDepth,
        (prop.width + prop.depth) * 32 + 20 + propSpread(prop),
        prop.height * 32 + projectedDepth + 50,
        camera
      )
    )
      return;
    const strength = this.propStrength(prop);
    if (prop.kind === 'cat' && prop.id === 'ambient-cat') this.cat(prop, strength);
    else if (prop.kind === 'tree') this.tree(prop, p, strength, time);
    else if (prop.kind === 'rowboat' && !this.reducedMotion) this.boat(prop, p, strength, time);
    else this.drawMoved(this.propSprite(prop, false, strength), p, prop, this.moved(prop, time));
    this.propLife(prop, time);
  }
  /** The wandering cat: one pose, or two blended while it changes from one to the next. */
  private cat(prop: WorldProp, strength: number): void {
    const layers = this.catLayers;
    if (layers.length === 1) {
      const position = project(layers[0].prop);
      this.draw(this.propSprite(layers[0].prop, false, strength), position.x, position.y);
      return;
    }
    if (!layers.length) return;
    this.catBlendPainter ??= new Painter(0.8, 0.8, 2.5, 2);
    paintCatMesh(this.catBlendPainter, layers, true);
    const sprite = this.catBlendPainter.sprite();
    if (strength) shadeSprite(sprite, strength, this.atmosphere.phase);
    const center = project({ x: prop.x + prop.width / 2, y: prop.y + prop.depth / 2 });
    this.draw(sprite, center.x, center.y);
  }
  /** The moored boat rocks about its own middle, harder when a fish has just jumped it. */
  private boat(prop: WorldProp, p: Point, strength: number, time: number): void {
    const rock = boatRock(time, prop.x);
    const jumped = this.cosmetics.frames.get(prop.id);
    const heave = jumped?.action === 'boat' ? boatHeave(jumped.phase) : 1;
    const middle = project({ x: prop.x + prop.width / 2, y: prop.y + prop.depth / 2 });
    const c = this.ctx;
    c.save();
    c.translate(middle.x, middle.y + rock.lift * Math.min(3, heave));
    c.rotate(rock.tilt * heave);
    c.translate(-middle.x, -middle.y);
    this.draw(this.propSprite(prop, false, strength), p.x, p.y);
    c.restore();
  }
  /** What lives on an object, over its sprite: its own small loops, a response, a signal. */
  private propLife(prop: WorldProp, time: number): void {
    if (prop.kind === 'crystal')
      paintCrystalAura(
        this.ctx,
        prop,
        this.asset('fx:crystal-aura', 'independent', crystalAura),
        time,
        this.reducedMotion
      );
    const reaction = this.stirring ? this.cosmetics.frames.get(prop.id) : undefined;
    paintObjectMotion(
      this.ctx,
      prop,
      time,
      this.reducedMotion,
      this.atmosphere,
      reaction,
      this.propSeason(prop),
      this.quality
    );
    if (reaction) {
      paintCosmeticResponse(this.ctx, reaction, this.reducedMotion);
      paintAntic(this.ctx, prop, reaction, { ...this.antics, season: this.propSeason(prop) });
    }
    const signal = this.signals.get(prop.id);
    if (signal) paintPrivateSignal(this.ctx, prop, signal);
  }
  /**
   * How a poked, brushed or carried-off object is moved this frame; null when it stands
   * as it was painted. The plastic flamingo also trembles on its wire leg in the breeze.
   */
  private moved(prop: WorldProp, time: number): Motion | null {
    if (this.reducedMotion) return null;
    if (prop.kind === 'flamingo') return this.flamingoMotion(prop, time);
    // On nearly every frame nothing answers and nothing bends: then no object is asked.
    if (!this.stirring) return null;
    return (
      reactionMotion(prop, this.cosmetics.frames.get(prop.id)) ??
      brushMotion(prop, this.cosmetics.brushed.get(prop.id))
    );
  }
  private flamingoMotion(prop: WorldProp, time: number): Motion {
    const frame = this.cosmetics.frames.get(prop.id);
    const taken = frame?.action === 'saucer' ? frame.phase : frame ? null : this.visit;
    if (taken !== null) return abductedMotion(taken);
    const spun = reactionMotion(prop, frame);
    if (spun) return spun;
    this.tremble.turn = windAt(prop.x, prop.y, time) * 0.05;
    return this.tremble;
  }
  /** Draw a baked sprite moved about its object's foot: the same picture, elsewhere for a moment. */
  private drawMoved(
    sprite: Sprite,
    at: Point,
    prop: WorldProp,
    motion: Motion | null,
    context = this.ctx
  ): void {
    if (!motion) {
      this.draw(sprite, at.x, at.y, context);
      return;
    }
    const foot = project({ x: prop.x + prop.width / 2, y: prop.y + prop.depth / 2 });
    context.save();
    context.translate(foot.x + motion.x, foot.y + motion.y);
    context.rotate(motion.turn);
    context.transform(1, 0, motion.lean, 1, 0, 0);
    context.scale(motion.sx, motion.sy);
    context.translate(-foot.x, -foot.y);
    this.draw(sprite, at.x, at.y, context);
    context.restore();
  }
  /** The plateau's two near faces, under the ground that overhangs them. */
  private plateau(camera: Camera): void {
    const night = nightStrength(this.atmosphere.phase);
    const tint = night ? [nightColour(night, this.atmosphere.phase)] : [];
    const key = night ? ':night:' + this.atmosphere.phase : '';
    paintPlateauSkirt(
      this.ctx,
      this.world,
      camera,
      this.asset('plateau:lit' + key, 'ambient', () => paintPlateauStrip(tint)),
      this.asset('plateau:shaded' + key, 'ambient', () =>
        paintPlateauStrip([PLATEAU_SHADE, ...tint])
      )
    );
    this.drawCount += 2;
  }
  /** Ground shade first: it lies under every object and under the night tint. */
  private treeShades(camera: Camera): void {
    const daylight = 1 - nightStrength(this.atmosphere.phase) * 1.25;
    if (daylight <= 0) return;
    const c = this.ctx;
    c.save();
    c.globalAlpha = daylight;
    for (const prop of this.trees) {
      const tree = treeStyleOf(prop),
        { wide } = treeStature(tree);
      const base = project({ x: prop.x + prop.width / 2, y: prop.y + prop.depth / 2 });
      if (!this.visible(base.x + wide, base.y, wide * 2.4, wide * 1.4, camera)) continue;
      const season = this.propSeason(prop);
      const bare = season === 'winter' ? 'bare' : 'leaf';
      const sprite = this.asset(
        `season:${season}:shade:${tree.species}:${tree.maturity}:${bare}`,
        'independent',
        () => trimSprite(paintTreeShade(tree, usesDenseTextures(this.quality) ? 1.5 : 1, season))
      );
      this.draw(sprite, base.x, base.y);
    }
    c.restore();
  }
  /** A rooted crown leans with the breeze and thins while it hides the person behind it. */
  private tree(prop: WorldProp, p: Point, strength: number, time: number): void {
    const c = this.ctx,
      tree = treeStyleOf(prop);
    const sprite = this.propSprite(prop, false, strength);
    const baseY = p.y + ((prop.width + prop.depth) / 2) * 16;
    const alpha = this.crownAlpha(prop, tree, { x: p.x, y: baseY });
    const shaken = this.stirring ? this.cosmetics.frames.get(prop.id) : undefined;
    const sway = this.reducedMotion
      ? 0
      : treeSway(tree.species, prop.x, prop.y, time) *
          (this.atmosphere.weather === 'rain' ? 1.6 : 1) +
        (shaken?.action === 'tree' ? treeShake(shaken.phase) : 0);
    if (!sway && alpha === 1) {
      this.draw(sprite, p.x, p.y);
      return;
    }
    c.save();
    c.globalAlpha = alpha;
    // Shear about the collar: the trunk's foot and its shade never slide.
    c.transform(1, 0, sway, 1, -sway * baseY, 0);
    this.draw(sprite, p.x, p.y);
    c.restore();
  }
  private crownAlpha(prop: WorldProp, tree: TreePresentation, base: Point): number {
    const actor = this.purpose === 'interactive' ? this.ownActor : null;
    const { wide, tall } = treeStature(tree);
    let hides = false;
    if (actor && actor.position.x < prop.x + prop.width && actor.position.y < prop.y + prop.depth) {
      const foot = project(actor.position);
      hides =
        Math.abs(foot.x - base.x) < wide + 12 &&
        foot.y - 34 < base.y - tall * 0.2 &&
        foot.y > base.y - tall - 10;
    }
    const current = this.thinned.get(prop.id) ?? 1;
    const target = hides ? 0.34 : 1;
    const next = this.reducedMotion
      ? target
      : current + (target - current) * Math.min(1, this.frameStep * 7);
    if (next > 0.995) this.thinned.delete(prop.id);
    else this.thinned.set(prop.id, next);
    return next > 0.995 ? 1 : next;
  }
  private actor(
    actor: Actor,
    bip: boolean,
    time: number,
    c: CanvasRenderingContext2D,
    alias?: string
  ): void {
    const p = project(actor.position);
    c.save();
    const lying = actor.pose?.kind === 'lie';
    // A sitter's shadow falls on the floor its seat stands on: the ground, or a raised stage.
    const contact = project(actor.position, lying ? actor.pose?.elevation : actor.pose?.floor);
    c.translate(contact.x, contact.y + (lying ? 0 : 3));
    c.fillStyle = lying ? 'rgba(24,47,44,.12)' : 'rgba(24,47,44,.24)';
    c.beginPath();
    if (lying) c.ellipse(0, 0, 30, 8, -Math.atan(0.5), 0, Math.PI * 2);
    else c.ellipse(0, 0, 17, 5.4, 0, 0, Math.PI * 2);
    c.fill();
    c.restore();
    this.paintCompanion(actor, c, true);
    this.actorBody(actor, bip, time, c, p, alias);
    this.paintCompanion(actor, c, false);
    if (bip && this.purpose === 'interactive')
      // The mark stays beside the head, wherever sitting or lying has put it.
      paintActingMark(
        c,
        { x: p.x, y: p.y - (liaHeadroom(actor.pose) - liaHeadroom(null)) },
        this.acting.state
      );
    const strength = ambientStrength(
      this.atmosphere.phase,
      isSheltered(this.world, actor.position)
    );
    if (strength) {
      c.save();
      c.globalCompositeOperation = 'source-atop';
      c.fillStyle = nightColour(strength, this.atmosphere.phase);
      c.fillRect(p.x - 80, p.y - 112, 160, 160);
      c.restore();
    }
    if (this.purpose === 'photo') return;
    if (isFolk(actor)) return this.folkLabel(actor, c, p);
    const plateBottom = this.actorLabel(actor, bip, c, p, alias);
    if (!bip)
      paintEmote(c, p, actor.emote, performance.now() / 1000, this.reducedMotion, plateBottom);
  }
  /** The dog walker's dog, on whichever side of her it stands: behind her first, else after. */
  private paintCompanion(actor: Actor, c: CanvasRenderingContext2D, behind: boolean): void {
    if (!isFolk(actor) || !actor.dog) return;
    const dog = actor.dog;
    if (dog.position.x + dog.position.y < actor.position.x + actor.position.y !== behind) return;
    paintDog(c, dog, leashHand(actor.position, actor.heading ?? 2), this.reducedMotion);
  }
  /**
   * Whether a character holds its umbrella up now: the quarter's people and LIA, out under the
   * rain. The person's own avatar and the visitors' never carry one.
   */
  private umbrella(actor: Actor, bip: boolean): boolean {
    return (bip || isFolk(actor)) && underRain(this.world, this.atmosphere.weather, actor);
  }
  /** A character of the quarter shows its name only near the person, once the quarter has words. */
  private folkLabel(folk: Folk, c: CanvasRenderingContext2D, p: Point): void {
    const name = this.folkView.label(folk, this.scene?.player.position ?? folk.position);
    if (name) this.actorLabel(folk, false, c, p, name, FOLK_PLATE);
  }
  /** Paints the name plate and returns its lower edge, which a gesture must never cover. */
  private actorLabel(
    actor: Actor,
    bip: boolean,
    c: CanvasRenderingContext2D,
    p: Point,
    alias?: string,
    colour = bip ? '#295953' : '#37434e'
  ): number {
    c.font = '600 12px system-ui, sans-serif';
    c.textAlign = 'center';
    c.textBaseline = 'middle';
    const full = alias ?? actor.label ?? (bip ? this.labels.bip : this.labels.player);
    let plate = this.nameplates.get(full);
    if (!plate) {
      const label = fitActorLabel(full, text => c.measureText(text).width, 116);
      plate = { label, width: c.measureText(label).width + 18 };
      if (this.nameplates.size >= 32) this.nameplates.clear();
      this.nameplates.set(full, plate);
    }
    const lying = actor.pose?.kind === 'lie';
    const umbrella = this.umbrella(actor, bip);
    const { label, width: w } = plate,
      y =
        p.y -
        (bip
          ? liaHeadroom(actor.pose) + 13 + (umbrella ? LIA_UMBRELLA_RISE : 0)
          : lying
            ? 104
            : plateOver(avatarLabelOffset(actor.appearance), umbrella));
    c.fillStyle = colour;
    c.beginPath();
    c.roundRect(p.x - w / 2, y - (lying ? 8 : 10), w, lying ? 16 : 21, 7);
    c.fill();
    c.fillStyle = '#fffdf5';
    c.fillText(label, p.x, y + 1);
    return y + (lying ? 8 : 11);
  }
  private actorBody(
    actor: Actor,
    bip: boolean,
    time: number,
    c: CanvasRenderingContext2D,
    p: Point,
    alias?: string
  ): void {
    if (isFolk(actor)) {
      this.draw(
        this.folkView.sprite(actor, this.reducedMotion, this.umbrella(actor, false)),
        p.x,
        p.y,
        c
      );
      return;
    }
    if (
      !(bip && this.lia?.draw(c, p, actor, time, this.reducedMotion, this.umbrella(actor, true)))
    ) {
      const phase = actor.walking && !this.reducedMotion ? Math.floor(actor.phase) % 8 : 0;
      const tone = publicTint(alias ?? actor.label ?? this.labels.player);
      const { heading, interaction } =
        actor === this.ownActor
          ? cosmeticActor(actor, this.cosmetics.frames, this.reducedMotion)
          : {
              heading: bip ? actor.facing : (actor.heading ?? actor.facing * 2),
              interaction: undefined,
            };
      const key =
        (bip ? 'bip' : 'person') +
        ':' +
        (actor.appearance ? appearanceSignature(actor.appearance) : 'legacy') +
        ':' +
        tone +
        ':' +
        heading +
        ':' +
        phase +
        ':' +
        (actor.pose ? actor.pose.kind + actor.pose.elevation : 'stand') +
        ':' +
        JSON.stringify(interaction);
      this.draw(
        this.actorSprites.get(key, () =>
          paintActor(
            bip,
            actor.facing,
            phase,
            1.5,
            tone,
            heading,
            actor.pose,
            actor.appearance,
            interaction
          )
        ),
        p.x,
        p.y,
        c
      );
    }
  }
  private actorImage(actor: Actor, bip: boolean, time: number, alias?: string): Rect {
    const p = project(actor.position);
    const area = { x: p.x - 80, y: p.y - 112, width: 160, height: 160 };
    const c = this.actorContext;
    c.setTransform(1, 0, 0, 1, 0, 0);
    c.globalCompositeOperation = 'source-over';
    c.clearRect(0, 0, 320, 320);
    c.setTransform(2, 0, 0, 2, -area.x * 2, -area.y * 2);
    this.actor(actor, bip, time, c, alias);
    this.heldBarbell(actor, c);
    // Erase only solid foreground artwork. Repainting whole props would double
    // blend their shadows and damage pixels outside the actor's silhouette.
    c.globalCompositeOperation = 'destination-out';
    // A character of the quarter is cut where its body and its dog are: a prop whose art only
    // reaches the edge of the layer bakes no mask for it.
    const cut = isFolk(actor) ? folkBody(actor, p) : area;
    for (const prop of actorOccluders(this.propIndex.query(cut), actor.position, cut)) {
      // A thinned crown is seen through: it no longer cuts the people behind it.
      if (this.thinned.has(prop.id)) continue;
      // The prop a person sits in never hides them, save what of it stands before them: the
      // chess table of the bandstand before its player's knees.
      if (prop.id === actor.pose?.prop) {
        const front = this.seatFront(prop);
        if (front) this.drawMoved(front, project(prop), prop, this.moved(prop, time), c);
        continue;
      }
      // What paints nothing where the actor is drawn hides nothing of it: no mask for it.
      if (!this.reaches(prop, cut, time)) continue;
      // What hides the actor is cut out where it is drawn, wherever a poke has moved it.
      this.drawMoved(this.propSprite(prop, true), project(prop), prop, this.moved(prop, time), c);
    }
    c.globalCompositeOperation = 'source-over';
    return area;
  }
  private heldBarbell(actor: Actor, c: CanvasRenderingContext2D): void {
    if (actor !== this.ownActor || !actor.pose) return;
    const frame = this.cosmetics.frames.get(actor.pose.prop);
    if (frame?.action !== 'workout') return;
    const prop = this.world.props.find(item => item.id === frame.id);
    if (!prop) return;
    const decor = this.cosmetics.presentation(prop.id, this.reducedMotion);
    const strength = ambientStrength(
      this.atmosphere.phase,
      isSheltered(this.world, actor.position)
    );
    // The bar is rigid and the projection linear: one sprite per bench and light,
    // moved along its lift, never one sprite per quantised press position.
    const sprite = this.asset(
      'held:' +
        this.propKey(prop) +
        (strength ? ':night:' + this.atmosphere.phase + ':' + strength : ''),
      'ambient',
      () =>
        shadeSprite(
          paintHeldBarbell(prop, bakeRatio(prop, this.quality)),
          strength,
          this.atmosphere.phase
        )
    );
    const at = project(prop);
    const lift = heldBarbellOffset(prop, decor);
    this.draw(sprite, at.x + lift.x, at.y + lift.y, c);
  }
  private compositeActor(
    actor: Actor,
    bip: boolean,
    time: number,
    camera: Camera,
    alias?: string
  ): void {
    const foot = project(actor.position);
    // Include the full 160px actor layer, nameplate and raised/lying poses.
    // Offscreen actors must not rasterize artwork or foreground masks.
    if (!this.visible(foot.x, foot.y + 8, 80, 120, camera)) return;
    const area = this.actorImage(actor, bip, time, alias);
    this.ctx.drawImage(this.actorLayer, area.x, area.y, area.width, area.height);
    this.drawCount++;
  }
  /** Read back a single pixel on a deliberate tap or the bounded hover tick, using the same occlusion as paint. */
  pick(point: Point, sim: Simulation): SceneTarget | 'self' | null {
    const pixel = project(point);
    const actor = this.pickActor(pixel, sim);
    if (actor) return actor;
    const life = this.cosmetics.pickLife(pixel);
    return life ? { kind: 'object', id: life } : this.pickProp(pixel);
  }
  private pickActor(pixel: Point, sim: Simulation): SceneTarget | 'self' | null {
    const actors = [
      { actor: sim.player, target: 'self' as const, bip: false, alias: undefined },
      { actor: sim.bip, target: { kind: 'lia' as const }, bip: true, alias: undefined },
      ...sim.visitors.map(actor => ({
        actor,
        target: { kind: 'peer' as const, id: actor.id },
        bip: false,
        alias: actor.label,
      })),
      // A keeper stands for its venue: a click on it opens its house.
      ...sim.folk.flatMap(actor => {
        const target = this.folkView.target(actor);
        return target ? [{ actor, target, bip: false, alias: undefined }] : [];
      }),
    ]
      .sort(
        (a, b) => a.actor.position.x + a.actor.position.y - b.actor.position.x - b.actor.position.y
      )
      .reverse();
    for (const item of actors) {
      const foot = project(item.actor.position);
      if (Math.abs(pixel.x - foot.x) >= 80 || pixel.y < foot.y - 112 || pixel.y >= foot.y + 48)
        continue;
      const area = this.actorImage(item.actor, item.bip, sim.time, item.alias);
      if (
        this.actorContext.getImageData(
          Math.floor((pixel.x - area.x) * 2),
          Math.floor((pixel.y - area.y) * 2),
          1,
          1
        ).data[3] > 32
      )
        return item.target;
    }
    return null;
  }
  private pickProp(pixel: Point): SceneTarget | null {
    // The index retains the complete scene order, including wall dependencies
    // outside this pixel's candidates. Insert the moving cat as render() does.
    const candidates = this.propIndex.query({ x: pixel.x, y: pixel.y, width: 1, height: 1 });
    for (const roamer of this.cosmetics.roaming) {
      const index = candidates.findIndex(
        prop =>
          roamer.x + roamer.y + roamer.width + roamer.depth <=
          prop.x + prop.y + prop.width + prop.depth
      );
      candidates.splice(index < 0 ? candidates.length : index, 0, roamer);
    }
    for (let index = candidates.length - 1; index >= 0; index--) {
      const prop = candidates[index];
      if (!hasPickSurface(prop) || !this.hitsProp(prop, pixel)) continue;
      // A crown hides what is behind it and answers nothing: the click is a place to go.
      if (prop.kind === 'tree' && !onTreeTrunk(prop, pixel)) return null;
      return { kind: 'object', id: prop.id };
    }
    return null;
  }
  private hitsProp(prop: WorldProp, pixel: Point): boolean {
    if (this.signals.has(prop.id) && hitsPrivateSignal(prop, pixel)) return true;
    if (prop.id === 'ambient-cat' && prop.kind === 'cat' && this.catLayers.length > 1) {
      this.catBlendPainter ??= new Painter(0.8, 0.8, 2.5, 2);
      paintCatMesh(this.catBlendPainter, this.catLayers, false);
      const sprite = this.catBlendPainter.sprite();
      const center = project({ x: prop.x + prop.width / 2, y: prop.y + prop.depth / 2 });
      const px = Math.floor(
        ((pixel.x - center.x + sprite.anchorX) * sprite.canvas.width) / sprite.width
      );
      const py = Math.floor(
        ((pixel.y - center.y + sprite.anchorY) * sprite.canvas.height) / sprite.height
      );
      if (px < 0 || py < 0 || px >= sprite.canvas.width || py >= sprite.canvas.height) return false;
      return (sprite.canvas.getContext('2d')?.getImageData(px, py, 1, 1).data[3] ?? 0) > 32;
    }

    return this.propMaskAlpha(prop, pixel) > 32;
  }
  private propMaskAlpha(prop: WorldProp, pixel: Point): number {
    const at = project(prop),
      frame = propFrame(prop);
    const x = pixel.x - at.x,
      y = pixel.y - at.y;
    if (
      x < -frame.anchorX ||
      x > frame.width - frame.anchorX ||
      y < -frame.anchorY ||
      y > frame.height - frame.anchorY
    )
      return 0;
    const sprite = this.propSprite(prop, true);
    const px = Math.floor(((x + sprite.anchorX) * sprite.canvas.width) / sprite.width);
    const py = Math.floor(((y + sprite.anchorY) * sprite.canvas.height) / sprite.height);
    if (px < 0 || py < 0 || px >= sprite.canvas.width || py >= sprite.canvas.height) return 0;
    return sprite.canvas.getContext('2d')?.getImageData(px, py, 1, 1).data[3] ?? 0;
  }
  /** What holds LIA in the scene: kept and filled in, never rebuilt on a frame. */
  private readonly presence: LiaPresence = { speaking: false, toward: null };
  private readonly towards: Point = { x: 0, y: 0 };
  /** One of LIA's own bubbles is being said: for about as long as it takes to say it. */
  private liaSpeaks(): boolean {
    if (this.purpose !== 'interactive' || !this.speech) return false;
    for (const line of this.speech.getSnapshot()) {
      if (line.speaker !== 'lia') continue;
      const said = performance.now() - line.created;
      return (
        said >= 0 &&
        said <
          Math.min(line.until - line.created, SPEAKING_MS[0] + line.text.length * SPEAKING_MS[1])
      );
    }
    return false;
  }
  /** What holds LIA in the scene: a bubble it is saying, and what its eyes are on. */
  private liaPresence(sim: Simulation): LiaPresence {
    const presence = this.presence;
    presence.speaking = this.liaSpeaks();
    const life = sim.life,
      lia = sim.bip.position,
      person = sim.player.position;
    const noticed = life.attention && sim.time < life.attention.until ? life.attention.at : null;
    const watched =
      noticed ?? (Math.hypot(person.x - lia.x, person.y - lia.y) < LIA_WATCHES ? person : null);
    if (!watched) {
      presence.toward = null;
      return presence;
    }
    // The projection of a difference: the two points need not be projected apart.
    const dx = watched.x - lia.x,
      dy = watched.y - lia.y;
    this.towards.x = (dx - dy) * 32;
    this.towards.y = (dx + dy) * 16;
    presence.toward = this.towards;
    return presence;
  }
  private syncActing(camera: Camera, sim: Simulation): void {
    if (!this.lia) return;
    const foot = project(sim.bip.position);
    this.lia.setVisible(this.visible(foot.x, foot.y + 8, 80, 120, camera));
    this.lia.attend(this.liaPresence(sim));
    if (!this.actingDirty) return;
    this.lia.setActing(this.acting);
    this.actingDirty = false;
  }
  /** What the frame needs before a pixel is painted: who is where, and what is answering. */
  private prepare(camera: Camera, sim: Simulation): number {
    this.ownActor = sim.player;
    this.scene = sim;
    this.cosmetics.sample(
      sim.time,
      this.atmosphere,
      this.quality,
      this.reducedMotion,
      performance.now(),
      camera,
      sim.player.position,
      this.walkers
    );
    const night = nightStrength(this.atmosphere.phase);
    const antics = this.antics;
    antics.time = sim.time;
    antics.season = this.season;
    antics.reduced = this.reducedMotion;
    antics.night = night;
    this.visit = this.saucerComes(night) ? saucerVisit(sim.time) : null;
    this.stirring = this.cosmetics.frames.size > 0 || this.cosmetics.brushed.size > 0;
    this.catLayers = this.cosmetics.cat
      ? catRenderLayers(this.cosmetics.cat, this.reducedMotion ? 0 : sim.time)
      : [];
    this.syncActing(camera, sim);
    return night;
  }
  /** Every object in depth order; what roams joins the authored order at its own depth. */
  private props(camera: Camera, time: number): void {
    for (const prop of this.sorted) if (prop.height < 0.1) this.prop(prop, camera, time);
    paintPondMotion(this.ctx, this.world, camera, time, this.quality, this.reducedMotion);
    const roaming = this.cosmetics.roaming;
    let next = 0;
    const depth = (prop: WorldProp) => prop.x + prop.y + prop.width + prop.depth;
    for (const prop of this.sorted) {
      if (prop.height < 0.1) continue;
      while (next < roaming.length && depth(roaming[next]) <= depth(prop))
        this.prop(roaming[next++], camera, time);
      this.prop(prop, camera, time);
    }
    while (next < roaming.length) this.prop(roaming[next++], camera, time);
  }
  render(camera: Camera, sim: Simulation, hovered: string | null = null): void {
    if (this.disposed) return;
    const night = this.prepare(camera, sim);
    const c = this.ctx;
    this.drawCount = 0;
    c.setTransform(this.ratio, 0, 0, this.ratio, 0, 0);
    c.fillStyle = '#131d30';
    c.fillRect(0, 0, camera.width, camera.height);
    paintStars(c, camera, this.atmosphere.phase, this.quality);
    paintShootingStar(c, camera, this.atmosphere.phase, sim.time, this.reducedMotion);
    const glow =
      nightStrength(this.atmosphere.phase) || this.cosmetics.hasLight()
        ? this.asset('ambient:lamp-glow', 'independent', paintLampGlow)
        : null;
    c.translate(camera.width / 2, camera.height / 2);
    c.scale(camera.zoom, camera.zoom);
    c.translate(-camera.center.x, -camera.center.y);
    this.plateau(camera);
    this.floors(camera);
    this.frameStep = Math.max(0, Math.min(0.1, sim.time - this.frameTime));
    this.frameTime = sim.time;
    this.treeShades(camera);
    c.save();
    c.setTransform(this.ratio, 0, 0, this.ratio, 0, 0);
    paintGroundShade(c, this.world, camera, this.atmosphere);
    paintGroundLights(c, this.world, camera, this.atmosphere, glow, this.cosmetics.light);
    c.restore();
    this.paintGroundMarkers(sim, hovered);
    if (this.cosmetics.frames.size)
      this.forResponses((prop, frame) => paintAnticGround(c, prop, frame, this.antics));
    const actors = [
      { value: sim.player, bip: false, alias: undefined },
      { value: sim.bip, bip: true, alias: undefined },
      ...sim.visitors.map(visitor => ({ value: visitor, bip: false, alias: visitor.label })),
      ...sim.folk.map(folk => ({ value: folk, bip: false, alias: undefined })),
    ].sort(
      (a, b) => a.value.position.x + a.value.position.y - (b.value.position.x + b.value.position.y)
    );
    this.props(camera, sim.time);
    paintAmbientLife(
      c,
      this.world,
      this.atmosphere,
      sim.time,
      this.quality,
      this.reducedMotion,
      this.cosmetics.life,
      this.cosmetics.frames
    );
    for (const item of actors)
      this.compositeActor(item.value, item.bip, sim.time, camera, item.alias);
    this.paintAir(sim.time, night);
    paintFireflies(
      c,
      this.world,
      camera,
      this.atmosphere,
      sim.time,
      this.quality,
      this.reducedMotion,
      this.season
    );
    c.setTransform(this.ratio, 0, 0, this.ratio, 0, 0);
    paintAtmosphere(
      c,
      this.world,
      camera,
      this.atmosphere,
      sim.time,
      this.quality,
      this.reducedMotion,
      glow,
      this.cosmetics.light
    );
    this.paintSpeech(camera, sim);
  }
  /** The scene being painted; what a frame needs of it is read, never copied. */
  private scene: Simulation | null = null;
  /** True while something answers a poke or bends: otherwise no object is even asked. */
  private stirring = false;
  /** One description of the frame for every response: filled in, never rebuilt. */
  private readonly antics: AnticScene = {
    time: 0,
    season: 'neutral',
    reduced: false,
    night: 0,
    quarry: frame => {
      const sim = this.scene;
      if (!sim) return frame.point;
      return frame.by === 'lia' ? sim.bip.position : sim.player.position;
    },
  };
  /** Where each actor on the move stands: asked four times a second, when the brush is due. */
  private readonly walkers = (): readonly Point[] => {
    const sim = this.scene;
    if (!sim) return [];
    return [sim.player, sim.bip, ...sim.visitors, ...sim.folk]
      .filter(actor => actor.walking)
      .map(actor => actor.position);
  };
  /** The plastic flamingo trembling on its wire leg: one motion, turned a little each frame. */
  private readonly tremble: Motion = { x: 0, y: 0, lean: 0, sx: 1, sy: 1, turn: 0 };
  /** Every response under way, with the object that gives it. */
  private forResponses(paint: (prop: WorldProp, frame: CosmeticFrame) => void): void {
    for (const frame of this.cosmetics.frames.values()) {
      const prop =
        this.propsById.get(frame.id) ?? this.cosmetics.roaming.find(item => item.id === frame.id);
      if (prop) paint(prop, frame);
    }
  }
  /** The saucer keeps to clear nights, and to a scene somebody is actually playing. */
  private saucerComes(night: number): boolean {
    const weather = this.atmosphere.weather;
    return (
      this.purpose === 'interactive' &&
      !this.reducedMotion &&
      night >= 0.5 &&
      weather !== 'rain' &&
      weather !== 'snow' &&
      weather !== 'fog'
    );
  }
  /** What flies over everybody: what a response sends up, and the sky's own visitors. */
  private paintAir(time: number, night: number): void {
    const c = this.ctx;
    if (this.cosmetics.frames.size)
      this.forResponses((prop, frame) => paintAnticAir(c, prop, frame, this.antics));
    if (this.purpose !== 'interactive' || this.reducedMotion) return;
    const flamingo = this.flamingo;
    const called = flamingo ? this.cosmetics.frames.get(flamingo.id) : undefined;
    const phase = called?.action === 'saucer' ? called.phase : called ? null : this.visit;
    if (flamingo && phase !== null) paintSaucer(c, flamingo, phase, time);
    const weather = this.atmosphere.weather;
    if (night < 0.25 && weather !== 'rain' && weather !== 'snow') paintPaperPlane(c, time);
  }
  private paintGroundMarkers(sim: Simulation, hovered: string | null): void {
    if (this.purpose === 'photo') return;
    const c = this.ctx;
    paintRoute(c, sim.player.position, sim.player.path, this.showRoute);
    const selected = hovered
      ? (this.propsById.get(hovered) ?? this.cosmetics.roaming.find(prop => prop.id === hovered))
      : null;
    if (selected) paintHoverFootprint(c, selected);
    const goal = sim.player.path.at(-1);
    if (goal && this.showRoute) {
      const p = project(goal);
      c.strokeStyle = '#f4ead0';
      c.lineWidth = 2;
      c.beginPath();
      c.ellipse(p.x, p.y, 13, 6, 0, 0, Math.PI * 2);
      c.stroke();
    }
  }
  private paintSpeech(camera: Camera, sim: Simulation): void {
    if (this.purpose === 'interactive' && this.speech)
      this.speechPainter.draw(this.ctx, camera, sim, this.speech.getSnapshot(), (actor, lia) =>
        this.umbrella(actor, lia)
      );
  }
  get textureBytes(): number {
    let result = this.actorLayer.width * this.actorLayer.height * 4;
    if (this.catBlendPainter)
      result += this.catBlendPainter.canvas.width * this.catBlendPainter.canvas.height * 4;
    for (const { sprite } of this.sprites.values()) result += spriteBytes(sprite);
    for (const sprite of this.floorTiles.values()) result += spriteBytes(sprite);
    for (const chunk of this.chunks.values()) result += spriteBytes(chunk.sprite);
    result += this.recentFloorBytes;
    result += this.actorSprites.bytes;
    result += this.folkView.bytes;
    result += this.reactiveSprites.bytes;
    result += this.lia?.textureBytes ?? 0;
    return result;
  }
  destroy(): void {
    if (this.disposed) return;
    this.disposed = true;
    if (this.catBlendPainter) {
      this.catBlendPainter.canvas.width = 0;
      this.catBlendPainter.canvas.height = 0;
      this.catBlendPainter = null;
    }
    this.catLayers = [];
    this.ownActor = null;
    this.lia?.destroy();
    this.lia = null;
    this.releaseSprites();
    this.propLayouts.clear();
    for (const sprite of this.floorTiles.values()) freeSprite(sprite);
    for (const chunk of this.chunks.values()) freeSprite(chunk.sprite);
    for (const chunk of this.recentFloor.values()) freeSprite(chunk.sprite);
    this.actorSprites.clear();
    this.folkView.clear();
    this.reactiveSprites.clear();
    this.cosmetics.clear();
    this.floorTiles.clear();
    this.chunks.clear();
    this.recentFloor.clear();
    this.recentFloorBytes = 0;
    this.floorEdges.clear();
    this.nameplates.clear();
    this.speechPainter.clear();
    this.privateProps.clear();
    this.signals.clear();
    this.thinned.clear();
    this.trees = [];
    this.flamingo = undefined;
    this.scene = null;
    this.propsById.clear();
    this.acting = NEUTRAL_WORLD_ACTING;
    this.homeSignature = '';
    this.sorted = [];
    this.propIndex.clear();
    this.actorLayer.width = 0;
    this.actorLayer.height = 0;
    this.canvas.width = 1;
    this.canvas.height = 1;
  }
}
