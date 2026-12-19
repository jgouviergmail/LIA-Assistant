/**
 * The writer of every face drawn by the page: the only place that touches the DOM for the
 * native skins and the drawn companions (a 3D model has its own, `model/writer.ts`).
 *
 * Each frame it pushes the channel values onto the root element as `--rig-*` custom
 * properties (`channel-publisher.ts`), projects the mouth and the brows, and hands the body
 * to its relief.
 */

import { CHANNEL_KEYS, type ChannelValues, type EyeSide } from '@/components/eyes/rig/channels';
import {
  browPath,
  mouthPath,
  sculptedBrowPath,
  sculptedMouthContours,
  SVG_CHANNELS,
} from './face-geometry';
import { strokeContours } from './stroke-geometry';
import { BODY_STAGE_CHANNELS, createBodyStageWriter } from './body-stage-writer';
import { createAmbientPropWriter } from './ambient-prop-writer';
import { createChannelPublisher } from './channel-publisher';
import { createVolumeSurfaceWriter } from '../volume/volume-writer';
import { setBodyVolumeReducedMotion, setBodyVolumeVisibility } from '../volume/volume-binding';
import type { RigWriter } from './writer';

/** The stage writes its own channels, projected on the ground and held in the window. */
const PUBLISHED = CHANNEL_KEYS.filter(
  key => !(BODY_STAGE_CHANNELS as readonly string[]).includes(key)
);

function browShape(path: SVGPathElement | null): string {
  return path?.dataset.rigBrowShape ?? '';
}

function projectBrow(values: Readonly<ChannelValues>, path: SVGPathElement | null, side: EyeSide) {
  return (browShape(path) === 'sculpted' ? sculptedBrowPath : browPath)(values, side);
}

/** Stroke skins have their own SVG paint and cache, independent of the facial ribbons. */
function createStrokeWriter(root: HTMLElement) {
  const strokes = (['L', 'R'] as const).map(side => ({
    side,
    upper: root.querySelector<SVGPathElement>(`[data-rig-stroke="${side}"]`),
    lower: root.querySelector<SVGPathElement>(`[data-rig-ring="${side}"]`),
    contour: '',
    width: '',
    opacity: '',
  }));
  return {
    reset() {
      for (const stroke of strokes) stroke.contour = stroke.width = stroke.opacity = '';
    },
    write(values: Readonly<ChannelValues>) {
      if (root.dataset.style !== 'traits' && root.dataset.style !== 'anneaux') return;
      for (const drawnStroke of strokes) {
        const stroke = strokeContours(values, drawnStroke.side);
        const width = String(stroke.width);
        const opacity = String(stroke.lowerOpacity);
        if (drawnStroke.contour !== stroke.upper) {
          drawnStroke.upper?.setAttribute('d', stroke.upper);
          drawnStroke.contour = stroke.upper;
        }
        if (drawnStroke.width !== width) {
          drawnStroke.upper?.setAttribute('stroke-width', width);
          drawnStroke.lower?.setAttribute('stroke-width', width);
          drawnStroke.width = width;
        }
        if (drawnStroke.opacity !== opacity) {
          drawnStroke.lower?.setAttribute('opacity', opacity);
          drawnStroke.opacity = opacity;
        }
      }
    },
  };
}

function createFaceWriter(root: HTMLElement) {
  const strokeWriter = createStrokeWriter(root);
  const paths = [
    root.querySelector<SVGPathElement>('[data-rig-mouth]'),
    root.querySelector<SVGPathElement>('[data-rig-brow="L"]'),
    root.querySelector<SVGPathElement>('[data-rig-brow="R"]'),
    root.querySelector<SVGPathElement>('[data-rig-mouth-teeth]'),
    root.querySelector<SVGPathElement>('[data-rig-mouth-tongue]'),
  ];
  const previous = new Float64Array(SVG_CHANNELS.length).fill(NaN);
  const drawn = new Array<string | undefined>(paths.length);
  let previousLeftShape = '';
  let previousRightShape = '';
  let previousMouthShape = '';
  return {
    reset() {
      previous.fill(NaN);
      drawn.fill(undefined);
      previousLeftShape = previousRightShape = '';
      previousMouthShape = '';
      strokeWriter.reset();
    },
    write(values: Readonly<ChannelValues>) {
      const currentLeftShape = browShape(paths[1]);
      const currentRightShape = browShape(paths[2]);
      const currentMouthShape = paths[0]?.dataset.rigMouthShape ?? '';
      if (currentMouthShape !== previousMouthShape) {
        // A material can add or remove these paths while the same native skin
        // and clock remain mounted. Query only at that presentation boundary.
        paths[0] = root.querySelector<SVGPathElement>('[data-rig-mouth]');
        paths[3] = root.querySelector<SVGPathElement>('[data-rig-mouth-teeth]');
        paths[4] = root.querySelector<SVGPathElement>('[data-rig-mouth-tongue]');
        drawn[0] = drawn[3] = drawn[4] = undefined;
      }
      let changed =
        currentLeftShape !== previousLeftShape ||
        currentRightShape !== previousRightShape ||
        currentMouthShape !== previousMouthShape;
      previousLeftShape = currentLeftShape;
      previousRightShape = currentRightShape;
      previousMouthShape = currentMouthShape;
      for (let i = 0; i < SVG_CHANNELS.length; i++) {
        const value = values[SVG_CHANNELS[i]];
        if (Math.abs(value - previous[i]) < 0.0001) continue;
        previous[i] = value;
        changed = true;
      }
      if (!changed) return;
      strokeWriter.write(values);
      const mouth =
        currentMouthShape === 'sculpted'
          ? sculptedMouthContours(values)
          : { cavity: mouthPath(values), teeth: '', tongue: '' };
      const contours = [
        mouth.cavity,
        projectBrow(values, paths[1], 'L'),
        projectBrow(values, paths[2], 'R'),
        mouth.teeth,
        mouth.tongue,
      ];
      contours.forEach((contour, i) => {
        if (drawn[i] === contour) return;
        paths[i]?.setAttribute('d', contour);
        drawn[i] = contour;
      });
    },
  };
}

export function createRigWriter(element: HTMLElement): RigWriter {
  let writeFace = createFaceWriter(element);
  let style = element.dataset.style;
  const writeVolume = createVolumeSurfaceWriter(element);
  const ambient = createAmbientPropWriter(element);
  const published = createChannelPublisher(element, PUBLISHED);
  let active = true;
  const body = createBodyStageWriter(element);

  return {
    setBodyFrame(box, viewport) {
      body.setFrame(box, viewport);
    },
    write(values) {
      if (!active) return false;
      if (style !== element.dataset.style) {
        style = element.dataset.style;
        writeFace = createFaceWriter(element);
      }
      writeFace.write(values);
      writeVolume.write(values);
      ambient.write(values);
      body.write(values);
      published.write(values);
      // Every particle of the sheet reads a slow phase: the idle sampling serves it.
      return false;
    },
    setVisible(visible) {
      setBodyVolumeVisibility(element, visible);
    },
    setReducedMotion(reduced) {
      setBodyVolumeReducedMotion(element, reduced);
    },
    reset() {
      body.reset();
      writeFace.reset();
      writeVolume.reset();
      ambient.reset();
      published.reset();
    },
    dispose() {
      active = false;
      ambient.dispose();
      writeVolume.dispose();
    },
  };
}
