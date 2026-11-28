/**
 * What the companion's visor shows. The face rig supplies the living part: how open the
 * eyes are, where they look, the mouth. The visor adds what a screen can do and a face
 * cannot: for a passing feeling its eyes turn into hearts, notes, spirals or chevrons.
 * Geometry only: no clock of its own, no image and no rig.
 */
import type { EyeExpression } from '@/components/eyes/expression-engine';
import type { ChannelValues } from '@/components/eyes/rig/channels';
import type { LiaFeeling } from '../lia-feelings';

type Glyph = 'arcs' | 'hearts' | 'spirals' | 'chevrons' | 'lines' | 'notes' | 'stars';
/** What a feeling asks of the face rig, and what it draws in place of the eyes. */
export const LIA_FACES: Record<LiaFeeling, { expression: EyeExpression; glyph: Glyph | null }> = {
  plain: { expression: 'neutral', glyph: null },
  glad: { expression: 'joy', glyph: 'arcs' },
  love: { expression: 'tender', glyph: 'hearts' },
  startled: { expression: 'surprise', glyph: null },
  dizzy: { expression: 'worried', glyph: 'spirals' },
  cross: { expression: 'anger', glyph: 'chevrons' },
  cheeky: { expression: 'wink', glyph: null },
  curious: { expression: 'question', glyph: null },
  dozing: { expression: 'bored', glyph: 'lines' },
  music: { expression: 'joy', glyph: 'notes' },
  wonder: { expression: 'excited', glyph: 'stars' },
};

/** The visor shuts, swaps what it shows and opens again in this long. */
export const VISOR_SWAP_SECONDS = 0.24;
/**
 * The feeling on show. A change is made behind a blink of the visor's own, so that
 * hearts never morph into chevrons: the eyes close on one and open on the other.
 */
export class LiaVisor {
  private shown: LiaFeeling = 'plain';
  private wanted: LiaFeeling = 'plain';
  private since = -Infinity;
  private until = Infinity;
  /** The feeling asked for; it lapses back to plain eyes after `seconds`. */
  cue(feeling: LiaFeeling, time: number, seconds = Infinity): void {
    this.until = feeling === 'plain' ? Infinity : time + seconds;
    if (feeling === this.wanted) return;
    this.wanted = feeling;
    this.since = time;
  }
  get feeling(): LiaFeeling {
    return this.wanted;
  }
  private readonly look: { feeling: LiaFeeling; shut: number } = { feeling: 'plain', shut: 0 };
  /**
   * What to paint at this instant: the feeling, and how shut the swap holds the eyes.
   * A live view, asked for on every frame: read it, never retain it.
   */
  at(time: number, still: boolean): Readonly<{ feeling: LiaFeeling; shut: number }> {
    if (time >= this.until) this.cue('plain', time);
    // A clock that went back (another scene) finishes the swap at once.
    const progress = still || time < this.since ? 1 : (time - this.since) / VISOR_SWAP_SECONDS;
    if (progress >= 0.5) this.shown = this.wanted;
    this.look.feeling = this.shown;
    this.look.shut = progress >= 1 ? 0 : Math.sin(Math.max(0, progress) * Math.PI);
    return this.look;
  }
}

/** The channels of the rig the visor reads. */
export type FaceValues = Pick<
  ChannelValues,
  'sxL' | 'sxR' | 'syL' | 'syR' | 'blinkL' | 'blinkR' | 'gazeX' | 'gazeY'
>;
export interface VisorLook {
  feeling: LiaFeeling;
  /** 0 to 1: how far the swap of feeling holds the eyes shut. */
  shut: number;
  /** 0 to 1: how far lying down closes plain eyes. */
  lying: number;
  time: number;
  /** Reduced motion: every glyph holds one frame. */
  still: boolean;
}

const LIGHT = '#b3f3fa';
/** Eye centres on the visor plane, in the cropped pixels of a front view. */
const EYES = [
  ['L', 48],
  ['R', 151],
] as const;
const EYE_Y = 36;
/** How far a full gaze carries the eyes across the visor. */
const GAZE_X = 14;
const GAZE_Y = 9;
const TAU = Math.PI * 2;

function heart(c: CanvasRenderingContext2D, beat: number): void {
  c.scale(1 + beat * 0.1, 1 + beat * 0.1);
  c.beginPath();
  c.moveTo(0, 21);
  c.bezierCurveTo(-34, -2, -17, -30, 0, -11);
  c.bezierCurveTo(17, -30, 34, -2, 0, 21);
  c.fill();
}
function spiral(c: CanvasRenderingContext2D, turn: number): void {
  c.rotate(turn);
  c.lineWidth = 7;
  c.beginPath();
  for (let step = 0; step <= 40; step++) {
    const angle = (step / 40) * TAU * 2.2,
      radius = 2 + (step / 40) * 20;
    c.lineTo(Math.cos(angle) * radius, Math.sin(angle) * radius);
  }
  c.stroke();
}
function note(c: CanvasRenderingContext2D, bob: number): void {
  c.translate(0, bob * 6);
  c.beginPath();
  c.ellipse(-5, 13, 12, 8.5, -0.35, 0, TAU);
  c.fill();
  c.lineWidth = 6;
  c.beginPath();
  c.moveTo(5, 12);
  c.lineTo(5, -20);
  c.quadraticCurveTo(14, -18, 19, -6);
  c.stroke();
}
function star(c: CanvasRenderingContext2D, twinkle: number): void {
  c.rotate(twinkle * 0.35);
  const reach = 23 + twinkle * 3;
  c.beginPath();
  for (let point = 0; point < 8; point++) {
    const angle = (point / 8) * TAU - Math.PI / 2,
      radius = point % 2 ? 7 : reach;
    c.lineTo(Math.cos(angle) * radius, Math.sin(angle) * radius);
  }
  c.closePath();
  c.fill();
}
/** One glyph about its own centre; `side` mirrors what has a left and a right. */
function glyph(c: CanvasRenderingContext2D, kind: Glyph, side: 1 | -1, look: VisorLook): void {
  const clock = look.still ? 0 : look.time;
  c.lineCap = 'round';
  c.lineJoin = 'round';
  if (kind === 'arcs') {
    c.lineWidth = 12;
    c.beginPath();
    c.moveTo(-18, 10);
    c.quadraticCurveTo(0, -26, 18, 10);
    c.stroke();
  } else if (kind === 'hearts') heart(c, look.still ? 0 : Math.max(0, Math.sin(clock * 6.5)));
  else if (kind === 'spirals') spiral(c, side * clock * 5.5);
  else if (kind === 'chevrons') {
    c.lineWidth = 11;
    c.beginPath();
    c.moveTo(-13 * side, -17);
    c.lineTo(13 * side, 0);
    c.lineTo(-13 * side, 17);
    c.stroke();
  } else if (kind === 'lines') {
    c.beginPath();
    c.roundRect(-20, -1, 40, 9, 4.5);
    c.fill();
  } else if (kind === 'notes') note(c, look.still ? 0 : Math.sin(clock * 7 + (side > 0 ? 0 : 2)));
  else star(c, look.still ? 0 : Math.sin(clock * 4 + side));
}
/** The small z of a doze, rising in the corner of the visor. */
function snore(c: CanvasRenderingContext2D, look: VisorLook): void {
  c.lineWidth = 4.5;
  c.lineCap = 'round';
  c.lineJoin = 'round';
  for (let index = 0; index < 2; index++) {
    const rise = look.still ? 0.4 + index * 0.4 : (((look.time * 0.45 + index * 0.5) % 1) + 1) % 1;
    const size = 6 + rise * 7;
    c.globalAlpha = Math.sin(rise * Math.PI);
    c.beginPath();
    c.moveTo(176 + rise * 16 - size, 12 - rise * 22 - size);
    c.lineTo(176 + rise * 16 + size, 12 - rise * 22 - size);
    c.lineTo(176 + rise * 16 - size, 12 - rise * 22 + size);
    c.lineTo(176 + rise * 16 + size, 12 - rise * 22 + size);
    c.stroke();
  }
  c.globalAlpha = 1;
}

/**
 * Paint the face on the visor plane of a front view (the caller has set that plane).
 * `mouth` is the rig's own contour, already built.
 */
export function paintVisor(
  c: CanvasRenderingContext2D,
  values: FaceValues,
  look: VisorLook,
  mouth: Path2D | null
): void {
  const kind = LIA_FACES[look.feeling].glyph;
  c.save();
  c.fillStyle = LIGHT;
  c.strokeStyle = LIGHT;
  const open = (1 - look.shut) * (kind ? 1 : 1 - 0.8 * look.lying);
  for (const [side, x] of EYES) {
    const squeeze = (1 - values[`blink${side}`]) * open;
    const cx = x + values.gazeX * GAZE_X,
      cy = EYE_Y + values.gazeY * GAZE_Y;
    if (!kind) {
      const width = 36 * values[`sx${side}`],
        height = Math.max(3, 46 * values[`sy${side}`] * squeeze);
      // A screen glows a little: one pale larger shape behind the eye. Never a shadow
      // blur, which costs a blur pass per shape on every frame.
      c.globalAlpha = 0.22;
      c.beginPath();
      c.roundRect(cx - width / 2 - 7, cy - height / 2 - 7, width + 14, height + 14, 18);
      c.fill();
      c.globalAlpha = 1;
      c.beginPath();
      c.roundRect(cx - width / 2, cy - height / 2, width, height, 12);
      c.fill();
      continue;
    }
    c.save();
    c.translate(cx, cy);
    c.scale(1, Math.max(0.08, squeeze));
    glyph(c, kind, side === 'L' ? 1 : -1, look);
    c.restore();
  }
  if (kind === 'lines') snore(c, look);
  c.translate(62, 76);
  c.scale(0.85, 0.6);
  if (mouth) c.fill(mouth);
  c.restore();
}
