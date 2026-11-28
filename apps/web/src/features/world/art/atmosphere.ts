import { paintPrecipitation } from './precipitation';
import { coveredRectangles } from '../shelter';
import type { Atmosphere } from '../atmosphere';
import type { Camera, Quality, Rect, WorldDefinition, WorldProp } from '../types';
import { project } from '../geometry';
import { ambientStrength, nightColour, nightStrength } from './lighting';
import { canonicalSize, rotateModelPoint } from './model';
import { garlandBulbs } from './garden-decor';
import { GHOST_LIGHT, footlights } from './theatre';
import { orientedOffset, ownMeasures } from './oriented';
import { bandstandBulbs, gateBulbs, gateLanterns, kioskFestoons } from './language-quarter';
import { festoonBulbs } from './festoon';
import { houseFestoon } from './quarter-roofs';
import type { Sprite } from './painter';

/** One cached radial texture serves ground pools and bulb bloom at different scales. */
export function paintLampGlow(): Sprite {
  const canvas = document.createElement('canvas');
  canvas.width = canvas.height = 160;
  const c = canvas.getContext('2d');
  if (!c) throw new Error('Canvas unavailable');
  const glow = c.createRadialGradient(80, 80, 0, 80, 80, 80);
  glow.addColorStop(0, 'rgba(255,250,219,.95)');
  glow.addColorStop(0.08, 'rgba(255,235,185,.72)');
  glow.addColorStop(0.26, 'rgba(255,216,146,.28)');
  glow.addColorStop(0.58, 'rgba(255,195,112,.07)');
  glow.addColorStop(1, 'rgba(255,184,77,0)');
  c.fillStyle = glow;
  c.fillRect(0, 0, 160, 160);
  return { canvas, width: 160, height: 160, anchorX: 80, anchorY: 80 };
}
function screenRect(c: CanvasRenderingContext2D, r: Rect, camera: Camera): void {
  const corners = [
    { x: r.x, y: r.y },
    { x: r.x + r.width, y: r.y },
    { x: r.x + r.width, y: r.y + r.height },
    { x: r.x, y: r.y + r.height },
  ];
  for (let i = 0; i < corners.length; i++) {
    const p = project(corners[i]),
      x = (p.x - camera.center.x) * camera.zoom + camera.width / 2,
      y = (p.y - camera.center.y) * camera.zoom + camera.height / 2;
    if (i) c.lineTo(x, y);
    else c.moveTo(x, y);
  }
  c.closePath();
}
function clipOutdoors(c: CanvasRenderingContext2D, world: WorldDefinition, camera: Camera): void {
  c.beginPath();
  c.rect(0, 0, camera.width, camera.height);
  for (const r of coveredRectangles(world)) screenRect(c, r, camera);
  c.clip('evenodd');
}

// Ground tint is clipped to the plateau: the star field is never painted over.
export function paintGroundShade(
  c: CanvasRenderingContext2D,
  world: WorldDefinition,
  camera: Camera,
  atmosphere: Atmosphere
): void {
  const outside = nightStrength(atmosphere.phase);
  if (!outside) return;
  const inside = ambientStrength(atmosphere.phase, true);
  c.save();
  c.beginPath();
  screenRect(c, { x: 0, y: 0, width: world.width, height: world.height }, camera);
  c.clip();
  c.fillStyle = nightColour(inside, atmosphere.phase);
  c.fillRect(0, 0, camera.width, camera.height);
  clipOutdoors(c, world, camera);
  // Alpha composition gives exactly the outdoor level, not two stacked night tints.
  c.fillStyle = nightColour((outside - inside) / (1 - inside), atmosphere.phase);
  c.fillRect(0, 0, camera.width, camera.height);
  c.restore();
}

/** The halo of one bulb of a string of lights, at zoom 1. */
const BULB_HALO = 15;

/** One emitter of warm light: a scene position and the sizes of its pool and halo. */
interface Light {
  x: number;
  y: number;
  /** Height of the source; its pool lies on the ground below it. */
  z: number;
  /** Projected widths at zoom 1; zero paints nothing for that pass. */
  pool: number;
  halo: number;
  /** Relative strength of the pool, for small sources that should not flood the turf. */
  spill: number;
  /** Height of the surface the pool lies on: the ground, or a table top painted later. */
  rest: number;
}
interface Fixture {
  id: string;
  /** Only switchable fixtures follow the owner's local choice. */
  switchable: boolean;
  lights: readonly Light[];
}
type LightAt = (
  x: number,
  y: number,
  z: number,
  pool: number,
  halo: number,
  spill?: number,
  rest?: number
) => Light;
/**
 * An empty stage at night: the row of footlights, the ghost light and two pools from the stands,
 * placed in the stage's own frame (`oriented.ts`), whichever way the stage faces its hall.
 */
function stageFixture(stage: WorldProp, light: LightAt): Fixture {
  const top = stage.height,
    { width, depth } = ownMeasures(stage);
  const own: LightAt = (x, y, ...rest) => {
    const at = orientedOffset(stage, x, y);
    return light(at.x, at.y, ...rest);
  };
  return {
    id: stage.id,
    switchable: false,
    lights: [
      ...footlights(stage).map(x => own(x, depth - 0.14, top + 0.1, 0, 13)),
      own(GHOST_LIGHT.x, GHOST_LIGHT.y, top + GHOST_LIGHT.z, 170, 46, 0.85, top),
      own(width * 0.3, depth * 0.55, top, 260, 0, 0.6, top),
      own(width * 0.72, depth * 0.55, top, 260, 0, 0.6, top),
    ],
  };
}
function fixtureOf(prop: WorldProp): Fixture | null {
  const light = (
    x: number,
    y: number,
    z: number,
    pool: number,
    halo: number,
    spill = 1,
    rest = 0
  ): Light => ({ x: prop.x + x, y: prop.y + y, z, pool, halo, spill, rest });
  if (prop.kind === 'lamp')
    return { id: prop.id, switchable: true, lights: [light(0.21, 0.21, 1.91, 220, 76)] };
  if (prop.kind === 'languageSign')
    return {
      id: prop.id,
      switchable: false,
      lights: [
        ...gateLanterns(prop).map(at => light(at.x, at.y, at.z, 180, 60)),
        ...gateBulbs(prop).map(bulb => light(bulb.x, bulb.y, bulb.z, 0, BULB_HALO, 0.5)),
      ],
    };
  // A house of the quarter keeps a lantern lit by its door, on the street it opens south to, and
  // the string of lights along its roof.
  if (prop.kind === 'storefront') {
    const festoon = houseFestoon(prop);
    return {
      id: prop.id,
      switchable: false,
      lights: [
        light(prop.width / 2, prop.depth + 0.05, 2.7, 120, 40, 0.7),
        ...(festoon ? festoonBulbs(festoon) : []).map(bulb =>
          light(bulb.x, bulb.y, bulb.z, 0, BULB_HALO, 0.5)
        ),
      ],
    };
  }
  // The strings of lights down the tourist office's dome.
  if (prop.kind === 'kiosk')
    return {
      id: prop.id,
      switchable: false,
      lights: kioskFestoons(prop)
        .flatMap(festoonBulbs)
        .map(bulb => light(bulb.x, bulb.y, bulb.z, 0, BULB_HALO, 0.5)),
    };
  // The string round the bandstand's eaves, and the soft light it leaves on its floor.
  if (prop.kind === 'bandstand')
    return {
      id: prop.id,
      switchable: false,
      lights: [
        ...bandstandBulbs(prop).map(bulb => light(bulb.x, bulb.y, bulb.z, 0, BULB_HALO, 0.5)),
        light(prop.width / 2, prop.depth / 2, prop.height - 1.2, 170, 0, 0.6, 0.5),
      ],
    };
  // The quarter's street lamps light the street at night, whatever the garden's switch says.
  if (prop.kind === 'streetLamp')
    return {
      id: prop.id,
      switchable: false,
      lights: [light(prop.width / 2, prop.depth / 2, prop.height - 0.5, 250, 72)],
    };
  if (prop.kind === 'tablelamp') {
    const { w, d } = canonicalSize(prop);
    const at = rotateModelPoint({ x: 0.3, y: 0.3, z: 1.3 }, w, d, prop.facing ?? 1);
    return { id: prop.id, switchable: true, lights: [light(at.x, at.y, 1.3, 88, 52, 0.55, 0.85)] };
  }
  if (prop.kind === 'pathlight')
    return { id: prop.id, switchable: false, lights: [light(0.17, 0.17, 0.55, 104, 30, 0.7)] };
  if (prop.kind === 'pier')
    return {
      id: prop.id,
      switchable: false,
      lights: [light(0.07, prop.depth - 0.09, 1.06, 150, 36, 0.8)],
    };
  if (prop.kind === 'theatreStage') return stageFixture(prop, light);
  if (prop.kind === 'spotlight') {
    const lens = orientedOffset(prop, 0.25, 0.1);
    return { id: prop.id, switchable: false, lights: [light(lens.x, lens.y, 1.74, 0, 34)] };
  }
  if (prop.kind === 'garland')
    return {
      id: prop.id,
      switchable: false,
      // Every bulb has its halo; one in three lends a soft pool to the lawn below.
      lights: garlandBulbs(prop).map((bulb, i) =>
        light(bulb.x, bulb.y, bulb.z, i % 3 === 1 ? 96 : 0, BULB_HALO, 0.5)
      ),
    };
  return null;
}
const fixtures = new WeakMap<WorldDefinition['props'], readonly Fixture[]>();
function fixturesOf(world: WorldDefinition): readonly Fixture[] {
  let found = fixtures.get(world.props);
  if (!found) {
    found = world.props.flatMap(prop => {
      const fixture = fixtureOf(prop);
      return fixture ? [fixture] : [];
    });
    fixtures.set(world.props, found);
  }
  return found;
}
function drawGlow(
  c: CanvasRenderingContext2D,
  light: Light,
  camera: Camera,
  glow: Sprite,
  ground: boolean
): void {
  const size = ground ? light.pool : light.halo;
  if (!size) return;
  const at = project(light, ground ? light.rest : light.z);
  const w = size * camera.zoom;
  const h = ground ? w * 0.5 : w;
  const x = (at.x - camera.center.x) * camera.zoom + camera.width / 2;
  const y = (at.y - camera.center.y) * camera.zoom + camera.height / 2;
  if (x < -w || x > camera.width + w || y < -h || y > camera.height + h) return;
  c.drawImage(glow.canvas, x - w / 2, y - h / 2, w, h);
}
/** Pools precede furniture; source halos follow it, so light does not flatten silhouettes. */
export function paintGroundLights(
  c: CanvasRenderingContext2D,
  world: WorldDefinition,
  camera: Camera,
  atmosphere: Atmosphere,
  glow: Sprite | null,
  light?: (id: string) => boolean | undefined
): void {
  if (!glow) return;
  c.save();
  c.globalCompositeOperation = 'screen';
  for (const fixture of fixturesOf(world)) {
    const strength = lightStrength(fixture, atmosphere, light) * 0.88;
    if (strength <= 0) continue;
    for (const source of fixture.lights) {
      // A raised pool lights its own table top, after the furniture is painted.
      if (!source.pool || source.rest > 0) continue;
      c.globalAlpha = strength * source.spill;
      drawGlow(c, source, camera, glow, true);
    }
  }
  c.restore();
}
function paintNight(
  c: CanvasRenderingContext2D,
  world: WorldDefinition,
  camera: Camera,
  atmosphere: Atmosphere,
  glow: Sprite | null,
  light?: (id: string) => boolean | undefined
): void {
  if (!glow) return;
  c.save();
  c.globalCompositeOperation = 'screen';
  for (const fixture of fixturesOf(world)) {
    const strength = lightStrength(fixture, atmosphere, light);
    if (strength <= 0) continue;
    for (const source of fixture.lights) {
      c.globalAlpha = strength;
      drawGlow(c, source, camera, glow, false);
      if (source.rest <= 0) continue;
      c.globalAlpha = strength * source.spill;
      drawGlow(c, source, camera, glow, true);
    }
  }
  c.restore();
}
function lightStrength(
  fixture: Fixture,
  atmosphere: Atmosphere,
  light?: (id: string) => boolean | undefined
): number {
  const state = fixture.switchable ? light?.(fixture.id) : undefined;
  if (state === false) return 0;
  return state === true
    ? Math.max(0.4, nightStrength(atmosphere.phase) / 0.6)
    : nightStrength(atmosphere.phase) / 0.6;
}

/** Cosmetic only, bounded particles, no flashes and no layout/authority mutations. */
export function paintAtmosphere(
  c: CanvasRenderingContext2D,
  world: WorldDefinition,
  camera: Camera,
  atmosphere: Atmosphere,
  time: number,
  quality: Quality,
  reduced: boolean,
  glow: Sprite | null,
  light?: (id: string) => boolean | undefined
): void {
  paintNight(c, world, camera, atmosphere, glow, light);
  if (atmosphere.weather === 'fog') {
    c.save();
    clipOutdoors(c, world, camera);
    c.fillStyle = 'rgba(225,236,229,.10)';
    c.fillRect(0, 0, camera.width, camera.height);
    c.restore();
  }
  if (reduced || !['rain', 'snow'].includes(atmosphere.weather)) return;
  paintPrecipitation(c, world, camera, time, quality, atmosphere.weather === 'rain');
}
