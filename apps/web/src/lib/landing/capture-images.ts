/**
 * From a capture view to the files a page draws, through each campaign's manifest: its revision
 * (every address carries `?v=<revision>`, so a re-shot capture is never served stale) and the
 * original's dimensions (the stage's `srcset` never announces a width the file does not have).
 *
 * The landing's gallery and the demo page's mosaic read the same files through here. Kept apart
 * from `captures.ts`, which imports nothing on purpose (the variant generator loads it through
 * Node's type stripping).
 */

import homeProof from '../../../public/screenshots/manifest.json';
import applicationProof from '../../../public/screenshots/proof/manifest.json';
import extendedProof from '../../../public/screenshots/proof/extended-manifest.json';
import monitoringProof from '../../../public/screenshots/proof/grafana-manifest.json';
import toolsProof from '../../../public/screenshots/proof/tools-manifest.json';

import {
  CAPTURE_STAGE_DEFAULT_WIDTH,
  CAPTURE_THUMB_WIDTH,
  type CaptureCampaign,
  type CaptureView,
  captureFileName,
  captureOriginalPath,
  captureStageSrcSet,
  captureVariantPath,
} from './captures';

interface CaptureManifest {
  revision: string;
  images: { file: string; width: number; height: number }[];
}

/** Every campaign's revision and native dimensions. */
const CAPTURE_MANIFESTS: Record<CaptureCampaign, CaptureManifest> = {
  home: homeProof,
  application: applicationProof,
  extended: extendedProof,
  monitoring: monitoringProof,
  tools: toolsProof,
};

/** The files of one capture, as a page draws them. */
export interface CaptureImage {
  /** The original, for the full-screen view. */
  src: string;
  /** The stage's default variant. */
  stageSrc: string;
  /** The stage's candidates. */
  srcSet: string;
  /** The thumbnail variant. */
  thumbSrc: string;
  /** The original's dimensions, when its campaign records them. */
  width: number | undefined;
  height: number | undefined;
}

/**
 * The files of a capture view.
 *
 * @param view - The view.
 * @returns Its original, its variants and its dimensions.
 */
export function captureImage(view: CaptureView): CaptureImage {
  const manifest = CAPTURE_MANIFESTS[view.campaign];
  const capture = manifest.images.find(image => image.file === captureFileName(view));
  const query = `?v=${manifest.revision}`;
  return {
    src: `${captureOriginalPath(view)}${query}`,
    stageSrc: `${captureVariantPath(view.file, CAPTURE_STAGE_DEFAULT_WIDTH)}${query}`,
    srcSet: captureStageSrcSet(view.file, capture?.width, query),
    thumbSrc: `${captureVariantPath(view.file, CAPTURE_THUMB_WIDTH)}${query}`,
    width: capture?.width,
    height: capture?.height,
  };
}
