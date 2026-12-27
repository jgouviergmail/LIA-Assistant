/**
 * The demo page is the demonstrator's access page (owner's direction of 2026-12-20): the site's
 * header, the hero with what to know before the button, the screens a visitor can try, what
 * comes after the demo, and the footer — under ONE read of the demonstrator. The guided
 * missions are gone from it.
 */

import { render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

vi.mock('@/components/landing/LandingHeader', () => ({
  LandingHeader: () => <div data-testid="landing-header" />,
}));
vi.mock('@/components/landing/LandingFooter', () => ({
  LandingFooter: () => <div data-testid="landing-footer" />,
}));
vi.mock('@/components/landing/demo-access/DemoAccessHero', () => ({
  DemoAccessHero: () => <div data-testid="demo-hero" />,
}));
vi.mock('@/components/landing/demo-access/DemoCaptureMosaic', () => ({
  DemoCaptureMosaic: ({ captures }: { captures: { key: string; name: string }[] }) => (
    <ul data-testid="demo-mosaic">
      {captures.map(capture => (
        <li key={capture.key}>{capture.name}</li>
      ))}
    </ul>
  ),
}));
vi.mock('@/components/landing/demo-access/DemoOpenButton', () => ({
  DemoOpenButton: ({ label }: { label: string }) => <span data-testid="demo-open">{label}</span>,
}));
vi.mock('@/components/landing/demo-access/DemoAccessViewed', () => ({
  DemoAccessViewed: () => <div data-testid="demo-viewed" />,
}));
vi.mock('@/hooks/useDemoAvailability', () => ({
  DemoAvailabilityProvider: ({ children }: { children: React.ReactNode }) => (
    <div data-testid="demo-provider">{children}</div>
  ),
  useDemoAvailability: () => ({ state: 'checking', url: null, capabilities: null }),
}));
vi.mock('@/components/showroom/GuidedShowroom', () => ({
  GuidedShowroom: () => <div data-testid="guided-showroom" />,
}));

import DemoPage, { generateMetadata } from '../page';

const PARAMS = { params: Promise.resolve({ lng: 'fr' }) };

describe('DemoPage', () => {
  it('draws the access page in order, under one read of the demonstrator', async () => {
    const { container } = render(await DemoPage(PARAMS));

    const provider = screen.getByTestId('demo-provider');
    const order = ['landing-header', 'demo-hero', 'demo-mosaic', 'demo-open', 'landing-footer'];
    const markers = container.querySelectorAll('[data-testid]');
    const positions = order.map(id => {
      const element = screen.getByTestId(id);
      expect(provider).toContainElement(element);
      return Array.prototype.indexOf.call(markers, element);
    });
    expect([...positions].sort((a, b) => a - b)).toEqual(positions);
    expect(screen.getByTestId('demo-viewed')).toBeInTheDocument();
    expect(screen.queryByTestId('guided-showroom')).toBeNull();
  });

  it('hands the mosaic its screens with their names in the page language', async () => {
    render(await DemoPage(PARAMS));

    expect(screen.getByText(/^Agrandir : Consulter et corriger la mémoire$/)).toBeInTheDocument();
    expect(
      screen.getByRole('heading', { level: 2, name: 'Ce que tu peux y essayer' })
    ).toBeInTheDocument();
  });

  it('serves its own indexable metadata', async () => {
    const base = 'https://lia.test';
    vi.stubEnv('NEXT_PUBLIC_APP_URL', base);
    vi.stubEnv('APP_URL_SERVER', '');
    const metadata = await generateMetadata(PARAMS);

    expect(metadata.title).toBe('Essayer LIA : la démo en ligne, gratuite');
    expect(metadata.alternates?.canonical).toBe(`${base}/demo`);
    expect(metadata.robots).toBeUndefined();
    vi.unstubAllEnvs();
  });
});
