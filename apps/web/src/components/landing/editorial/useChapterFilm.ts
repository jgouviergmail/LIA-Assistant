'use client';

import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from 'react';
import { isInView } from '@/lib/in-view';

const REDUCED_MOTION = '(prefers-reduced-motion: reduce)';
/** Seen this much, the film plays; less, it waits (a muted film is never played out of view). */
const IN_VIEW_THRESHOLD = 0.25;

function subscribeToMotion(onChange: () => void) {
  const query = window.matchMedia(REDUCED_MOTION);
  query.addEventListener('change', onChange);
  return () => query.removeEventListener('change', onChange);
}
const motionReduced = () => window.matchMedia(REDUCED_MOTION).matches;
/** The server cannot know the reader's preference: it draws the still poster, as less motion would. */
const motionReducedOnServer = () => true;

/**
 * A muted film that stands for a chapter's picture: it plays only while it is in view and the
 * reader has not asked for less motion (the poster then stands still); the reader's own button
 * pauses it or plays it, whatever that preference.
 */
export function useChapterFilm() {
  const video = useRef<HTMLVideoElement>(null);
  const reduced = useSyncExternalStore(subscribeToMotion, motionReduced, motionReducedOnServer);
  // The reader's own choice, once they pressed the button: it outranks their preference.
  const [chosen, setChosen] = useState<boolean | null>(null);
  // Each press of « play » asks again, even when the film was already wanted (a browser that
  // refused to start it).
  const [asked, setAsked] = useState(0);
  const [inView, setInView] = useState(false);
  const [playing, setPlaying] = useState(false);
  const wanted = chosen ?? !reduced;

  useEffect(() => {
    const element = video.current;
    if (!element) return;
    const observer = new IntersectionObserver(entries => setInView(isInView(entries)), {
      threshold: IN_VIEW_THRESHOLD,
    });
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    const element = video.current;
    if (!element) return;
    if (wanted && inView) {
      element.muted = true;
      // A browser that refuses to start it keeps the poster; the button still offers it.
      element.play().catch(() => undefined);
    } else {
      element.pause();
    }
  }, [wanted, inView, asked]);

  const play = useCallback(() => {
    setChosen(true);
    setAsked(count => count + 1);
  }, []);
  const pause = useCallback(() => setChosen(false), []);
  /** Jumps to a moment of the film; it plays from there if it was playing. */
  const seek = useCallback((seconds: number) => {
    if (video.current) video.current.currentTime = seconds;
  }, []);

  return {
    video,
    playing,
    play,
    pause,
    seek,
    /** What the element tells back: a film that starts or stops says so. */
    listeners: { onPlay: () => setPlaying(true), onPause: () => setPlaying(false) },
  };
}
