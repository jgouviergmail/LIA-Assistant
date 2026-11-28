import { expect, it, vi } from 'vitest';
import { nativeEngineExternal, configureNativeEngine } from '../native-build';

it('keeps the proprietary engine unmodified and loads only its declared same-origin module', () => {
  const callback = vi.fn();
  nativeEngineExternal({ request: '@superdoc/docx-engine' }, callback);
  expect(callback).toHaveBeenCalledWith(null, 'import /word/engine.mjs');
  callback.mockClear();
  nativeEngineExternal({ request: 'superdoc' }, callback);
  expect(callback).toHaveBeenCalledWith();
});

it('preserves existing Webpack externals and leaves the server configuration alone', () => {
  const previous = vi.fn();
  const server = { externals: [previous] };
  expect(configureNativeEngine(server, true)).toBe(server);
  expect(server.externals).toEqual([previous]);
  const client = { externals: [previous] };
  configureNativeEngine(client, false);
  expect(client.externals).toEqual([previous, nativeEngineExternal]);
});

it('declares the native module features supported by LIA browsers without resetting other output options', () => {
  const client = { output: { publicPath: '/_next/', environment: { arrowFunction: false } } };
  configureNativeEngine(client, false);
  expect(client.output).toEqual({
    publicPath: '/_next/',
    environment: { arrowFunction: false, dynamicImport: true, asyncFunction: true },
  });
});
