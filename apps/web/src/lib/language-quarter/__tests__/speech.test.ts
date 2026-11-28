import { describe, expect, it } from 'vitest';
import { pickVoice, type SpeechVoice } from '../speech';

const voice = (lang: string, name = lang): SpeechVoice => ({ lang, name, localService: true });

describe('pickVoice', () => {
  it('prefers the practised variant, then any voice of the language', () => {
    const voices = [voice('en-US'), voice('en-GB'), voice('fr-FR')];
    expect(pickVoice(voices, 'en', 'en-GB')?.lang).toBe('en-GB');
    expect(pickVoice([voice('en-US')], 'en', 'en-GB')?.lang).toBe('en-US');
  });

  it('reads the platform spellings of a tag', () => {
    expect(pickVoice([voice('it_IT')], 'it', 'it-IT')?.lang).toBe('it_IT');
    expect(pickVoice([voice('DE-de')], 'de', 'de-DE')?.lang).toBe('DE-de');
  });

  it('gives Mandarin a Mandarin voice, never Cantonese', () => {
    expect(pickVoice([voice('zh-HK'), voice('zh-TW')], 'zh-CN', 'zh-CN')?.lang).toBe('zh-TW');
    expect(pickVoice([voice('zh-HK'), voice('yue-HK')], 'zh-CN', 'zh-CN')).toBeNull();
    expect(pickVoice([voice('cmn-Hans-CN'), voice('zh-CN')], 'zh-CN', 'zh-CN')?.lang).toBe('zh-CN');
  });

  it('offers nothing where the device has no voice for the language', () => {
    expect(pickVoice([voice('fr-FR')], 'es', 'es-MX')).toBeNull();
    expect(pickVoice([], 'it', 'it-IT')).toBeNull();
  });
});
