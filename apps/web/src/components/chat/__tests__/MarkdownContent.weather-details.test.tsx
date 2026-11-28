/**
 * The weather tiles and official alerts survive the chat's sanitizer whole.
 *
 * On the renderer's own HTML (`weather_details_corpus.json`, pinned by the API):
 * the « See more » readings stay a description list (a name per value, read
 * together by assistive technology), the alerts stay a named region whose level
 * the stylesheet reads from a class modifier (the sanitizer strips a list item's
 * `data-*`), and a source is a link only when it is a web address.
 */
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { render, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { MarkdownContent } from '../MarkdownContent';

vi.mock('react-i18next', () => ({ useTranslation: () => ({ t: (key: string) => key }) }));

interface Case {
  id: string;
  html: string;
}
const corpus: Case[] = JSON.parse(
  readFileSync(
    join(process.cwd(), '../api/tests/unit/domains/agents/display/weather_details_corpus.json'),
    'utf8'
  )
);

function card(id: string): string {
  const found = corpus.find(item => item.id === id);
  if (!found) throw new Error(`Missing backend weather fixture ${id}`);
  return found.html;
}

describe('weather details in a chat message', () => {
  it('keeps every reading as a named tile', () => {
    const { container } = render(<MarkdownContent content={card('current_alerts')} />);
    const grid = container.querySelector('dl.lia-weather-details');
    expect(grid).not.toBeNull();
    const tiles = grid!.querySelectorAll(':scope > .lia-weather-detail');
    expect(tiles.length).toBeGreaterThanOrEqual(12);
    for (const tile of tiles) {
      // The classes the stylesheet lays the tile out by survive the sanitizer too.
      expect(tile.querySelector('dt.lia-weather-detail__label')?.textContent?.trim()).toBeTruthy();
      expect(tile.querySelector('dd.lia-weather-detail__value')?.textContent?.trim()).toBeTruthy();
    }
    const names = [...grid!.querySelectorAll('.lia-weather-detail__name')].map(
      name => name.textContent
    );
    expect(names).toContain('Rafales');
    expect(container.textContent).toContain('41 km/h');
    // The glyphs are decoration: their ligature names stay out of the reading.
    for (const glyph of grid!.querySelectorAll('.lia-icon')) {
      expect(glyph).toHaveAttribute('aria-hidden', 'true');
    }
  });

  it('opens the card on the official alerts, levels kept for the stylesheet as class modifiers', () => {
    const { container } = render(<MarkdownContent content={card('current_alerts')} />);
    const region = container.querySelector('div.lia-weather-alerts');
    expect(region).toHaveAttribute('role', 'region');
    expect(region).toHaveAttribute('aria-label', 'Alertes officielles');
    const items = region!.querySelectorAll('li.lia-weather-alert');
    expect(items[0]).toHaveClass('lia-weather-alert--severe');
    expect(items[1]).toHaveClass('lia-weather-alert--moderate');
    const [first] = within(region as HTMLElement).getAllByRole('listitem');
    expect(within(first).getByRole('link', { name: 'Météo-France' })).toHaveAttribute(
      'href',
      'https://vigilance.meteofrance.fr/'
    );
    // In force on the corpus clock (Friday 18:30 in Paris), ending on Saturday.
    expect(first.textContent).toContain("Jusqu'à Sam 06:00");
  });

  it('states the alerts once at the head of a series, and says when they could not be read', () => {
    const series = render(<MarkdownContent content={card('forecast_alerts')} />).container;
    expect(series.querySelectorAll('div.lia-weather-alerts')).toHaveLength(1);
    expect(series.querySelector('.lia-weather-slot div.lia-weather-alerts')).toBeNull();
    const blind = render(<MarkdownContent content={card('alerts_unavailable')} />).container;
    expect(blind.querySelector('.lia-weather-alerts__note')?.textContent).toContain(
      'Alertes officielles indisponibles'
    );
  });
});
