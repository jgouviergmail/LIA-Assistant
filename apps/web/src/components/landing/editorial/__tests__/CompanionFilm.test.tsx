import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import record from '../../../../../public/landing/companion/companion-eyes.json';
import { CompanionFilm } from '../CompanionFilm';

const LABELS = {
  description: 'The companion’s eyes, filmed from its engine',
  play: 'Play',
  pause: 'Pause',
  caption: 'Filmed frame by frame',
};

let observed: { callback: IntersectionObserverCallback; elements: Element[] }[];
let reducedMotion: boolean;
let play: ReturnType<typeof vi.spyOn>;
let pause: ReturnType<typeof vi.spyOn>;

/** The film comes into view, or leaves it. */
function inView(isIntersecting: boolean) {
  act(() => {
    for (const observer of observed)
      observer.callback(
        observer.elements.map(target => ({ target, isIntersecting }) as IntersectionObserverEntry),
        {} as IntersectionObserver
      );
  });
}

beforeEach(() => {
  observed = [];
  reducedMotion = false;
  vi.stubGlobal(
    'IntersectionObserver',
    class {
      private readonly entry: { callback: IntersectionObserverCallback; elements: Element[] };
      constructor(callback: IntersectionObserverCallback) {
        this.entry = { callback, elements: [] };
        observed.push(this.entry);
      }
      observe(element: Element) {
        this.entry.elements.push(element);
      }
      unobserve() {}
      disconnect() {}
    }
  );
  vi.stubGlobal(
    'matchMedia',
    vi.fn((query: string) => ({
      matches: query.includes('prefers-reduced-motion') && reducedMotion,
      media: query,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      addListener: vi.fn(),
      removeListener: vi.fn(),
      onchange: null,
      dispatchEvent: vi.fn(),
    }))
  );
  // As a browser does: a film that starts or stops says so.
  play = vi.spyOn(HTMLMediaElement.prototype, 'play').mockImplementation(function (
    this: HTMLMediaElement
  ) {
    this.dispatchEvent(new Event('play'));
    return Promise.resolve();
  });
  pause = vi.spyOn(HTMLMediaElement.prototype, 'pause').mockImplementation(function (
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

describe('CompanionFilm', () => {
  it('names the film of the page’s language, each file at its recorded revision', () => {
    const { container } = render(<CompanionFilm lng="es" labels={LABELS} />);
    const video = screen.getByLabelText(LABELS.description);
    const revisions = record.films.es;

    expect(video).toHaveAttribute(
      'poster',
      `/landing/companion/companion-eyes.es.webp?v=${revisions.poster}`
    );
    expect(
      [...container.querySelectorAll('source')].map(source => source.getAttribute('src'))
    ).toEqual([
      `/landing/companion/companion-eyes.es.webm?v=${revisions.webm}`,
      `/landing/companion/companion-eyes.es.mp4?v=${revisions.mp4}`,
    ]);
    // Muted, looped, played in place, and nothing fetched before it is asked to play.
    expect(video).toHaveProperty('muted', true);
    expect(video).toHaveAttribute('loop');
    expect(video).toHaveAttribute('playsinline');
    expect(video).toHaveAttribute('preload', 'none');
    expect(screen.getByText(LABELS.caption)).toBeInTheDocument();
  });

  it('shows the English film to a language the device does not speak', () => {
    render(<CompanionFilm lng="pt" labels={LABELS} />);
    expect(screen.getByLabelText(LABELS.description).getAttribute('poster')).toContain(
      'companion-eyes.en.webp'
    );
  });

  it('plays only while it is in view, and stops when it leaves', () => {
    render(<CompanionFilm lng="fr" labels={LABELS} />);
    expect(play).not.toHaveBeenCalled();

    inView(true);
    expect(play).toHaveBeenCalledTimes(1);
    expect(screen.getByRole('button', { name: LABELS.pause })).toBeInTheDocument();

    inView(false);
    expect(pause).toHaveBeenCalled();
    expect(screen.getByRole('button', { name: LABELS.play })).toBeInTheDocument();
  });

  it('keeps its poster still for a reader who asked for less motion, until they press play', () => {
    reducedMotion = true;
    render(<CompanionFilm lng="fr" labels={LABELS} />);
    inView(true);
    expect(play).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole('button', { name: LABELS.play }));
    expect(play).toHaveBeenCalledTimes(1);
    expect(screen.getByRole('button', { name: LABELS.pause })).toBeInTheDocument();
  });

  it('stays paused once the reader paused it, even back in view', () => {
    render(<CompanionFilm lng="fr" labels={LABELS} />);
    inView(true);
    fireEvent.click(screen.getByRole('button', { name: LABELS.pause }));
    expect(screen.getByRole('button', { name: LABELS.play })).toBeInTheDocument();

    play.mockClear();
    inView(false);
    inView(true);
    expect(play).not.toHaveBeenCalled();
  });
});
