/**
 * What the rig needs of whoever shows a face.
 *
 * Two writers exist: `apply.ts` draws the native skins and the drawn companions with HTML,
 * SVG and a relief; `model/writer.ts` hands the same frames to a real 3D model. The rig
 * knows neither: it computes the channels, and the writer is the only one to touch the page.
 */
import type { BodyBox, BodyViewport } from '../body-motion-geometry';
import type { ChannelValues } from './channels';
import type { EyeRig } from './runtime';

export interface RigWriter {
  /**
   * Show a frame. `elapsedMs` is the time it carries on the shared clock (none for a
   * repaint). Answers whether something it draws travels on its own, too fast to be sampled
   * now and then: the clock then gives it every frame.
   */
  write(values: Readonly<ChannelValues>, elapsedMs?: number): boolean;
  setBodyFrame(box: BodyBox, viewport: BodyViewport): void;
  /** The page shows the face, or does not. */
  setVisible(visible: boolean): void;
  setReducedMotion(reduced: boolean): void;
  /** One of the rig's little scenes is due. Answers true when whoever shows the face plays
   * one of its own instead: there is one clock for both. */
  takesTurn?(): boolean;
  /** Forget what was written: the next `write` says everything again. */
  reset(): void;
  /** Release the renderer's references; a disposed writer cannot paint. */
  dispose(): void;
}

/** The rig is handed over for what a writer may ask of it: the face it lends to its own
 * scenes (`EyeRig.lendFace`), and what the page is doing (`EyeRig.situation`). */
export type CreateRigWriter = (element: HTMLElement, rig?: EyeRig) => RigWriter;
