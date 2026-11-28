'use client';

import { useCallback, useEffect, useState } from 'react';
import { pickVoice } from '@/lib/language-quarter/speech';
import type { PracticeLanguage } from '@/types/training';

function synthesis(): SpeechSynthesis | null {
  return typeof window !== 'undefined' && 'speechSynthesis' in window
    ? window.speechSynthesis
    : null;
}

/**
 * Read a line aloud with the device's own voice for the practised language. Voices load late
 * on most engines (`voiceschanged`); a device without one offers nothing. Leaving the screen
 * stops what is being read.
 */
export function useLanguageVoice(language: PracticeLanguage | null, variant: string | null) {
  const [voices, setVoices] = useState<SpeechSynthesisVoice[]>([]);
  useEffect(() => {
    const synth = synthesis();
    if (!synth) return;
    const read = () => setVoices(synth.getVoices());
    read();
    synth.addEventListener('voiceschanged', read);
    return () => {
      synth.removeEventListener('voiceschanged', read);
      synth.cancel();
    };
  }, []);
  const voice = language && variant ? pickVoice(voices, language, variant) : null;
  const speak = useCallback(
    (text: string) => {
      const synth = synthesis();
      if (!synth || !voice) return;
      synth.cancel();
      const utterance = new SpeechSynthesisUtterance(text);
      utterance.voice = voice;
      utterance.lang = voice.lang;
      synth.speak(utterance);
    },
    [voice]
  );
  return { available: voice !== null, speak };
}
