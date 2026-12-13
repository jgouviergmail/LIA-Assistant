/**
 * The frost crown shares the body's canvas, pose and clock (ADR-294, follow-up of
 * 2026-12-08). It goes around the head: its rear half is drawn against the body's
 * depth, so the head hides it wherever the head is, and its front half over the
 * body. The face, a layer above the canvas, stays over both, as over the fallback.
 */
import type { ChannelValues } from '../rig/channels';
import { createClothMaterial } from './cloth-material';
import { CROWN_ART, crownOpacity, type CrownFit } from './crown-fit';
import { crownWrapMesh } from './crown-wrap';
import type { VolumeGraphics } from './mesh-gpu';
import type { VolumePose } from './volume-geometry';

type Material = NonNullable<ReturnType<typeof createClothMaterial>>;

export function createCrownGpu(
  canvas: HTMLCanvasElement,
  gl: VolumeGraphics,
  fit: CrownFit,
  onTextureReady: () => void,
  extent = 1.3
) {
  const { mesh, rearIndices } = crownWrapMesh(fit);
  const rear = { first: 0, count: rearIndices };
  const front = { first: rearIndices, count: mesh.indices.length - rearIndices };
  let active = true,
    failed = false,
    material: Material | null = null;
  const stop = () => {
    material?.dispose();
    material = null;
  };
  const fail = () => {
    failed = true;
    stop();
  };
  return {
    /** Draws the crown when the freezing weather shows it; true once it is on screen. */
    draw(values: Readonly<ChannelValues>, pose: VolumePose): boolean {
      const opacity = crownOpacity(values.weatherFreezing);
      if (!active || failed) return false;
      if (opacity === 0) {
        stop();
        return false;
      }
      material ??= createClothMaterial(
        canvas,
        gl,
        mesh,
        extent,
        CROWN_ART.url,
        onTextureReady,
        fail,
        {
          material: 'hard',
          mipmapped: true,
        }
      );
      if (!material) {
        fail();
        return false;
      }
      if (failed || !material.ready()) return false;
      const { lightWarm, lightCool } = values;
      try {
        // Neither half writes depth: the crown hides nothing of itself.
        gl.depthMask(false);
        gl.depthFunc(gl.LEQUAL);
        material.gpu.drawRange(rear, pose, lightWarm, lightCool, opacity);
        gl.depthFunc(gl.ALWAYS);
        material.gpu.drawRange(front, pose, lightWarm, lightCool, opacity);
        return true;
      } finally {
        gl.depthFunc(gl.LEQUAL);
        gl.depthMask(true);
      }
    },
    dispose() {
      if (!active) return;
      active = false;
      stop();
    },
  };
}
