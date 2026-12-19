'use client';

import { useEffect, useRef, useState, useSyncExternalStore } from 'react';
import record from '../../../../public/landing/companion/companion-eyes.json';
import { Pause, Play } from '@/lib/icons';
import {
  COMPANION_FILM_SIZE,
  companionFilmLanguage,
  companionFilmSources,
  type CompanionFilmRevisions,
} from '@/lib/landing/companion-film';

/** What the renderer recorded, by language (the guard holds every language to its files). */
const FILMS: Readonly<Record<string, CompanionFilmRevisions>> = record.films;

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

export interface CompanionFilmLabels {
  /** What the film shows, read in place of the picture. */
  description: string;
  play: string;
  pause: string;
  /** The line under the film: where it comes from. */
  caption: string;
}

/**
 * The companion's eyes, filmed from the device's own engine (`lib/landing/companion-film.ts`):
 * every state, gesture, mood and scene it plays, its notices in the page's language. Muted and
 * looped, it plays only while it is in view and the reader has not asked for less motion (the
 * poster then stands still); its button pauses it or plays it, whatever that preference.
 */
export function CompanionFilm({ lng, labels }: { lng: string; labels: CompanionFilmLabels }) {
  const video = useRef<HTMLVideoElement>(null);
  const language = companionFilmLanguage(lng);
  const sources = companionFilmSources(language, FILMS[language]);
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
    const observer = new IntersectionObserver(
      ([entry]) => setInView(entry?.isIntersecting ?? false),
      { threshold: IN_VIEW_THRESHOLD }
    );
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

  const toggle = () => {
    setChosen(!playing);
    if (!playing) setAsked(count => count + 1);
  };

  return (
    <figure>
      <div className="relative flex justify-center rounded-2xl border border-border bg-black px-4 pb-16 pt-8 shadow-[var(--lia-shadow-sm)] sm:pb-10 sm:pt-10">
        <video
          ref={video}
          width={COMPANION_FILM_SIZE.width}
          height={COMPANION_FILM_SIZE.height}
          poster={sources.poster}
          muted
          loop
          playsInline
          preload="none"
          aria-label={labels.description}
          onPlay={() => setPlaying(true)}
          onPause={() => setPlaying(false)}
          className="h-auto w-full max-w-[17rem] rounded-[1.75rem] ring-1 ring-white/15 sm:max-w-[19rem]"
        >
          <source src={sources.webm} type="video/webm" />
          <source src={sources.mp4} type="video/mp4" />
        </video>
        <button
          type="button"
          onClick={toggle}
          className="absolute bottom-3 right-3 inline-flex items-center gap-2 rounded-lg border border-white/20 bg-black/70 px-3 py-2 text-sm font-medium text-white transition-colors hover:bg-white/10 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          {playing ? (
            <Pause className="size-4" aria-hidden="true" />
          ) : (
            <Play className="size-4" aria-hidden="true" />
          )}
          {playing ? labels.pause : labels.play}
        </button>
      </div>
      <figcaption className="mt-3 text-center text-sm leading-relaxed text-muted-foreground">
        {labels.caption}
      </figcaption>
    </figure>
  );
}
