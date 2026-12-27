'use client';

/**
 * LIA's eyes on the public landing — the same widget as the chat, on its
 * own surface.
 *
 * The visitor may have no account: the widget needs none. Its three chat
 * signals sit at rest here, the psyche store defaults to disabled (ADR-240's
 * graceful degradation) and everything the face does on its own — breath,
 * idle gestures, mimics, sketches — plays on a resting expression. The
 * position dragged here is the landing's own (`EyesSurface`). The public
 * presentation is BIP in 3D (ADR-425), always awake, at the largest size on desktop.
 * Narrow screens omit the floating widget so it cannot cover the proof or actions.
 * It is independent
 * of the visitor's saved application style, size and gender.
 *
 * Loaded lazily: the landing is the first page a visitor sees, and the rig
 * with its tables must not be on its critical path (bundle discipline).
 * Client-only, because the widget positions itself from the viewport.
 */

import dynamic from 'next/dynamic';
import { useEffect, useState } from 'react';
import { useMediaQuery } from '@/hooks/useMediaQuery';

const EyesWidget = dynamic(
  () => import('@/components/eyes/EyesWidget').then(module => module.EyesWidget),
  { ssr: false }
);

interface LandingEyesProps {
  /**
   * The id of a section that already shows BIP (the short home page's hero, `HOME_HERO_ID`,
   * shared by the page and the hero so the two cannot drift): the floating widget waits until
   * that section reports it has left the screen, so the page never shows two BIPs at once.
   */
  afterId?: string;
}

export function LandingEyes({ afterId }: LandingEyesProps = {}) {
  const narrow = useMediaQuery('(max-width: 639px)');
  const past = usePastSection(afterId);
  if (narrow || !past) return null;
  return (
    <EyesWidget
      surface="landing"
      styleId="bip3d"
      size="xl"
      variant="male"
      chatStatus="idle"
      streamPhase="answer"
      hitlAwaiting={false}
    />
  );
}

/**
 * Whether the named section is off screen, as its observer last reported; true when no section
 * is named. The state is only ever set by the observer, never in the effect's body.
 */
function usePastSection(id: string | undefined): boolean {
  const [past, setPast] = useState(false);

  useEffect(() => {
    if (id === undefined) return;
    const section = document.getElementById(id);
    if (!section) return;
    const observer = new IntersectionObserver(entries => {
      for (const entry of entries) setPast(!entry.isIntersecting);
    });
    observer.observe(section);
    return () => observer.disconnect();
  }, [id]);

  return id === undefined || past;
}
