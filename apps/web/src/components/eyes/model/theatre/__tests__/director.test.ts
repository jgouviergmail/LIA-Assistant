/** Who decides what a companion plays: how often, where there is room, and what cuts it. */
import { describe, expect, it } from 'vitest';
import type { Liveliness } from '../../../liveliness';
import { NEUTRAL_CONTEXT } from '../../../rig/direction';
import type { RigSituation } from '../../../rig/runtime';
import {
  createDirector,
  createPlaybill,
  goesOn,
  sideFor,
  type Occasion,
  type Room,
} from '../director';
import { aloneWith, SCENES } from '../repertoire';

const WIDE: Room = { left: 6, right: 6, above: 6, em: 64 };

/** A repeatable source of draws. */
function draws(seed = 7) {
  let state = seed;
  return () => ((state = (state * 16807) % 2147483647) - 1) / 2147483646;
}
const direct = (
  liveliness: Liveliness,
  random: () => number = draws(),
  closeness = 0,
  playbill = createPlaybill()
) =>
  createDirector({
    anatomy: { name: 'bip' },
    random,
    liveliness: () => liveliness,
    closeness: () => closeness,
    playbill,
  });

describe('how often', () => {
  /** How many of two hundred quiet moments bring a scene. */
  const taken = (liveliness: Liveliness) => {
    const director = direct(liveliness);
    return Array.from({ length: 200 }, (_, i) => director.cue('turn', WIDE, i * 80)).filter(Boolean)
      .length;
  };

  it('follows the life the person wants it to have', () => {
    const [discreet, lively, theatrical] = [
      taken('discreet'),
      taken('lively'),
      taken('theatrical'),
    ];
    expect(discreet).toBe(0);
    expect(lively).toBeGreaterThan(50);
    expect(lively).toBeLessThan(110);
    expect(theatrical).toBeGreaterThan(130);
  });

  it('always takes the first quiet moment, once for the whole visit', () => {
    const never = () => 0.999;
    const playbill = createPlaybill();
    expect(direct('lively', never, 0, playbill).cue('turn', WIDE, 0)).not.toBeNull();
    // another page: the same evening
    expect(direct('lively', never, 0, playbill).cue('turn', WIDE, 90)).toBeNull();
    expect(direct('discreet', () => 0).cue('turn', WIDE, 0)).toBeNull();
  });

  it('never celebrates the same thing twice in a row', () => {
    const director = direct('theatrical', () => 0);
    expect(director.cue('sent', WIDE, 0)?.name).toBe('message');
    expect(director.cue('sent', WIDE, 30)).toBeNull();
    expect(director.cue('sent', WIDE, 200)?.name).toBe('message');
    expect(director.cue('accomplished', WIDE, 201)?.name).toBe('triumphs');
    expect(director.cue('accomplished', WIDE, 210)).toBeNull();
  });

  it('answers the person’s hand whatever the life chosen', () => {
    for (const liveliness of ['discreet', 'lively', 'theatrical'] as const)
      for (const occasion of ['sulk', 'met', 'arrives'] as const)
        expect(direct(liveliness, () => 0.99).cue(occasion, WIDE, 0)?.name).toBe(occasion);
  });
});

describe('what it plays alone', () => {
  it('is every scene of its body, its own more often, never one of the last three', () => {
    const director = direct('theatrical');
    const played: string[] = [];
    for (let i = 0; i < 2000; i += 1) {
      const cue = director.cue('turn', WIDE, i * 80);
      if (!cue) continue;
      expect(played.slice(-3)).not.toContain(cue.name);
      played.push(cue.name);
    }
    expect(new Set(played)).toEqual(new Set(aloneWith({ name: 'bip' })));
    const count = (name: string) => played.filter(one => one === name).length;
    expect(count('battery')).toBeGreaterThan(count('coffee'));
  });

  it('holds out its hand more often to a friend', () => {
    const offered = (closeness: number) => {
      const director = direct('theatrical', draws(3), closeness);
      return Array.from(
        { length: 1500 },
        (_, i) => director.cue('turn', WIDE, i * 80)?.name
      ).filter(name => name === 'offered').length;
    };
    expect(offered(1)).toBeGreaterThan(offered(0) * 1.4);
  });
});

describe('where there is room', () => {
  it('turns to the other side of the window, or gives up a story nobody would see', () => {
    const nearRight: Room = { ...WIDE, right: 1.6 },
      nearLeft: Room = { ...WIDE, left: 1.6 };
    expect(sideFor(SCENES.coffee, WIDE)).toBe(false);
    expect(sideFor(SCENES.coffee, nearRight)).toBe(true);
    expect(sideFor(SCENES.coffee, nearLeft)).toBe(false);
    expect(sideFor(SCENES.coffee, { ...WIDE, left: 1.5, right: 1.5 })).toBeNull();
    // its key is on one side only
    expect(sideFor(SCENES.rewind, nearRight)).toBeNull();
    // under the top of the window, nothing that comes from above
    expect(sideFor(SCENES.downpour, { ...WIDE, above: 1.6 })).toBeNull();
  });

  it('still has something to play at the edge of a telephone', () => {
    const corner: Room = { left: 4.4, right: 1.7, above: 8, em: 64 };
    const director = direct('theatrical');
    const cues = Array.from({ length: 300 }, (_, i) => director.cue('turn', corner, i * 80));
    const names = new Set(cues.flatMap(cue => (cue ? [cue.name] : [])));
    expect(names.size).toBeGreaterThanOrEqual(6);
    expect(cues.some(cue => cue?.mirrored)).toBe(true);
  });

  it('tells no story with small things to a small companion, and still greets', () => {
    const small: Room = { ...WIDE, em: 20 };
    const director = direct('theatrical', () => 0);
    for (const occasion of ['turn', 'sent', 'returned'] as const)
      expect(director.cue(occasion, small, 0)).toBeNull();
    expect(director.cue('greets', small, 0)?.name).toBe('waves');
  });
});

describe('what cuts it', () => {
  const now = (
    expression: RigSituation['expression'],
    context: Partial<RigSituation['context']> = {}
  ): RigSituation => {
    const whole = { ...NEUTRAL_CONTEXT, ...context };
    return {
      expression,
      taken: Boolean(whole.activity) || whole.responding || whole.attending,
      context: whole,
    };
  };
  const typing = now('attentive', { attending: true });

  it('a scene it began by itself ends when LIA is needed, or when it falls asleep', () => {
    expect(goesOn('turn', now('neutral'), 3)).toBe(true);
    expect(goesOn('turn', typing, 3)).toBe(false);
    expect(goesOn('turn', now('neutral', { activity: 'reading' }), 3)).toBe(false);
    expect(goesOn('turn', now('sleepy'), 3)).toBe(false);
  });

  it('what the person brought about wakes it up, and gives way to work too', () => {
    for (const occasion of ['greets', 'arrives', 'sulk', 'met', 'returned'] satisfies Occasion[]) {
      expect(goesOn(occasion, now('sleepy'), 1)).toBe(true);
      expect(goesOn(occasion, typing, 1)).toBe(false);
    }
  });

  it('a message is put away while LIA thinks, until the answer is written', () => {
    const waiting = (expression: RigSituation['expression']) =>
      now(expression, { attending: true });
    expect(goesOn('sent', waiting('attentive'), 0.4), 'just sent').toBe(true);
    expect(goesOn('sent', waiting('thinking'), 2)).toBe(true);
    expect(goesOn('sent', waiting('searching'), 4)).toBe(true);
    expect(goesOn('sent', waiting('attentive'), 4), 'the answer comes').toBe(false);
    expect(goesOn('sent', waiting('question'), 4)).toBe(false);
  });

  it('a success is celebrated over the answer, and not over the next message', () => {
    expect(goesOn('accomplished', now('joy', { responding: true }), 1)).toBe(true);
    expect(goesOn('accomplished', typing, 1)).toBe(false);
  });
});
