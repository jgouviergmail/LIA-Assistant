import { describe, expect, it } from 'vitest';
import { WORLD } from '../definition';
import { LIA_HAUNTS, LIA_PLAN_AHEAD, type Ambience } from '../lia-life';
import { REMARKS_RETRY_SECONDS, WrittenRemarks, remarkScene } from '../lia-remarks';
import { createSimulation, stepSimulation } from '../simulation';

const STILL = { x: 0, y: 0 };
const KNOWN = new Set(LIA_HAUNTS.map(haunt => haunt.id));
const FAIR: Ambience = { phase: 'noon', weather: 'neutral', sunny: true };

function day(seed: number, ambience: Ambience = FAIR) {
  const sim = createSimulation(WORLD, seed);
  sim.ambience = ambience;
  return sim;
}
/** Step until LIA sets off for a stop it was not heading to; returns that stop. */
function nextStop(sim: ReturnType<typeof day>): string {
  const before = sim.life.haunt,
    was = sim.life.stage;
  for (let step = 0; step < 60 * 240; step++) {
    stepSimulation(sim, 1 / 30, STILL);
    sim.life.quip = null;
    const going = sim.life.stage === 'going';
    if (going && (sim.life.haunt !== before || was !== 'going')) return sim.life.haunt!;
    if (!going && was === 'going' && sim.life.stage === 'staying') return nextStop(sim);
  }
  throw new Error('LIA never set off');
}

describe('LIA knows its next stops', () => {
  it('draws its itinerary ahead and then follows it', () => {
    const sim = day(7);
    const first = nextStop(sim);
    expect(KNOWN.has(first)).toBe(true);
    expect(sim.life.plan).toHaveLength(LIA_PLAN_AHEAD - 1);
    for (const id of sim.life.plan) expect(KNOWN.has(id), id).toBe(true);
    // No stop comes back before seven others: a day reads as errands.
    const order = [first, ...sim.life.plan];
    order.forEach((id, index) =>
      expect(order.slice(Math.max(0, index - 6), index), id).not.toContain(id)
    );
    const planned = sim.life.plan.slice(0, 4);
    const visited = planned.map(() => nextStop(sim));
    expect(visited).toEqual(planned);
    expect(sim.life.plan.length).toBeGreaterThanOrEqual(LIA_PLAN_AHEAD - 2);
  });

  it('lives the same day from the same seed', () => {
    const a = day(11),
      b = day(11);
    nextStop(a);
    nextStop(b);
    expect(a.life.plan).toEqual(b.life.plan);
  });

  it('draws its day again when the weather turns', () => {
    const sim = day(5);
    nextStop(sim);
    const fair = sim.life.planned;
    sim.ambience = { phase: 'noon', weather: 'rain', sunny: false };
    nextStop(sim);
    expect(sim.life.planned).not.toBe(fair);
    const outdoors = sim.life.plan.filter(
      id => LIA_HAUNTS.find(haunt => haunt.id === id)?.outdoors
    );
    // Rain sends it indoors: the plan drawn under it is not a garden tour.
    expect(outdoors.length).toBeLessThan(LIA_PLAN_AHEAD / 2);
  });

  it('speaks where lines were written for it, and nowhere else about a place', () => {
    const sim = day(3);
    nextStop(sim);
    const scripted = new Set(sim.life.plan.filter((_, index) => index % 2 === 0));
    sim.life.scripted = scripted;
    const spoken: string[] = [];
    for (let step = 0; step < 30 * 60 * 12; step++) {
      stepSimulation(sim, 1 / 30, STILL);
      const quip = sim.life.quip;
      sim.life.quip = null;
      if (quip?.startsWith('haunts.')) spoken.push(quip.split('.')[1]);
    }
    expect(spoken.length).toBeGreaterThan(0);
    for (const place of spoken) expect(scripted.has(place), place).toBe(true);
  });
});

describe('the scene asks for written lines sparingly', () => {
  const plan = ['pier', 'gnome', 'stage', 'cat', 'moles', 'sofa', 'oak', 'edge'];

  it('asks for every other stop ahead, up to the lot, and once', () => {
    const remarks = new WrittenRemarks();
    expect(remarks.wanted(plan, 3, 10)).toEqual(['pier', 'stage', 'moles']);
    // The lot is on its way: nothing more is asked until it comes back.
    expect(remarks.wanted(plan, 3, 11)).toBeNull();
    expect(remarks.wanted([], 3, 11)).toBeNull();
  });

  it('asks nothing when the instance offers no lot or the plan is empty', () => {
    const remarks = new WrittenRemarks();
    expect(remarks.wanted(plan, 0, 10)).toBeNull();
    expect(remarks.wanted([], 6, 10)).toBeNull();
    expect(remarks.scripted.size).toBe(0);
  });

  it('keeps a line until it is said, and asks again only when nothing waits ahead', () => {
    const remarks = new WrittenRemarks();
    remarks.wanted(plan, 3, 10);
    const before = remarks.scripted;
    remarks.offer(
      { pier: ' The fish ignore me. ', stage: 'To be, or to buffer.', moles: '  ' },
      12
    );
    expect(remarks.scripted).not.toBe(before);
    expect([...remarks.scripted].sort()).toEqual(['pier', 'stage']);
    expect(remarks.line('pier')).toBe('The fish ignore me.');
    expect(remarks.line('moles')).toBeNull();
    // A line is still waiting on the way, wherever it now stands in the plan: no new lot.
    expect(remarks.wanted(plan.slice(2), 3, 60)).toBeNull();
    expect(remarks.wanted(['gnome', ...plan.slice(2)], 3, 60)).toBeNull();
    const stable = remarks.scripted;
    remarks.spoken('gnome');
    expect(remarks.scripted).toBe(stable);
    remarks.spoken('pier');
    remarks.spoken('stage');
    expect(remarks.line('pier')).toBeNull();
    expect(remarks.scripted.size).toBe(0);
    expect(remarks.wanted(plan.slice(4), 2, 90)).toEqual(['moles', 'oak']);
  });

  it('waits after an answer that brought nothing', () => {
    const remarks = new WrittenRemarks();
    remarks.wanted(plan, 3, 10);
    remarks.offer({}, 12);
    expect(remarks.wanted(plan, 3, 12 + REMARKS_RETRY_SECONDS - 1)).toBeNull();
    expect(remarks.wanted(plan, 3, 12 + REMARKS_RETRY_SECONDS)).toEqual(['pier', 'stage', 'moles']);
  });

  it('tells the scene in the three closed words the server accepts', () => {
    expect(remarkScene({ phase: 'dawn', weather: 'neutral', sunny: true }, 'neutral')).toEqual({
      time_of_day: 'morning',
      weather: 'clear',
      season: 'summer',
    });
    expect(remarkScene({ phase: 'afternoon', weather: 'fog', sunny: false }, 'winter')).toEqual({
      time_of_day: 'day',
      weather: 'fog',
      season: 'winter',
    });
    expect(remarkScene({ phase: 'unknown', weather: 'snow', sunny: false }, 'autumn')).toEqual({
      time_of_day: 'day',
      weather: 'snow',
      season: 'autumn',
    });
    for (const phase of ['evening', 'night'] as const)
      expect(remarkScene({ phase, weather: 'rain', sunny: false }, 'spring').time_of_day).toBe(
        phase
      );
  });
});
