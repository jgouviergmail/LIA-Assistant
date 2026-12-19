/**
 * How strong the beat is right now, in [0, 1], for what DRAWS on it (the landing's canvas)
 * instead of being styled by it. 0 while no music plays.
 *
 * Apart from `beat-sync.ts`, which is fetched with the sound only.
 */
let level = 0;

export const beatLevel = (): number => level;

export function setBeatLevel(value: number): void {
  level = value;
}
