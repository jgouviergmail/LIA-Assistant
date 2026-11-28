import { expect, it } from 'vitest';
import { CosmeticScene } from '../cosmetic-scene';
import { WORLD } from '../definition';
import { createCamera, project } from '../geometry';
import { ambientLifeAt, catAt, gnomeAt } from '../world-life';
import { reactionAmount } from '../art/reactive-decor';
import type { Atmosphere } from '../atmosphere';
const atmosphere: Atmosphere = {
  phase: 'afternoon',
  weather: 'neutral',
  sunny: true,
  time: null,
  timezone: null,
};
it('reacts once to a real fauna approach, waits for departure and reentry, and respects reduced motion', () => {
  const agent = ambientLifeAt(WORLD, atmosphere, 0, 'balanced', false)[0];
  const camera = createCamera({ width: 800, height: 600 }, agent.point);
  const scene = new CosmeticScene(WORLD);
  scene.sample(0, atmosphere, 'balanced', false, 0, camera, agent.point);
  expect(scene.frames.has(agent.id)).toBe(true);
  scene.sample(0, atmosphere, 'balanced', false, 2100, camera, agent.point);
  expect(scene.frames.has(agent.id)).toBe(false);
  scene.sample(0, atmosphere, 'balanced', false, 2400, camera, { x: -1000, y: -1000 });
  scene.sample(0, atmosphere, 'balanced', false, 2700, camera, agent.point);
  expect(scene.frames.has(agent.id)).toBe(true);
  scene.sample(0, atmosphere, 'balanced', true, 3000, camera, agent.point);
  expect(scene.life).toEqual([]);
  expect(scene.frames.has(agent.id)).toBe(false);
});
it('turns the local cat briefly, restores its patrol and never adds collision geometry', () => {
  const cat = catAt(WORLD, 0);
  if (!cat) throw new Error('Missing cat');
  const original = JSON.stringify(WORLD);
  const camera = createCamera({ width: 800, height: 600 }, cat);
  const scene = new CosmeticScene(WORLD);
  scene.sample(0, atmosphere, 'balanced', false, 0, camera, { x: -1000, y: -1000 });
  expect(scene.activate(cat.id, camera, 0, 'balanced')).toBe(true);
  scene.sample(0, atmosphere, 'balanced', false, 300, camera, { x: -1000, y: -1000 });
  expect(scene.cat?.facing).not.toBe(cat.facing);
  scene.sample(0, atmosphere, 'balanced', false, 1700, camera, { x: -1000, y: -1000 });
  expect(scene.cat).toEqual(cat);
  expect(JSON.stringify(WORLD)).toBe(original);
  scene.clear();
  expect(scene.frames.size).toBe(0);
});
it('bounds anticipation, response and settling without integrating displacement', () => {
  expect(reactionAmount(0)).toBe(0);
  expect(reactionAmount(0.04)).toBeLessThan(0);
  expect(reactionAmount(0.25)).toBeGreaterThan(0);
  for (let step = 0; step <= 1000; step++)
    expect(Math.abs(reactionAmount(step / 1000))).toBeLessThanOrEqual(1);
  expect(reactionAmount(1)).toBe(0);
  expect(reactionAmount(100)).toBe(0);
});
it('picks the butterfly at its painted response position and forgets expired motion', () => {
  const butterfly = ambientLifeAt(WORLD, atmosphere, 0, 'balanced', false).find(
    agent => agent.action === 'butterfly'
  );
  if (!butterfly) throw new Error('Missing butterfly');
  const scene = new CosmeticScene(WORLD);
  const camera = createCamera({ width: 800, height: 600 }, butterfly.point);
  const far = { x: -1000, y: -1000 };
  scene.sample(0, atmosphere, 'balanced', false, 0, camera, far);
  expect(scene.activate(butterfly.id, camera, 0, 'balanced')).toBe(true);
  expect(scene.activate('unknown', camera, 0, 'balanced')).toBe(false);
  scene.sample(0, atmosphere, 'balanced', false, 800, camera, far);
  const rest = project(butterfly.point, butterfly.elevation);
  const moving = { x: rest.x + 15, y: rest.y - 4 };
  expect(scene.pickLife(moving)).toBe(butterfly.id);
  expect(scene.pickLife(rest)).not.toBe(butterfly.id);
  expect(scene.reaction(butterfly.id, false)).toBe(0);
  expect(scene.reaction('unknown', false)).toBe(0);
  scene.sample(0, atmosphere, 'balanced', false, 2000, camera, far);
  expect(scene.pickLife(rest)).toBe(butterfly.id);
});
it('round-trips only authored local lamp and screen appearance, clears it on destruction and cancels an active reaction', () => {
  const lamp = WORLD.props.find(prop => prop.kind === 'lamp');
  const screen = WORLD.props.find(prop => prop.kind === 'display');
  const machine = WORLD.props.find(prop => prop.kind === 'machine');
  if (!lamp || !screen || !machine) throw new Error('Missing authored decor');
  const scene = new CosmeticScene(WORLD, [
    { id: lamp.id, light: true },
    { id: screen.id, screen: 3 },
    { id: 'foreign', light: true },
  ]);
  expect(scene.light(lamp.id)).toBe(true);
  expect(scene.hasLight()).toBe(true);
  expect(scene.photoDecor()).toEqual([
    { id: lamp.id, light: true },
    { id: screen.id, screen: 3 },
  ]);
  const restored = new CosmeticScene(WORLD, scene.photoDecor());
  expect(restored.presentation(screen.id, false)).toEqual({ id: screen.id, screen: 3 });
  const camera = createCamera({ width: 800, height: 600 }, machine);
  expect(scene.activate(machine.id, camera, 0, 'balanced')).toBe(true);
  scene.sample(0, atmosphere, 'balanced', false, 600, camera, machine);
  expect(scene.presentation(machine.id, false).machine).toBeGreaterThan(0);
  expect(scene.presentation(machine.id, true).machine).toBe(0.5);
  scene.cancel(machine.id);
  scene.sample(0, atmosphere, 'balanced', false, 800, camera, machine);
  expect(scene.frames.has(machine.id)).toBe(false);
  expect(scene.presentation(machine.id, false)).toEqual({});
  scene.clear();
  expect(scene.hasLight()).toBe(false);
  expect(scene.photoDecor()).toEqual([]);
  expect(scene.light(lamp.id)).toBeUndefined();
});
it('projects a reduced workout safely and refuses painted or clickable state for removed targets and ambient birds', () => {
  const prop = WORLD.props.find(item => item.key === 'workout-1');
  if (!prop) throw new Error('Missing workout');
  const scene = new CosmeticScene(WORLD);
  const camera = createCamera({ width: 800, height: 600 }, prop);
  expect(scene.activate(prop.id, camera, 0, 'low')).toBe(true);
  scene.sample(0, atmosphere, 'low', false, 1800, camera, prop);
  expect(scene.presentation(prop.id, true)).toMatchObject({ press: 0.5, barReach: 1 });
  expect(scene.presentation(prop.id, false).press).toBeGreaterThan(0);
  scene.effects.activate(
    { id: 'removed', action: 'plant', point: prop, elevation: 0 },
    1800,
    true,
    'balanced'
  );
  scene.sample(0, atmosphere, 'balanced', false, 1900, camera, prop);
  expect(scene.frames.has('removed')).toBe(false);
  const bird = scene.life.find(agent => agent.action === 'bird');
  if (!bird) throw new Error('Missing ambient bird');
  expect(scene.target(bird.id)).toBeNull();
  expect(scene.pickLife(project(bird.point, bird.elevation))).not.toBe(bird.id);
});
it('lights the evening only for a lamp switched on, never for one switched off or a screen', () => {
  const lamp = WORLD.props.find(prop => prop.kind === 'lamp');
  const screen = WORLD.props.find(prop => prop.kind === 'display');
  if (!lamp || !screen) throw new Error('Missing authored decor');
  const scene = new CosmeticScene(WORLD, [
    { id: lamp.id, light: false },
    { id: screen.id, screen: 2 },
  ]);
  expect(scene.hasLight()).toBe(false);
  expect(scene.light(lamp.id)).toBe(false);
  expect(new CosmeticScene(WORLD, [{ id: lamp.id, light: true }]).hasLight()).toBe(true);
});
it('sways a touched plant with full motion and holds it still under reduced motion', () => {
  const plant = WORLD.props.find(prop => prop.kind === 'plant');
  if (!plant) throw new Error('Missing authored plant');
  const scene = new CosmeticScene(WORLD);
  const camera = createCamera({ width: 800, height: 600 }, plant);
  expect(scene.activate(plant.id, camera, 0, 'balanced')).toBe(true);
  scene.sample(0, atmosphere, 'balanced', false, 400, camera, plant);
  expect(scene.reaction(plant.id, false)).not.toBe(0);
  expect(scene.reaction(plant.id, true)).toBe(0);
});

const AWAY = { x: -1000, y: -1000 };
const centreOf = (prop: { x: number; y: number; width: number; depth: number }) => ({
  x: prop.x + prop.width / 2,
  y: prop.y + prop.depth / 2,
});
it('answers a poked molehill from another hill each time, and the sign from the hill beside it', () => {
  const hills = WORLD.props.filter(prop => prop.kind === 'molehill');
  const sign = WORLD.props.find(prop => prop.kind === 'nomolesign')!;
  const camera = createCamera({ width: 1600, height: 1200 }, hills[0]);
  const scene = new CosmeticScene(WORLD);
  scene.sample(0, atmosphere, 'balanced', false, 0, camera, AWAY);
  expect(scene.activate(hills[0].id, camera, 0, 'balanced')).toBe(true);
  scene.sample(0, atmosphere, 'balanced', false, 100, camera, AWAY);
  const first = [...scene.frames.keys()];
  expect(first).toHaveLength(1);
  expect(first[0]).not.toBe(hills[0].id);
  expect(hills.some(hill => hill.id === first[0])).toBe(true);
  // Poked again once that answer is over, the same hill is answered from the third.
  expect(scene.activate(hills[0].id, camera, 5000, 'balanced')).toBe(true);
  scene.sample(0, atmosphere, 'balanced', false, 5100, camera, AWAY);
  const second = [...scene.frames.keys()];
  expect(second).toHaveLength(1);
  expect([hills[0].id, first[0]]).not.toContain(second[0]);
  // Whoever reads the sign aloud is answered from the hill that stands by it.
  const beside = [...hills].sort((a, b) => {
    const from = (hill: typeof a) =>
      Math.hypot(centreOf(hill).x - sign.x, centreOf(hill).y - sign.y);
    return from(a) - from(b);
  })[0];
  expect(scene.activate(sign.id, camera, 12000, 'balanced')).toBe(true);
  scene.sample(0, atmosphere, 'balanced', false, 12100, camera, AWAY);
  expect([...scene.frames.keys()]).toEqual([beside.id]);
  expect(scene.frames.get(beside.id)).toMatchObject({ action: 'mole', by: 'player' });
});
it('spins the flamingo by day, and sends the saucer for it after dark', () => {
  const flamingo = WORLD.props.find(prop => prop.kind === 'flamingo')!;
  const camera = createCamera({ width: 800, height: 600 }, flamingo);
  const scene = new CosmeticScene(WORLD);
  scene.sample(0, atmosphere, 'balanced', false, 0, camera, AWAY);
  expect(scene.responseTo(flamingo.id)).toBe('flamingo');
  expect(scene.activate(flamingo.id, camera, 0, 'balanced')).toBe(true);
  scene.sample(0, atmosphere, 'balanced', false, 100, camera, AWAY);
  expect(scene.frames.get(flamingo.id)?.action).toBe('flamingo');
  const night: Atmosphere = { ...atmosphere, phase: 'night' };
  scene.sample(0, night, 'balanced', false, 6000, camera, AWAY);
  expect(scene.responseTo(flamingo.id)).toBe('saucer');
  expect(scene.activate(flamingo.id, camera, 6000, 'balanced', undefined, 'lia')).toBe(true);
  // The visit lasts its twelve seconds, and stays the saucer's and its author's throughout.
  scene.sample(0, night, 'balanced', false, 17000, camera, AWAY);
  expect(scene.frames.get(flamingo.id)).toMatchObject({ action: 'saucer', by: 'lia' });
  scene.sample(0, night, 'balanced', false, 18100, camera, AWAY);
  expect(scene.frames.has(flamingo.id)).toBe(false);
  expect(scene.responseTo('unknown')).toBeNull();
});
it('bends what a walker passes through, in a pool of its own, and nothing under reduced motion', () => {
  const grass = WORLD.props.find(prop => prop.kind === 'tallgrass')!;
  const bed = WORLD.props.find(prop => prop.kind === 'flowers')!;
  const at = centreOf(grass);
  const camera = createCamera({ width: 800, height: 600 }, at);
  const scene = new CosmeticScene(WORLD);
  // Nobody walks: nothing bends.
  let asked = 0;
  const nobody = () => {
    asked++;
    return [];
  };
  scene.sample(0, atmosphere, 'balanced', false, 0, camera, AWAY, nobody);
  expect(scene.brushed.size).toBe(0);
  // Who is walking is asked when the brush is due, four times a second: not on every frame.
  scene.sample(0, atmosphere, 'balanced', false, 16, camera, AWAY, nobody);
  scene.sample(0, atmosphere, 'balanced', false, 33, camera, AWAY, nobody);
  expect(asked).toBe(1);
  // Somebody walks through it, and somebody else far from anything.
  scene.sample(0, atmosphere, 'balanced', false, 300, camera, AWAY, () => [
    { x: at.x + 0.3, y: at.y + 0.2 },
    AWAY,
  ]);
  expect(scene.brushed.has(grass.id)).toBe(true);
  // A sway is not a response: the same clump still answers a poke, at once.
  expect(scene.frames.size).toBe(0);
  expect(scene.activate(grass.id, camera, 300, 'balanced')).toBe(true);
  scene.sample(0, atmosphere, 'balanced', false, 2000, camera, AWAY);
  expect(scene.brushed.has(grass.id)).toBe(false);
  // Close enough to share a tile's neighbourhood, too far to touch: nothing bends.
  const beside = new CosmeticScene(WORLD);
  beside.sample(0, atmosphere, 'balanced', false, 0, camera, AWAY);
  beside.sample(0, atmosphere, 'balanced', false, 300, camera, AWAY, () => [
    { x: at.x + 1.05, y: at.y + 0.95 },
  ]);
  expect(beside.brushed.has(grass.id)).toBe(false);
  // A bed of flowers bends too, though it never answers a poke.
  const flowers = createCamera({ width: 800, height: 600 }, centreOf(bed));
  scene.sample(0, atmosphere, 'balanced', false, 2400, flowers, AWAY, () => [centreOf(bed)]);
  expect(scene.brushed.has(bed.id)).toBe(true);
  expect(scene.activate(bed.id, flowers, 2400, 'balanced')).toBe(false);
  const still = new CosmeticScene(WORLD);
  still.sample(0, atmosphere, 'balanced', true, 0, camera, AWAY, () => [at]);
  still.sample(0, atmosphere, 'balanced', true, 300, camera, AWAY, () => [at]);
  expect(still.brushed.size).toBe(0);
  scene.clear();
  expect(scene.brushed.size).toBe(0);
});
it('lets the gnome be poked wherever it stands, and keeps a response its own action', () => {
  const gnome = gnomeAt(WORLD, 0)!;
  const camera = createCamera({ width: 800, height: 600 }, gnome);
  const scene = new CosmeticScene(WORLD);
  scene.sample(0, atmosphere, 'balanced', false, 0, camera, AWAY);
  expect(scene.target(gnome.id)?.action).toBe('gnome');
  expect(scene.roaming.some(prop => prop.id === gnome.id)).toBe(true);
  expect(scene.activate(gnome.id, camera, 0, 'balanced')).toBe(true);
  scene.sample(0, atmosphere, 'balanced', false, 500, camera, AWAY);
  const frame = scene.frames.get(gnome.id)!;
  expect(frame).toMatchObject({ action: 'gnome', by: 'player' });
  expect(frame.point).toEqual(centreOf(gnome));
});
it('builds nothing while nothing answers and nothing bends: an idle frame reuses what the last one had', () => {
  const gnome = gnomeAt(WORLD, 0)!;
  const camera = createCamera({ width: 800, height: 600 }, gnome);
  const scene = new CosmeticScene(WORLD);
  scene.sample(0, atmosphere, 'balanced', false, 0, camera, AWAY);
  const frames = scene.frames,
    brushed = scene.brushed;
  expect(frames.size + brushed.size).toBe(0);
  for (let now = 16; now < 2000; now += 16)
    scene.sample(now / 1000, atmosphere, 'balanced', false, now, camera, AWAY);
  // The same two empty maps, sixty times a second: not one built per frame.
  expect(scene.frames).toBe(frames);
  expect(scene.brushed).toBe(brushed);
  expect(scene.effects.frames(2000, 'balanced')).toBe(scene.effects.frames(2016, 'balanced'));
  // Once a response is over, the scene is idle again and says so the same way.
  expect(scene.activate(gnome.id, camera, 2000, 'balanced')).toBe(true);
  scene.sample(2.1, atmosphere, 'balanced', false, 2100, camera, AWAY);
  expect(scene.frames.size).toBe(1);
  scene.sample(9, atmosphere, 'balanced', false, 9000, camera, AWAY);
  expect(scene.frames).toBe(frames);
});
it('answers from the only hill of a garden that has one, and keeps no gnome where there is no garden', () => {
  const hill = WORLD.props.find(prop => prop.kind === 'molehill')!;
  const lonely = new CosmeticScene({ ...WORLD, props: [hill] });
  const camera = createCamera({ width: 800, height: 600 }, hill);
  lonely.sample(0, atmosphere, 'balanced', false, 0, camera, AWAY);
  expect(lonely.activate(hill.id, camera, 0, 'balanced')).toBe(true);
  lonely.sample(0, atmosphere, 'balanced', false, 100, camera, AWAY);
  expect([...lonely.frames.keys()]).toEqual([hill.id]);
  // Without a garden there is no gnome, however long the scene runs.
  const indoors = new CosmeticScene({
    ...WORLD,
    zones: WORLD.zones.filter(zone => zone.id !== 'garden'),
  });
  for (const time of [0, 80, 160])
    indoors.sample(time, atmosphere, 'balanced', false, time * 1000, camera, AWAY);
  expect(indoors.gnome).toBeNull();
  expect(indoors.roaming.every(prop => prop.kind !== 'gnome')).toBe(true);
  expect(indoors.target('ambient-gnome')).toBeNull();
});
