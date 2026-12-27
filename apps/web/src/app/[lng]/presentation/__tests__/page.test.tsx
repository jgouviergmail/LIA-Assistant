/**
 * Composition contract of the full presentation (`/[lng]/presentation`): every section the
 * short home page handed over (owner, 2026-12-19), in the order the home used to show them,
 * inside the cosmos scope, under a heading of its own.
 *
 * Heavy server sections are mocked to lightweight markers: the oracle is the composition, not
 * the sections' internals (each has its own tests).
 */

import { render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

vi.mock('@/components/seo/JsonLd', () => ({
  BreadcrumbJsonLd: () => <div data-testid="jsonld-breadcrumb" />,
}));
vi.mock('@/components/landing/AuthRedirect', () => ({
  AuthRedirect: () => <div data-testid="auth-redirect" />,
}));
vi.mock('@/components/landing/LandingHeader', () => ({
  LandingHeader: () => <div data-testid="landing-header" />,
}));
vi.mock('@/components/landing/editorial/EditorialChapters', () => ({
  EditorialChapters: ({ ghosts }: { ghosts?: boolean }) => (
    <div data-testid="editorial-chapters" data-ghosts={String(ghosts)} />
  ),
}));
vi.mock('@/components/landing/editorial/PromiseSection', () => ({
  PromiseSection: () => <div data-testid="promise-section" />,
}));
vi.mock('@/components/landing/editorial/PersonalContextSection', () => ({
  PersonalContextSection: () => <div data-testid="personal-context-section" />,
}));
vi.mock('@/components/landing/editorial/PlatformSection', () => ({
  PlatformSection: () => <div data-testid="platform-section" />,
}));
vi.mock('@/components/landing/editorial/BasicsBand', () => ({
  BasicsBand: () => <div data-testid="basics-band" />,
}));
vi.mock('@/components/landing/editorial/TransparencySection', () => ({
  TransparencySection: ({ ghost }: { ghost?: React.ReactNode }) => (
    <div data-testid="transparency-section">{ghost}</div>
  ),
}));
vi.mock('@/components/landing/editorial/GallerySection', () => ({
  GallerySection: () => <div data-testid="gallery-section" />,
}));
vi.mock('@/components/landing/TechSection', () => ({
  TechSection: () => <div data-testid="tech-section" />,
}));
vi.mock('@/components/landing/BlogPreviewSection', () => ({
  BlogPreviewSection: () => <div data-testid="blog-preview" />,
}));
vi.mock('@/components/landing/ChangelogSection', () => ({
  ChangelogSection: () => <div data-testid="changelog-section" />,
}));
vi.mock('@/components/landing/LandingFooter', () => ({
  LandingFooter: () => <div data-testid="landing-footer" />,
}));
vi.mock('@/components/landing/editorial/PositioningSection', () => ({
  PositioningSection: () => <div data-testid="positioning-section" />,
}));
vi.mock('@/components/landing/editorial/ArgumentsSection', () => ({
  ArgumentsSection: () => <div data-testid="arguments-section" />,
}));
vi.mock('@/components/landing/comparison/ComparisonSection', () => ({
  ComparisonSection: () => <div data-testid="comparison-section" />,
}));
vi.mock('@/components/landing/integrations/IntegrationsSection', () => ({
  IntegrationsSection: () => <div data-testid="integrations-section" />,
}));
vi.mock('@/components/landing/LandingEyes', () => ({
  LandingEyes: () => <div data-testid="landing-eyes" />,
}));

import PresentationPage, { generateMetadata } from '../page';

const PARAMS = { params: Promise.resolve({ lng: 'fr' }) };

describe('PresentationPage', () => {
  it('opens on its own heading, then every section the home used to carry, in order', async () => {
    const { container } = render(await PresentationPage(PARAMS));

    expect(container.querySelector('.landing-page.cosmos')).toBeInTheDocument();
    // Server sections read the real French catalogue; client ones the test's key echo.
    expect(
      screen.getByRole('heading', { level: 1, name: 'Présentation de LIA' })
    ).toBeInTheDocument();

    const order = [
      'landing-header',
      'positioning-section',
      'arguments-section',
      'comparison-section',
      'integrations-section',
      'gallery-section',
      'promise-section',
      'personal-context-section',
      'editorial-chapters',
      'basics-band',
      'transparency-section',
      'platform-section',
      'tech-section',
      'changelog-section',
      'blog-preview',
      'landing-footer',
    ];
    const markers = container.querySelectorAll('[data-testid]');
    const positions = order.map(id =>
      Array.prototype.indexOf.call(markers, screen.getByTestId(id))
    );
    expect([...positions].sort((a, b) => a - b)).toEqual(positions);

    // The chapters keep their ghost words, the day and the finale render live.
    expect(screen.getByTestId('editorial-chapters')).toHaveAttribute('data-ghosts', 'true');
    expect(screen.getByRole('heading', { name: 'landing.day.title' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'landing.home_cta.title' })).toBeInTheDocument();
    expect(screen.getByTestId('landing-eyes')).toBeInTheDocument();
  });

  it('is an indexable page of its own address, in every language', async () => {
    const base = 'https://lia.test';
    vi.stubEnv('NEXT_PUBLIC_APP_URL', base);
    vi.stubEnv('APP_URL_SERVER', '');
    const metadata = await generateMetadata(PARAMS);
    expect(metadata.robots).toBeUndefined();
    expect(metadata.alternates?.canonical).toBe(`${base}/presentation`);
    expect(metadata.alternates?.languages).toMatchObject({
      fr: `${base}/presentation`,
      en: `${base}/en/presentation`,
    });
    expect(metadata.title).toBeTruthy();
    vi.unstubAllEnvs();
  });
});
