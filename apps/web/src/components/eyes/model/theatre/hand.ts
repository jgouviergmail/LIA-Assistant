/**
 * What the person's hand does to the companion: stroked, it purrs; poked, it giggles, then has
 * enough, then sulks; picked up, it hangs by its top and swings; shaken, it is dizzy; put down,
 * it lands on its feet and says so.
 *
 * The page moves the companion under the pointer (`useFloatingDrag`): nothing here travels. The
 * hand is told where the pointer is, in the model's units, and answers with numbers.
 */
import type { EyeExpression } from '../../expression-engine';
import { seenSize } from '../framing';
import { between, mix, smooth, unit as share, within } from '../scene/curves';
import type { Actor } from './actor';
import { burst, dizzy, dust, hearts, ownly, type Put } from './effects';
import { eased, elastic } from './elastic';
import type { Aim } from './look';
import type { BodyNumber, Numbers } from './numbers';
import type { Legs } from './puppet';
import type { Place } from './scene';
import { carriedBy, type Vector } from './space';
import { onPicture } from './stage';

/** The pointer, where the viewer sees it: to the right of the companion, above its ground. */
export interface Pointer {
  readonly x: number;
  readonly high: number;
}
/** What happened, for whoever decides what comes next. */
export type Gesture = 'stroke' | 'poke' | 'enough' | 'sulk' | 'lift' | 'shake' | 'land' | 'greet';

export interface Hand {
  /** Over the companion's place, whether it touches it or not; `null` when it leaves. `when` is
   * the time of the event, in seconds: only what separates two of them counts. */
  hover(at: Pointer | null, when: number): void;
  press(at: Pointer): boolean;
  release(): void;
  /** The page has begun to move the companion, at this speed (units a second); then, no more. */
  carry(speed: Pointer): void;
  drop(): void;
  /** Whether a point is on the companion, wherever a scene has taken it. */
  touches(at: Pointer): boolean;
  step(dt: number): void;
  readonly numbers: Numbers;
  readonly aim: Aim;
  /** What its face wears because of the hand, `null` when the hand has nothing to say. */
  readonly face: EyeExpression | null;
  /** The height it is held by while it hangs, `null` when it stands. */
  readonly heldBy: number | null;
  /** Something of it still moves. */
  readonly busy: boolean;
  draw(put: Put): void;
}

const GRAVITY = 15;
/** How high it hangs under the hand, and how long a poke is remembered. */
const LIFTED = 0.42,
  MEMORY = 6;
/** How many pokes are fun, then one too many. */
const ENOUGH = 4;
/** How shaken it must be to see stars, and to be afraid before that. */
const DIZZY = 6,
  SCARED = 2.5;
/** A hand the page says nothing of for this long, in seconds, has stopped. */
const STILL_THERE = 0.12;

const NOTHING: Aim = { x: 0, y: 0, much: 0 };

/** How far two legs swing side by side, in degrees, before one foot meets the other. */
function dangleOf(legs: Legs | null): number {
  if (!legs) return 0;
  const tight = Math.min((legs.sole.half * 0.96) / legs.hip[0], 1);
  return Math.min((Math.acos(tight) * 180) / Math.PI, 38);
}

/** The body swings under the hand, the legs under the body: a weight hung by its top. */
function createSwing() {
  let angle = 0,
    speed = 0,
    was = 0;
  const legs = elastic(60, 4.2);
  const swing = (dt: number, held: boolean, push: number) => {
    const pull = held ? 30 : 70,
      drag = held ? 2.6 : 11;
    speed += (-pull * Math.sin(angle) - drag * speed + push * 0.42) * dt;
    angle = within(angle + speed * dt, 1.15);
  };
  return {
    /** `across` is how fast the hand goes. */
    step(dt: number, held: boolean, free: boolean, across: number) {
      const push = held && dt > 0 ? within((across - was) / dt, 260) : 0;
      was = across;
      if (free) for (let left = dt; left > 0; left -= STEP) swing(Math.min(left, STEP), held, push);
      else {
        angle *= Math.exp(-dt * 12);
        speed = 0;
      }
      legs.to(free ? speed * 0.1 + angle * 0.35 : 0, dt);
    },
    get angle() {
      return angle;
    },
    get speed() {
      return speed;
    },
    get legs() {
      return legs.value;
    },
  };
}
const STEP = 1 / 120;

export function createHand(actor: Actor, told: (what: Gesture) => void): Hand {
  const { anatomy } = actor;
  const { marks, half, neck } = anatomy;
  const dangling = dangleOf(anatomy.build.legs);
  const swing = createSwing();
  const lean = elastic(190, 8.5),
    squash = elastic(260, 13),
    jump = elastic(230, 12),
    fold = elastic(200, 10),
    open = elastic(95, 8);
  let pointer: Pointer | null = null,
    heardAt = -9,
    went = 0;
  let pressed = false,
    held = false,
    carried = 0,
    speed: Pointer = { x: 0, high: 0 };
  /** Above the ground while it hangs or falls, and how fast it falls. */
  let high = 0,
    falls = 0,
    falling = false;
  /** Its own time, and the last time the page said anything of the hand. */
  let clock = 0,
    heard = -9,
    stroke = 0,
    giggle = 0,
    annoyed = 0,
    crossEyed = 0,
    shaken = 0,
    stars = 0,
    landed = -9,
    landedHard = 0,
    greets = -9;
  let pokes: readonly number[] = [],
    poked: Place = [0, 1.3, 0.8],
    pokedAt = -9;
  let numbers: Numbers = {},
    aim: Aim = NOTHING,
    face: EyeExpression | null = null;

  const touches = ({ x, high: at }: Pointer) => {
    const on = (matrix: Actor['carriers']['head'], p: Vector, size: number) => {
      const where = carriedBy(matrix, p),
        near = seenSize(where[1]);
      const [across, high] = onPicture([where[0], where[2], -where[1]]);
      return Math.hypot(x - across, at - high) < size * near;
    };
    const face_ = neck ? marks.eyes : marks.top * 0.52;
    return (
      on(actor.carriers.head, [0, -0.2, face_], Math.max(half * 0.98, marks.top * 0.5)) ||
      on(actor.carriers.torso, [0, -0.2, anatomy.middle], 0.72)
    );
  };

  /** The same places on every body: its lid, its cheeks, its belly, its feet. */
  const react = (at: Pointer, force: number) => {
    const side = Math.sign(at.x) || 1,
      up = at.high / marks.top;
    if (up > 0.8) {
      // on the lid: it sinks, and squints at the finger
      squash.set(squash.value, -3.4 * force);
      crossEyed = 0.9;
    } else if (up > 0.39)
      lean.set(lean.value, -side * 150 * force * Math.min(Math.abs(at.x) / 0.5 + 0.35, 1));
    else if (up > 0.14) {
      // the belly: it folds
      fold.set(fold.value, 190 * force);
      squash.set(squash.value, -2.2 * force);
    } else jump.set(jump.value, 3.2 * force);
  };

  const poke = (at: Pointer) => {
    poked = [at.x, at.high, 0.85];
    pokedAt = clock;
    pokes = [...pokes.filter(when => clock - when < MEMORY), clock];
    if (pokes.length > ENOUGH) {
      pokes = [];
      giggle = annoyed = 0;
      told('sulk');
    } else if (pokes.length === ENOUGH) {
      annoyed = 1.3;
      giggle = 0;
      lean.set(lean.value, -(Math.sign(at.x) || 1) * 95);
      told('enough');
    } else {
      annoyed = 0;
      giggle = 0.95 + pokes.length * 0.2;
      react(at, 1 + Math.min(pokes.length, 5) * 0.16);
      told('poke');
    }
  };

  const land = (hit: number) => {
    high = falls = 0;
    falling = false;
    landed = clock;
    landedHard = share(hit / 8);
    squash.set(0, -3.2 - hit * 0.9);
    lean.set(0, within(-speed.x * 22, 110));
    stars = shaken > DIZZY ? 3.4 : 0;
    greets = stars > 0 || carried < 0.4 ? -9 : clock + 0.55;
    shaken = 0;
    told('land');
  };

  const fall = (dt: number) => {
    for (let left = dt; left > 0 && falling; left -= STEP) {
      const h = Math.min(left, STEP);
      falls -= GRAVITY * h;
      high += falls * h;
      if (high <= 0) land(-falls);
    }
  };

  const shake = (dt: number, across: number) => {
    const turnsBack = Math.sign(across) !== Math.sign(went) && Math.abs(across - went) > 1.6;
    const was = shaken;
    shaken = shaken * Math.exp(-dt * 0.55) + (turnsBack ? 1.35 : 0);
    if (was <= DIZZY && shaken > DIZZY) told('shake');
    went = across;
  };

  /** A slow hand on the head, for a moment. */
  const stroked = (dt: number) => {
    const { x, high: up } = speed,
      pace = Math.hypot(x, up);
    const strokes =
      pointer !== null &&
      !pressed &&
      !held &&
      clock - heard < STILL_THERE &&
      pace > 0.35 &&
      pace < 9 &&
      giggle <= 0 &&
      annoyed <= 0 &&
      pointer.high > marks.eyes * 0.72 &&
      touches(pointer);
    const was = stroke;
    stroke = share(stroke + (strokes ? dt * 0.75 : -dt * 0.55));
    if (was <= 0.35 && stroke > 0.35) told('stroke');
  };

  const fade = (dt: number) => {
    giggle = Math.max(giggle - dt, 0);
    annoyed = Math.max(annoyed - dt, 0);
    stars = Math.max(stars - dt, 0);
    crossEyed = Math.max(crossEyed - dt, 0);
    for (const one of [lean, squash, jump, fold]) one.to(0, dt);
  };

  /** How much each mood shows, from 0 to 1. */
  const moods = () => {
    const greeting =
      greets > 0
        ? smooth(between(clock, greets, greets + 0.16)) *
          (1 - smooth(between(clock, greets + 0.95, greets + 1.2)))
        : 0;
    return {
      laugh: smooth(giggle / 0.35),
      purr: smooth(between(stroke, 0.12, 0.6)),
      dazed: smooth(stars / 0.8),
      greeting,
      cross: annoyed > 0 ? 1 : 0,
    };
  };

  const tell = () => {
    const { laugh, purr, dazed, greeting, cross } = moods();
    const free = held || falling;
    const toPointer = (pointer?.x ?? 0) > 0 ? 1 : -1,
      giggles = Math.sin(clock * 34),
      reels = Math.sin(clock * 4.1);
    const happy = held && carried > 1.6 && shaken < SCARED ? 1 : 0;
    const raised = open.value * 62 + 18 * laugh + greeting * 78 * (1 + 0.1 * Math.sin(clock * 26));
    const bent = greeting * (neck ? (half > 1 ? 0 : 14) : 48);
    const dangles = within((swing.legs * 180) / Math.PI, dangling);
    const made: Partial<Record<BodyNumber, number>> = {
      y: high + Math.max(jump.value, 0) * 0.5 + greeting * 0.05,
      lean:
        (-swing.angle * 180) / Math.PI +
        lean.value +
        giggles * 3.2 * laugh +
        reels * 9 * dazed +
        toPointer * 3 * purr,
      sq:
        (1 + squash.value * 0.16 + (free ? within(falls * 0.012, 0.06) : 0) + greeting * 0.05) *
        (1 + Math.sin(clock * 100) * 0.006 * purr + giggles * 0.02 * laugh - 0.03 * purr),
      bow: fold.value * 0.5,
      tilt: toPointer * 10 * purr + Math.sin(clock * 4.1 - 0.7) * 9 * dazed,
      nod: -3 * purr + 5 * dazed + (free ? 4 : 0),
      glad: Math.max(purr, laugh, greeting, happy),
      curve: 0.7 * Math.max(purr, laugh, greeting) - 0.3 * dazed - 0.4 * cross,
      open: 0.6 * laugh * (0.5 + 0.5 * giggles),
      frown: 9 * cross,
      brows: 0.02 * laugh - 0.02 * cross,
      pupils: mix(1, 0.6, dazed),
      raiseL: raised,
      raiseR: raised,
      bendL: bent,
      bendR: bent,
    };
    if (free) {
      made.outL = -dangles;
      made.outR = dangles;
      made.pitchL = -22;
      made.pitchR = -15;
    }
    numbers = made;
    aim = aimOf(purr, dazed, free);
    face = faceOf(free, { laugh, purr, dazed, greeting });
  };

  const aimOf = (purr: number, dazed: number, free: boolean): Aim => {
    if (dazed > 0.02)
      return { x: Math.cos(clock * 7) * 0.75, y: Math.sin(clock * 7) * 0.75, much: dazed };
    if (crossEyed > 0 || clock - pokedAt < 0.5)
      return {
        x: within(poked[0], 1),
        y: within((marks.eyes - poked[1]) / 0.7, 1),
        much: 0.95,
      };
    if (free)
      return {
        x: within(speed.x * 0.12, 0.9),
        y: falling ? 0.9 : within(0.35 - speed.high * 0.08, 0.85),
        much: 0.9,
      };
    return purr > 0.02 ? { x: 0, y: 0, much: purr } : NOTHING;
  };

  const faceOf = (
    free: boolean,
    { laugh, purr, dazed, greeting }: Record<'laugh' | 'purr' | 'dazed' | 'greeting', number>
  ): EyeExpression | null => {
    if (falling) return 'surprise';
    if (free) {
      if (shaken > SCARED) return 'fear';
      return carried > 1.6 ? 'joy' : 'surprise';
    }
    if (dazed > 0.02) return 'worried';
    if (annoyed > 0) return 'anger';
    if (laugh > 0.02 || greeting > 0.02) return 'joy';
    return purr > 0.25 ? 'tender' : null;
  };

  return {
    hover(at, when) {
      const dt = when - heardAt;
      if (at && pointer && dt > 0 && dt < 0.2 && !held) {
        const pace = Math.max(dt, 0.004);
        speed = {
          x: mix(speed.x, (at.x - pointer.x) / pace, 0.4),
          high: mix(speed.high, (at.high - pointer.high) / pace, 0.4),
        };
      } else if (!held) speed = { x: 0, high: 0 };
      pointer = at;
      heardAt = when;
      heard = clock;
    },
    press(at) {
      pointer = at;
      pressed = touches(at);
      return pressed;
    },
    release() {
      const at = pointer;
      if (pressed && !held && at) poke(at);
      pressed = false;
    },
    carry(next) {
      if (!held) {
        held = true;
        carried = shaken = went = giggle = annoyed = stroke = 0;
        falls = 0;
        falling = false;
        told('lift');
      }
      speed = next;
      heard = clock;
    },
    drop() {
      pressed = false;
      if (!held) return;
      held = false;
      falling = true;
      falls = Math.min(Math.max(speed.high * 0.2, -3), 1.5);
    },
    touches,
    step(dt) {
      clock += dt;
      if (held) {
        carried += dt;
        high = eased(high, LIFTED, 14, dt);
        shake(dt, speed.x);
        // a hand that stops sends nothing more: the last speed it told fades
        if (clock - heard > STILL_THERE) speed = { x: 0, high: 0 };
      }
      if (falling) fall(dt);
      else if (!held) high = eased(high, 0, 18, dt);
      swing.step(dt, held, held || falling, speed.x);
      const spread = falling ? 1 : share(0.28 + Math.abs(swing.speed) * 0.08);
      open.to(held || falling ? spread : 0, dt);
      stroked(dt);
      fade(dt);
      tell();
    },
    get numbers() {
      return numbers;
    },
    get aim() {
      return aim;
    },
    get face() {
      return face;
    },
    get heldBy() {
      if (held) return marks.top - 0.15;
      return falling ? marks.top * 0.45 : null;
    },
    get busy() {
      const still = !held && !falling && stroke <= 0 && giggle <= 0 && annoyed <= 0 && stars <= 0;
      return (
        !still || clock - landed < 2.2 || clock - pokedAt < 1.4 || Math.abs(swing.angle) > 0.01
      );
    },
    draw(put: Put) {
      const own = ownly(put);
      dust(put, clock - landed, [0, 0, 0.1], 0.6 + landedHard * 0.7, 10);
      dizzy(put, clock, smooth(stars / 0.8), actor.carriers.head);
      hearts(put, clock, smooth(between(stroke, 0.55, 0.95)));
      if (pokes.length < ENOUGH && annoyed <= 0)
        burst(own, clock - pokedAt, [poked[0], poked[1], anatomy.front + 0.3], 0.42, 5);
      if (greets > 0) burst(put, clock - greets - 0.1, [-1.35, 1.3, 0.4], 0.7, 6);
    },
  };
}
