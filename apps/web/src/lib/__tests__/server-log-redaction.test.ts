/**
 * What the web server writes to its own log, with a proxied request's query string in it.
 *
 * The oracle is the text that reaches the stream: a real `console.error` over a real
 * `Writable`, in the exact call Next makes when the API does not answer
 * (`next/dist/server/lib/router-utils/proxy-request.js`).
 */

import { Console } from 'node:console';
import { Writable } from 'node:stream';

import { afterEach, describe, expect, it, vi } from 'vitest';

import { register } from '@/instrumentation';
import { redactStreamQueries, redactUrlQueries } from '@/lib/server-log-redaction';

const SECRET = 'test-only-value';
const WEBHOOK = `http://api:8000/api/v1/webhooks/google/pubsub?token=${SECRET}`;

/** A stream that keeps what it was given, as Docker's log driver would. */
function recordingStream(): { stream: Writable; written: () => string } {
  const chunks: string[] = [];
  const stream = new Writable({
    write(chunk: Buffer, _encoding, done) {
      chunks.push(chunk.toString('utf8'));
      done();
    },
  });
  return { stream, written: () => chunks.join('') };
}

describe('redactUrlQueries', () => {
  it.each([
    [
      `Failed to proxy ${WEBHOOK} Error: connect ECONNREFUSED 192.0.2.10:8000`,
      'Failed to proxy http://api:8000/api/v1/webhooks/google/pubsub?[REDACTED] Error: connect ECONNREFUSED 192.0.2.10:8000',
    ],
    [
      'Failed to proxy http://api:8000/api/v1/auth/google/callback?code=4/0Ab&state=Zx9 Error',
      'Failed to proxy http://api:8000/api/v1/auth/google/callback?[REDACTED] Error',
    ],
    [
      'http://api:8000/api/v1/rag-spaces/documents?q=Jean%20Dupont&limit=20',
      'http://api:8000/api/v1/rag-spaces/documents?[REDACTED]',
    ],
    [
      `{ url: '/api/v1/webhooks/google/pubsub?token=${SECRET}', method: 'POST' }`,
      "{ url: '/api/v1/webhooks/google/pubsub?[REDACTED]', method: 'POST' }",
    ],
    [
      `{"url":"http://api:8000/x?page=2&token=${SECRET}#top"}`,
      '{"url":"http://api:8000/x?[REDACTED]#top"}',
    ],
  ])('withholds the whole query string of %s', (line, expected) => {
    expect(redactUrlQueries(line)).toBe(expected);
  });

  it.each([
    'Failed to proxy http://api:8000/api/v1/health Error: socket hang up',
    'Did the API answer? No, status=503',
    'really?yes',
    '',
  ])('leaves %j as written', line => {
    expect(redactUrlQueries(line)).toBe(line);
  });

  it('changes nothing the second time', () => {
    const once = redactUrlQueries(WEBHOOK);
    expect(redactUrlQueries(once)).toBe(once);
  });

  it('stays linear on a hostile request line', () => {
    const started = performance.now();
    redactUrlQueries('?'.repeat(200_000));
    redactUrlQueries('?a'.repeat(200_000));
    expect(performance.now() - started).toBeLessThan(1_000);
  });
});

describe('redactStreamQueries', () => {
  it('withholds the query string of the line Next writes when the API is down', () => {
    const { stream, written } = recordingStream();
    redactStreamQueries(stream);
    const error = Object.assign(new Error('connect ECONNREFUSED 192.0.2.10:8000'), {
      code: 'ECONNREFUSED',
    });

    new Console(stream, stream).error(`Failed to proxy ${WEBHOOK}`, error);

    expect(written()).not.toContain(SECRET);
    expect(written()).toContain(
      'Failed to proxy http://api:8000/api/v1/webhooks/google/pubsub?[REDACTED]'
    );
    expect(written()).toContain("code: 'ECONNREFUSED'");
  });

  it('reaches a URL carried by an object the console prints', () => {
    const { stream, written } = recordingStream();
    redactStreamQueries(stream);

    new Console(stream, stream).error(new Error('proxy'), { target: WEBHOOK });

    expect(written()).not.toContain(SECRET);
  });

  it('keeps the contract of write: bytes untouched, encoding and callback passed on', async () => {
    const { stream, written } = recordingStream();
    redactStreamQueries(stream);
    const done = vi.fn();

    stream.write(Buffer.from('bytes '));
    stream.write('6869', 'hex');
    await new Promise<void>(resolve => {
      stream.write(' end', () => {
        done();
        resolve();
      });
    });

    expect(written()).toBe('bytes hi end');
    expect(done).toHaveBeenCalledOnce();
  });
});

describe('register', () => {
  const stdout = process.stdout.write;
  const stderr = process.stderr.write;

  afterEach(() => {
    process.stdout.write = stdout;
    process.stderr.write = stderr;
    vi.unstubAllEnvs();
  });

  it('covers both of the server process streams', async () => {
    vi.stubEnv('NEXT_RUNTIME', 'nodejs');
    await register();
    expect(process.stdout.write).not.toBe(stdout);
    expect(process.stderr.write).not.toBe(stderr);
  });

  it('touches nothing outside the Node server', async () => {
    vi.stubEnv('NEXT_RUNTIME', 'edge');
    await register();
    expect(process.stdout.write).toBe(stdout);
    expect(process.stderr.write).toBe(stderr);
  });
});
