/** Keep the separately licensed, integrity-checked engine out of application transforms. */
export function nativeEngineExternal(
  context: { request?: string },
  callback: (error?: Error | null, external?: string) => void
) {
  if (context.request === '@superdoc/docx-engine') callback(null, 'import /word/engine.mjs');
  else callback();
}

interface NativeWebpackConfig {
  externals?: unknown;
  output?: {
    environment?: Record<string, unknown>;
    [key: string]: unknown;
  };
}

export function configureNativeEngine<T extends NativeWebpackConfig>(config: T, isServer: boolean) {
  if (isServer) return config;
  const previous = config.externals;
  const entries: unknown[] = Array.isArray(previous) ? previous : previous ? [previous] : [];
  config.externals = [...entries, nativeEngineExternal];
  // Next's conservative inferred target does not describe its supported browsers.
  // The native module remains a same-origin ES module, outside code transforms.
  config.output = {
    ...config.output,
    environment: { ...config.output?.environment, dynamicImport: true, asyncFunction: true },
  };
  return config;
}
