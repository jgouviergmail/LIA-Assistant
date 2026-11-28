/**
 * One provider day in a line, beside a calendar's day: the glyph, the low and the high,
 * the chance of rain only when there is one. The global i18n stub echoes keys, so the
 * page's own labels are read back by their keys.
 */
import { render } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import type { WeatherPageDay, WeatherPagePlace } from '@/types/weather-page';

import { DayWeather } from '../DayWeather';

function day(overrides: Partial<WeatherPageDay> = {}): WeatherPageDay {
  return {
    date_iso: '2026-11-27',
    temp_min_c: 3.4,
    temp_max_c: 7.6,
    condition_code: 'Rain',
    description: 'Averses',
    precipitation_percent: 60,
    thunderstorm_percent: null,
    sunrise_local: null,
    sunset_local: null,
    ...overrides,
  };
}

const ANNECY: WeatherPagePlace = { name: 'Annecy', source: 'home' };

function drawn(overrides: Partial<WeatherPageDay> = {}, place: WeatherPagePlace = ANNECY) {
  const { container } = render(<DayWeather lng="en" day={day(overrides)} place={place} />);
  return container.firstElementChild as HTMLElement;
}

describe('DayWeather', () => {
  it('reads the low, the high and the chance of rain, with the page labels', () => {
    const line = drawn();

    expect(line.textContent).toContain('3°');
    expect(line.textContent).toContain('8°');
    expect(line.textContent).toContain('60%');
    expect(line.textContent).toContain('Averses');
    expect(line.textContent).toContain('weather_page.low');
    expect(line.textContent).toContain('weather_page.high');
    expect(line.textContent).toContain('weather_page.rain_chance');
    expect(line.querySelector('svg')).not.toBeNull();
  });

  it.each([0, null])('says nothing of rain when its chance is %s', chance => {
    const line = drawn({ precipitation_percent: chance });

    expect(line.textContent).not.toContain('%');
    expect(line.textContent).not.toContain('weather_page.rain_chance');
  });

  it('rounds a negative range as the page does', () => {
    const line = drawn({ temp_min_c: -12.4, temp_max_c: -2.6 });

    expect(line.textContent).toContain('-12°');
    expect(line.textContent).toContain('-3°');
  });

  it('names the place and the provider words in its tooltip', () => {
    expect(drawn().title).toBe('Annecycommon.label_separatorAverses');
  });

  it('names the place by where it comes from when nobody resolved its name', () => {
    const line = drawn({}, { name: null, source: 'last_known' });

    expect(line.title).toBe('weather_page.source.last_knowncommon.label_separatorAverses');
  });

  it('without the provider words, the tooltip is the place alone', () => {
    const line = drawn({ description: '' });

    expect(line.title).toBe('Annecy');
  });

  it('draws no emoji for a condition it has no glyph for, and keeps the figures', () => {
    const line = drawn({ condition_code: 'Unknown', precipitation_percent: 0 });

    expect(line.querySelector('svg')).toBeNull();
    expect(line.textContent).not.toMatch(/\p{Extended_Pictographic}/u);
    expect(line.textContent).toContain('3°');
  });
});
