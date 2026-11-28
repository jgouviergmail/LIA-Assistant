/**
 * Reading a word or a partner's line aloud with the device's own voice (ADR-396): no server,
 * no spend, nothing recorded. Where the device has no voice for the practised language, the
 * control is not offered.
 */
import type { PracticeLanguage } from '@/types/training';

/** What a voice choice reads of the platform's voices. */
export type SpeechVoice = Pick<SpeechSynthesisVoice, 'lang' | 'name' | 'localService'>;

/** Tags of Chinese voices that speak Cantonese, not the Mandarin practised here. */
const CANTONESE = /^(yue|zh-hk|zh-mo)/;

function tag(lang: string): string {
  return lang.replace(/_/g, '-').toLowerCase();
}

function speaks(voice: SpeechVoice, language: PracticeLanguage): boolean {
  const spoken = tag(voice.lang);
  if (language === 'zh-CN') return !CANTONESE.test(spoken) && /^(zh|cmn)/.test(spoken);
  return spoken === language || spoken.startsWith(`${language}-`);
}

/**
 * The voice that reads the practised language best: its regional variant, else any voice of
 * the language (for Chinese, any Mandarin voice).
 */
export function pickVoice<T extends SpeechVoice>(
  voices: readonly T[],
  language: PracticeLanguage,
  variant: string
): T | null {
  const wanted = tag(variant);
  return (
    voices.find(voice => tag(voice.lang) === wanted) ??
    voices.find(voice => speaks(voice, language)) ??
    null
  );
}
