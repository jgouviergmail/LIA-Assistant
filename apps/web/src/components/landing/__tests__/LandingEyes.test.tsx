/**
 * LandingEyes — the chat widget on the landing surface, at rest, lazily.
 *
 * `next/dynamic` is stubbed to a component that echoes its props: the point
 * of this test is the WIRING (surface, resting signals, client-only load),
 * the widget itself is tested in `components/eyes/__tests__`.
 */

import { beforeEach, describe, it, expect, vi } from 'vitest';
import { act, render, screen } from '@testing-library/react';

// `vi.mock` is hoisted above every import and constant: the factory's
// state must be hoisted with it.
const hoisted = vi.hoisted(() => ({ dynamicOptions: [] as unknown[], narrow: false }));

vi.mock('@/hooks/useMediaQuery', () => ({ useMediaQuery: () => hoisted.narrow }));

beforeEach(() => {
  hoisted.narrow = false;
});

vi.mock('next/dynamic', () => ({
  default: (_loader: unknown, options: unknown) => {
    hoisted.dynamicOptions.push(options);
    return (props: Record<string, unknown>) => (
      <div
        data-testid="eyes-widget"
        data-surface={String(props.surface)}
        data-status={String(props.chatStatus)}
        data-phase={String(props.streamPhase)}
        data-hitl={String(props.hitlAwaiting)}
        data-style={String(props.styleId)}
        data-size={String(props.size)}
        data-variant={String(props.variant)}
      />
    );
  },
}));

import { LandingEyes } from '@/components/landing/LandingEyes';

describe('LandingEyes', () => {
  it('mounts the eyes widget on the LANDING surface, with every chat signal at rest', () => {
    render(<LandingEyes />);
    const widget = screen.getByTestId('eyes-widget');
    expect(widget).toHaveAttribute('data-surface', 'landing');
    expect(widget).toHaveAttribute('data-status', 'idle');
    expect(widget).toHaveAttribute('data-phase', 'answer');
    expect(widget).toHaveAttribute('data-hitl', 'false');
  });

  it('presents BIP in 3D at maximum size on desktop', () => {
    render(<LandingEyes />);
    const widget = screen.getByTestId('eyes-widget');
    expect(widget).toHaveAttribute('data-style', 'bip3d');
    expect(widget).toHaveAttribute('data-size', 'xl');
    expect(widget).toHaveAttribute('data-variant', 'male');
  });

  it('leaves the narrow homepage free of a floating widget over its content', () => {
    hoisted.narrow = true;
    render(<LandingEyes />);
    expect(screen.queryByTestId('eyes-widget')).not.toBeInTheDocument();
  });

  it('loads the widget client-only — it positions itself from the viewport', () => {
    expect(hoisted.dynamicOptions).toContainEqual({ ssr: false });
  });

  it('waits until the hero has left the screen when the hero already shows BIP', () => {
    // The short home page draws BIP large in its hero: one BIP at a time (owner's direction
    // of 2026-12-19), the floating one takes over once the hero is passed.
    const observers: ObserverStub[] = [];
    class ObserverStub implements IntersectionObserver {
      readonly root = null;
      readonly rootMargin = '0px';
      readonly scrollMargin = '0px';
      readonly thresholds: readonly number[] = [0];
      constructor(readonly report: IntersectionObserverCallback) {
        observers.push(this);
      }
      observe(): void {}
      unobserve(): void {}
      disconnect(): void {}
      takeRecords(): IntersectionObserverEntry[] {
        return [];
      }
    }
    vi.stubGlobal('IntersectionObserver', ObserverStub);
    const hero = document.createElement('section');
    hero.id = 'home-hero';
    document.body.appendChild(hero);
    const leftTheScreen: IntersectionObserverEntry = {
      boundingClientRect: hero.getBoundingClientRect(),
      intersectionRatio: 0,
      intersectionRect: hero.getBoundingClientRect(),
      isIntersecting: false,
      rootBounds: null,
      target: hero,
      time: 0,
    };

    render(<LandingEyes afterId="home-hero" />);
    expect(screen.queryByTestId('eyes-widget')).not.toBeInTheDocument();

    act(() => {
      observers.forEach(observer => observer.report([leftTheScreen], observer));
    });
    expect(screen.getByTestId('eyes-widget')).toBeInTheDocument();

    hero.remove();
    vi.unstubAllGlobals();
  });
});
