/**
 * « Pourquoi LIA » and « Et bien plus encore » (owner's direction of 2026-12-19): the thesis and
 * its three pillars, then twelve capabilities, each a door to its chapter of the full
 * presentation.
 */

import { render, screen, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { CapabilityBento } from '../CapabilityBento';
import { WhySection } from '../WhySection';

describe('WhySection', () => {
  it('states the thesis and its three pillars', async () => {
    render(await WhySection({ lng: 'fr' }));

    expect(
      screen.getByRole('heading', {
        level: 2,
        name: 'Plus une IA te connaît, plus elle doit t’appartenir.',
      })
    ).toBeInTheDocument();
    expect(screen.getAllByRole('heading', { level: 3 }).map(h => h.textContent)).toEqual([
      // LIA is « un assistant », a neutral term: named, never « elle » (owner, 2026-12-20).
      'LIA te connaît vraiment.',
      'LIA te rend des comptes.',
      'LIA n’appartient qu’à toi.',
    ]);
  });
});

describe('CapabilityBento', () => {
  it('opens twelve capabilities onto their chapters of the presentation', async () => {
    render(await CapabilityBento({ lng: 'fr' }));

    const list = screen.getByRole('list');
    const tiles = within(list).getAllByRole('link');
    expect(tiles).toHaveLength(12);
    for (const tile of tiles) {
      expect(tile.getAttribute('href')).toMatch(/^\/presentation#[a-z-]+$/);
    }
    expect(screen.getByRole('link', { name: /Tout découvrir/ })).toHaveAttribute(
      'href',
      '/presentation'
    );
  });

  it('prefixes the doors on a non-default language', async () => {
    render(await CapabilityBento({ lng: 'en' }));

    for (const tile of within(screen.getByRole('list')).getAllByRole('link')) {
      expect(tile.getAttribute('href')).toMatch(/^\/en\/presentation#[a-z-]+$/);
    }
  });
});
