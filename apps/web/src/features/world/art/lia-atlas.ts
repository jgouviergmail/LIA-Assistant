import { createEyeRig, type RigPose } from '@/components/eyes/rig/runtime';
import { mouthPath } from '@/components/eyes/rig/face-geometry';
import { blinkTapes } from '@/components/eyes/rig/gestures';
import { createLifeRandom } from '@/components/eyes/rig/life';
import type { Actor, Point } from '../types';
import type { LiaFeeling } from '../lia-feelings';
import {
  NEUTRAL_WORLD_ACTING,
  WORLD_ACTING_ACCENT_MS,
  type WorldActingFrame,
} from '../world-acting';
import { relative } from '@/components/eyes/rig/choreo';
import { LIA_FACES, LiaVisor, paintVisor, type VisorLook } from './lia-face';
import { LiaFaceLife, gazeToward } from './lia-face-life';
import { LIA_TALL as TALL, liaStance } from './lia-stance';
import {
  LIA_CUTOUTS,
  LIFT,
  cutPieces,
  freePieces,
  liaGait,
  piecesBytes,
  type Gait,
  type Limb,
  type Piece,
  type Pieces,
  type Rect,
} from './lia-cutout';

import { liaUmbrella, paintLiaCanopy, paintLiaShaft, type LiaUmbrella } from './umbrella';

import layout from '../../../../public/world/bip/v2/layout.json';

/** Authored poses, losslessly repacked; the native rig supplies eyes and mouth. */
export const LIA_FRAMES = layout.frames;
/** How LIA holds its umbrella in each view, worked out once. */
const UMBRELLAS: readonly LiaUmbrella[] = LIA_FRAMES.map((frame, view) =>
  liaUmbrella(view, frame.width)
);
/** The umbrella LIA holds up in a view, if it holds one: lying down it lets it go. */
function heldUmbrella(view: number, umbrella: boolean | undefined, shape: Shape) {
  return umbrella && shape.lying < 0.5 ? UMBRELLAS[view] : null;
}
/** The shape its stance asks of the body: where, how turned, how seated, how lying. */
function bodyShape(actor: Actor, stance: ReturnType<typeof liaStance>): Shape {
  return {
    x: stance.x,
    y: stance.y,
    turn: stance.turn,
    seated: actor.pose?.kind === 'sit' ? 1 : 0,
    lying: stance.lying ? 1 : 0,
  };
}

/** How the body is set down at an instant: where, how turned, how folded, how asleep. */
interface Shape {
  x: number;
  y: number;
  turn: number;
  seated: number;
  lying: number;
}
/** Sitting down, lying down and getting up take this long, with a small hop on the way. */
const SETTLE_SECONDS = 0.42;
const HOP = 7;
/** Beyond this many scene pixels the companion was moved, not seated: it is drawn where it is. */
const SETTLE_REACH = 96;
const ease = (p: number) => p * p * (3 - 2 * p);
const between = (from: number, to: number, p: number) => from + (to - from) * p;
function blend(from: Shape, to: Shape, p: number): Shape {
  return {
    x: between(from.x, to.x, p),
    y: between(from.y, to.y, p),
    turn: between(from.turn, to.turn, p),
    seated: between(from.seated, to.seated, p),
    lying: between(from.lying, to.lying, p),
  };
}

/** What holds the companion in the scene at this instant, as the presentation reads it. */
export interface LiaPresence {
  /** One of its own bubbles is being said. */
  speaking: boolean;
  /** Scene pixels from its head to what holds its eye; null when nothing does. */
  toward: Point | null;
}
export interface LiaAtlasOptions {
  /** A still picture has no life of its own: no blink, no wandering eye, no mimic. */
  alive?: boolean;
  /** Seeds that life; the same seed blinks and glances at the same instants. */
  seed?: number;
}
const PLAIN_EYES = Object.freeze({ feeling: 'plain' as LiaFeeling, shut: 0 });
/** A gaze no frame has asked for yet: the first one always reaches the rig. */
const NO_GAZE = 99;
/** A glance jumps; eyes that follow someone glide. */
const GLANCE = { frequency: 6.5, damping: 1 };
const FOLLOW = { frequency: 3.2, damping: 1 };

/** One image and the existing native rig, stepped by the world's clock. No timer. */
export class LiaAtlas {
  private image: HTMLImageElement | null;
  private ready = false;
  private disposed = false;
  private time = 0;
  private rig: ReturnType<typeof createEyeRig>;
  private alive: boolean;
  private life: LiaFaceLife;
  private visor = new LiaVisor();
  private shown: Readonly<{ feeling: LiaFeeling; shut: number }> = PLAIN_EYES;
  private still = false;
  private readonly look: VisorLook = {
    feeling: 'plain',
    shut: 0,
    lying: 0,
    time: 0,
    still: false,
  };
  private frame: WorldActingFrame = NEUTRAL_WORLD_ACTING;
  private presence: LiaPresence = { speaking: false, toward: null };
  private mouth = '';
  private mouthShape: Path2D | null = null;
  /** The acting frame's own pose, serialised when it arrives: never on a paint. */
  private frameKey = '';
  /** What the rig was last asked to hold: that pose, acted with this expression. */
  private posedFrame: string | null = null;
  private posedAs = '';
  private contextKey = '';
  /** The gaze last sent to the rig, in twentieths; `NO_GAZE` is straight ahead. */
  private gazeX = Number.NaN;
  private gazeY = Number.NaN;
  private eventKey: string | null = null;
  private visible = true;
  private hasBeat = false;
  /** The pieces of each view, cut on first use; null where the still must be drawn whole. */
  private pieces: (Pieces | null | undefined)[] = [];
  /** The pose being settled into: what it was eased from, since when, and what was last drawn. */
  private settling: { key: string; since: number; from: Shape; shown: Shape; at: Point } | null =
    null;

  setVisible(value: boolean): void {
    if (this.disposed || value === this.visible) return;
    this.visible = value;
    if (!value) this.cancelBeat();
  }
  private cancelBeat(): void {
    this.rig.settle();
    this.hasBeat = false;
  }

  setActing(frame: WorldActingFrame): void {
    if (this.disposed) return;
    this.frame = frame;
    this.frameKey = JSON.stringify(frame.pose);
    this.syncPose();
    const context = JSON.stringify(frame.context);
    if (context !== this.contextKey) {
      this.contextKey = context;
      this.rig.setContext(frame.context);
    }
    this.syncAccent(frame);
    if (!this.visible) this.cancelBeat();
  }
  /** What the scene knows of the companion's attention; read on the next paint. */
  attend(presence: LiaPresence): void {
    if (this.disposed) return;
    this.presence = presence;
  }
  /** Show a feeling on the visor for a while. Real work always shows instead. */
  feel(feeling: LiaFeeling, time: number, seconds: number): void {
    if (!this.disposed && this.alive) this.visor.cue(feeling, time, seconds);
  }
  /**
   * Real work, and what it expresses, always comes before the companion's own airs. Idle,
   * the frame still carries a face of its own (the mood, the hour): that is no work.
   */
  private get working(): boolean {
    return this.frame.state !== 'idle';
  }
  private syncPose(): void {
    const pose: RigPose = this.frame.pose;
    const feeling = this.visor.feeling;
    // With no passing feeling, the face it rests on is its mood's, as the frame says.
    const expression =
      this.working || (!this.presence.speaking && feeling === 'plain')
        ? pose.expression
        : this.presence.speaking
          ? 'speaking'
          : LIA_FACES[feeling].expression;
    // Asked on every paint: two comparisons, and nothing built, while nothing changed.
    if (this.frameKey === this.posedFrame && expression === this.posedAs) return;
    this.posedFrame = this.frameKey;
    this.posedAs = expression;
    this.rig.setPose(expression === pose.expression ? pose : { ...pose, expression });
  }
  /**
   * Where the eyes go: where real work sends them, else to what holds the companion's
   * eye in the scene, else wherever its own glances take them.
   */
  private syncGaze(view: number, wander: Point | null): void {
    const held = this.presence.toward ? gazeToward(view, this.presence.toward) : null;
    const gaze = this.frame.gaze ?? held ?? wander;
    // A twentieth of the way is finer than the visor can show: smaller moves are not sent.
    const x = gaze ? Math.round(gaze.x * 20) : NO_GAZE,
      y = gaze ? Math.round(gaze.y * 20) : NO_GAZE;
    if (x === this.gazeX && y === this.gazeY) return;
    this.gazeX = x;
    this.gazeY = y;
    if (this.frame.gaze || !gaze) this.rig.setGaze(gaze);
    else this.rig.setGaze(gaze, held ? FOLLOW : GLANCE);
  }
  private syncAccent(frame: WorldActingFrame): void {
    if (!frame.accentAlive && this.hasBeat) this.cancelBeat();
    if (!frame.eventKey || frame.eventKey === this.eventKey) return;
    this.eventKey = frame.eventKey;
    if (!this.visible || !frame.accentAlive) return;
    this.hasBeat = true;
    this.rig.play(
      relative(
        'bodyY',
        [
          [0, 0],
          [95, 0.018],
          [320, -0.07],
          [650, 0],
        ],
        WORLD_ACTING_ACCENT_MS,
        { frequency: 5.5, damping: 1 }
      )
    );
  }

  constructor(options: LiaAtlasOptions = {}) {
    this.alive = options.alive ?? true;
    const seed = options.seed ?? 0x11a;
    this.rig = createEyeRig({
      characterId: 'bip',
      allowSleep: false,
      // The face's own life: mimics of the mouth and, now and then, a whole small scene.
      lifeRandom: this.alive ? createLifeRandom(seed) : undefined,
    });
    this.life = new LiaFaceLife(createLifeRandom(seed ^ 0x9e3779b9));
    const image = new Image();
    this.image = image;
    image.onload = () => {
      this.ready =
        !this.disposed &&
        image.naturalWidth === layout.width &&
        image.naturalHeight === layout.height;
    };
    image.onerror = () => {
      this.ready = false;
    };
    image.src = layout.src;
  }

  get textureBytes(): number {
    if (!this.ready) return 0;
    return this.pieces.reduce(
      (sum, pieces) => sum + (pieces ? piecesBytes(pieces) : 0),
      layout.width * layout.height * 4
    );
  }

  /** Prepare this independent atlas for a still; do not step the rig. */
  async prepareImage(): Promise<void> {
    const image = this.image;
    if (this.ready || !image || this.disposed || typeof image.decode !== 'function') return;
    try {
      await image.decode();
    } catch {
      return;
    }
    this.ready =
      !this.disposed &&
      image === this.image &&
      image.naturalWidth === layout.width &&
      image.naturalHeight === layout.height;
  }

  /**
   * The body's present shape. A change of pose is eased from where the body was drawn,
   * with a small hop: LIA sits down, lies down and gets up, it is not swapped.
   */
  private shapeAt(
    at: Point,
    key: string,
    target: Shape,
    time: number,
    reduced: boolean
  ): Shape & { hop: number } {
    const last = this.settling;
    if (!last || reduced) {
      this.settling = { key, since: -Infinity, from: target, shown: target, at: { ...at } };
      return { ...target, hop: 0 };
    }
    if (key !== last.key) {
      const moved = { x: last.at.x - at.x, y: last.at.y - at.y };
      const near = Math.hypot(moved.x, moved.y) <= SETTLE_REACH;
      last.key = key;
      last.since = near ? time : -Infinity;
      last.from = near
        ? { ...last.shown, x: last.shown.x + moved.x, y: last.shown.y + moved.y }
        : target;
    }
    const elapsed = time - last.since;
    const p = elapsed >= 0 && elapsed < SETTLE_SECONDS ? elapsed / SETTLE_SECONDS : 1;
    last.shown = blend(last.from, target, ease(p));
    last.at = { ...at };
    return { ...last.shown, hop: Math.sin(p * Math.PI) * HOP };
  }
  private piecesOf(view: number, frame: Rect): Pieces | null {
    if (this.pieces[view] === undefined)
      this.pieces[view] = this.image ? cutPieces(this.image, frame, LIA_CUTOUTS[view]) : null;
    return this.pieces[view] ?? null;
  }
  private arm(c: CanvasRenderingContext2D, piece: Piece, limb: Limb, angle: number): void {
    const [x, y] = limb.pivot;
    c.save();
    c.translate(x, y);
    c.rotate(angle);
    c.translate(-x, -y);
    c.drawImage(piece.canvas, piece.x, piece.y);
    c.restore();
  }
  /**
   * A shadow under each sole. It stays on the floor when the foot lifts, and thins:
   * that is what plants a step, and what keeps a standing figure from floating.
   */
  private footShadows(c: CanvasRenderingContext2D, view: number, gait: Gait): void {
    LIA_CUTOUTS[view].legs.forEach((leg, index) => {
      const step = gait.legs[index];
      const off = Math.min(1, step.lift / LIFT);
      // Seated or lying, the feet are well off the floor: no shadow of theirs reaches it.
      if (!leg.sole || step.lift > LIFT * 1.5) return;
      c.fillStyle = `rgba(18, 38, 36, ${(0.3 * (1 - off * 0.55)).toFixed(3)})`;
      c.beginPath();
      c.ellipse(
        leg.sole[0] + step.x,
        leg.sole[1] + step.y + step.lift,
        46 - off * 10,
        15 - off * 4,
        0,
        0,
        Math.PI * 2
      );
      c.fill();
    });
  }
  /**
   * Paint one view in the pixels of its frame: legs, then the trunk with its arms and face; with
   * an umbrella, the near arm raised to it, its shaft behind the head and its canopy over it.
   */
  private paint(
    c: CanvasRenderingContext2D,
    view: number,
    frame: Rect,
    gait: Gait,
    lying: number,
    breath: number,
    umbrella: LiaUmbrella | null
  ): void {
    const image = this.image;
    if (!image) return;
    const pieces = this.piecesOf(view, frame);
    if (!pieces) {
      // No canvas to cut on: the still, whole.
      c.drawImage(
        image,
        frame.x,
        frame.y,
        frame.width,
        frame.height,
        0,
        0,
        frame.width,
        frame.height
      );
      if (view < 2) this.face(c, view, lying);
      return;
    }
    const cutout = LIA_CUTOUTS[view];
    this.footShadows(c, view, gait);
    pieces.legs.forEach((piece, index) => {
      const { x, y } = gait.legs[index];
      // The top of the leg, half-way out: it fills the hip when the foot steps from under the trunk.
      const hip = Math.max(
        0,
        Math.min(piece.canvas.height, cutout.legs[index].pivot[1] + 16 - piece.y)
      );
      if (hip)
        c.drawImage(
          piece.canvas,
          0,
          0,
          piece.canvas.width,
          hip,
          piece.x + x / 2,
          piece.y + y / 2,
          piece.canvas.width,
          hip
        );
      c.drawImage(piece.canvas, piece.x + x, piece.y + y);
    });
    const [cx, cy, , ry] = cutout.trunk;
    c.save();
    // The trunk leans and breathes about the hips, and rises on each step.
    c.translate(cx, cy + ry);
    c.rotate(gait.roll);
    c.scale(1, breath);
    c.translate(-cx, -(cy + ry) - gait.rise);
    this.arm(c, pieces.arms[0], cutout.arms[0], gait.arms[0]);
    if (umbrella) paintLiaShaft(c, umbrella);
    c.drawImage(pieces.body.canvas, 0, 0);
    if (view < 2) this.face(c, view, lying);
    this.arm(c, pieces.arms[1], cutout.arms[1], umbrella ? umbrella.angle : gait.arms[1]);
    if (umbrella) paintLiaCanopy(c, umbrella);
    c.restore();
  }

  /** Draws LIA at its foot point; `umbrella`, out in the rain, it holds its own up. */
  draw(
    c: CanvasRenderingContext2D,
    at: Point,
    actor: Actor,
    time: number,
    reduced: boolean,
    umbrella?: boolean
  ): boolean {
    if (!this.ready || !this.image || this.disposed) return false;
    const stance = liaStance(actor.pose, actor.facing);
    const view = LIA_FRAMES[stance.view] ? stance.view : 1;
    const frame = LIA_FRAMES[view];
    this.rig.setReducedMotion(reduced);
    this.enliven(view, time, reduced);
    this.rig.step(Math.max(0, Math.min(64, (time - this.time) * 1000)));
    this.time = time;
    const shape = this.shapeAt(at, actor.pose?.id ?? 'up', bodyShape(actor, stance), time, reduced);
    const gait = liaGait(view, {
      stride: actor.walking ? actor.phase : null,
      seated: shape.seated,
      lying: shape.lying,
      time,
      still: reduced,
    });
    c.save();
    // The rig's own lift and sway belong to a figure standing on its own, in motion.
    this.setDown(c, at, shape, frame, reduced || !!actor.pose);
    // Lying, the body only breathes.
    const breath = reduced ? 1 : 1 + Math.sin(time * 1.3) * 0.012 * shape.lying;
    this.paint(c, view, frame, gait, shape.lying, breath, heldUmbrella(view, umbrella, shape));
    c.restore();
    return true;
  }

  /**
   * Sets the body down where its shape puts it, scaled from the atlas to the scene: turned about
   * its middle to lie or sit where its furniture is, or, standing, swaying about its planted feet.
   */
  private setDown(
    c: CanvasRenderingContext2D,
    at: Point,
    shape: Shape & { hop: number },
    frame: Rect,
    still: boolean
  ): void {
    const values = this.rig.values();
    const scale = TALL / frame.height;
    c.translate(at.x + shape.x, at.y + shape.y - shape.hop + (still ? 0 : values.bodyY * 12));
    if (shape.turn) {
      c.translate(0, -TALL / 2);
      c.rotate(shape.turn);
      c.translate(0, TALL / 2);
    } else
      c.rotate(
        (Math.max(-2.2, Math.min(2.2, values.bodyRoll + values.tilt * 0.12)) * Math.PI) / 180
      );
    c.translate(-(frame.width * scale) / 2, -TALL);
    c.scale(scale, scale);
  }

  /**
   * The face's own small life, on the scene clock: a blink when one is due, the eyes on
   * what holds them, the visor's present feeling. Nothing here is a timer.
   */
  private enliven(view: number, time: number, reduced: boolean): void {
    this.still = reduced || !this.alive;
    const live = !this.still && this.visible;
    if (live && this.life.step(time)) this.rig.play(...blinkTapes());
    this.syncGaze(view, live ? this.life.gaze : null);
    const shown = this.visor.at(time, reduced);
    this.shown = this.working ? PLAIN_EYES : shown;
    // The feeling may just have lapsed, or a bubble opened: the rig follows.
    this.syncPose();
  }
  private face(c: CanvasRenderingContext2D, facing: number, lying = 0): void {
    const values = this.rig.values();
    c.save();
    // Match the actual visor planes of the two front views, in cropped atlas pixels.
    if (facing === 0) c.transform(1, -0.19, 0.04, 1, 91, 124);
    else c.transform(1, 0.19, -0.04, 1, 72, 83);
    const shape = mouthPath(values);
    if (shape !== this.mouth) {
      this.mouth = shape;
      this.mouthShape = new Path2D(shape);
    }
    // One look, filled in: the visor is painted on every frame and builds nothing to do it.
    const look = this.look;
    look.feeling = this.shown.feeling;
    look.shut = this.shown.shut;
    look.lying = lying;
    look.time = this.time;
    look.still = this.still;
    paintVisor(c, values, look, this.mouthShape);
    c.restore();
  }

  destroy(): void {
    if (this.disposed) return;
    this.disposed = true;
    this.ready = false;
    if (this.image) {
      this.image.onload = null;
      this.image.onerror = null;
      this.image.src = '';
      this.image = null;
    }
    for (const pieces of this.pieces) if (pieces) freePieces(pieces);
    this.pieces = [];
    this.mouthShape = null;
  }
}
