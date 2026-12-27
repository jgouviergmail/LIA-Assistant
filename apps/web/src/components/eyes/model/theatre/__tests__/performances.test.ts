/**
 * Every body plays everything it can, on its published model, and nothing of it ever comes
 * apart, stretches, or goes through anything (owner, 2026-12-19: a first version where limbs
 * stretched and a head came off was refused). The person's hand is held to the same.
 */
import { describe, expect, it } from 'vitest';
import { bodyOf, EVERY_BODY, nameOf } from '../../__tests__/published';
import { playedBy, SCENES, type SceneName } from '../repertoire';
import type { Scene } from '../scene';
import { LIMITS, refused, review, type Report } from './inspection';

/** What went too far, said so that one can go and look. */
const said = (report: Report) =>
  refused(report).map(
    fault =>
      `${fault} ${report[fault][0].toFixed(3)} of ${LIMITS[fault]} at ${report[fault][1].toFixed(2)} s`
  );
/** What takes over from another scene is watched from there. */
const after = (name: SceneName) =>
  name === 'met' ? { after: [SCENES.offered, 1.5] as const } : {};

/** One of each family plays everything facing the other side too: a mirror is the same for all. */
const FACING_BOTH_SIDES: ReadonlySet<string> = new Set([
  'bip3d male',
  'boulon3d female',
  'oscar3d male',
  'moss3d female',
  'nimbo3d male',
  'orbit3d female',
  'cozmo3d male',
]);

describe.each(EVERY_BODY.map(one => [nameOf(one), one] as const))('%s', (who, wearer) => {
  const body = bodyOf(wearer);

  it.each(playedBy(body.anatomy))('plays %s without coming apart', name => {
    const scene: Scene = SCENES[name];
    expect(said(review(body, { scene, ...after(name) }))).toEqual([]);
    if (scene.oneSided || !FACING_BOTH_SIDES.has(who)) return;
    expect(said(review(body, { scene, mirrored: true, ...after(name) })), 'in a mirror').toEqual(
      []
    );
  });

  it('is stroked, poked, carried, shaken and dropped without coming apart', () => {
    expect(said(review(body, { scene: null }))).toEqual([]);
  });
});
