/**
 * The header row under the pointer (owner request, 2026-11-26): the pointed icon
 * is shown large with its title under it, its neighbours a little less, and the
 * wave follows the pointer along the row.
 *
 * What must hold, read on the rendered row:
 *  - the pointed icon is the large one and the title names it, at once;
 *  - leaving gives the row back exactly as it was;
 *  - the keyboard gets the same wave, a finger gets none;
 *  - the title is the row's own label, never a second accessible name;
 *  - an open menu of the row and a reader who asked for less motion get no wave.
 *
 * jsdom lays nothing out, so the row's geometry is supplied: 36 px slots, 40 px
 * apart, as the header draws them from `lg`.
 */

import { act, fireEvent } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { renderWithProviders, screen } from '@/__tests__/test-utils';
import { DASHBOARD_DESTINATIONS, navEntries } from '@/lib/dashboard-nav';
import { DOCK_TUNING } from '@/lib/dock/dock-wave';

import { DashboardHeaderNav } from '../DashboardHeaderNav';

const ENTRIES = navEntries(DASHBOARD_DESTINATIONS, () => true);
const LABELS = ENTRIES.map(entry =>
  entry.kind === 'group' ? entry.group.labelKey : entry.destination.labelKey
);
const GROUP_AT = ENTRIES.findIndex(entry => entry.kind === 'group');

const SLOT = 36;
const PITCH = 40;
const PEAK = 1 + DOCK_TUNING.glyphGain;

/** Where the row stands; a test moves it to play a resize. */
let rowLeft = 190;

const centre = (index: number): number => rowLeft + 10 + index * PITCH + SLOT / 2;

function row(): HTMLElement {
  return screen.getByRole('navigation');
}

function icons(): HTMLElement[] {
  return Array.from(row().querySelectorAll<HTMLElement>('[data-dock-item]'));
}

function part(index: number, name: 'glyph' | 'tile'): HTMLElement {
  const found = icons()[index].querySelector<HTMLElement>(`[data-dock-${name}]`);
  if (!found) throw new Error(`icon ${index} has no ${name}`);
  return found;
}

/** The scale an icon's glyph is drawn at: 1 when the row left it alone. */
function glyphScale(index: number): number {
  const scale = /scale\(([\d.]+)\)/.exec(part(index, 'glyph').style.transform);
  return scale ? Number(scale[1]) : 1;
}

function title(): HTMLElement {
  const found = row().querySelector<HTMLElement>('[data-dock-label]');
  if (!found) throw new Error('the row has no title');
  return found;
}

/** Whether the row is drawn exactly as the stylesheet draws it. */
function isUntouched(): boolean {
  return icons().every(
    (_, index) =>
      part(index, 'glyph').style.transform === '' && part(index, 'tile').style.transform === ''
  );
}

function point(position: number, pointerType = 'mouse'): void {
  fireEvent.pointerMove(row(), { clientX: position, pointerType });
}

/** Lets the frames due over a span of time run. */
function frames(milliseconds: number): void {
  act(() => {
    vi.advanceTimersByTime(milliseconds);
  });
}

/** The row as the layout draws it, for a set of entries. */
function header(entries = ENTRIES, activeSegment = 'chat') {
  return (
    <DashboardHeaderNav
      entries={entries}
      buildHref={route => `/fr${route}`}
      translate={key => key}
      isActiveRoute={segment => segment === activeSegment}
    />
  );
}

function draw(activeSegment = 'chat') {
  return renderWithProviders(header(ENTRIES, activeSegment));
}

/** The row without one destination. */
function without(segment: string) {
  return ENTRIES.filter(entry => entry.kind === 'group' || entry.destination.segment !== segment);
}

beforeEach(() => {
  rowLeft = 190;
  // The frames alone are played by hand; timers stay real, so `user` works as usual.
  vi.useFakeTimers({
    toFake: ['requestAnimationFrame', 'cancelAnimationFrame', 'performance'],
  });
  vi.spyOn(Element.prototype, 'getBoundingClientRect').mockImplementation(function measured(
    this: Element
  ) {
    if (this.tagName === 'NAV') return new DOMRect(rowLeft, 14, ENTRIES.length * PITCH + 20, SLOT);
    const nav = this.closest('nav');
    if (!nav || !this.hasAttribute('data-dock-item')) return new DOMRect(0, 0, 0, 0);
    const index = Array.from(nav.querySelectorAll('[data-dock-item]')).indexOf(this);
    return new DOMRect(rowLeft + 10 + index * PITCH, 14, SLOT, SLOT);
  });
});

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
});

describe('DashboardHeaderNav, under the pointer', () => {
  it('draws one icon per entry of the row, each with its tile and its glyph', () => {
    draw();

    expect(icons()).toHaveLength(ENTRIES.length);
    expect(isUntouched()).toBe(true);
    expect(title()).toHaveTextContent('');
  });

  it('shows the pointed icon large, its neighbours less, the far ones at their own size', () => {
    draw();
    point(centre(4));
    frames(900);

    expect(glyphScale(4)).toBeCloseTo(PEAK, 2);
    expect(glyphScale(3)).toBeGreaterThan(1.4);
    expect(glyphScale(3)).toBeLessThan(glyphScale(4));
    expect(glyphScale(5)).toBeCloseTo(glyphScale(3), 2);
    // Beyond the wave's reach an icon keeps its size: it only steps aside.
    expect(glyphScale(0)).toBe(1);
    expect(glyphScale(ENTRIES.length - 1)).toBe(1);
    expect(part(0, 'tile').style.transform).toBe(part(0, 'glyph').style.transform);
  });

  it('grows the tile with its glyph, and less than it', () => {
    draw('relations');
    point(centre(4));
    frames(900);

    const tile = /scale\(([\d.]+)\)/.exec(part(4, 'tile').style.transform);
    expect(Number(tile?.[1])).toBeCloseTo(1 + DOCK_TUNING.tileGain, 2);
    expect(Number(tile?.[1])).toBeLessThan(glyphScale(4));
  });

  it('writes the title of the pointed icon under it', () => {
    draw();
    point(centre(4));
    frames(900);

    expect(title()).toHaveTextContent(LABELS[4]);
    expect(title().style.opacity).toBe('1');
    expect(title().style.transform).toBe(`translateX(${(centre(4) - rowLeft).toFixed(1)}px)`);
  });

  it('names the pointed icon before the first frame is drawn', () => {
    draw();
    act(() => {
      point(centre(4));
    });
    frames(17);

    expect(title()).toHaveTextContent(LABELS[4]);
  });

  it('keeps the title out of the accessible names: the icon is named once', () => {
    draw();
    point(centre(4));
    frames(900);

    expect(title()).toHaveAttribute('aria-hidden', 'true');
    expect(screen.getAllByRole('link', { name: LABELS[4] })).toHaveLength(1);
    expect(icons()[4]).not.toHaveAttribute('title');
  });

  it('moves the large icon and renames the title as the pointer glides', () => {
    draw();
    point(centre(4));
    frames(900);

    point(centre(7));
    frames(900);

    expect(title()).toHaveTextContent(LABELS[7]);
    expect(glyphScale(7)).toBeCloseTo(PEAK, 2);
    expect(glyphScale(4)).toBe(1);
  });

  it('names the group like any icon of the row', () => {
    draw();
    point(centre(GROUP_AT));
    frames(900);

    // The first rubric of the row (owner, 2026-12-01): « S'informer ».
    expect(title()).toHaveTextContent('navigation.inform');
    expect(glyphScale(GROUP_AT)).toBeCloseTo(PEAK, 2);
  });

  it('gives the row back as it was when the pointer leaves', () => {
    draw();
    point(centre(4));
    frames(900);

    fireEvent.pointerLeave(row());
    frames(1500);

    expect(isUntouched()).toBe(true);
    expect(title().style.opacity).toBe('0');
    expect(title()).toHaveTextContent('');
  });

  it('leaves the row alone under a finger', () => {
    draw();
    point(centre(4), 'touch');
    frames(900);

    expect(isUntouched()).toBe(true);
    expect(title()).toHaveTextContent('');
  });

  it('draws the same wave on the icon the keyboard reaches, and lets go when it leaves', () => {
    draw();
    act(() => {
      icons()[5].focus();
    });
    frames(900);

    expect(glyphScale(5)).toBeCloseTo(PEAK, 2);
    expect(title()).toHaveTextContent(LABELS[5]);

    act(() => {
      icons()[5].blur();
    });
    frames(1500);
    expect(isUntouched()).toBe(true);
    expect(title()).toHaveTextContent('');
  });

  it('withdraws the wave while the menu of the group is open, and resumes once closed', async () => {
    const { user } = draw();
    point(centre(GROUP_AT));
    frames(900);
    expect(glyphScale(GROUP_AT)).toBeCloseTo(PEAK, 2);

    await user.click(icons()[GROUP_AT]);
    expect(screen.getByRole('menu')).toBeInTheDocument();
    frames(1500);
    expect(isUntouched()).toBe(true);
    expect(title().style.opacity).toBe('0');

    await user.keyboard('{Escape}');
    expect(screen.queryByRole('menu')).not.toBeInTheDocument();
    point(centre(2));
    frames(900);
    expect(glyphScale(2)).toBeCloseTo(PEAK, 2);
  });

  it('shows the title alone to a reader who asked for less motion', () => {
    const matchMedia = vi.mocked(window.matchMedia);
    const usual = matchMedia.getMockImplementation();
    matchMedia.mockImplementation(query => ({
      matches: query === '(prefers-reduced-motion: reduce)',
      media: query,
      onchange: null,
      addListener: vi.fn(),
      removeListener: vi.fn(),
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      dispatchEvent: vi.fn(),
    }));
    try {
      draw();
      point(centre(4));
      frames(100);

      expect(isUntouched()).toBe(true);
      expect(title()).toHaveTextContent(LABELS[4]);
      expect(title().style.opacity).toBe('1');
    } finally {
      if (usual) matchMedia.mockImplementation(usual);
    }
  });

  it('follows the row where a resize moved it', () => {
    draw();
    point(centre(4));
    frames(900);

    rowLeft = 420;
    fireEvent(window, new Event('resize'));
    point(centre(6));
    frames(900);

    expect(glyphScale(6)).toBeCloseTo(PEAK, 2);
    expect(title().style.transform).toBe(`translateX(${(centre(6) - rowLeft).toFixed(1)}px)`);
  });

  it('follows the row when the instance swaps one destination for another', () => {
    // Same number of icons, another one in the fourth slot (Home, the feed, the chat
    // before it): the wave must draw the icon the row shows NOW, never the one it replaced.
    const before = without('sms');
    const after = without('tools');
    const { rerender } = renderWithProviders(header(before));
    point(centre(3));
    frames(900);
    expect(title()).toHaveTextContent('navigation.tools');

    rerender(header(after));
    point(centre(3));
    frames(900);

    expect(screen.getByRole('link', { name: 'navigation.sms' })).toBe(icons()[3]);
    expect(glyphScale(3)).toBeCloseTo(PEAK, 2);
    expect(title()).toHaveTextContent('navigation.sms');
  });

  it('leaves no frame pending once the row is gone', () => {
    const { unmount } = draw();
    point(centre(4));
    expect(vi.getTimerCount()).toBe(1);

    unmount();

    expect(vi.getTimerCount()).toBe(0);
  });
});
