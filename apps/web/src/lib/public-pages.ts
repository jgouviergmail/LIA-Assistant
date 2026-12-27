/**
 * The public pages of the site, as ONE list.
 *
 * `sitemap.ts` and `robots.ts` both need to know what is public, and both used
 * to carry their own hand-typed copy. The copies drifted, as copies do: `/more`
 * and `/demo` were announced in the sitemap while no robots rule ever named
 * them, and adding `/changelog` meant remembering two files. A second
 * hand-maintained list is how a page ships and is never declared — so there is
 * one list, and `__tests__/public-pages.test.ts` checks it against the
 * filesystem so a new page cannot stay silently undeclared.
 *
 * This is the SEO declaration only. Two neighbouring lists answer different
 * questions and must not be merged into it:
 *  - `PUBLIC_ROUTE_SEGMENTS` (`api-client.ts`) answers "may an anonymous
 *    visitor stay here on a 401?" — true for token-bearing pages like
 *    `/reset-password`, which must never be indexed;
 *  - `PUBLIC_FAQ_SECTIONS` and friends answer what a given page renders.
 */

// Relative on purpose: `next.config.ts` loads this module to build its header
// rules, before any path alias is resolved.
import { isLanguage, languages } from '../i18n/settings';

/** How often a page's content is expected to change, in sitemap vocabulary. */
export type ChangeFrequency = 'weekly' | 'monthly' | 'yearly';

/** One indexable public page. */
export interface PublicPage {
  /** Unlocalized path, always absolute (`/faq`, `/` for the home). */
  readonly path: string;
  /** Sitemap `changefreq` hint. */
  readonly changeFrequency: ChangeFrequency;
  /** Sitemap `priority`, 0 to 1. */
  readonly priority: number;
  /**
   * What dates the page, when something does: `release` for a page every
   * release rewrites (its news, its counts, its stamp), `articles` for the
   * list that follows its newest article. A page with neither states no date:
   * a `lastmod` is read only as long as it is true.
   */
  readonly lastModified?: 'release' | 'articles';
}

/**
 * Every indexable public page, in sitemap order.
 *
 * `/changelog` is `weekly` like the blog and the home: it gains an entry at
 * every release, which is precisely the rhythm a crawler should expect.
 */
export const PUBLIC_PAGES: readonly PublicPage[] = [
  { path: '/', changeFrequency: 'weekly', priority: 1.0, lastModified: 'release' },
  // Everything the short home page no longer carries (owner, 2026-12-19).
  { path: '/presentation', changeFrequency: 'weekly', priority: 0.9, lastModified: 'release' },
  { path: '/blog', changeFrequency: 'weekly', priority: 0.8, lastModified: 'articles' },
  { path: '/faq', changeFrequency: 'monthly', priority: 0.7, lastModified: 'release' },
  { path: '/changelog', changeFrequency: 'weekly', priority: 0.6, lastModified: 'release' },
  { path: '/more', changeFrequency: 'monthly', priority: 0.7, lastModified: 'release' },
  // The living maps follow the code: a new decision lands on the history, and
  // on the two maps' details, at every release.
  { path: '/maps', changeFrequency: 'weekly', priority: 0.6, lastModified: 'release' },
  { path: '/maps/functional', changeFrequency: 'weekly', priority: 0.6, lastModified: 'release' },
  { path: '/maps/technical', changeFrequency: 'weekly', priority: 0.6, lastModified: 'release' },
  { path: '/maps/history', changeFrequency: 'weekly', priority: 0.6, lastModified: 'release' },
  { path: '/demo', changeFrequency: 'monthly', priority: 0.5 },
  // The three guides carry the release's stamp and its counts.
  { path: '/why', changeFrequency: 'monthly', priority: 0.7, lastModified: 'release' },
  { path: '/how', changeFrequency: 'monthly', priority: 0.7, lastModified: 'release' },
  { path: '/story', changeFrequency: 'monthly', priority: 0.7, lastModified: 'release' },
  { path: '/privacy', changeFrequency: 'yearly', priority: 0.5 },
  { path: '/terms', changeFrequency: 'yearly', priority: 0.5 },
  { path: '/login', changeFrequency: 'monthly', priority: 0.3 },
  { path: '/register', changeFrequency: 'monthly', priority: 0.3 },
];

// These two indexable pages enter the application and retain its negotiation.
// Editorial pages come from the sitemap's declaration, not a second page list.
const publicContentPaths = new Set(
  PUBLIC_PAGES.filter(({ path }) => path !== '/login' && path !== '/register').map(
    ({ path }) => path
  )
);

/** Whether a pathname names editorial content whose URL alone declares its language. */
export function isPublicContentPath(pathname: string): boolean {
  const firstSegment = pathname.split('/')[1];
  const unlocalizedPath = isLanguage(firstSegment)
    ? pathname.slice(firstSegment.length + 1) || '/'
    : pathname;
  const path = unlocalizedPath.replace(/\/$/, '') || '/';
  return publicContentPaths.has(path) || path.startsWith('/blog/');
}

/**
 * Routes deliberately kept out of the indexable set, and why.
 *
 * The reason is not decoration: it is what makes the completeness guard a
 * decision rather than a rubber stamp. A route landing here without one fails
 * the guard.
 */
export const NON_INDEXED_SEGMENTS: Readonly<Record<string, string>> = {
  'world-preview': 'development-only local graphics prototype; production responds with notFound',
  dashboard: 'authenticated area — blocked for every crawler',
  'account-inactive': 'authenticated lifecycle state, meaningless without a session',
  'registration-success': 'transient confirmation reached only after a POST',
  'forgot-password': 'account-recovery entry point, no content to rank',
  'reset-password': 'token-bearing URL — indexing one would publish the token',
  'verify-email': 'token-bearing URL — indexing one would publish the token',
  'oauth-callback': 'transient provider redirect, never a destination',
  'native-auth':
    'code-bearing deep-link landing for the shells — indexing one would publish the code',
  share: 'PWA share-target receiver, redirects immediately',
};

/**
 * Header rule sources for the routes kept out of the index: each segment and
 * everything under it, with and without a language prefix.
 *
 * robots.txt can forbid a crawl, never the indexing of an address someone else
 * linked. A token-bearing URL therefore says `noindex` itself, on the wire,
 * whatever the page renders (`next.config.ts` sends `X-Robots-Tag` on these).
 */
export function nonIndexedHeaderSources(): string[] {
  const prefix = `/:lng(${languages.join('|')})`;
  return Object.keys(NON_INDEXED_SEGMENTS).flatMap(segment => [
    `/${segment}/:path*`,
    `${prefix}/${segment}/:path*`,
  ]);
}

/** Sitemap paths, home excluded — the shape robots.txt lists. */
export function indexablePathsWithoutHome(): string[] {
  return PUBLIC_PAGES.filter(page => page.path !== '/').map(page => page.path);
}
