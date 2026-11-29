import assert from 'node:assert/strict';
import test from 'node:test';
import { landingBeatMap } from '../src/promo/landing-beats.ts';
import { BEAT, FPS, SECTIONS, type SectionId } from '../src/promo/timing.ts';

type Sections = Record<SectionId, { start: number; beats: number }>;

const gaps = (map: Array<[number, number, boolean]>): Array<[number, number]> =>
  map
    .slice(1)
    .map(([ms], i): [number, number] => [map[i][0], ms])
    .filter(([from, to]) => to - from !== 1000);

test('the current cut pulses from the drop to the final hit, silent through the breakdown and the build', () => {
  const map = landingBeatMap(SECTIONS, BEAT, FPS);
  const drop = (SECTIONS.reveal.start * BEAT * 1000) / FPS;
  const final = (SECTIONS.outro.start * BEAT * 1000) / FPS;
  assert.deepEqual(map[0], [drop, 1, drop % 2000 === 0]);
  assert.deepEqual(map.at(-1), [final, 1, true]);
  assert.ok(map.every(([ms], i) => i === 0 || ms > map[i - 1][0]), 'strictly ascending');
  assert.ok(map.every(([ms, , bar]) => bar === (ms % 2000 === 0)), 'bars on the bar lines');
  const breakdownFrom = (SECTIONS.anticipate.start * BEAT * 1000) / FPS;
  const breakdownTo = ((SECTIONS.anticipate.start + SECTIONS.anticipate.beats) * BEAT * 1000) / FPS;
  assert.deepEqual(gaps(map), [
    [breakdownFrom - 1000, breakdownTo],
    [final - 5000, final],
  ]);
});

test('the rule reproduces the map published for the 114-second cut (2026-11-14)', () => {
  // That cut had neither the inbox nor the spaces: every section after `act` started earlier
  // by their beats.
  const inserted = SECTIONS.inbox.beats + SECTIONS.spaces.beats;
  const previous = Object.fromEntries(
    Object.entries(SECTIONS)
      .filter(([id]) => id !== 'inbox' && id !== 'spaces')
      .map(([id, s]) => [id, { ...s, start: s.start >= SECTIONS.anticipate.start ? s.start - inserted : s.start }]),
  ) as Sections;
  const map = landingBeatMap(previous, BEAT, FPS);
  // The published file: 89 entries, 8 s to 108 s, silent 56-63 s and 104-107 s.
  assert.equal(map.length, 89);
  assert.deepEqual(map[0], [8000, 1, true]);
  assert.deepEqual(map.at(-1), [108000, 1, true]);
  assert.deepEqual(gaps(map), [
    [55000, 64000],
    [103000, 108000],
  ]);
  assert.ok(map.slice(1, -1).every(([, weight]) => weight === 0.7));
});
