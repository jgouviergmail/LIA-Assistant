/**
 * The build a bundle belongs to.
 *
 * `Dockerfile.prod` stamps every production build (`NEXT_PUBLIC_BUILD_STAMP`) and
 * Next inlines the stamp into the page's bundle and the server's alike: a page
 * knows the build it runs, a server the build it serves, and the two differ
 * exactly when the page was opened before a deployment. A build made any other
 * way (`next dev`, a test build) carries no stamp, and nothing is then compared.
 */

const STAMP = /^[A-Za-z0-9._:-]{1,64}$/;

/** What `GET /api/build-stamp` answers. */
export interface ServedBuild {
  build: string | null;
}

/**
 * A stamp in its bounded form.
 *
 * @param value - What a build or a server gave as its stamp.
 * @returns The stamp, or null for anything that is not one.
 */
export function buildStampOf(value: unknown): string | null {
  return typeof value === 'string' && STAMP.test(value) ? value : null;
}

/** The build this bundle belongs to, or null when its build stamped none. */
export const THIS_BUILD: string | null = buildStampOf(process.env.NEXT_PUBLIC_BUILD_STAMP);
