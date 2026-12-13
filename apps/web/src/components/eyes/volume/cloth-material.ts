/** A single garment texture owns its decoder and GPU allocation through teardown. */
import { createMeshGpu, type SurfaceMaterial, type VolumeGraphics } from './mesh-gpu';
import type { VolumeMesh } from './volume-geometry';

export interface GarmentMaterialOptions {
  /** How the surface takes the light (the scarf is woven, the frost crown is ice). */
  material?: SurfaceMaterial;
  /** A power-of-two drawing shown far smaller than its pixels (the crown's crystals). */
  mipmapped?: boolean;
}

export function createClothMaterial(
  canvas: HTMLCanvasElement,
  gl: VolumeGraphics,
  mesh: VolumeMesh,
  extent: number,
  url: string,
  onReady: () => void,
  onFailure: () => void,
  { material = 'woven', mipmapped = false }: GarmentMaterialOptions = {}
) {
  const gpu = createMeshGpu(canvas, gl, mesh, false, extent, false, 0, material);
  if (!gpu) return null;
  let active = true,
    ready = false;
  const image = new Image();
  image.onload = () => {
    if (!active) return;
    gpu.upload(image, undefined, mipmapped);
    ready = true;
    onReady();
  };
  image.onerror = () => {
    if (active) onFailure();
  };
  image.src = url;
  return {
    gpu,
    ready: () => ready,
    dispose() {
      if (!active) return;
      active = false;
      image.onload = image.onerror = null;
      gpu.dispose();
    },
  };
}
