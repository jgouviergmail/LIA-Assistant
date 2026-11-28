/**
 * The page's modes over the API's views: every view belongs to one mode, a mode opens the
 * view it already showed, and a day chosen leaves the view alone but on « tomorrow ».
 */
import { describe, expect, it } from 'vitest';
import { CINEMA_TAB_VIEWS, TV_VIEWS } from '@/types/media';
import {
  CINEMA_MODES,
  EVENING_PARTS,
  NOW_SELECTIONS,
  TV_MODES,
  cinemaModeOf,
  cinemaViewOfMode,
  dayChoice,
  isNowSelection,
  shownDay,
  tvModeOf,
  tvViewOfMode,
} from '../modes';

const DAYS = ['2026-11-26', '2026-11-27', '2026-11-28'];

describe('the guide', () => {
  it('gives every view of the API one of its four modes', () => {
    expect(TV_MODES).toHaveLength(4);
    for (const view of TV_VIEWS) expect(TV_MODES).toContain(tvModeOf(view));
    expect(tvModeOf(null)).toBeNull();
    expect(TV_VIEWS.map(tvModeOf)).toEqual(['live', 'day', 'evening', 'evening', 'day', 'grid']);
  });

  it('opens a mode on the view it already showed', () => {
    // An evening keeps its part; a day keeps « tomorrow », which names its own day.
    expect(tvViewOfMode('evening', 'late')).toBe('late');
    expect(tvViewOfMode('evening', 'live')).toBe('prime');
    expect(tvViewOfMode('day', 'tomorrow')).toBe('tomorrow');
    expect(tvViewOfMode('day', 'grid')).toBe('day');
    expect(tvViewOfMode('live', 'prime')).toBe('live');
    expect(tvViewOfMode('grid', null)).toBe('grid');
    // Every part of an evening is a view of the evening's mode.
    for (const part of EVENING_PARTS) expect(tvModeOf(part)).toBe('evening');
  });

  it('shows the day chosen, today by default, and the second day on « tomorrow »', () => {
    expect(shownDay('prime', null, DAYS)).toBe('2026-11-26');
    expect(shownDay('prime', '2026-11-28', DAYS)).toBe('2026-11-28');
    expect(shownDay('tomorrow', null, DAYS)).toBe('2026-11-27');
    expect(shownDay('tomorrow', null, ['2026-11-26'])).toBeNull();
    expect(shownDay(null, null, [])).toBeNull();
  });

  it('names a day without naming a view, but on « tomorrow »', () => {
    // Today is « no day named »: the address then names nothing.
    expect(dayChoice('prime', '2026-11-26', DAYS)).toEqual({ day: null });
    expect(dayChoice(null, '2026-11-28', DAYS)).toEqual({ day: '2026-11-28' });
    // « Tomorrow » names its own day: another day there is that day's list.
    expect(dayChoice('tomorrow', '2026-11-28', DAYS)).toEqual({ view: 'day', day: '2026-11-28' });
    expect(dayChoice('tomorrow', '2026-11-26', DAYS)).toEqual({ view: 'day', day: null });
  });
});

describe('the cinema', () => {
  it('gives every view of the tab one of its three modes', () => {
    expect(CINEMA_MODES).toHaveLength(3);
    for (const view of CINEMA_TAB_VIEWS) expect(CINEMA_MODES).toContain(cinemaModeOf(view));
    expect(cinemaModeOf(null)).toBeNull();
    expect(cinemaModeOf('upcoming')).toBe('upcoming');
    expect(cinemaModeOf('watchlist')).toBe('watchlist');
  });

  it('holds every other view as a selection of « in cinemas »', () => {
    const selections = CINEMA_TAB_VIEWS.filter(view => cinemaModeOf(view) === 'now');
    expect([...selections].sort()).toEqual([...NOW_SELECTIONS].sort());
    for (const view of NOW_SELECTIONS) expect(isNowSelection(view)).toBe(true);
    expect(isNowSelection('upcoming')).toBe(false);
    expect(isNowSelection('watchlist')).toBe(false);
    expect(isNowSelection(null)).toBe(false);
  });

  it('opens « in cinemas » on the selection it already showed', () => {
    expect(cinemaViewOfMode('now', 'gems')).toBe('gems');
    expect(cinemaViewOfMode('now', 'upcoming')).toBe('all');
    expect(cinemaViewOfMode('now', null)).toBe('all');
    expect(cinemaViewOfMode('upcoming', 'gems')).toBe('upcoming');
    expect(cinemaViewOfMode('watchlist', 'all')).toBe('watchlist');
  });
});
