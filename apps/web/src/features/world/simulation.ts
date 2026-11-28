import { MOVEMENT } from './movement';
import type { Actor, Point, Visitor, WorldDefinition, ZoneId } from './types';
import { facingFromMotion, headingFromMotion } from './art/actor-direction';
import {
  compileNavigation,
  findRoute,
  moveActor,
  nearbyWalkable,
  type Navigation,
} from './navigation';
import {
  createLiaLife,
  interruptLiaLife,
  stepLiaLife,
  type Ambience,
  type LiaLife,
} from './lia-life';
import { createFolk, stepFolk, type Folk, type FolkId } from './quarter-folk';
export interface Simulation {
  world: WorldDefinition;
  navigation: Navigation;
  player: Actor;
  visitors: Visitor[];
  bip: Actor;
  bipFollowing: boolean;
  /** An explicit approach holds only the local companion; peers remain authoritative. */
  bipInteractionHeld: boolean;
  noticeFollowing?: boolean;
  /** LIA's own day when nobody calls it; never shared, never authoritative. */
  life: LiaLife;
  /** The hour and the sky as the presentation knows them. */
  ambience?: Ambience;
  /** True while LIA really works for its person: it stops strolling. */
  bipBusy?: boolean;
  /** The people of the language quarter: presentation only, nobody else sees them. */
  folk: Folk[];
  /** Who of the quarter greeted the person on this step; the runtime shows it, then clears it. */
  folkGreeting: FolkId | null;
  /** When anybody of the quarter last greeted the person, in scene time. */
  folkGreetedAt: number;
  /** True while a private panel holds the scene: nobody of the quarter greets the person. */
  greetingsHeld?: boolean;
  /** How loud the street musician is heard where the person stands: 0 out of earshot. */
  audience: number;
  wait: number;
  time: number;
}
const SPEED = MOVEMENT.walk;
/** A called companion runs while more than this much of its way is left: its own day
 * takes it across the map, and nobody waits half a minute for a friend. */
const HURRY_TILES = 4;
const idle: Point = { x: 0, y: 0 };
function actor(position: Point): Actor {
  return { position: { ...position }, path: [], walking: false, phase: 0, facing: 0 };
}
export function createSimulation(world: WorldDefinition, seed = 1): Simulation {
  const navigation = compileNavigation(world);
  return {
    world,
    navigation,
    player: actor(world.spawn),
    visitors: [],
    bip: actor(world.bipSpawn),
    bipFollowing: false,
    bipInteractionHeld: false,
    life: createLiaLife(seed),
    folk: createFolk(world, navigation, seed),
    folkGreeting: null,
    folkGreetedAt: -Infinity,
    audience: 0,
    wait: 1.5,
    time: 0,
  };
}
export function directionFromScreen(direction: Point): Point {
  // Combined keys follow the projected floor axes, not a screen-space 45-degree ray.
  const vertical = direction.y * (direction.x === 0 ? 2 : 1);
  const p = { x: direction.x + vertical, y: vertical - direction.x };
  const n = Math.hypot(p.x, p.y);
  return n ? { x: p.x / n, y: p.y / n } : { ...idle };
}
function move(sim: Simulation, value: Actor, dt: number, input: Point, speed: number): void {
  if (value.pose) {
    value.walking = false;
    return;
  }
  const before = value.position;
  const n = Math.hypot(input.x, input.y);
  if (n) {
    value.path = [];
    value.position = moveActor(sim.navigation, before, {
      x: (input.x / n) * speed * dt,
      y: (input.y / n) * speed * dt,
    });
  } else followPath(value, speed * dt);
  const dx = value.position.x - before.x,
    dy = value.position.y - before.y;
  value.walking = Math.hypot(dx, dy) > 0.0001;
  if (value.walking) {
    value.heading = headingFromMotion({ x: dx, y: dy }, value.heading ?? value.facing * 2);
    value.facing = facingFromMotion({ x: dx, y: dy });
    value.phase += (Math.hypot(dx, dy) * 8) / 1.8;
  }
}
function followPath(value: Actor, distance: number): void {
  let remaining = distance;
  for (let limit = 0; limit < 8 && value.path.length && remaining > 0; limit++) {
    const target = value.path[0];
    const dx = target.x - value.position.x,
      dy = target.y - value.position.y;
    const length = Math.hypot(dx, dy);
    if (length <= remaining) {
      value.position = { ...target };
      value.path.shift();
      remaining -= length;
    } else {
      value.position = {
        x: value.position.x + (dx / length) * remaining,
        y: value.position.y + (dy / length) * remaining,
      };
      remaining = 0;
    }
  }
}
export function walkTo(sim: Simulation, destination: Point, running = false): boolean {
  const route = findRoute(sim.navigation, sim.player.position, destination);
  if (!route.length) return false;
  sim.player.path = route;
  sim.player.running = running;
  return true;
}
export function callBip(sim: Simulation): void {
  sim.bipFollowing = !sim.bipFollowing;
  sim.wait = 0;
  sim.bip.path = [];
}
function followPlayer(sim: Simulation, dt: number): void {
  if (sim.bip.path.length) return;
  sim.wait -= dt;
  if (sim.wait > 0) return;
  sim.wait = 0.8;
  // A screen-side offset keeps both silhouettes and name tags readable in isometry.
  const near = { x: sim.player.position.x + 1.2, y: sim.player.position.y - 1.2 };
  const target = nearbyWalkable(sim.navigation, near);
  if (target) sim.bip.path = findRoute(sim.navigation, sim.bip.position, target);
}
export function stepSimulation(sim: Simulation, elapsed: number, input: Point): void {
  if (!Number.isFinite(elapsed) || elapsed <= 0 || !Number.isFinite(input.x + input.y)) return;
  const dt = Math.min(elapsed, 0.1);
  sim.time += dt;
  if (Math.hypot(input.x, input.y)) sim.player.running = false;
  move(sim, sim.player, dt, input, sim.player.running ? MOVEMENT.run : SPEED);
  if (!sim.player.path.length) sim.player.running = false;
  stepBip(sim, dt);
  stepFolk(sim, dt);
}
function stepBip(sim: Simulation, dt: number): void {
  if (sim.bipInteractionHeld) {
    interruptLiaLife(sim);
    sim.bip.walking = false;
    facePlayer(sim);
    return;
  }
  const following = sim.bipFollowing || sim.noticeFollowing === true;
  if (following) {
    interruptLiaLife(sim);
    followPlayer(sim, dt);
  } else stepLiaLife(sim);
  move(sim, sim.bip, dt, idle, bipSpeed(sim, following));
  if (following && !sim.bip.walking) facePlayer(sim);
}
/** On its own errands LIA strolls; called, it runs and slows down for the last steps. */
function bipSpeed(sim: Simulation, following: boolean): number {
  if (!following) return SPEED * 0.6;
  let from = sim.bip.position,
    left = 0;
  for (const point of sim.bip.path) {
    left += Math.hypot(point.x - from.x, point.y - from.y);
    from = point;
  }
  return left > HURRY_TILES ? MOVEMENT.run : SPEED * 0.85;
}
function facePlayer(sim: Simulation): void {
  const direction = {
    x: sim.player.position.x - sim.bip.position.x,
    y: sim.player.position.y - sim.bip.position.y,
  };
  sim.bip.facing = facingFromMotion(direction);
  sim.bip.heading = headingFromMotion(direction, sim.bip.heading ?? sim.bip.facing * 2);
}
export function currentZone(sim: Simulation): ZoneId {
  return zoneAt(sim.world, sim.player.position);
}
/** The named place a point stands in; outside every one of them, the open grounds. */
export function zoneAt(world: WorldDefinition, p: Point): ZoneId {
  return (
    world.zones.find(
      zone =>
        p.x >= zone.x && p.y >= zone.y && p.x < zone.x + zone.width && p.y < zone.y + zone.height
    )?.id ?? 'grounds'
  );
}
