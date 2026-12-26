/**
 * The web server's own log never carries a URL's query string.
 *
 * When the API does not answer, Next writes « Failed to proxy <url> » with the proxied
 * request's whole query string (`next/dist/server/lib/router-utils/proxy-request.js`):
 * the Pub/Sub webhook's `?token=`, an OAuth callback's `code`, a search's words. The log
 * collector masks known parameter names before Loki (ADR-317), but the container's own
 * log, the one `docker logs` reads, kept the value.
 *
 * The whole query is withheld, never a list of names: a list lives in two languages
 * already, and the path is what a proxy failure is diagnosed with. The seam is the
 * stream, not `console`: Next, React and Node all end there, objects already printed.
 */

import type { Writable } from 'node:stream';

/** From the `?` of a URL to what ends it in a line: a blank, a quote, a bracket, a fragment. */
const URL_QUERY = /\?[^\s"'`<>#\\]+/g;

const REDACTED_QUERY = '?[REDACTED]';

/**
 * Withhold the query string of every URL in a text; the path stays readable.
 * One pass over the text, whatever it holds: nothing here backtracks.
 */
export function redactUrlQueries(text: string): string {
  return text.replace(URL_QUERY, run => (run.includes('=') ? REDACTED_QUERY : run));
}

/** Make a stream withhold URL query strings in every text written to it. */
export function redactStreamQueries(stream: Writable): void {
  const write = stream.write;
  stream.write = new Proxy(write, {
    apply(target, _receiver, [chunk, ...rest]: Parameters<typeof write>) {
      const text: unknown = chunk;
      return Reflect.apply(target, stream, [
        typeof text === 'string' ? redactUrlQueries(text) : text,
        ...rest,
      ]);
    },
  });
}
