import { nightStrength } from './lighting';
import { paintPondLife } from './pond';
import { paintRoomMotion } from './room-motion';
import type { Atmosphere } from '../atmosphere';
import type { CosmeticFrame } from '../cosmetic-effects';
import { paintBilliardBall } from './reactive-decor';
import type { Season } from '../season';
import { paintGardenMotion, paintScreenMotion } from './garden-motion';
import {
  paintBees,
  paintDragonfly,
  paintFrog,
  paintMoths,
  paintPinwheel,
  paintPondFamily,
  paintSquirrel,
} from './garden-life';
import { treeStature, treeStyleOf } from '../tree-catalogue';
/** Tiny local decorative loops. No timers, network, user data or per-frame textures. */
import { project } from '../geometry';
import type { Quality, WorldProp } from '../types';
import { paintMole, paintRubberDuck, paintSnail, paintSock, paintTumbleweed } from './whimsy';
import { paintPiazzaWater, paintPigeons } from './language-quarter';

/** Authored hosts of a small life; the key names the creature, never a coordinate. */
export const LIFE_HOSTS = {
  frog: 'frog-lily',
  dragonflies: ['reeds-dragonfly-a', 'reeds-dragonfly-b'],
  squirrels: ['squirrel-grove', 'squirrel-oak'],
  mole: 'molehill-busy',
  snail: 'snail-post',
  laundry: 'garland-laundry',
} as const;

interface Host {
  c: CanvasRenderingContext2D;
  prop: WorldProp;
  /** The response this object is giving to a poke, if any. */
  reaction: CosmeticFrame | undefined;
  time: number;
  reduced: boolean;
  atmosphere: Atmosphere | undefined;
  season: Season;
  quality: Quality;
  /** Strength of the night, 0 by day. */
  night: number;
}
/** Day creatures need motion, a fair day and a season that is not winter. */
function lively(host: Host): boolean {
  const weather = host.atmosphere?.weather;
  return (
    !host.reduced &&
    host.season !== 'winter' &&
    host.night < 0.25 &&
    weather !== 'rain' &&
    weather !== 'snow'
  );
}
const hosts = (keys: readonly string[], key: string | undefined) => (key ? keys.indexOf(key) : -1);
/** What lives beside each kind of host; a kind absent from the table hosts nothing. */
const GARDEN_LIFE: Partial<Record<WorldProp['kind'], (host: Host) => void>> = {
  pond: h => {
    paintPondFamily(h.c, h.prop, h.time, h.reduced, h.atmosphere, h.season);
    paintRubberDuck(
      h.c,
      h.prop,
      h.time,
      h.reduced,
      h.reaction?.action === 'pond' ? h.reaction.phase : undefined
    );
  },
  theatreStage: h => paintTumbleweed(h.c, h.prop, h.time, h.reduced),
  // The square's fountain plays all day and night; its pigeons come out by day.
  piazzaFountain: h => {
    paintPiazzaWater(h.c, h.prop, h.time, h.reduced);
    if (lively(h)) paintPigeons(h.c, h.prop, h.time);
  },
  molehill: h => {
    // Called out by a poke, the mole is painted by its response; otherwise it keeps its rounds.
    if (h.reaction?.action !== 'mole' && h.prop.key === LIFE_HOSTS.mole && lively(h))
      paintMole(h.c, h.prop, h.time);
  },
  pathlight: h => {
    if (h.prop.key === LIFE_HOSTS.snail && lively(h)) paintSnail(h.c, h.prop, h.time);
  },
  garland: h => {
    if (h.prop.key === LIFE_HOSTS.laundry) paintSock(h.c, h.prop, h.time, h.reduced);
  },
  pinwheel: h =>
    paintPinwheel(
      h.c,
      h.prop,
      h.time,
      h.reduced,
      h.reaction?.action === 'pinwheel' ? h.reaction.phase : undefined
    ),
  waterlily: h => {
    if (h.prop.key === LIFE_HOSTS.frog)
      paintFrog(
        h.c,
        h.prop,
        h.time,
        h.reduced,
        h.atmosphere,
        h.season,
        h.reaction?.action === 'frog' ? h.reaction.phase : undefined
      );
  },
  lamp: h => {
    if (h.reduced || h.quality === 'low' || h.season === 'winter') return;
    paintMoths(h.c, h.prop, h.time, h.atmosphere?.weather === 'rain' ? 0 : h.night);
  },
  reeds: h => {
    const index = hosts(LIFE_HOSTS.dragonflies, h.prop.key);
    if (index >= 0 && h.quality !== 'low' && lively(h)) paintDragonfly(h.c, h.prop, h.time, index);
  },
  beehive: h => {
    if (lively(h)) paintBees(h.c, h.prop, h.time, h.quality === 'low' ? 1 : 4);
  },
  tree: h => {
    if (hosts(LIFE_HOSTS.squirrels, h.prop.key) < 0) return;
    // Shake its tree and the squirrel comes down to scold, whatever the hour.
    const scolding =
      !h.reduced &&
      h.reaction?.action === 'tree' &&
      h.reaction.phase > 0.2 &&
      h.season !== 'winter';
    if (scolding || lively(h))
      paintSquirrel(h.c, h.prop, h.time, treeStature(treeStyleOf(h.prop)).tall * 0.3, scolding);
  },
};

export function paintObjectMotion(
  c: CanvasRenderingContext2D,
  prop: WorldProp,
  time: number,
  reduced: boolean,
  atmosphere?: Atmosphere,
  reaction?: CosmeticFrame,
  season: Season = 'neutral',
  quality: Quality = 'balanced'
): void {
  // Position offsets desynchronise repeated fixtures without timers or more frames.
  time += prop.x * 0.17 + prop.y * 0.11;
  if (prop.kind === 'billiards') paintBilliardBall(c, prop, reaction, reduced);
  paintRoomMotion(c, prop, time, reduced, atmosphere);
  paintGardenMotion(c, prop, time, season, reduced);
  if (!reduced) {
    if (prop.kind === 'pond')
      paintPondLife(c, prop, time, atmosphere ? nightStrength(atmosphere.phase) : 0);
    paintScreenMotion(c, prop, time);
  }
  GARDEN_LIFE[prop.kind]?.({
    c,
    prop,
    reaction,
    time,
    reduced,
    atmosphere,
    season,
    quality,
    night: atmosphere ? nightStrength(atmosphere.phase) : 0,
  });
  if (prop.kind !== 'fountain') return;
  const at = (x: number, y: number, z: number) => project({ x: prop.x + x, y: prop.y + y }, z);
  c.save();
  c.lineCap = 'round';
  const phase = reduced ? 0.35 : time;
  for (let i = 0; i < 8; i++) {
    const angle = (i * Math.PI) / 4;
    const a = at(1.5, 1.5, 1.03),
      b = at(1.5 + Math.cos(angle) * 0.37, 1.5 + Math.sin(angle) * 0.37, 1.72);
    const end = at(1.5 + Math.cos(angle) * 0.85, 1.5 + Math.sin(angle) * 0.85, 0.28);
    c.beginPath();
    c.moveTo(a.x, a.y);
    c.quadraticCurveTo(b.x, b.y, end.x, end.y);
    c.strokeStyle = 'rgba(211,241,226,.57)';
    c.lineWidth = 1.3;
    c.stroke();
    const t = (phase * 0.85 + i * 0.137) % 1;
    const x = (1 - t) * (1 - t) * a.x + 2 * (1 - t) * t * b.x + t * t * end.x;
    const y = (1 - t) * (1 - t) * a.y + 2 * (1 - t) * t * b.y + t * t * end.y;
    c.fillStyle = '#edf7e6';
    c.beginPath();
    c.arc(x, y, 1.3, 0, Math.PI * 2);
    c.fill();
  }
  c.restore();
}
