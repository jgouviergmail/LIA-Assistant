/**
 * What a character of the language quarter holds is held out before it and big enough to read
 * (owner's review, 20 Nov): never a slab against its belly, and its hands reach it.
 */
import { describe, expect, it } from 'vitest';
import type { MeshBuilder } from '../art/actor-mesh';
import { folkArm } from '../art/folk-arms';
import { HEAD_BOTTOM, TORSO_FRONT } from '../art/person';
import { paintKit } from '../art/quarter-folk';
import type { PersonInteraction } from '../decor-presentation';
import type { FolkKit } from '../quarter-folk';

interface Block {
  readonly x: number;
  readonly y: number;
  readonly z: number;
  readonly w: number;
  readonly d: number;
  readonly h: number;
  readonly color: string;
}
/** Records the boxes a kit or an arm adds; a detail on a face changes no geometry. */
class Recorder implements MeshBuilder {
  readonly blocks: Block[] = [];
  box(x: number, y: number, z: number, w: number, d: number, h: number, color: string): void {
    this.blocks.push({ x, y, z, w, d, h, color });
  }
  front(): void {}
}
const HOLD: PersonInteraction = { kind: 'hold', phase: 0 };
const STRUM: PersonInteraction = { kind: 'strum', phase: 0 };
const TYPE: PersonInteraction = { kind: 'type', phase: 0 };
/** How far before the torso's front what is held stands, at least. */
const CLEARANCE = 0.08;
const SKIN = '#c58c66';

function kit(kind: FolkKit, gesture: PersonInteraction, seated = false, bob = 0): Block[] {
  const recorder = new Recorder();
  paintKit(recorder, kind, bob, seated, gesture);
  return recorder.blocks;
}
function hands(gesture: PersonInteraction, bob = 0): Block[] {
  const recorder = new Recorder();
  for (const x of [0.02, 0.84]) folkArm(recorder, x, bob, '#2f63a6', SKIN, gesture);
  return recorder.blocks.filter(block => block.color === SKIN);
}
const near = (blocks: readonly Block[]) => Math.min(...blocks.map(b => b.y));
const far = (blocks: readonly Block[]) => Math.max(...blocks.map(b => b.y + b.d));
const left = (blocks: readonly Block[]) => Math.min(...blocks.map(b => b.x));
const right = (blocks: readonly Block[]) => Math.max(...blocks.map(b => b.x + b.w));
const bottom = (blocks: readonly Block[]) => Math.min(...blocks.map(b => b.z));
const top = (blocks: readonly Block[]) => Math.max(...blocks.map(b => b.z + b.h));

describe('what the quarter holds', () => {
  it.each(['map', 'book', 'laptop'] as const)(
    'holds its %s out before the chest, clear of the body, below the face',
    held => {
      const blocks = kit(held, HOLD);
      expect(blocks.length).toBeGreaterThan(0);
      expect(near(blocks)).toBeGreaterThanOrEqual(TORSO_FRONT + CLEARANCE);
      // As wide as the body at least: a thing read at a glance, not a badge on a shirt.
      expect(right(blocks) - left(blocks)).toBeGreaterThanOrEqual(0.7);
      expect(top(blocks)).toBeLessThanOrEqual(HEAD_BOTTOM);
    }
  );

  it.each(['map', 'book', 'laptop'] as const)('reaches its %s with both hands', held => {
    const blocks = kit(held, HOLD);
    // A hand out at the object's near edge, one each side, within its width.
    const reaching = hands(HOLD).filter(palm => palm.y + palm.d >= near(blocks));
    expect(reaching.filter(palm => palm.x < 0.5)).not.toHaveLength(0);
    expect(reaching.filter(palm => palm.x > 0.5)).not.toHaveLength(0);
    for (const palm of reaching) {
      expect(palm.x).toBeGreaterThanOrEqual(left(blocks) - 0.1);
      expect(palm.x + palm.w).toBeLessThanOrEqual(right(blocks) + 0.1);
    }
  });

  it('opens a seated laptop on the knees, its lid standing at their end', () => {
    const elevation = 0.665;
    const bob = elevation - 0.53;
    const blocks = kit('laptop', TYPE, true, bob);
    // On the thighs, never sunk into them, and reaching past the knees' top.
    expect(bottom(blocks)).toBeGreaterThanOrEqual(elevation + 0.12 - 0.001);
    expect(far(blocks)).toBeGreaterThanOrEqual(0.95);
    expect(top(blocks)).toBeLessThanOrEqual(HEAD_BOTTOM + bob);
    // The typing hands are on its keyboard, not above it.
    const keys = hands(TYPE, bob);
    expect(keys.length).toBeGreaterThanOrEqual(2);
    for (const palm of keys) {
      expect(palm.z).toBeLessThanOrEqual(bottom(blocks) + 0.12);
      expect(palm.y + palm.d).toBeGreaterThan(near(blocks));
    }
  });

  it('holds the guitar before the body, its neck out past the side, a hand on each', () => {
    const blocks = kit('guitar', STRUM);
    expect(near(blocks)).toBeGreaterThanOrEqual(TORSO_FRONT + CLEARANCE);
    // The neck runs well past the body and the arm hanging beside it.
    expect(right(blocks)).toBeGreaterThanOrEqual(1.3);
    expect(top(blocks)).toBeLessThanOrEqual(HEAD_BOTTOM);
    const palms = hands(STRUM);
    // The strumming hand in front of its soundboard, the other one out on its neck.
    expect(Math.max(...palms.map(b => b.y + b.d))).toBeGreaterThan(far(blocks));
    expect(Math.max(...palms.map(b => b.x + b.w))).toBeGreaterThanOrEqual(1.05);
  });
});
