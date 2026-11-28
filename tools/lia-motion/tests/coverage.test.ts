import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { FULL_SCENES, FOCUS_SCENES, FEATURE_LABELS } from '../src/content.ts';

const source = readFileSync(
  new URL('../../../apps/web/src/components/landing/editorial/chapters-data.ts', import.meta.url),
  'utf8'
);
const inventory = source.match(
  /export const REQUIRED_FEATURE_KEYS[^=]*=\s*\[([\s\S]*?)\]\s*as const/
);
const keys = [...(inventory?.[1] ?? '').matchAll(/'([^']+)'/g)].map(match => match[1]).sort();

// The chapter film stopped being the landing's presentation on 2026-11-14 (ADR-341
// amendment): the motion-design film in `src/promo` presents what the landing adds
// since. This film keeps its own inventory, complete and still true: every feature
// it names is filmed, and every one is still a public feature of the landing.
test('the chapter film films its whole inventory, and only features still public', () => {
  assert.ok(keys.length > 0, 'canonical public inventory could not be read');
  const filmed = FULL_SCENES.flatMap(scene => scene.beats.flatMap(beat => beat.featureKeys));
  const labelled = Object.keys(FEATURE_LABELS).sort();
  assert.deepEqual([...new Set(filmed)].sort(), labelled);
  assert.deepEqual(
    labelled.filter(key => !keys.includes(key)),
    [],
    'the chapter film names a feature the landing no longer presents'
  );
});

test('the editorial source preserves dedicated focuses for major feature families', () => {
  const kinds = new Set<string>(FOCUS_SCENES.map(scene => scene.kind));
  for (const kind of [
    'avatars',
    'radio',
    'relations',
    'meeting',
    'knowledge',
    'routine',
    'ecosystem',
    'health',
    'journal',
    'habits',
  ]) {
    assert.ok(kinds.has(kind), `missing dedicated demonstration: ${kind}`);
  }
});
