/**
 * The public pages of the site are declared ONCE, and every SEO surface reads
 * that declaration.
 *
 * They used to be typed out twice — `sitemap.ts` listed twelve, `robots.ts`
 * listed eleven — and the two lists had already drifted: `/more` and `/demo`
 * were sitemapped but missing from every robots `allow`, and a thirteenth page
 * (`/changelog`) had to be added to both by hand. A second hand-maintained
 * list is how a page ships and is never declared.
 *
 * Three things are pinned here:
 *  1. what the sitemap offers, robots allows — no page announced to crawlers
 *     and then left out of the allow-list;
 *  2. the declaration is complete against the filesystem: every route under
 *     `app/[lng]` is either a declared public page or an explicitly and
 *     justifiably non-indexed one. A new page cannot be silently invisible;
 *  3. the declaration itself is well-formed (absolute paths, no duplicate).
 */

import fs from 'fs';
import path from 'path';

import { afterEach, describe, expect, it, vi } from 'vitest';

import { BLOG_ARTICLES } from '@/data/blog-articles';
import { fallbackLng, languages } from '@/i18n/settings';
import { LAST_UPDATED } from '@/lib/version';

import {
  NON_INDEXED_SEGMENTS,
  PUBLIC_PAGES,
  indexablePathsWithoutHome,
  isPublicContentPath,
  nonIndexedHeaderSources,
} from '../public-pages';
import robots from '../../app/robots';
import sitemap from '../../app/sitemap';

/**
 * Top-level route segments under `app/[lng]/` that render a page. Route groups
 * like `(auth)` don't appear in URLs — recurse into them. Same traversal as
 * `api-client.public-routes.test.ts`, which guards the 401 handler against the
 * same class of omission.
 */
function collectRouteSegments(dir: string): string[] {
  const segments: string[] = [];
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    if (!entry.isDirectory()) continue;
    const full = path.join(dir, entry.name);
    if (entry.name.startsWith('(')) {
      segments.push(...collectRouteSegments(full));
    } else if (fs.existsSync(path.join(full, 'page.tsx'))) {
      segments.push(entry.name);
    }
  }
  return segments;
}

describe('public pages declaration', () => {
  afterEach(() => {
    vi.unstubAllEnvs();
  });

  it('is well-formed: absolute paths, no duplicate, home included', () => {
    const paths = PUBLIC_PAGES.map(page => page.path);

    expect(paths).toContain('/');
    paths.forEach(p => expect(p.startsWith('/')).toBe(true));
    expect(new Set(paths).size).toBe(paths.length);
  });

  it('announces the full presentation the home page handed over, beside the home', () => {
    // Everything the short home page no longer carries lives there (owner, 2026-12-19):
    // it changes with every release, like the home did.
    expect(PUBLIC_PAGES).toContainEqual({
      path: '/presentation',
      changeFrequency: 'weekly',
      priority: 0.9,
      lastModified: 'release',
    });
    expect(isPublicContentPath('/en/presentation')).toBe(true);
  });

  it('covers every route under app/[lng] — declared public or deliberately not indexed', () => {
    const segments = collectRouteSegments(path.join(process.cwd(), 'src', 'app', '[lng]'));
    expect(segments.length).toBeGreaterThan(5);

    const declared = new Set(PUBLIC_PAGES.map(page => page.path));
    const undeclared = segments.filter(
      segment => !declared.has(`/${segment}`) && !(segment in NON_INDEXED_SEGMENTS)
    );

    // A non-empty list means a page nobody declared: absent from the sitemap
    // and from robots, so crawlers only ever reach it by luck. Add it to
    // PUBLIC_PAGES, or to NON_INDEXED_SEGMENTS with the reason it stays out.
    expect(undeclared).toEqual([]);
  });

  it('states a reason for every non-indexed route', () => {
    Object.entries(NON_INDEXED_SEGMENTS).forEach(([segment, reason]) => {
      expect(reason.length, `${segment} is excluded without a stated reason`).toBeGreaterThan(10);
    });
  });

  it('allows in robots.txt every page it announces in the sitemap', () => {
    vi.stubEnv('APP_URL_SERVER', 'https://example.test');

    const entries = sitemap();
    const catchAll = robots().rules;
    const rules = Array.isArray(catchAll) ? catchAll : [catchAll];
    const wildcard = rules.find(rule => rule.userAgent === '*');
    const allowed = new Set(
      [wildcard?.allow ?? []].flat().map(rule => rule.replace(/\/\*$/, '') || '/')
    );

    // Articles are allowed by the `/blog/*` wildcard, in every language.
    const article = new RegExp(`^(/(${languages.join('|')}))?/blog/.+`);
    const announced = entries
      .map(entry => new URL(entry.url).pathname)
      .filter(pathname => !article.test(pathname));
    expect(announced.length).toBeGreaterThan(5);

    const unallowed = announced.filter(pathname => !allowed.has(pathname));
    expect(unallowed).toEqual([]);
  });

  it('allows every declared page in every supported locale', () => {
    // The locale list is `i18n/settings`, not a copy: a seventh language would
    // otherwise ship with none of its pages allowed.
    const rules = [robots().rules].flat();
    const allowed = new Set([rules.find(rule => rule.userAgent === '*')?.allow ?? []].flat());

    languages.forEach(lng =>
      indexablePathsWithoutHome().forEach(p =>
        expect(allowed.has(`/${lng}${p}`), `${lng} misses ${p}`).toBe(true)
      )
    );
  });

  it('announces every language version, each with the whole set of alternates', () => {
    vi.stubEnv('APP_URL_SERVER', 'https://example.test');

    const entries = sitemap();
    const byUrl = new Map(entries.map(entry => [entry.url, entry]));
    expect(byUrl.size).toBe(entries.length);
    expect(entries).toHaveLength((PUBLIC_PAGES.length + BLOG_ARTICLES.length) * languages.length);

    for (const entry of entries) {
      const alternates = entry.alternates?.languages ?? {};
      // A version names itself, every other language and the default.
      expect(Object.keys(alternates).sort()).toEqual([...languages, 'x-default'].sort());
      expect(Object.values(alternates)).toContain(entry.url);
      expect(alternates['x-default']).toBe(alternates[fallbackLng]);
      // Reciprocity: every alternate is an announced entry carrying the same set.
      for (const lng of languages) {
        const other = byUrl.get(alternates[lng] as string);
        expect(other, `${alternates[lng]} is named but not announced`).toBeDefined();
        expect(other?.alternates?.languages).toEqual(alternates);
      }
    }
  });

  it('names no address that redirects: no trailing slash but the root', () => {
    vi.stubEnv('APP_URL_SERVER', 'https://example.test');

    const named = sitemap().flatMap(entry => [
      entry.url,
      ...Object.values(entry.alternates?.languages ?? {}),
    ]);
    const redirecting = named.filter(
      url => typeof url === 'string' && url.endsWith('/') && new URL(url).pathname !== '/'
    );
    expect(redirecting).toEqual([]);
  });

  it('dates a page from what changes it, never from the moment it is asked', () => {
    vi.stubEnv('APP_URL_SERVER', 'https://example.test');
    const release = new Date(LAST_UPDATED.slice(0, 10));

    const entries = sitemap();
    const dateOf = (pathname: string) =>
      entries.find(entry => new URL(entry.url).pathname === pathname)?.lastModified;

    expect(dateOf('/changelog')).toEqual(release);
    expect(dateOf('/en/changelog')).toEqual(release);
    // A page no release rewrites states no date.
    expect(dateOf('/privacy')).toBeUndefined();
    expect(dateOf('/login')).toBeUndefined();
    // An article is dated by its revision when it has one.
    const revised = BLOG_ARTICLES.find(article => article.updated !== undefined);
    expect(revised).toBeDefined();
    expect(dateOf(`/blog/${revised?.slug}`)).toEqual(new Date(revised?.updated ?? ''));
    const newest = Math.max(
      ...BLOG_ARTICLES.map(article => new Date(article.updated ?? article.date).getTime())
    );
    expect(dateOf('/blog')).toEqual(new Date(newest));
    // Nothing is dated in the future of the release it ships with.
    for (const entry of entries) {
      if (entry.lastModified === undefined) continue;
      expect(new Date(entry.lastModified).getTime()).toBeLessThanOrEqual(
        Math.max(release.getTime(), newest)
      );
    }
  });

  it('tells crawlers not to index a route kept out of the index, in every language', async () => {
    const sources = nonIndexedHeaderSources();
    for (const segment of Object.keys(NON_INDEXED_SEGMENTS)) {
      expect(sources).toContain(`/${segment}/:path*`);
      expect(sources).toContain(`/:lng(${languages.join('|')})/${segment}/:path*`);
    }
    // No public page is ever caught by one of these rules.
    for (const { path: route } of PUBLIC_PAGES) {
      const first = route.split('/')[1];
      expect(first in NON_INDEXED_SEGMENTS, route).toBe(false);
    }

    // The rules are what the server actually sends.
    const { default: config } = await import('../../../next.config');
    const rules = await config.headers!();
    for (const source of sources) {
      const rule = rules.find(candidate => candidate.source === source);
      expect(rule?.headers, source).toContainEqual({
        key: 'X-Robots-Tag',
        value: 'noindex, nofollow',
      });
    }
  });

  it('serves an honest empty sitemap when no origin is configured', () => {
    vi.stubEnv('APP_URL_SERVER', '');
    vi.stubEnv('NEXT_PUBLIC_APP_URL', '');

    expect(sitemap()).toEqual([]);
  });
});

describe('public content language boundary', () => {
  it.each(languages)('classifies every declared %s page, including trailing slashes', language => {
    for (const { path: route } of PUBLIC_PAGES) {
      const expected = route !== '/login' && route !== '/register';
      const prefixed = `/${language}${route === '/' ? '' : route}`;
      expect(isPublicContentPath(route), route).toBe(expected);
      expect(isPublicContentPath(prefixed), prefixed).toBe(expected);
      expect(isPublicContentPath(`${prefixed}/`), prefixed).toBe(expected);
    }
    expect(isPublicContentPath(`/${language}/blog/google-workspace`)).toBe(true);
    expect(isPublicContentPath(`/${language}/maps/functional`)).toBe(true);
  });

  it.each(['/dashboard', '/dashboard/chat', '/forgot-password', '/blogger', '/maps-private'])(
    'keeps %s in the application boundary',
    route => {
      expect(isPublicContentPath(route)).toBe(false);
      for (const language of languages) {
        expect(isPublicContentPath(`/${language}${route}`)).toBe(false);
      }
    }
  );
});
