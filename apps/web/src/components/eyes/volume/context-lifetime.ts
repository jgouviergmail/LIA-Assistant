/** A transparent, antialiased context that prefers the economical graphics card; null where
 * the browser has none to give. */
export function openNativeContext(canvas: HTMLCanvasElement): WebGLRenderingContext | null {
  if (typeof WebGLRenderingContext === 'undefined') return null;
  try {
    return canvas.getContext('webgl', {
      alpha: true,
      premultipliedAlpha: true,
      antialias: true,
      depth: true,
      stencil: false,
      preserveDrawingBuffer: false,
      powerPreference: 'low-power',
    });
  } catch {
    return null;
  }
}

/** Release the browser context only when its canvas is permanently detached. */
export interface NativeContextRelease {
  getExtension(name: 'WEBGL_lose_context'): { loseContext(): void } | null;
}
export function releaseNativeContext(context: NativeContextRelease | null) {
  try {
    context?.getExtension('WEBGL_lose_context')?.loseContext();
  } catch {
    return;
  }
}
