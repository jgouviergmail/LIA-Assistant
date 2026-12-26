/**
 * Runs once when the Next.js server starts, before it accepts a request
 * (the framework's `instrumentation` convention).
 */

export async function register(): Promise<void> {
  if (process.env.NEXT_RUNTIME === 'nodejs') {
    const { redactStreamQueries } = await import('./lib/server-log-redaction');
    redactStreamQueries(process.stdout);
    redactStreamQueries(process.stderr);
  }
}
