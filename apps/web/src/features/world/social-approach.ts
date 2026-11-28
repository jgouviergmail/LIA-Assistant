import type { SceneHost, SceneTarget } from './scene-interactions';
import { folkMeeting, type FolkId } from './quarter-folk';
/** Scene conversation intent. Proximity never grants access to private data. */
import { findRoute, type Navigation } from './navigation';
import type { Simulation } from './simulation';
import type { Point } from './types';
export type PersonTarget =
  | { kind: 'lia' }
  | { kind: 'peer'; id: string }
  /** A character of the language quarter: met beside it, presentation only. */
  | { kind: 'folk'; id: FolkId };
/** Someone the scene talks with rather than walks to: LIA, a visitor, a character of the quarter. */
export function isPersonTarget(target: SceneTarget): target is PersonTarget {
  return target.kind === 'lia' || target.kind === 'peer' || target.kind === 'folk';
}
export const SOCIAL_APPROACH_SECONDS = 30;
const distance = (a: Point, b: Point) => Math.hypot(a.x - b.x, a.y - b.y);
export function personPosition(sim: Simulation, target: PersonTarget): Point | null {
  if (target.kind === 'lia') return sim.bip.position;
  if (target.kind === 'folk') {
    const folk = sim.folk.find(person => person.id === target.id);
    return folk ? folkMeeting(folk) : null;
  }
  return sim.visitors.find(person => person.id === target.id)?.position ?? null;
}
export function conversationRoute(sim: Simulation, at: Point): Point[] {
  return shortConversationRoute(sim.navigation, sim.player.position, at, 2.5);
}
/** Bound conversational reach by a walkable route, never a line through a wall. */
export function shortConversationRoute(
  navigation: Navigation,
  from: Point,
  at: Point,
  maximum: number
): Point[] {
  if (distance(from, at) > maximum) return [];
  const route = findRoute(navigation, from, at, 64);
  let previous = from,
    length = 0;
  for (const next of route) {
    length += distance(previous, next);
    previous = next;
  }
  return length <= maximum ? route : [];
}
export class SocialApproach {
  private intent: { target: PersonTarget; expires: number; nextCheck: number } | null = null;
  constructor(
    private sim: Simulation,
    private host?: SceneHost
  ) {}
  cancel(): void {
    if (this.intent?.target.kind === 'lia') this.sim.bipInteractionHeld = false;
    this.intent = null;
  }
  start(target: PersonTarget): boolean {
    this.cancel();
    if (!this.host?.canOpen(target)) return false;
    const at = personPosition(this.sim, target);
    if (!at) return false;
    if (conversationRoute(this.sim, at).length) {
      this.sim.player.path = [];
      return this.host.open(target);
    }
    if (this.sim.player.pose || !this.approach(at)) return false;
    this.intent = {
      target,
      expires: this.sim.time + SOCIAL_APPROACH_SECONDS,
      nextCheck: this.sim.time + 0.5,
    };
    if (target.kind === 'lia') this.sim.bipInteractionHeld = true;
    return true;
  }
  update(): void {
    const intent = this.intent;
    if (!intent) return;
    const at = personPosition(this.sim, intent.target);
    if (!at || this.sim.time > intent.expires) {
      this.sim.player.path = [];
      this.cancel();
      return;
    }
    // A snapshot gap freezes the approach; authority back replans at once.
    if (this.host?.ready?.() === false) {
      this.sim.player.path = [];
      intent.nextCheck = this.sim.time;
      return;
    }
    if (!this.host?.canOpen(intent.target)) {
      this.sim.player.path = [];
      this.cancel();
      return;
    }
    if (conversationRoute(this.sim, at).length) {
      this.sim.player.path = [];
      if (this.host.open(intent.target)) this.cancel();
      return;
    }
    if (this.sim.time < intent.nextCheck) return;
    intent.nextCheck = this.sim.time + 0.5;
    if (!this.approach(at)) {
      this.sim.player.path = [];
      this.cancel();
    }
  }
  /**
   * Walk to a place beside the person from which a conversation can start: a spot a step away
   * across a corner two obstacles close (a tree and a scarecrow) is near, and no use.
   */
  private approach(at: Point): boolean {
    const goals = Array.from({ length: 8 }, (_, i) => ({
      x: at.x + Math.cos((i * Math.PI) / 4) * 1.4,
      y: at.y + Math.sin((i * Math.PI) / 4) * 1.4,
    }))
      .filter(goal => shortConversationRoute(this.sim.navigation, goal, at, 2.5).length > 0)
      .sort(
        (a, b) => distance(a, this.sim.player.position) - distance(b, this.sim.player.position)
      );
    for (const goal of goals) {
      const route = findRoute(this.sim.navigation, this.sim.player.position, goal);
      if (!route.length) continue;
      this.sim.player.path = route;
      return true;
    }
    return false;
  }
}
