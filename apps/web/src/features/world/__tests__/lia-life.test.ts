import { describe, expect, it } from 'vitest';
import en from '../../../../locales/en/translation.json';
import fr from '../../../../locales/fr/translation.json';
import de from '../../../../locales/de/translation.json';
import es from '../../../../locales/es/translation.json';
import itLocale from '../../../../locales/it/translation.json';
import zh from '../../../../locales/zh/translation.json';
import { WORLD } from '../definition';
import { cosmeticPropTarget } from '../cosmetic-interactions';
import { LIA_FEELINGS } from '../lia-feelings';
import { facingFromMotion } from '../art/actor-direction';
import { BRUSHES } from '../prop-antics';
import {
  FIDGET_REACH,
  TAP_EVERY,
  TAP_REACH,
  LIA_HAUNTS,
  LIA_MOODS,
  LIA_NOTICES_WITHIN,
  LIA_REACTIONS,
  locateHaunt,
  noticeLia,
  type Ambience,
} from '../lia-life';
import { findRoute, isWalkable } from '../navigation';
import { isSheltered } from '../shelter';
import { callBip, createSimulation, stepSimulation, type Simulation } from '../simulation';
import { WorldSpeech } from '../speech';
import type { Notification } from '@/hooks/useNotifications';

const LOCALES = { en, fr, de, es, it: itLocale, zh } as const;
const STILL = { x: 0, y: 0 };
const DAY: Ambience = { phase: 'afternoon', weather: 'neutral', sunny: true };

/** Live a stretch of LIA's day and report every place it settled in, with its remarks. */
function live(sim: Simulation, seconds: number) {
  const visits: string[] = [],
    remarks: string[] = [],
    plays: string[] = [];
  let staying = false;
  for (let step = 0; step < seconds * 20; step++) {
    stepSimulation(sim, 1 / 20, STILL);
    const life = sim.life;
    if (life.stage === 'staying' && !staying && life.haunt) visits.push(life.haunt);
    staying = life.stage === 'staying';
    if (life.quip) remarks.push(life.quip);
    if (life.play) plays.push(life.play);
    life.quip = null;
    life.play = null;
    // On its feet LIA stands on open ground; at rest it is exactly where its seat is.
    if (sim.bip.pose) expect(sim.bip.position).toEqual(sim.bip.pose.position);
    else expect(isWalkable(sim.navigation, sim.bip.position)).toBe(true);
  }
  return { visits, remarks, plays };
}
function fresh(seed: number, ambience: Ambience = DAY): Simulation {
  const sim = createSimulation(WORLD, seed);
  sim.ambience = ambience;
  // The person stays out of the way, at the far end of the hall.
  sim.player.position = { x: WORLD.spawn.x + 2, y: WORLD.spawn.y + 9 };
  return sim;
}

describe("LIA's own day", () => {
  it('finds every authored haunt of the campus and a way to stand there', () => {
    const sim = fresh(1);
    for (const haunt of LIA_HAUNTS) {
      const place = locateHaunt(sim, haunt);
      expect(place, haunt.id).not.toBeNull();
      expect(
        place!.stands.some(stand => findRoute(sim.navigation, WORLD.bipSpawn, stand).length > 0),
        haunt.id
      ).toBe(true);
      // A place declared outdoors is under the sky, an indoor one under a roof.
      if (!('roaming' in haunt.where))
        expect(
          place!.stands.some(stand => isSheltered(WORLD, stand)),
          haunt.id
        ).toBe(!haunt.outdoors);
      expect(haunt.stay[0]).toBeGreaterThanOrEqual(5);
      expect(haunt.stay[1]).toBeGreaterThan(haunt.stay[0]);
    }
    expect(new Set(LIA_HAUNTS.map(haunt => haunt.id)).size).toBe(LIA_HAUNTS.length);
  });

  it('lives the same day from the same seed and another from another', () => {
    const first = live(fresh(7), 240),
      again = live(fresh(7), 240),
      other = live(fresh(8), 240);
    expect(first.visits.length).toBeGreaterThan(4);
    expect(again).toEqual(first);
    expect(other.visits).not.toEqual(first.visits);
  });

  it('leaves the hall, goes out under the sky and never circles between the same places', () => {
    const { visits } = live(fresh(3), 900);
    expect(new Set(visits).size).toBeGreaterThanOrEqual(9);
    const outdoors = visits.filter(id => LIA_HAUNTS.find(haunt => haunt.id === id)?.outdoors);
    expect(outdoors.length).toBeGreaterThan(2);
    // Whatever was visited is not chosen again before several other places.
    visits.forEach((id, index) => expect(visits.slice(index + 1, index + 6)).not.toContain(id));
  });

  it('stays in for the rain and saves the stars and the lanterns for the night', () => {
    const share = (ambience: Ambience) => {
      const visits = [11, 12, 13].flatMap(seed => live(fresh(seed, ambience), 600).visits);
      const out = visits.filter(id => LIA_HAUNTS.find(haunt => haunt.id === id)?.outdoors);
      return { ratio: out.length / visits.length, visits };
    };
    const fair = share(DAY),
      rain = share({ phase: 'afternoon', weather: 'rain', sunny: false }),
      night = share({ phase: 'night', weather: 'neutral', sunny: false });
    expect(rain.ratio).toBeLessThan(fair.ratio / 2);
    for (const id of ['lounger', 'hives', 'orchard']) expect(night.visits).not.toContain(id);
    expect(night.visits.some(id => id === 'telescope' || id === 'lantern')).toBe(true);
  });

  it('stops strolling while it really works, then resumes its day', () => {
    const sim = fresh(5);
    live(sim, 6);
    sim.life.spoke = -100;
    sim.bipBusy = true;
    const working = live(sim, 20);
    const at = { ...sim.bip.position };
    expect(sim.bip.walking).toBe(false);
    expect(working.visits).toEqual([]);
    expect(working.remarks.filter(key => key.startsWith('moods.busy.'))).toHaveLength(1);
    live(sim, 5);
    expect(sim.bip.position).toEqual(at);
    sim.bipBusy = false;
    live(sim, 30);
    expect(sim.bip.position).not.toEqual(at);
  });

  it('drops its errand when called and picks a new one when released', () => {
    const sim = fresh(9);
    live(sim, 4);
    callBip(sim);
    live(sim, 30);
    const beside = Math.hypot(
      sim.bip.position.x - sim.player.position.x,
      sim.bip.position.y - sim.player.position.y
    );
    expect(beside).toBeLessThan(3);
    expect(sim.life.haunt).toBeNull();
    callBip(sim);
    const { visits } = live(sim, 120);
    expect(visits.length).toBeGreaterThan(0);
  });

  it('runs when it is called from afar, and only hurries once it is near', () => {
    const sim = fresh(2);
    const theatre = WORLD.zones.find(zone => zone.id === 'theatre')!;
    sim.bip.position = { ...theatre.arrival };
    callBip(sim);
    const covered = (seconds: number) => {
      let total = 0;
      for (let step = 0; step < seconds * 60; step++) {
        const before = { ...sim.bip.position };
        stepSimulation(sim, 1 / 60, STILL);
        total += Math.hypot(sim.bip.position.x - before.x, sim.bip.position.y - before.y);
      }
      return total / seconds;
    };
    const far = covered(2);
    expect(far).toBeGreaterThan(WORLD.movement!.walk * 1.2);
    expect(far).toBeLessThanOrEqual(WORLD.movement!.run + 0.01);
    // It arrives well before a stroll would have, then walks the last steps.
    for (let step = 0; step < 60 * 25; step++) stepSimulation(sim, 1 / 60, STILL);
    expect(
      Math.hypot(
        sim.bip.position.x - sim.player.position.x,
        sim.bip.position.y - sim.player.position.y
      )
    ).toBeLessThan(3);
    expect(sim.bip.walking).toBe(false);
  });

  it('sets off the object it came to play with, casting its own line from the boardwalk', () => {
    const sim = fresh(1);
    const pier = LIA_HAUNTS.find(haunt => haunt.id === 'pier')!;
    const place = locateHaunt(sim, pier)!;
    const pond = WORLD.props.find(prop => prop.kind === 'pond')!;
    expect(place.play).toBe(pond.id);
    expect(place.stands).toHaveLength(1);
    // The boardwalk stands over water that is otherwise closed to every walker.
    expect(isWalkable(sim.navigation, place.stands[0])).toBe(true);
    expect(isWalkable(sim.navigation, { x: place.stands[0].x - 2, y: place.stands[0].y + 1 })).toBe(
      false
    );
    const plays = new Set([1, 2, 3, 4].flatMap(seed => live(fresh(seed), 700).plays));
    expect(plays.size).toBeGreaterThan(1);
    for (const id of plays)
      expect(
        ['ambient-cat', 'ambient-gnome'].includes(id) || WORLD.props.some(prop => prop.id === id),
        id
      ).toBe(true);
  });

  it('sets off what stands nearest when a place names another kind, and never a deaf object', () => {
    const sim = fresh(1);
    const centre = (id: string) => {
      const prop = WORLD.props.find(item => item.id === id)!;
      return { kind: prop.kind, x: prop.x + prop.width / 2, y: prop.y + prop.depth / 2 };
    };
    for (const [id, kind] of [
      ['stage', 'spotlight'],
      ['kitchen-garden', 'vegetable'],
    ] as const) {
      const place = locateHaunt(
        sim,
        LIA_HAUNTS.find(haunt => haunt.id === id)!
      )!;
      const played = centre(place.play!);
      expect(played.kind).toBe(kind);
      const from = 'at' in place.haunt.where ? place.stands[0] : place.focus;
      const reach = (at: { x: number; y: number }) => Math.hypot(at.x - from.x, at.y - from.y);
      for (const other of WORLD.props.filter(prop => prop.kind === kind))
        expect(reach(played), id).toBeLessThanOrEqual(reach(centre(other.id)) + 1e-9);
    }
    // Whatever LIA sets off on its rounds has a response to give.
    for (const haunt of LIA_HAUNTS) {
      const play = locateHaunt(sim, haunt)?.play;
      if (!play || play.startsWith('ambient-')) continue;
      const prop = WORLD.props.find(item => item.id === play)!;
      expect(cosmeticPropTarget(prop), haunt.id).not.toBeNull();
    }
  });

  it('greets the person who walks up, once, and turns to them', () => {
    const sim = fresh(4);
    for (let step = 0; step < 4000 && sim.life.stage !== 'staying'; step++)
      stepSimulation(sim, 1 / 20, STILL);
    expect(sim.life.stage).toBe('staying');
    sim.life.quip = null;
    sim.life.spoke = -100;
    sim.life.greeted = -1000;
    sim.life.until = sim.time + 60;
    sim.player.position = { x: sim.bip.position.x + 1, y: sim.bip.position.y + 1 };
    const { remarks } = live(sim, 20);
    expect(remarks.filter(key => key.startsWith('moods.greet.'))).toHaveLength(1);
  });
});

describe('LIA at rest', () => {
  const haunt = (id: string) => LIA_HAUNTS.find(item => item.id === id)!;
  /** Live until LIA has settled into a seat or onto the ground, whatever the place. */
  function settle(ambience: Ambience = DAY): Simulation {
    for (let seed = 1; seed < 40; seed++) {
      const sim = fresh(seed, ambience);
      for (let step = 0; step < 20 * 600 && !sim.bip.pose; step++)
        stepSimulation(sim, 1 / 20, STILL);
      if (sim.bip.pose) return sim;
    }
    throw new Error('LIA never rested');
  }

  it('offers a free seat of the bench and never one that somebody has taken', () => {
    const sim = fresh(1);
    const bench = locateHaunt(sim, haunt('pond'))!;
    expect(bench.seat).toMatchObject({ kind: 'sit' });
    expect(bench.stands).toEqual([bench.seat!.approach]);
    // The person sits there: LIA is offered another place of the same bench.
    sim.player.pose = bench.seat;
    const next = locateHaunt(sim, haunt('pond'))!;
    expect(next.seat).not.toBeNull();
    expect(next.seat!.id).not.toBe(bench.seat!.id);
    expect(next.seat!.prop).toBe(bench.seat!.prop);
    // The lounger has one place: once a visitor lies there, LIA only stands beside it.
    const lounger = locateHaunt(sim, haunt('lounger'))!;
    expect(lounger.seat).toMatchObject({ kind: 'lie' });
    sim.visitors = [
      {
        id: 'peer',
        label: 'Peer',
        position: { ...lounger.seat!.position },
        from: { ...lounger.seat!.position },
        target: { ...lounger.seat!.position },
        blend: 1,
        facing: 1,
        walking: false,
        phase: 0,
        path: [],
        pose: lounger.seat,
      },
    ];
    const occupied = locateHaunt(sim, haunt('lounger'))!;
    expect(occupied.seat).toBeNull();
    expect(occupied.stands.length).toBeGreaterThan(0);
  });

  it('lies on the bare ground where no furniture is, to watch the clouds or the stars', () => {
    const sim = fresh(1);
    for (const id of ['clouds', 'stars']) {
      const place = locateHaunt(sim, haunt(id))!;
      expect(place.seat).toMatchObject({ kind: 'lie', prop: '' });
      expect(place.seat!.position).toEqual(place.stands[0]);
      expect(place.seat!.elevation).toBeLessThan(0.1);
    }
    expect(haunt('clouds').when).toBe('day');
    expect(haunt('stars').when).toBe('night');
  });

  it('settles in, keeps still, and gives its place up the moment its person wants it', () => {
    const sim = settle();
    const seat = sim.bip.pose!;
    expect(sim.bip.position).toEqual(seat.position);
    expect(sim.life.stage).toBe('staying');
    const facing = sim.bip.facing;
    sim.life.until = sim.time + 60;
    for (let step = 0; step < 200; step++) stepSimulation(sim, 1 / 20, STILL);
    // Ten seconds on: same place, same bearing, not a step taken.
    expect(sim.bip.pose).toBe(seat);
    expect(sim.bip.facing).toBe(facing);
    expect(sim.bip.walking).toBe(false);
    sim.player.pose = seat;
    stepSimulation(sim, 1 / 20, STILL);
    expect(sim.bip.pose).toBeNull();
    expect(isWalkable(sim.navigation, sim.bip.position)).toBe(true);
    for (let step = 0; step < 100; step++) stepSimulation(sim, 1 / 20, STILL);
    expect(sim.bip.pose?.id).not.toBe(seat.id);
  });

  it('gets up when it is called, and when real work or a conversation holds it', () => {
    const called = settle();
    callBip(called);
    stepSimulation(called, 1 / 20, STILL);
    expect(called.bip.pose).toBeNull();
    expect(called.life.seat).toBeNull();
    const held = settle();
    held.bipInteractionHeld = true;
    stepSimulation(held, 1 / 20, STILL);
    expect(held.bip.pose).toBeNull();
    // Thinking is done wherever LIA is: it keeps its seat while it works.
    const working = settle();
    const seat = working.bip.pose;
    working.bipBusy = true;
    for (let step = 0; step < 100; step++) stepSimulation(working, 1 / 20, STILL);
    expect(working.bip.pose).toBe(seat);
  });

  it('rests under the stars at night and never on a day bed after dark', () => {
    const night: Ambience = { phase: 'night', weather: 'neutral', sunny: false };
    const rests = new Set<string>();
    for (const seed of [21, 22, 23, 24, 25, 26]) {
      const sim = fresh(seed, night);
      for (let step = 0; step < 20 * 900; step++) {
        stepSimulation(sim, 1 / 20, STILL);
        if (sim.bip.pose && sim.life.haunt) rests.add(sim.life.haunt);
      }
    }
    expect(rests.has('lounger')).toBe(false);
    expect(rests.has('clouds')).toBe(false);
    expect(rests.size).toBeGreaterThan(0);
  });
});

describe("LIA's remarks", () => {
  it('has every declared line in the six languages, and no orphan line', () => {
    for (const [lang, locale] of Object.entries(LOCALES)) {
      const lines = locale.world.lia_life;
      expect(Object.keys(lines.haunts).sort(), lang).toEqual(
        LIA_HAUNTS.map(haunt => haunt.id).sort()
      );
      expect(Object.keys(lines.moods).sort(), lang).toEqual(Object.keys(LIA_MOODS).sort());
      expect(Object.keys(lines.reactions).sort(), lang).toEqual(Object.keys(LIA_REACTIONS).sort());
      for (const [reaction, { lines: count }] of Object.entries(LIA_REACTIONS)) {
        const said: Record<string, string> =
          lines.reactions[reaction as keyof typeof lines.reactions];
        expect(Object.keys(said), lang + ':' + reaction).toEqual(
          Array.from({ length: count }, (_, index) => String(index))
        );
        for (const text of Object.values(said)) {
          expect(text.trim().length, lang + ':' + reaction).toBeGreaterThan(4);
          expect(Array.from(text).length, lang + ':' + reaction).toBeLessThanOrEqual(110);
        }
      }
      for (const haunt of LIA_HAUNTS) {
        const said: Record<string, string> = lines.haunts[haunt.id as keyof typeof lines.haunts];
        expect(Object.keys(said), lang + ':' + haunt.id).toEqual(
          Array.from({ length: haunt.lines }, (_, index) => String(index))
        );
        for (const text of Object.values(said)) {
          expect(text.trim().length, lang + ':' + haunt.id).toBeGreaterThan(4);
          // A remark fits the bubble's four lines: it is a thought, not a speech.
          expect(Array.from(text).length, lang + ':' + haunt.id).toBeLessThanOrEqual(110);
        }
      }
      for (const [mood, count] of Object.entries(LIA_MOODS))
        expect(
          Object.keys(lines.moods[mood as keyof typeof lines.moods]),
          lang + ':' + mood
        ).toEqual(Array.from({ length: count }, (_, index) => String(index)));
    }
  });

  it('yields to every real notice and never brings LIA to its person', () => {
    const sim = createSimulation(WORLD);
    const speech = new WorldSpeech();
    expect(speech.muse('Too early.', 0)).toBe(false);
    speech.setActive(true);
    expect(speech.muse('   ', 0)).toBe(false);
    expect(speech.muse('A passing thought.', 0)).toBe(true);
    // One remark at a time.
    expect(speech.muse('Another.', 10)).toBe(false);
    speech.advance(sim, 100, false);
    expect(sim.noticeFollowing).toBe(false);
    expect(speech.getSnapshot()).toHaveLength(1);
    expect(speech.getSnapshot()[0]).toMatchObject({ ambient: true, kind: 'lia', speaker: 'lia' });
    // It fades by itself, sooner than a notice and in proportion to its length.
    const until = speech.getSnapshot()[0].until;
    expect(until).toBeGreaterThan(3200);
    expect(until).toBeLessThan(7000);
    speech.advance(sim, until + 1, false);
    expect(speech.getSnapshot()).toEqual([]);
    // A waiting notice silences remarks until it has been delivered.
    const notice: Notification = {
      id: 'n1',
      type: 'proactive_discussion',
      content: 'A real notice',
      timestamp: new Date(1_000_000),
      read: false,
      target_id: 'thread',
      metadata: { message_id: 'm1' },
    };
    speech.proactive(notice, until + 2, 1_000_000);
    expect(speech.muse('Not now.', until + 3)).toBe(false);
    speech.advance(sim, until + 4, false);
    expect(sim.noticeFollowing).toBe(true);
  });

  it('is cut to a bounded length and refused while proactive speech is paused', () => {
    const speech = new WorldSpeech();
    speech.setActive(true);
    speech.setProactivePaused(true);
    expect(speech.muse('Hidden behind a panel.', 0)).toBe(false);
    speech.setProactivePaused(false);
    expect(speech.muse('x'.repeat(400), 0)).toBe(true);
    expect(speech.bubbles(1)[0].text).toHaveLength(160);
  });
});

describe("what crosses LIA's face", () => {
  it('feels something on arriving at most places, for a moment or for a whole rest', () => {
    const felt = new Map<string, { feeling: string; seconds: number; rest: number | null }>();
    let plain = 0;
    for (const seed of [1, 2, 3]) {
      const sim = fresh(seed);
      // Nobody walks up: a greeting would cross its face instead.
      sim.player.position = { x: 2.5, y: 2.5 };
      let staying = false;
      for (let step = 0; step < 20 * 900; step++) {
        stepSimulation(sim, 1 / 20, STILL);
        const arrived = sim.life.stage === 'staying' && !staying;
        staying = sim.life.stage === 'staying';
        const cue = sim.life.feel;
        if (!cue) continue;
        sim.life.feel = null;
        if (cue.feeling === 'plain') plain++;
        // What it feels on arriving; what crosses its face later in the stay is another matter.
        else if (arrived && sim.life.haunt)
          felt.set(sim.life.haunt, {
            ...cue,
            rest: sim.bip.pose ? sim.life.until - sim.time : null,
          });
      }
    }
    expect(felt.size).toBeGreaterThan(8);
    // It leaves every place with a plain face.
    expect(plain).toBeGreaterThan(felt.size);
    for (const [id, cue] of felt) {
      expect(LIA_FEELINGS, id).toContain(cue.feeling);
      expect(cue.feeling, id).toBe(LIA_HAUNTS.find(haunt => haunt.id === id)!.feels);
      // A rest is felt for as long as it lasts; anything else crosses the face and goes.
      if (cue.rest === null) expect(cue.seconds, id).toBe(5);
      else expect(cue.seconds, id).toBeCloseTo(cue.rest, 5);
    }
    expect([...felt.values()].some(cue => cue.rest !== null)).toBe(true);
    expect(new Set([...felt.values()].map(cue => cue.feeling)).size).toBeGreaterThan(3);
  });

  /** Live until LIA has settled somewhere, standing or at rest. */
  function settled(seed: number, resting: boolean): Simulation {
    const sim = fresh(seed);
    sim.player.position = { x: 2.5, y: 2.5 };
    for (let step = 0; step < 20 * 1200; step++) {
      stepSimulation(sim, 1 / 20, STILL);
      if (sim.life.stage === 'staying' && !!sim.bip.pose === resting) break;
    }
    expect(sim.life.stage).toBe('staying');
    expect(!!sim.bip.pose).toBe(resting);
    sim.life.feel = null;
    sim.life.quip = null;
    sim.life.spoke = -100;
    return sim;
  }

  it('notices a prank played within its sight: it turns, it feels, and it may say so', () => {
    const sim = settled(1, false);
    const lia = sim.bip.position;
    const at = { x: lia.x + 2, y: lia.y };
    noticeLia(sim, 'hive', at);
    expect(sim.life.feel).toEqual({ feeling: 'startled', seconds: 3.5 });
    expect(sim.life.attention).toEqual({ at, until: sim.time + 3 });
    expect(sim.bip.facing).toBe(0);
    expect(sim.life.quip).toMatch(/^reactions\.bees\.[01]$/);
    // It does not comment on everything: the next prank gets a look, not a word.
    sim.life.quip = null;
    noticeLia(sim, 'gnome', { x: lia.x, y: lia.y + 2 });
    expect(sim.life.feel).toEqual({ feeling: 'glad', seconds: 3.5 });
    expect(sim.bip.facing).toBe(1);
    expect(sim.life.quip).toBeNull();
  });

  it('sees nothing too far away, nothing while it works, and is left cold by a lamp', () => {
    const sim = settled(1, false);
    const lia = { ...sim.bip.position },
      facing = sim.bip.facing;
    const untouched = () => {
      expect(sim.life.feel).toBeNull();
      expect(sim.life.attention).toBeNull();
      expect(sim.life.quip).toBeNull();
      expect(sim.bip.facing).toBe(facing);
    };
    noticeLia(sim, 'hive', { x: lia.x + LIA_NOTICES_WITHIN + 0.5, y: lia.y });
    untouched();
    noticeLia(sim, 'lamp', { x: lia.x + 1, y: lia.y });
    untouched();
    sim.bipBusy = true;
    noticeLia(sim, 'hive', { x: lia.x + 1, y: lia.y });
    untouched();
  });

  it('keeps its seat when a prank is played beside it: only its eyes go there', () => {
    const sim = settled(2, true);
    const seat = sim.bip.pose,
      facing = sim.bip.facing;
    const at = { x: sim.bip.position.x - 2, y: sim.bip.position.y - 2 };
    noticeLia(sim, 'trunk', at);
    expect(sim.bip.pose).toBe(seat);
    expect(sim.bip.facing).toBe(facing);
    expect(sim.life.attention?.at).toEqual(at);
    expect(sim.life.feel?.feeling).toBe('startled');
  });

  it('taps the scenery it walks past and fiddles with what stands in reach, on no seed', () => {
    const taps: { kind: string; at: number }[] = [],
      fiddled: string[] = [];
    for (const seed of [1, 2, 3, 4]) {
      const sim = fresh(seed);
      sim.player.position = { x: 2.5, y: 2.5 };
      let last = -Infinity;
      for (let step = 0; step < 20 * 900; step++) {
        stepSimulation(sim, 1 / 20, STILL);
        const id = sim.life.play;
        sim.life.play = null;
        const prop = id ? WORLD.props.find(item => item.id === id) : undefined;
        // No haunt sets plain scenery off on arrival: a nudge is always LIA's own idea.
        if (!prop || cosmeticPropTarget(prop)?.action !== 'nudge') continue;
        const at = { x: prop.x + prop.width / 2, y: prop.y + prop.depth / 2 };
        const lia = sim.bip.position;
        const far = Math.hypot(at.x - lia.x, at.y - lia.y);
        // Always on its feet: a seated LIA keeps its hands to itself.
        expect(sim.bip.pose ?? null, prop.id).toBeNull();
        if (sim.life.stage === 'going') {
          // In passing: within arm's reach, never what already bends, never twice in a row.
          taps.push({ kind: prop.kind, at: sim.time });
          // Read after the step that carried LIA on: one stride past where it reached out.
          expect(far, prop.id).toBeLessThanOrEqual(TAP_REACH + WORLD.movement!.run / 20);
          expect(prop.kind in BRUSHES, prop.kind).toBe(false);
          expect(sim.time - last).toBeGreaterThanOrEqual(TAP_EVERY);
          last = sim.time;
          continue;
        }
        // Standing: it looks at what it pokes, and is rather pleased with itself.
        fiddled.push(prop.kind);
        expect(far, prop.id).toBeLessThan(FIDGET_REACH);
        expect(sim.life.stage).toBe('staying');
        expect(sim.bip.facing).toBe(facingFromMotion({ x: at.x - lia.x, y: at.y - lia.y }));
        expect(sim.life.feel).toEqual({ feeling: 'cheeky', seconds: 2.5 });
      }
    }
    expect(taps.length).toBeGreaterThan(12);
    expect(new Set(taps.map(tap => tap.kind)).size).toBeGreaterThan(2);
    expect(fiddled.length).toBeGreaterThan(0);
  });

  it('lives the same day whatever it taps: the same seed visits the same places in the same order', () => {
    const visits = (seed: number) => live(fresh(seed), 500).visits;
    expect(visits(5)).toEqual(visits(5));
    expect(visits(5).length).toBeGreaterThan(8);
  });

  it('has a face and a line count for every reaction, in the vocabulary of its feelings', () => {
    for (const [reaction, { feels, lines }] of Object.entries(LIA_REACTIONS)) {
      expect(LIA_FEELINGS, reaction).toContain(feels);
      expect(lines, reaction).toBeGreaterThan(0);
    }
    for (const haunt of LIA_HAUNTS)
      if (haunt.feels) expect(LIA_FEELINGS, haunt.id).toContain(haunt.feels);
  });
});
