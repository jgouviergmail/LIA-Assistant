/**
 * The life of the floating companion: the scenes it plays by itself, what it does when
 * something happens, and the person's hand on it.
 *
 * This is the adapter: it reads the page (the stores, the pointer, the window) and tells the
 * theatre. What is worth playing is the director's business (`theatre/director.ts`), and what it
 * looks like the scenes'. It owns no clock: the painter steps it once for each picture.
 */
import type { BodyBox, BodyViewport } from '../body-motion-geometry';
import { closenessOf } from '../liveliness';
import type { EyeRig } from '../rig/runtime';
import { recentActivity } from '../activity';
import { useEyesSignalsStore } from '@/stores/eyesSignalsStore';
import { useEyesWidgetStore } from '@/stores/eyesWidgetStore';
import { leaves, settledIn, welcomeOf } from './stage-door';
import { bindTouch } from './touch';
import type { Theatre } from './theatre';
import {
  createDirector,
  createPlaybill,
  goesOn,
  type Cue,
  type Occasion,
  type Room,
} from './theatre/director';
import type { Gesture } from './theatre/hand';
import { SCENES } from './theatre/repertoire';

export interface Life {
  /** Before each picture: what begins, what is cut. */
  step(elapsedMs: number): void;
  /** One of the rig's little scenes is due: whether one of these is played instead. */
  takesTurn(): boolean;
  setRoom(box: BodyBox, viewport: BodyViewport): void;
  setVisible(visible: boolean): void;
  told(what: Gesture): void;
  dispose(): void;
}

export interface LifeStage {
  readonly root: HTMLElement;
  readonly rig: Pick<EyeRig, 'situation'>;
  readonly theatre: Theatre;
  /** Whether everything a scene brings on stage is here; it is asked for when it is not. */
  readonly ready: () => boolean;
  /** The person asked for less motion: it plays nothing. */
  readonly still: () => boolean;
  /** Whose life it is, for the next page (`stage-door.ts`). */
  readonly name: string;
  /** Where it stands, when the page has already said it. */
  readonly at: readonly [BodyBox, BodyViewport] | null;
  readonly random?: () => number;
}

/** It looks around for a moment before it greets someone, and gives up if they are busy. */
const GREETS_AFTER = 1.1,
  GREETS_BEFORE = 12;
/** Who comes back after this long, in seconds, finds it doing something of its own. */
const AWAY_LONG_ENOUGH = 60;
/** The scenes' own things are fetched once the page has had time for itself, in seconds; for a
 * companion that plays none by itself, once a hand is on it. */
const FETCHES_AFTER = 4;
/** How much a caress, then a hand given, count; and how often a caress may. */
const KINDNESS = { stroke: 1, hand: 3 } as const;
const CARESS_APART = 20;
/** What it plays before the scenes' own things are here. */
const BARE: ReadonlySet<Occasion> = new Set(['arrives', 'greets']);

const NO_ROOM: Room = { left: 0, right: 0, above: 0, em: 0 };
/** The window around the middle of its frame, in em. */
function roomOf({ left, top, width, height, fontSize: em }: BodyBox, window_: BodyViewport): Room {
  const x = left + width / 2;
  return {
    left: (x - window_.left) / em,
    right: (window_.left + window_.width - x) / em,
    above: (top + height / 2 - window_.top) / em,
    em,
  };
}

/** What was played lately, for the whole visit: a page navigation starts nothing over. */
const playbill = createPlaybill();

export function bindLife(stage: LifeStage): Life {
  const { root, rig, theatre, ready, still, name, random = Math.random } = stage;
  const { hand, player } = theatre;
  const director = createDirector({
    anatomy: theatre.actor.anatomy,
    random,
    liveliness: () => useEyesWidgetStore.getState().liveliness,
    closeness: () => closenessOf(useEyesWidgetStore.getState().bond),
    playbill,
  });
  let box: BodyBox | null = stage.at?.[0] ?? null,
    room = stage.at ? roomOf(...stage.at) : NO_ROOM;
  let now = 0,
    hiddenAt: number | null = null,
    caressedAt = -Infinity;
  let playing: Cue | null = null,
    begunAt = 0;
  const welcome = welcomeOf(name);
  let greets = welcome === 'greets';

  /** The page says what it plays, as it says everything a companion does; the rig's own little
   * scenes are in `data-scene` (`useEyesRig.ts`). */
  const playsNow = (cue: Cue | null) => {
    playing = cue;
    if (cue) root.dataset.plays = cue.name;
    else delete root.dataset.plays;
  };
  const begin = (cue: Cue | null): boolean => {
    if (!cue) return false;
    playsNow(cue);
    begunAt = now;
    theatre.play(SCENES[cue.name], cue.mirrored);
    return true;
  };
  /** Something happened: it is played now, or never. */
  const happens = (occasion: Occasion): boolean => {
    if (still() || !director.heeds(occasion)) return false;
    if (!BARE.has(occasion) && !ready()) return false;
    return begin(director.cue(occasion, room, performance.now() / 1000));
  };
  const cut = () => {
    playsNow(null);
    theatre.stop();
  };
  const kind = (by: number) => useEyesWidgetStore.getState().growKinder(by);

  /** A person notices who notices them: once, when nobody is busy. */
  const greeting = () => {
    if (!greets || now < GREETS_AFTER) return;
    const situation = rig.situation();
    if (situation.taken && now < GREETS_BEFORE) return;
    greets = false;
    settledIn(name);
    if (!situation.taken) happens('greets');
  };

  /** What the page now does with its face may end what it was playing. */
  const watch = () => {
    if (playing && !player.scene) playsNow(null);
    if (playing && !goesOn(playing.occasion, rig.situation(), now - begunAt)) cut();
  };

  const touch = bindTouch(root.closest<HTMLElement>('.lia-eyes-widget') ?? root, () => box, {
    hover: at => hand.hover(player.scene ? null : at, performance.now() / 1000),
    press(at) {
      if (theatre.offers(at)) {
        kind(KINDNESS.hand);
        if (playing) begin({ ...playing, name: 'met', occasion: 'met' });
        return;
      }
      // it keeps sulking, whatever one does, until one picks it up
      if (playing?.occasion === 'sulk' || !hand.touches(at)) return;
      if (playing) cut();
      ready();
      hand.press(at);
    },
    release: () => hand.release(),
    carry(speed) {
      if (playing) cut();
      hand.carry(speed);
    },
    drop: () => hand.drop(),
  });

  const stopSignals = useEyesSignalsStore.subscribe((state, before) => {
    if (state.turnOpen && !before.turnOpen) happens('sent');
    const { completedAnswerId, lastActivity } = state;
    if (completedAnswerId === null || completedAnswerId === before.completedAnswerId) return;
    if (recentActivity(lastActivity, Date.now())?.accomplished) happens('accomplished');
  });

  if (welcome === 'arrives') {
    settledIn(name);
    happens('arrives');
  }

  return {
    step(elapsedMs) {
      now += elapsedMs / 1000;
      if (now > FETCHES_AFTER && director.heeds('turn')) ready();
      greeting();
      watch();
    },
    takesTurn: () => !hand.busy && !player.scene && happens('turn'),
    setRoom(next, viewport) {
      box = next;
      room = roomOf(next, viewport);
    },
    setVisible(visible) {
      if (!visible) {
        hiddenAt ??= performance.now();
        // nobody comes back to the middle of a story
        if (player.scene) cut();
        return;
      }
      const away = hiddenAt === null ? 0 : (performance.now() - hiddenAt) / 1000;
      hiddenAt = null;
      if (away > AWAY_LONG_ENOUGH && !rig.situation().taken) happens('returned');
    },
    told(what) {
      if (what === 'sulk') happens('sulk');
      if (what !== 'stroke' || now - caressedAt < CARESS_APART) return;
      caressedAt = now;
      kind(KINDNESS.stroke);
    },
    dispose() {
      playsNow(null);
      touch();
      stopSignals();
      leaves(!useEyesWidgetStore.getState().visible);
    },
  };
}
