/**
 * The small life of the companion's eyes in the world: when it blinks, and where its
 * gaze wanders when nothing holds it. Seeded, and read on the scene clock: no timer, and
 * the same seed blinks at the same instants.
 */
import type { Point } from '../types';

/** Seconds between two blinks, shortest and longest. */
export const BLINK_GAP = [2.2, 6.2] as const;
/** One blink in this many is followed at once by a second. */
const DOUBLE_BLINK = 0.18;
const DOUBLE_BLINK_AFTER = 0.3;
/** Seconds between two wanders of the gaze, and how long one is held. */
const WANDER_GAP = [2.6, 6.5] as const;
const WANDER_HOLD = [0.5, 1.5] as const;
/** A clock that jumped this far (the companion was out of sight) restarts the schedule. */
const LOST = 1.5;

type Span = readonly [number, number];
const between = (random: () => number, [low, high]: Span) => low + random() * (high - low);

export class LiaFaceLife {
  private seen: number | null = null;
  private blinkAt = 0;
  private again = Infinity;
  private wanderAt = 0;
  private wander: { gaze: Point; until: number } | null = null;
  constructor(private random: () => number) {}

  private restart(time: number): void {
    this.blinkAt = time + between(this.random, [0.6, 2.4]);
    this.again = Infinity;
    this.wanderAt = time + between(this.random, [1.2, 3.2]);
    this.wander = null;
  }
  private blinks(time: number): boolean {
    if (time >= this.again) {
      this.again = Infinity;
      return true;
    }
    if (time < this.blinkAt) return false;
    this.blinkAt = time + between(this.random, BLINK_GAP);
    if (this.random() < DOUBLE_BLINK) this.again = time + DOUBLE_BLINK_AFTER;
    return true;
  }
  /** Mostly straight ahead, with a glance aside now and then. */
  private wanders(time: number): Point | null {
    if (this.wander && time < this.wander.until) return this.wander.gaze;
    this.wander = null;
    if (time < this.wanderAt) return null;
    // Sideways far more than up or down: a glance, not a roll of the eyes.
    const gaze = { x: (this.random() * 2 - 1) * 0.85, y: (this.random() * 2 - 1) * 0.3 };
    this.wander = { gaze, until: time + between(this.random, WANDER_HOLD) };
    this.wanderAt = this.wander.until + between(this.random, WANDER_GAP);
    return gaze;
  }
  /** Where the eyes rest when nothing holds them, as of the last step; null is straight ahead. */
  gaze: Point | null = null;
  /**
   * Advance to this instant. True on the frame a blink starts; `gaze` then says where
   * the eyes rest. Called on every frame the companion is painted: it allocates nothing
   * but the glance itself, a few times a minute.
   */
  step(time: number): boolean {
    const lost = this.seen === null || time < this.seen || time - this.seen > LOST;
    this.seen = time;
    if (lost) {
      this.restart(time);
      this.gaze = null;
      return false;
    }
    this.gaze = this.wanders(time);
    return this.blinks(time);
  }
}

/** The screen direction each front view of the companion faces, as a unit vector. */
const FORWARD: Record<number, Point> = {
  0: { x: 0.894, y: 0.447 },
  1: { x: -0.894, y: 0.447 },
};
/**
 * Turn « that way, in scene pixels » into a gaze of the face: straight ahead is the way
 * the view faces, and the eyes go as far aside as the thing is. Null in a back view.
 */
export function gazeToward(view: number, toward: Point): Point | null {
  const forward = FORWARD[view];
  const reach = Math.hypot(toward.x, toward.y);
  if (!forward || !Number.isFinite(reach)) return null;
  // What stands on the companion's own feet is looked at straight.
  if (reach < 6) return { x: 0, y: 0 };
  const clamp = (value: number) => Math.max(-1, Math.min(1, value));
  return {
    x: clamp((toward.x / reach - forward.x) * 0.95),
    y: clamp((toward.y / reach - forward.y) * 0.8),
  };
}
