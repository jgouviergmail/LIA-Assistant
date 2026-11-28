import { act, renderHook } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { useLanguageVoice } from '../useLanguageVoice';

/** The utterances the device was asked to read, as the platform receives them. */
class Utterance {
  voice: SpeechSynthesisVoice | null = null;
  lang = '';
  constructor(readonly text: string) {}
}
const spoken: Utterance[] = [];
const german = {
  lang: 'de-DE',
  name: 'Anna',
  localService: true,
  default: false,
  voiceURI: 'anna',
};
const synth = {
  getVoices: () => [german],
  speak: (utterance: Utterance) => spoken.push(utterance),
  cancel: vi.fn(),
  addEventListener: vi.fn(),
  removeEventListener: vi.fn(),
};

beforeEach(() => {
  spoken.length = 0;
  vi.stubGlobal('speechSynthesis', synth);
  vi.stubGlobal('SpeechSynthesisUtterance', Utterance);
});
afterEach(() => vi.unstubAllGlobals());

it('reads a line with the voice of the practised language', () => {
  const { result } = renderHook(() => useLanguageVoice('de', 'de-DE'));
  expect(result.current.available).toBe(true);
  act(() => result.current.speak('Hallo! Was darf es sein?'));
  expect(spoken).toHaveLength(1);
  expect(spoken[0].text).toBe('Hallo! Was darf es sein?');
  expect(spoken[0].voice).toBe(german);
  expect(spoken[0].lang).toBe('de-DE');
});

it('offers nothing for a language the device has no voice for', () => {
  const { result } = renderHook(() => useLanguageVoice('zh-CN', 'zh-CN'));
  expect(result.current.available).toBe(false);
  act(() => result.current.speak('你好'));
  expect(spoken).toHaveLength(0);
});
