/**
 * Composition contract of the short home page (`/[lng]`, owner's direction of 2026-12-19): the
 * hero and the film it kept, then the answers to « what for, for whom, how different, how does
 * it work », and the three ways in — everything else lives on `/presentation`. The production
 * contract stays (AuthRedirect, TrackView, JSON-LD, indexable SEO metadata).
 *
 * Sections are mocked to lightweight markers: the oracle is the composition, not the
 * sections' internals (each has its own tests).
 */

import { render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

vi.mock('@/components/seo/JsonLd', () => ({
  SoftwareApplicationJsonLd: () => <div data-testid="jsonld-software" />,
}));
vi.mock('@/components/landing/AuthRedirect', () => ({
  AuthRedirect: () => <div data-testid="auth-redirect" />,
}));
vi.mock('@/components/telemetry/TelemetryBootstrap', () => ({
  TrackView: ({ event }: { event: string }) => <div data-testid="track-view" data-event={event} />,
}));
vi.mock('@/components/landing/LandingHeader', () => ({
  LandingHeader: () => <div data-testid="landing-header" />,
}));
vi.mock('@/components/landing/LandingFooter', () => ({
  LandingFooter: () => <div data-testid="landing-footer" />,
}));
vi.mock('@/components/landing/LandingEyes', () => ({
  LandingEyes: ({ afterId }: { afterId?: string }) => (
    <div data-testid="landing-eyes" data-after={afterId} />
  ),
}));
vi.mock('@/components/landing/video/LandingVideoSection', () => ({
  LandingVideoSection: () => <div data-testid="landing-video-section" />,
}));
vi.mock('@/components/landing/home/HomeHero', () => ({
  HomeHero: () => <div data-testid="home-hero" />,
  HOME_DAYS_ANCHOR: 'everyday',
  HOME_HERO_ID: 'home-hero',
}));
vi.mock('@/components/landing/home/DaySection', () => ({
  DaySection: () => <div data-testid="day-section" />,
}));
vi.mock('@/components/landing/home/WhySection', () => ({
  WhySection: () => <div data-testid="why-section" />,
}));
vi.mock('@/components/landing/home/CapabilityBento', () => ({
  CapabilityBento: () => <div data-testid="capability-bento" />,
}));
vi.mock('@/components/landing/home/DuelSection', () => ({
  DuelSection: () => <div data-testid="duel-section" />,
}));
vi.mock('@/components/landing/home/HomeQuestions', () => ({
  HomeQuestions: () => <div data-testid="home-questions" />,
}));
vi.mock('@/components/landing/home/StartSection', () => ({
  StartSection: () => <div data-testid="start-section" />,
}));
vi.mock('@/hooks/useDemoAvailability', () => ({
  DemoAvailabilityProvider: ({ children }: { children: React.ReactNode }) => (
    <div data-testid="demo-provider">{children}</div>
  ),
}));
vi.mock('@/components/landing/home/MovedAnchors', () => ({
  MovedAnchors: ({ presentationHref }: { presentationHref: string }) => (
    <div data-testid="moved-anchors" data-presentation={presentationHref} />
  ),
}));

import HomePage, { generateMetadata } from '../page';

const PARAMS = { params: Promise.resolve({ lng: 'fr' }) };

describe('HomePage (short home)', () => {
  it('keeps the hero and the film, then answers in order, inside .cosmos', async () => {
    const { container } = render(await HomePage(PARAMS));

    expect(container.querySelector('.landing-page.cosmos')).toBeInTheDocument();
    // Both ways into the demo share one read of the demonstrator.
    expect(screen.getByTestId('demo-provider')).toContainElement(
      screen.getByTestId('start-section')
    );
    const order = [
      'landing-header',
      'home-hero',
      'landing-video-section',
      'day-section',
      'why-section',
      'capability-bento',
      'duel-section',
      'home-questions',
      'start-section',
      'landing-footer',
    ];
    const markers = container.querySelectorAll('[data-testid]');
    const positions = order.map(id =>
      Array.prototype.indexOf.call(markers, screen.getByTestId(id))
    );
    expect([...positions].sort((a, b) => a - b)).toEqual(positions);
  });

  it('hands the old anchors to the presentation and lets BIP float only past the hero', async () => {
    render(await HomePage(PARAMS));

    expect(screen.getByTestId('moved-anchors')).toHaveAttribute(
      'data-presentation',
      '/presentation'
    );
    expect(screen.getByTestId('landing-eyes')).toHaveAttribute('data-after', 'home-hero');
  });

  it('keeps the production contract', async () => {
    render(await HomePage(PARAMS));

    expect(screen.getByTestId('auth-redirect')).toBeInTheDocument();
    expect(screen.getByTestId('track-view')).toHaveAttribute('data-event', 'landing_view');
    expect(screen.getByTestId('jsonld-software')).toBeInTheDocument();
  });

  it('serves indexable SEO metadata (canonical + hreflang, no noindex)', async () => {
    const base = 'https://lia.test';
    vi.stubEnv('NEXT_PUBLIC_APP_URL', base);
    vi.stubEnv('APP_URL_SERVER', '');
    const metadata = await generateMetadata(PARAMS);
    expect(metadata.robots).toBeUndefined();
    expect(metadata.alternates?.canonical).toBe(`${base}/`);
    expect(metadata.alternates?.languages).toMatchObject({
      fr: `${base}/`,
      en: `${base}/en`,
      'x-default': `${base}/`,
    });
    expect(metadata.title).toBeTruthy();
    vi.unstubAllEnvs();
  });

  it('falls back to RELATIVE canonicals when no origin is configured', async () => {
    vi.stubEnv('NEXT_PUBLIC_APP_URL', '');
    vi.stubEnv('APP_URL_SERVER', '');
    const metadata = await generateMetadata(PARAMS);

    expect(metadata.alternates?.canonical).toBe('/');
    expect(metadata.alternates?.languages).toMatchObject({ fr: '/', en: '/en', 'x-default': '/' });
    vi.unstubAllEnvs();
  });
});
