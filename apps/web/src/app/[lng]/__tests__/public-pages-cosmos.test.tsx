/**
 * The public space wears the cosmos identity since the swap: `/more` and
 * `/demo` (the demonstrator's access page since 2026-12-20) carry the full scope, every reading page (story, why, how, faq,
 * blog index + article, privacy, terms, the four pages of `/maps`) carries the
 * CALM sub-scope, and none of them is dev-gated (they are the real routes,
 * indexable in production).
 *
 * Real content components are mocked to markers — each page's content has its
 * own tests; the oracle here is the scope + composition per page TYPE.
 */

import { render } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

vi.mock('@/components/seo/JsonLd', async importOriginal => ({
  // serializeJsonLd stays real (pure helper used by blog metadata).
  ...(await importOriginal<typeof import('@/components/seo/JsonLd')>()),
  BreadcrumbJsonLd: () => <div data-testid="jsonld-breadcrumb" />,
  BlogListJsonLd: () => <div data-testid="jsonld-bloglist" />,
  FAQPageJsonLd: () => <div data-testid="jsonld-faq" />,
}));
vi.mock('@/components/landing/LandingHeader', () => ({
  LandingHeader: () => <div data-testid="landing-header" />,
}));
// The pre-paint script belongs to server rendering; RTL mounts client trees.
vi.mock('@/components/landing/cosmic/CosmosDarkFirst', () => ({
  CosmosDarkFirst: () => <div data-testid="cosmos-dark-first" />,
}));
vi.mock('@/components/landing/more/MoreContent', () => ({
  MoreContent: () => <div data-testid="more-content" />,
}));
vi.mock('@/components/landing/LandingFooter', () => ({
  LandingFooter: () => <div data-testid="landing-footer" />,
}));
vi.mock('@/components/landing/demo-access/DemoAccessHero', () => ({
  DemoAccessHero: () => <div data-testid="demo-access-hero" />,
}));
// One read of the demonstrator per page: answered « checking » here, no request leaves.
vi.mock('@/hooks/useDemoAvailability', () => ({
  DemoAvailabilityProvider: ({ children }: { children: React.ReactNode }) => children,
  useDemoAvailability: () => ({ state: 'checking', url: null, capabilities: null }),
}));
vi.mock('@/components/guides/StoryContent', () => ({
  StoryContent: () => <div data-testid="story-content" />,
}));
vi.mock('@/components/guides/WhyContent', () => ({
  WhyContent: () => <div data-testid="why-content" />,
}));
vi.mock('@/components/guides/HowContent', () => ({
  HowContent: () => <div data-testid="how-content" />,
}));
vi.mock('@/components/faq/PublicFAQContent', () => ({
  PublicFAQContent: () => <div data-testid="faq-content" />,
}));
vi.mock('@/components/changelog/ChangelogHistory', () => ({
  ChangelogHistory: () => <div data-testid="changelog-history" />,
}));
vi.mock('@/components/maps/FunctionalMap', () => ({
  FunctionalMap: () => <div data-testid="functional-map" />,
}));
vi.mock('@/components/maps/TechnicalMap', () => ({
  TechnicalMap: () => <div data-testid="technical-map" />,
}));
vi.mock('@/components/maps/HistoryMap', () => ({
  HistoryMap: () => <div data-testid="history-map" />,
}));
vi.mock('@/components/blog/BlogCard', () => ({
  BlogCard: () => <div data-testid="blog-card" />,
}));
vi.mock('@/components/blog/BlogArticleContent', () => ({
  BlogArticleContent: () => <div data-testid="blog-article" />,
}));
vi.mock('@/components/legal/PrivacyContent', () => ({
  PrivacyContent: () => <div data-testid="privacy-content" />,
}));
vi.mock('@/components/legal/TermsContent', () => ({
  TermsContent: () => <div data-testid="terms-content" />,
}));
vi.mock('@/components/LanguageSelector', () => ({
  LanguageSelector: () => <div data-testid="language-selector" />,
}));
vi.mock('@/components/theme-toggle', () => ({
  ThemeToggle: () => <div data-testid="theme-toggle" />,
}));
vi.mock('@/components/layout/PublicFooter', () => ({
  PublicFooter: () => <div data-testid="public-footer" />,
}));
vi.mock('@/components/telemetry/TelemetryBootstrap', () => ({
  TrackView: ({ event }: { event: string }) => <div data-testid="track-view" data-event={event} />,
}));
import { BLOG_ARTICLES } from '@/data/blog-articles';
import BlogArticlePage from '../blog/[slug]/page';
import BlogPage from '../blog/page';
import ChangelogPage from '../changelog/page';
import DemoPage from '../demo/page';
import FaqPage from '../faq/page';
import HowPage from '../how/page';
import MapsPage from '../maps/page';
import FunctionalMapPage from '../maps/functional/page';
import HistoryMapPage from '../maps/history/page';
import TechnicalMapPage from '../maps/technical/page';
import MorePage from '../more/page';
import PrivacyPage from '../privacy/page';
import StoryPage from '../story/page';
import TermsPage from '../terms/page';
import WhyPage from '../why/page';

const PARAMS = { params: Promise.resolve({ lng: 'fr' }) };

describe('public pages — cosmos identity', () => {
  afterEach(() => {
    vi.unstubAllEnvs();
  });

  it('/more wraps the real MoreContent in the full cosmos scope', async () => {
    const { container, getByTestId } = render(await MorePage(PARAMS));
    expect(container.querySelector('.landing-page.cosmos')).toBeInTheDocument();
    expect(container.querySelector('.cosmos-calm')).not.toBeInTheDocument();
    expect(getByTestId('more-content')).toBeInTheDocument();
    expect(getByTestId('cosmic-backdrop')).toBeInTheDocument();
    expect(getByTestId('cosmos-dark-first')).toBeInTheDocument();
    expect(getByTestId('public-footer')).toBeInTheDocument();
    expect(getByTestId('jsonld-breadcrumb')).toBeInTheDocument();
  });

  it('/demo is the demonstrator access page, in the full cosmos scope and dark first', async () => {
    const { container, getByTestId, queryByTestId } = render(await DemoPage(PARAMS));
    expect(container.querySelector('.landing-page.cosmos')).toBeInTheDocument();
    expect(container.querySelector('.cosmos-calm')).not.toBeInTheDocument();
    expect(getByTestId('cosmos-dark-first')).toBeInTheDocument();
    expect(getByTestId('cosmic-backdrop')).toBeInTheDocument();
    expect(getByTestId('landing-header')).toBeInTheDocument();
    expect(getByTestId('demo-access-hero')).toBeInTheDocument();
    expect(getByTestId('landing-footer')).toBeInTheDocument();
    // The page counts its view credential-less (`demo_viewed`), never through the
    // credentialed TrackView emitter.
    expect(queryByTestId('track-view')).not.toBeInTheDocument();
  });

  it.each([
    ['story', StoryPage, 'story-content'],
    ['why', WhyPage, 'why-content'],
    ['how', HowPage, 'how-content'],
    ['faq', FaqPage, 'faq-content'],
    ['changelog', ChangelogPage, 'changelog-history'],
    ['maps', MapsPage, 'jsonld-breadcrumb'],
    ['maps/functional', FunctionalMapPage, 'functional-map'],
    ['maps/technical', TechnicalMapPage, 'technical-map'],
    ['maps/history', HistoryMapPage, 'history-map'],
    ['blog', BlogPage, 'jsonld-bloglist'],
    ['privacy', PrivacyPage, 'privacy-content'],
    ['terms', TermsPage, 'terms-content'],
  ])('/%s applies the CALM sub-scope to its real content', async (_n, Page, marker) => {
    const { container, getByTestId } = render(await Page(PARAMS));
    expect(container.querySelector('.cosmos.cosmos-calm')).toBeInTheDocument();
    expect(getByTestId(marker)).toBeInTheDocument();
    expect(getByTestId('cosmic-backdrop')).toBeInTheDocument();
    // Calm doctrine: no ghost word, no pinned scene on reading surfaces.
    expect(container.querySelector('.cosmos-ghost-frame')).not.toBeInTheDocument();
    expect(container.querySelector('.cosmos-pin-stage')).not.toBeInTheDocument();
  });

  it('/blog/[slug] applies the CALM sub-scope to a real article', async () => {
    const slug = BLOG_ARTICLES[0].slug;
    const { container, getByTestId } = render(
      await BlogArticlePage({ params: Promise.resolve({ lng: 'fr', slug }) })
    );
    expect(container.querySelector('.cosmos.cosmos-calm')).toBeInTheDocument();
    expect(getByTestId('blog-article')).toBeInTheDocument();
  });

  it.each([
    ['more', MorePage],
    ['demo', DemoPage],
    ['story', StoryPage],
    ['faq', FaqPage],
    ['changelog', ChangelogPage],
    ['maps', MapsPage],
  ])('/%s is NOT dev-gated (real route, renders in production)', async (_n, Page) => {
    vi.stubEnv('NODE_ENV', 'production');
    const { container } = render(await Page(PARAMS));
    expect(container.querySelector('.cosmos')).toBeInTheDocument();
  });
});
