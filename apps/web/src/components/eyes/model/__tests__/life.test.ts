/**
 * The life of the floating companion, read on the page: the pointer told to the model, what
 * happens in LIA, what it remembers from one page to the next.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { Activity } from '../../activity';
import type { BodyBox, BodyViewport } from '../../body-motion-geometry';
import { NEUTRAL_CONTEXT } from '../../rig/direction';
import { restChannelValues } from '../../rig/channels';
import type { RigSituation } from '../../rig/runtime';
import { createDrawList } from '../scene/draws';
import { bindLife, type Life } from '../life';
import { forgetStageDoor, leaves, settledIn, welcomeOf } from '../stage-door';
import { createTheatre, type Theatre } from '../theatre';
import type { Gesture } from '../theatre/hand';
import { SCENES, type SceneName } from '../theatre/repertoire';
import { inModel } from '../touch';
import { bodyOf } from './published';
import { useEyesSignalsStore } from '@/stores/eyesSignalsStore';
import { useEyesWidgetStore } from '@/stores/eyesWidgetStore';

const BOX: BodyBox = { left: 500, top: 300, width: 166, height: 166, fontSize: 64 };
const WINDOW: BodyViewport = { left: 0, top: 0, width: 1280, height: 800 };
const FRAME = 1 / 60;

const body = bodyOf({ character: 'bip3d', variant: 'male' });
let open: { life: Life; host: HTMLElement }[] = [];

/** A companion on a page, its frames in the test's hands. */
function living({
  name = 'bip3d/male',
  random = () => 0,
  ready = () => true,
  still = () => false,
}: {
  name?: string;
  random?: () => number;
  ready?: () => boolean;
  still?: () => boolean;
} = {}) {
  const host = document.createElement('div');
  host.className = 'lia-eyes-widget';
  host.tabIndex = 0;
  const root = document.createElement('span');
  host.append(root);
  document.body.append(host);
  let situation: RigSituation = { expression: 'neutral', taken: false, context: NEUTRAL_CONTEXT };
  let life: Life | null = null;
  const told: Gesture[] = [];
  const theatre: Theatre = createTheatre(body, createDrawList(), what => {
    told.push(what);
    life?.told(what);
  });
  life = bindLife({
    root,
    rig: { situation: () => situation },
    theatre,
    ready,
    still,
    name,
    at: [BOX, WINDOW],
    random,
  });
  const bound = life;
  open.push({ life: bound, host });
  const run = (seconds: number) => {
    for (let t = 0; t < seconds; t += FRAME) {
      bound.step(FRAME * 1000);
      theatre.step({
        values: restChannelValues(),
        travel: { x: 0, y: 0, roll: 0, sx: 1, sy: 1 },
        dt: FRAME,
      });
    }
  };
  const plays = (): SceneName | null => {
    const found = Object.entries(SCENES).find(([, scene]) => scene === theatre.player.scene);
    return found ? (found[0] as SceneName) : null;
  };
  const at = (x: number, y: number) => ({ clientX: 583 + x, clientY: 383 + y, pointerId: 1 });
  const pointer = (type: string, x: number, y: number, more: PointerEventInit = {}) =>
    host.dispatchEvent(
      new PointerEvent(type, {
        bubbles: true,
        button: 0,
        pointerType: 'mouse',
        ...at(x, y),
        ...more,
      })
    );
  return {
    host,
    life: bound,
    theatre,
    told,
    run,
    plays,
    says: () => root.dataset.plays,
    pointer,
    poke(x = 10, y = -20) {
      pointer('pointerdown', x, y);
      pointer('pointerup', x, y);
    },
    becomes(next: Partial<RigSituation>) {
      situation = { ...situation, ...next };
    },
  };
}
const activity = (over: Partial<Activity>): Activity => ({
  version: 1,
  run_id: 'run',
  invocation_id: 'one',
  family: 'communicating',
  intent: 'act',
  phase: 'finished',
  outcome: 'succeeded',
  ...over,
});

beforeEach(() => {
  forgetStageDoor();
  settledIn('bip3d/male');
  localStorage.clear();
  useEyesWidgetStore.setState({ liveliness: 'theatrical', bond: { kindness: 0 }, visible: true });
  useEyesSignalsStore.getState().reset();
});
afterEach(() => {
  for (const { life, host } of open) {
    life.dispose();
    host.remove();
  }
  open = [];
  vi.restoreAllMocks();
});

describe('how it begins', () => {
  it('greets who opens the page, once, when they are not busy', () => {
    forgetStageDoor();
    const first = living();
    expect(first.plays()).toBeNull();
    first.becomes({ taken: true });
    first.run(2);
    expect(first.plays()).toBeNull();
    first.becomes({ taken: false });
    first.run(0.1);
    expect(first.plays()).toBe('waves');
    expect(first.says()).toBe('waves');
    first.run(6);
    expect(first.plays()).toBeNull();
    expect(first.says(), 'it is over').toBeUndefined();
    const next = living();
    next.run(2);
    expect(next.plays(), 'another page is no second hello').toBeNull();
  });

  it('comes in by itself when it was just chosen, or unfolded', () => {
    const chosen = living({ name: 'oscar3d/female' });
    expect(chosen.plays()).toBe('arrives');
    useEyesWidgetStore.setState({ visible: false });
    chosen.life.dispose();
    open = open.filter(one => one.life !== chosen.life);
    useEyesWidgetStore.setState({ visible: true });
    expect(living({ name: 'oscar3d/female' }).plays()).toBe('arrives');
  });

  it('the stage door tells an entrance from a navigation', () => {
    forgetStageDoor();
    expect(welcomeOf('a')).toBe('greets');
    settledIn('a');
    expect(welcomeOf('a')).toBe('stays');
    expect(welcomeOf('b')).toBe('arrives');
    leaves(false);
    expect(welcomeOf('a')).toBe('stays');
    leaves(true);
    expect(welcomeOf('a')).toBe('arrives');
  });
});

describe('what it plays', () => {
  it('takes a turn of the rig when it has a scene to play, and lets go of it when it is needed', () => {
    const { life, plays, says, run, becomes } = living();
    expect(life.takesTurn()).toBe(true);
    const scene = plays();
    expect(scene).not.toBeNull();
    expect(life.takesTurn(), 'one scene at a time').toBe(false);
    run(0.5);
    expect(plays()).toBe(scene);
    expect(says(), 'the page says what it plays').toBe(scene);
    becomes({ taken: true });
    run(0.05);
    expect(plays()).toBeNull();
    expect(says()).toBeUndefined();
  });

  it('plays nothing that uses things before they are here', () => {
    let here = false;
    const ready = vi.fn(() => here);
    const { life } = living({ ready });
    expect(life.takesTurn()).toBe(false);
    here = true;
    expect(life.takesTurn()).toBe(true);
  });

  it('fetches its things when it will have a use for them, and not before', () => {
    const ready = vi.fn(() => true);
    const { run } = living({ ready });
    run(3.5);
    expect(ready, 'the page first').not.toHaveBeenCalled();
    run(1);
    expect(ready).toHaveBeenCalled();
    useEyesWidgetStore.setState({ liveliness: 'discreet' });
    const asked = vi.fn(() => true);
    const discreet = living({ ready: asked });
    discreet.run(8);
    expect(discreet.life.takesTurn()).toBe(false);
    useEyesSignalsStore.getState().beginTurn('a');
    expect(asked, 'it plays nothing by itself').not.toHaveBeenCalled();
    discreet.poke();
    expect(asked, 'a fifth poke would bring a flower').toHaveBeenCalled();
  });

  it('leaves every turn to the rig for who wants it discreet', () => {
    useEyesWidgetStore.setState({ liveliness: 'discreet' });
    expect(living().life.takesTurn()).toBe(false);
  });

  it('plays nothing, whatever happens, for who has just asked for less motion', () => {
    let quiet = false;
    const { life, plays, says } = living({ still: () => quiet });
    quiet = true;
    expect(life.takesTurn()).toBe(false);
    useEyesSignalsStore.getState().beginTurn('a');
    expect(plays()).toBeNull();
    expect(says(), 'nor says that it plays').toBeUndefined();
    quiet = false;
    expect(life.takesTurn()).toBe(true);
  });

  it('puts a message away when one is sent, and celebrates only what was really done', () => {
    const { plays, run, becomes } = living();
    const signals = useEyesSignalsStore.getState;
    signals().beginTurn('a');
    expect(plays()).toBe('message');
    becomes({ expression: 'thinking', taken: true });
    run(2);
    expect(plays(), 'while LIA thinks').toBe('message');
    becomes({ expression: 'attentive' });
    run(0.05);
    expect(plays(), 'the answer is being written').toBeNull();

    signals().recordActivity(activity({ intent: 'read' }), 'a', false);
    signals().completeTurn('a');
    expect(plays(), 'a reading is no triumph').toBeNull();
    signals().beginTurn('b');
    signals().recordActivity(activity({}), 'b', false);
    becomes({ expression: 'joy', taken: true });
    signals().completeTurn('b');
    expect(plays()).toBe('triumphs');
  });

  it('is caught dancing by who comes back after a while, never in the middle of a story', () => {
    let now = 1_000_000;
    vi.spyOn(performance, 'now').mockImplementation(() => now);
    const { life, plays } = living();
    life.takesTurn();
    expect(plays()).not.toBeNull();
    life.setVisible(false);
    expect(plays()).toBeNull();
    now += 20_000;
    life.setVisible(true);
    expect(plays(), 'a glance elsewhere is no absence').toBeNull();
    life.setVisible(false);
    now += 90_000;
    life.setVisible(true);
    expect(plays()).toBe('caught');
  });
});

describe('the person’s hand, on the page', () => {
  it('is told where it is, as the model counts', () => {
    const middle = inModel(BOX, 583, 383);
    expect(middle.x).toBeCloseTo(0, 6);
    expect(middle.high).toBeCloseTo(1.14 / 0.97, 5);
    expect(inModel(BOX, 583 + 62.08, 383).x).toBeCloseTo(1, 5);
    expect(inModel(BOX, 583, 383 - 62.08).high - middle.high).toBeCloseTo(1, 5);
  });

  it('pokes with a press that does not travel, carries with one that does', () => {
    const { poke, told, pointer, run, theatre } = living();
    poke();
    run(0.1);
    expect(told).toEqual(['poke']);
    expect(theatre.face).toBe('joy');
    pointer('pointerdown', 0, 0);
    pointer('pointermove', 2, 1);
    expect(told).toEqual(['poke']);
    pointer('pointermove', 60, 1);
    expect(told).toEqual(['poke', 'lift']);
    pointer('pointerup', 60, 1);
    run(1);
    expect(told).toEqual(['poke', 'lift', 'land']);
  });

  it('is not the hand that presses a button of its toolbar, nor the one that scrolls by', () => {
    const { host, told, pointer } = living();
    const button = document.createElement('button');
    host.append(button);
    button.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true, button: 0 }));
    pointer('pointerup', 0, 0);
    pointer('pointerdown', 10, -20);
    pointer('pointercancel', 10, -20);
    expect(told).toEqual([]);
  });

  it('pokes from the keyboard too, and keeps the page still', () => {
    const { host, told } = living();
    const space = new KeyboardEvent('keydown', { key: ' ', cancelable: true, bubbles: true });
    host.dispatchEvent(space);
    expect(space.defaultPrevented).toBe(true);
    expect(told).toEqual(['poke']);
    host.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowLeft', bubbles: true }));
    expect(told).toEqual(['poke']);
  });

  it('cuts a story, sets off a sulk at the fifth poke, and cannot console it by poking', () => {
    const { life, plays, poke, run, told, pointer } = living();
    life.takesTurn();
    poke();
    expect(plays()).toBeNull();
    for (let i = 0; i < 4; i += 1) {
      run(0.5);
      poke();
    }
    expect(told.at(-1)).toBe('sulk');
    expect(plays()).toBe('sulk');
    run(0.5);
    poke();
    expect(plays()).toBe('sulk');
    expect(told.at(-1)).toBe('sulk');
    pointer('pointerdown', 0, 0);
    pointer('pointermove', 40, 0);
    expect(plays(), 'picked up, it forgets').toBeNull();
  });

  it('that meets the one it holds out is remembered as a kindness', () => {
    const { theatre, life, run, poke, plays } = living({ random: () => 0.999 });
    // the last of the shared scenes: it holds out its hand
    theatre.play(SCENES.offered);
    run(1.4);
    poke(0, -20);
    expect(useEyesWidgetStore.getState().bond.kindness).toBe(3);
    expect(plays()).toBe('offered');
    life.dispose();
  });

  it('that strokes is remembered too, once in a while', () => {
    const { life } = living();
    life.told('stroke');
    life.told('stroke');
    expect(useEyesWidgetStore.getState().bond.kindness).toBe(1);
    life.step(25_000);
    life.told('stroke');
    expect(useEyesWidgetStore.getState().bond.kindness).toBe(2);
  });

  it('is heard no more once the companion has left', () => {
    const { life, poke, told } = living();
    life.dispose();
    poke();
    useEyesSignalsStore.getState().beginTurn('z');
    expect(told).toEqual([]);
  });
});
