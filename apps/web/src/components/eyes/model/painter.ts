/** What the writer asks of whoever paints a 3D companion, alive or still. */
import type { BodyBox, BodyViewport } from '../body-motion-geometry';
import type { EyeExpression } from '../expression-engine';
import type { Moment } from './composer';
import type { Footing } from './theatre/actor';

/** What one picture shows, as far as the page and the rig need to know. */
export interface Shown {
  /** Something in it travels on its own, too fast to be sampled now and then: the shared
   * clock then gives every frame. */
  readonly quick: boolean;
  /** Where its feet are: the page draws the shade there. */
  readonly footing: Footing;
  /** The face one of its scenes, or the person's hand, gives it; `null` when nobody does. */
  readonly face: EyeExpression | null;
}

/** Standing at its place, as its still picture does. */
export const AT_ITS_PLACE: Shown = {
  quick: false,
  footing: { x: 0, high: 0, wide: 1 },
  face: null,
};

export interface Painter {
  /** Show one frame of the rig. */
  paint(moment: Moment): Shown;
  setVisible(visible: boolean): void;
  setReducedMotion(reduced: boolean): void;
  /** The size of one em, in CSS pixels. */
  resize(fontSize: number): void;
  /** Where the companion stands in the window: a scene needs room, a pointer needs a place. */
  setRoom(box: BodyBox, viewport: BodyViewport): void;
  /** One of the rig's little scenes is due: whether the companion plays one of its own. */
  takesTurn(): boolean;
  dispose(): void;
}

/**
 * A painter that is still on its way: its code and its shapes are only fetched by a page
 * that shows a 3D companion. What was asked meanwhile is remembered, not queued: the first
 * picture is the present one.
 *
 * The code arrives as a way to BUILD the painter, built only if the companion is still
 * there: a painter asks for its files the moment it exists, so one built for a companion
 * already gone would read them for nobody.
 */
export function deferredPainter(load: () => Promise<() => Painter>): Painter {
  let painter: Painter | null = null,
    disposed = false;
  let moment: Moment | null = null;
  /** The last thing asked of each kind. */
  const asked = new Map<string, (ready: Painter) => void>();
  const ask = (kind: string, act: (ready: Painter) => void) => {
    asked.set(kind, act);
    if (painter) act(painter);
  };
  load().then(
    build => {
      if (disposed) return;
      let ready: Painter;
      try {
        ready = build();
      } catch {
        // It could not start: the still picture is what this page shows.
        disposed = true;
        return;
      }
      painter = ready;
      for (const act of asked.values()) act(ready);
      if (moment) ready.paint(moment);
    },
    () => {
      // The code did not come: the still picture is what this page shows.
      disposed = true;
    }
  );
  return {
    paint(next) {
      moment = next;
      return painter?.paint(next) ?? AT_ITS_PLACE;
    },
    setVisible: next => ask('visible', ready => ready.setVisible(next)),
    setReducedMotion: next => ask('reduced', ready => ready.setReducedMotion(next)),
    resize: next => ask('size', ready => ready.resize(next)),
    setRoom: (box, viewport) => ask('room', ready => ready.setRoom(box, viewport)),
    takesTurn: () => painter?.takesTurn() ?? false,
    dispose() {
      disposed = true;
      painter?.dispose();
      painter = null;
    },
  };
}
