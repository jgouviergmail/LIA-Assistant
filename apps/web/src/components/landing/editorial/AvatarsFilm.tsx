'use client';

import { useState } from 'react';
import record from '../../../../public/landing/avatars/avatars-film.json';
import { Button } from '@/components/ui/button';
import { Pause, Play, StepForward } from '@/lib/icons';
import {
  AVATARS_FILM_PARTS,
  AVATARS_FILM_SIZE,
  avatarsFilmSources,
  partAt,
  type FilmPart,
} from '@/lib/landing/avatars-film';
import { useChapterFilm } from './useChapterFilm';

export interface AvatarsFilmLabels {
  /** What the film shows, read in place of the picture. */
  description: string;
  play: string;
  pause: string;
  next: string;
  /** The line under the film: where it comes from. */
  caption: string;
  /** What is played, part by part: no word is drawn in the picture. */
  parts: Readonly<Record<FilmPart, { title: string; line: string }>>;
}

/** The poster is the whole company: until the film has begun, that is what the words say. */
const ON_THE_POSTER: FilmPart = 'everyone';

/**
 * The 3D avatars in their little theatre, shot from the application's own models
 * (`lib/landing/avatars-film.ts`). One film serves every language: its words are the page's, under
 * the picture, and follow what is played; a reader who has seen enough of a scene asks for the next.
 */
export function AvatarsFilm({ labels }: { labels: AvatarsFilmLabels }) {
  const { video, playing, play, pause, seek, listeners } = useChapterFilm();
  const [part, setPart] = useState<FilmPart>(ON_THE_POSTER);
  const sources = avatarsFilmSources(record);
  const { title, line } = labels.parts[part];

  const next = () => {
    const element = video.current;
    if (!element) return;
    // From the poster, « next » is the first scene.
    const at = element.currentTime > 0 ? AVATARS_FILM_PARTS.indexOf(part) + 1 : 0;
    const begins = record.begins[at % AVATARS_FILM_PARTS.length];
    seek(begins);
    setPart(partAt(record.begins, begins));
    play();
  };

  return (
    <figure>
      <div className="overflow-hidden rounded-2xl border border-border bg-card shadow-[var(--lia-shadow-sm)]">
        <video
          ref={video}
          width={AVATARS_FILM_SIZE.width}
          height={AVATARS_FILM_SIZE.height}
          poster={sources.poster}
          muted
          loop
          playsInline
          preload="none"
          aria-label={labels.description}
          {...listeners}
          onTimeUpdate={event => setPart(partAt(record.begins, event.currentTarget.currentTime))}
          className="block h-auto w-full"
        >
          <source src={sources.webm} type="video/webm" />
          <source src={sources.mp4} type="video/mp4" />
        </video>
        <div className="flex flex-col gap-3 border-t border-border p-4 sm:flex-row sm:items-center sm:justify-between sm:p-5">
          {/* Two lines kept for the words on a phone: the page never moves as they change. */}
          <p className="min-h-[4.5rem] min-w-0 text-sm leading-6 sm:min-h-12">
            <strong className="block text-base font-semibold">{title}</strong>
            <span className="text-muted-foreground">{line}</span>
          </p>
          <div className="flex shrink-0 flex-wrap gap-2">
            <Button type="button" variant="outline" onClick={playing ? pause : play}>
              {playing ? <Pause aria-hidden="true" /> : <Play aria-hidden="true" />}
              {playing ? labels.pause : labels.play}
            </Button>
            <Button type="button" variant="outline" onClick={next}>
              <StepForward aria-hidden="true" />
              {labels.next}
            </Button>
          </div>
        </div>
      </div>
      <figcaption className="mt-3 text-center text-sm leading-relaxed text-muted-foreground">
        {labels.caption}
      </figcaption>
    </figure>
  );
}
