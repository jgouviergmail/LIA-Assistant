import { describe, expect, it } from 'vitest';
import type { TextTranslationOptions, TextTranslator } from '@/i18n/types';
import { durationText } from '../media-chrome';

/** Writes the key and its parameters, so that the form chosen is read back. */
const t: TextTranslator = (key: string, options?: TextTranslationOptions) =>
  options ? `${key}${JSON.stringify(options)}` : key;

describe('a duration in words', () => {
  it('says minutes under an hour, hours and minutes past it, and a round hour alone', () => {
    expect(durationText(t, 45)).toBe('media.duration.minutes{"minutes":45}');
    expect(durationText(t, 65)).toBe('media.duration.hours_minutes{"hours":1,"minutes":"05"}');
    expect(durationText(t, 120)).toBe('media.duration.hours{"hours":2}');
  });
});
