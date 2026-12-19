/** What the writer asks of whoever paints a 3D companion, alive or still. */
import type { Moment } from './composer';

export interface Painter {
  /**
   * Show one frame of the rig. Answers whether something in it travels on its own, too fast
   * to be sampled now and then: the shared clock then gives every frame.
   */
  paint(moment: Moment): boolean;
  setVisible(visible: boolean): void;
  setReducedMotion(reduced: boolean): void;
  /** The size of one em, in CSS pixels. */
  resize(fontSize: number): void;
  dispose(): void;
}

/**
 * A painter that is still on its way: its code and its shapes are only fetched by a page
 * that shows a 3D companion. What was asked meanwhile is remembered, not queued: the first
 * picture is the present one.
 */
export function deferredPainter(load: () => Promise<Painter>): Painter {
  let painter: Painter | null = null,
    disposed = false;
  let moment: Moment | null = null,
    visible: boolean | null = null,
    reduced: boolean | null = null,
    fontSize: number | null = null;
  load().then(
    ready => {
      if (disposed) {
        ready.dispose();
        return;
      }
      painter = ready;
      if (fontSize !== null) ready.resize(fontSize);
      if (reduced !== null) ready.setReducedMotion(reduced);
      if (visible !== null) ready.setVisible(visible);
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
      return painter?.paint(next) ?? false;
    },
    setVisible(next) {
      visible = next;
      painter?.setVisible(next);
    },
    setReducedMotion(next) {
      reduced = next;
      painter?.setReducedMotion(next);
    },
    resize(next) {
      fontSize = next;
      painter?.resize(next);
    },
    dispose() {
      disposed = true;
      painter?.dispose();
      painter = null;
    },
  };
}
