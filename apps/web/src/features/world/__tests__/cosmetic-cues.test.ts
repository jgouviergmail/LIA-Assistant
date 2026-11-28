import { expect, it } from 'vitest';
import { WORLD } from '../definition';
import { cosmeticCue } from '../audio/cosmetic-cues';
import { SOUND_FILES } from '../audio/catalogue';
import { COSMETIC_ACTIONS, UNBOUND_RESPONSES } from '../cosmetic-interactions';
it('assigns a distinct local sound to every authored machine and refuses unknown machine identities', () => {
  const machines = WORLD.props.filter(prop => prop.kind === 'machine');
  expect(machines).toHaveLength(3);
  const cues = machines.map(prop => cosmeticCue('machine', prop.id));
  expect(cues).not.toContain(null);
  expect(new Set(cues).size).toBe(3);
  expect(cosmeticCue('machine', 'unknown')).toBeNull();
  expect(cosmeticCue('machine', '__proto__')).toBeNull();
  expect(cosmeticCue('plant')).toBe('leaves');
});

it('gives every response a person can set off a sound of its own, the lamps and screens excepted', () => {
  // A switch and a slide change in silence; everything that moves makes itself heard.
  const silent = new Set(['lamp', 'screen', 'butterfly', 'machine', 'bird']);
  for (const action of [...COSMETIC_ACTIONS, ...UNBOUND_RESPONSES]) {
    if (silent.has(action)) continue;
    const cue = cosmeticCue(action);
    expect(cue, action).not.toBeNull();
    expect(Object.hasOwn(SOUND_FILES, cue ?? ''), action).toBe(true);
  }
  // The poke of the day and the visit of the night are two different sounds.
  expect(cosmeticCue('flamingo')).not.toBe(cosmeticCue('saucer'));
});
