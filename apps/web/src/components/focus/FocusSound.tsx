'use client';

import { useEffect, useRef, useState } from 'react';
import { Button } from '@/components/ui/button';
import { CloudRain, VolumeX } from '@/lib/icons';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { useAmbientAudioPriority } from '@/hooks/useAmbientAudioPriority';
import { useApplicationAccountLifetime } from '@/hooks/useApplicationAccountLifetime';
import { useFocusAudioStore } from '@/stores/focusAudioStore';
import { BrowserWorldAudio } from '@/features/world/audio/browser-audio';
import { Soundscape } from '@/features/world/audio/soundscape';

/** Explicit local opt-in using the existing bounded sound engine and priority owners. */
export function FocusSound({
  lng,
  active,
  ownerId,
}: {
  lng: Language;
  active: boolean;
  ownerId: string;
}) {
  const { t } = useTranslation(lng);
  const { isCurrent } = useApplicationAccountLifetime(ownerId);
  const priority = useAmbientAudioPriority();
  const player = useRef<Soundscape | null>(null);
  const token = useRef(Symbol('focus_audio'));
  const [enabled, setEnabled] = useState(false);
  const [failed, setFailed] = useState(false);
  const claimant = useFocusAudioStore(state => state.owner);
  useEffect(() => {
    const engine = new Soundscape(new BrowserWorldAudio());
    player.current = engine;
    engine.setVolume(0.2);
    void engine.select('rain');
    const owner = token.current;
    return () => {
      engine.destroy();
      player.current = null;
      useFocusAudioStore.getState().release(owner);
    };
  }, []);
  useEffect(() => {
    const engine = player.current;
    const update = () => {
      const paused =
        !active ||
        priority ||
        document.hidden ||
        !isCurrent() ||
        !enabled ||
        claimant !== token.current;
      engine?.pause(paused);
    };
    update();
    document.addEventListener('visibilitychange', update);
    return () => document.removeEventListener('visibilitychange', update);
  }, [active, priority, isCurrent, enabled, claimant]);
  useEffect(() => {
    if (!active) {
      player.current?.disable();
      useFocusAudioStore.getState().release(token.current);
    }
  }, [active]);
  const toggle = async () => {
    if (enabled) {
      player.current?.disable();
      useFocusAudioStore.getState().release(token.current);
      setEnabled(false);
      return;
    }
    if (!active || priority || !isCurrent()) return;
    const engine = player.current;
    useFocusAudioStore.getState().claim(token.current);
    engine?.pause(false);
    const ok = await engine?.enable();
    if (player.current !== engine || !isCurrent()) return;
    setEnabled(!!ok);
    setFailed(!ok);
    if (!ok) useFocusAudioStore.getState().release(token.current);
  };
  const playing = enabled && active;
  return (
    <div className="space-y-1.5">
      <Button
        variant={playing ? 'softPrimary' : 'ghost'}
        className="min-h-11"
        aria-pressed={playing}
        aria-disabled={!active || priority}
        onClick={() => void toggle()}
      >
        {playing ? (
          <VolumeX className="size-4" aria-hidden="true" />
        ) : (
          <CloudRain className="size-4" aria-hidden="true" />
        )}
        {t(playing ? 'focus.sound_off' : 'focus.sound_on')}
      </Button>
      {failed && (
        <p role="status" className="text-sm text-muted-foreground">
          {t('focus.sound_failed')}
        </p>
      )}
    </div>
  );
}
