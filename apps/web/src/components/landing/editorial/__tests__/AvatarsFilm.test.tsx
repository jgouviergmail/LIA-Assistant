/** The avatars' film on the page: its words follow what is played, and the reader leads it. */
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import record from '../../../../../public/landing/avatars/avatars-film.json';
import { AVATARS_FILM_PARTS, type FilmPart } from '@/lib/landing/avatars-film';
import { AvatarsFilm, type AvatarsFilmLabels } from '../AvatarsFilm';

const said = (part: FilmPart) => ({ title: `title of ${part}`, line: `line of ${part}` });
const LABELS: AvatarsFilmLabels = {
  description: 'The avatars in their little theatre',
  play: 'Play',
  pause: 'Pause',
  next: 'Next scene',
  caption: 'Shot from the application',
  parts: {
    itch: said('itch'),
    coffee: said('coffee'),
    barbell: said('barbell'),
    caught: said('caught'),
    glass: said('glass'),
    battery: said('battery'),
    message: said('message'),
    rewind: said('rewind'),
    bowtie: said('bowtie'),
    thirsty: said('thirsty'),
    triumphs: said('triumphs'),
    arrives: said('arrives'),
    downpour: said('downpour'),
    carousel: said('carousel'),
    saver: said('saver'),
    everyone: said('everyone'),
  },
};

let seen: IntersectionObserverCallback[];
let play: ReturnType<typeof vi.spyOn>;

/** The film comes into view, or leaves it. */
function inView(...crossings: boolean[]) {
  act(() => {
    const observer = new IntersectionObserver(() => {});
    for (const callback of seen.slice())
      callback(
        crossings.map(isIntersecting => ({ isIntersecting }) as IntersectionObserverEntry),
        observer
      );
  });
}
const film = () => screen.getByLabelText<HTMLVideoElement>(LABELS.description);
/** The film has played up to here. */
function playedTo(seconds: number) {
  film().currentTime = seconds;
  fireEvent.timeUpdate(film());
}

beforeEach(() => {
  seen = [];
  vi.stubGlobal(
    'IntersectionObserver',
    class {
      constructor(callback: IntersectionObserverCallback) {
        seen.push(callback);
      }
      observe() {}
      unobserve() {}
      disconnect() {}
    }
  );
  // As a browser does: a film that starts or stops says so.
  play = vi.spyOn(HTMLMediaElement.prototype, 'play').mockImplementation(function (
    this: HTMLMediaElement
  ) {
    this.dispatchEvent(new Event('play'));
    return Promise.resolve();
  });
  vi.spyOn(HTMLMediaElement.prototype, 'pause').mockImplementation(function (
    this: HTMLMediaElement
  ) {
    this.dispatchEvent(new Event('pause'));
  });
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe('AvatarsFilm', () => {
  it('names one film for every language, at its recorded revision, and fetches nothing yet', () => {
    const { container } = render(<AvatarsFilm labels={LABELS} />);
    expect(film()).toHaveAttribute(
      'poster',
      `/landing/avatars/avatars-film.webp?v=${record.poster}`
    );
    expect(
      [...container.querySelectorAll('source')].map(source => source.getAttribute('src'))
    ).toEqual([
      `/landing/avatars/avatars-film.webm?v=${record.webm}`,
      `/landing/avatars/avatars-film.mp4?v=${record.mp4}`,
    ]);
    expect(film()).toHaveProperty('muted', true);
    expect(film()).toHaveAttribute('loop');
    expect(film()).toHaveAttribute('playsinline');
    expect(film()).toHaveAttribute('preload', 'none');
    expect(play).not.toHaveBeenCalled();
  });

  it('says the whole company over its poster, then each scene as it is played', () => {
    render(<AvatarsFilm labels={LABELS} />);
    expect(screen.getByText('title of everyone')).toBeVisible();
    inView(true);
    AVATARS_FILM_PARTS.forEach((part, i) => {
      playedTo(record.begins[i] + 1);
      expect(screen.getByText(`title of ${part}`)).toBeVisible();
      expect(screen.getByText(`line of ${part}`)).toBeVisible();
    });
    playedTo(0.1);
    expect(screen.getByText('title of itch'), 'it begins again').toBeVisible();
  });

  it('goes to the next scene when asked, from the poster to the last one and round again', () => {
    render(<AvatarsFilm labels={LABELS} />);
    const next = screen.getByRole('button', { name: LABELS.next });
    fireEvent.click(next);
    expect(film().currentTime).toBe(0);
    expect(screen.getByText('title of itch')).toBeVisible();
    playedTo(2);
    fireEvent.click(next);
    expect(film().currentTime).toBe(record.begins[1]);
    expect(screen.getByText('title of coffee')).toBeVisible();
    playedTo(record.seconds - 1);
    fireEvent.click(next);
    expect(film().currentTime).toBe(0);
  });

  it('plays for who landed on it while the page was busy', () => {
    render(<AvatarsFilm labels={LABELS} />);
    inView(false, true);
    expect(play).toHaveBeenCalledTimes(1);
  });

  it('plays while it is in view, and the reader has the last word', () => {
    render(<AvatarsFilm labels={LABELS} />);
    inView(true);
    expect(play).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByRole('button', { name: LABELS.pause }));
    expect(screen.getByRole('button', { name: LABELS.play })).toBeVisible();
    play.mockClear();
    inView(false);
    inView(true);
    expect(play).not.toHaveBeenCalled();
    // asking for a scene is asking to see it
    fireEvent.click(screen.getByRole('button', { name: LABELS.next }));
    expect(play).toHaveBeenCalled();
    expect(screen.getByRole('button', { name: LABELS.pause })).toBeVisible();
  });
});
