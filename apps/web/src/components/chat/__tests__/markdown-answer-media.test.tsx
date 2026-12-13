/**
 * The pictures and videos an answer places, drawn from its HTML (2026-12-11).
 *
 * The server hands a set (`data-media-set`) at the size the response model chose; the page
 * draws a picture as a tile that opens a lightbox and a video as its thumbnail, opened where
 * it lives (never embedded). A picture learns its own proportions when it loads, so one
 * alone on its row shows whole. A picture that does not load leaves; what was left out is
 * said; an attribute the page cannot read leaves the server's static fallback in place.
 */

import { fireEvent, render, screen, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const { trackAnswerRefusal, checkPageFreshness, i18n } = vi.hoisted(() => ({
  trackAnswerRefusal: vi.fn(),
  checkPageFreshness: vi.fn(async (_maxAgeMs?: number) => false),
  // A stable `t` that shows what it was asked to say: the key and its values.
  i18n: {
    t: (key: string, values?: Record<string, unknown>) =>
      values ? `${key} ${Object.values(values).join(' ')}` : key,
    i18n: { language: 'en' },
  },
}));
vi.mock('@/lib/product-telemetry', () => ({ trackAnswerRefusal }));
vi.mock('@/lib/page-freshness', () => ({ checkPageFreshness, remindStalePage: vi.fn() }));
vi.mock('react-i18next', () => ({ useTranslation: () => i18n }));

import { MarkdownAnswerMedia } from '../markdown-answer-media';
import type { MediaSet } from '@/lib/answer-media';

const PHOTO = 'https://images.example.test/trail.jpg';
const TRAIL = 'https://www.example.test/trail/1';
const VIDEO = 'https://www.youtube.com/watch?v=dQw4w9WgXcQ';
const POSTER = 'https://i.ytimg.com/vi/dQw4w9WgXcQ/hqdefault.jpg';
const INLINE = 'data:image/webp;base64,UklGRhoAAABXRUJQVlA4TA0AAAAvAAAAEAcQERGIiP4HAA==';

function set(overrides: Partial<MediaSet> = {}): MediaSet {
  return {
    version: 1,
    items: [
      { kind: 'image', src: PHOTO, link: TRAIL, caption: 'Tour du Mont Blanc' },
      { kind: 'video', src: POSTER, link: VIDEO, caption: 'Five days around the massif' },
      { kind: 'image', src: INLINE, link: null, caption: null },
    ],
    omitted: 0,
    cut: false,
    ...overrides,
  };
}

function draw(wire: unknown) {
  return render(
    <MarkdownAnswerMedia
      className="lia-media"
      data-media-set={typeof wire === 'string' ? wire : JSON.stringify(wire)}
    >
      <ul className="lia-media__fallback">
        <li>Static fallback</li>
      </ul>
    </MarkdownAnswerMedia>
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  checkPageFreshness.mockResolvedValue(false);
});

describe('MarkdownAnswerMedia', () => {
  it('draws each picture as a tile that opens it, each video as a link to its site', () => {
    draw(set());

    expect(screen.queryByText('Static fallback')).toBeNull();
    const pictures = screen.getAllByRole('button', { name: /^answer_media\.enlarge/ });
    expect(pictures).toHaveLength(2);
    const video = screen.getByRole('link', { name: /youtube\.com/ });
    expect(video).toHaveAttribute('href', VIDEO);
    expect(video).toHaveAttribute('target', '_blank');
    expect(video).toHaveAttribute('rel', expect.stringContaining('noopener'));
    // A caption that names a page opens that page.
    expect(screen.getByRole('link', { name: 'Tour du Mont Blanc' })).toHaveAttribute('href', TRAIL);
  });

  it('keeps the size the response model chose on the block', () => {
    const { container } = render(
      <MarkdownAnswerMedia
        className="lia-media lia-media--large"
        data-media-set={JSON.stringify(set())}
      >
        <ul className="lia-media__fallback" />
      </MarkdownAnswerMedia>
    );

    expect(container.firstElementChild).toHaveClass('lia-media', 'lia-media--large');
  });

  it('says a lone picture’s proportions once, on its block: never on its tile too', () => {
    const { container } = draw(set({ items: [set().items[0]] }));
    const image = container.querySelector('img') as HTMLImageElement;
    const block = container.firstElementChild as HTMLElement;
    expect(block).not.toHaveAttribute('data-natural');
    Object.defineProperty(image, 'naturalWidth', { configurable: true, value: 1200 });
    Object.defineProperty(image, 'naturalHeight', { configurable: true, value: 800 });

    fireEvent.load(image);

    expect(block.style.getPropertyValue('--lia-media-natural-ratio')).toBe('1.5');
    const tile = container.querySelector('figure') as HTMLElement;
    expect(tile).not.toHaveAttribute('data-natural');
    expect(tile.style.getPropertyValue('--lia-media-natural-ratio')).toBe('');
  });

  it('hands a lone picture’s proportions to its block, so a block beside words fits it', () => {
    const { container } = draw(set({ items: [set().items[0]] }));
    const image = container.querySelector('img') as HTMLImageElement;
    Object.defineProperty(image, 'naturalWidth', { configurable: true, value: 360 });
    Object.defineProperty(image, 'naturalHeight', { configurable: true, value: 540 });

    fireEvent.load(image);

    const block = container.firstElementChild as HTMLElement;
    expect(block).toHaveAttribute('data-natural');
    expect(block.style.getPropertyValue('--lia-media-natural-w')).toBe('360px');
    expect(Number(block.style.getPropertyValue('--lia-media-natural-ratio'))).toBeCloseTo(2 / 3);
  });

  it('leaves a group’s block to its tiles: each picture keeps its own proportions', () => {
    const { container } = draw(set());
    const image = container.querySelector('img') as HTMLImageElement;
    Object.defineProperty(image, 'naturalWidth', { configurable: true, value: 800 });
    Object.defineProperty(image, 'naturalHeight', { configurable: true, value: 600 });

    fireEvent.load(image);

    expect(container.firstElementChild).not.toHaveAttribute('data-natural');
    expect(container.querySelector('figure[data-natural]')).not.toBeNull();
  });

  it('keeps the size’s frame for a picture that loads without proportions', () => {
    const { container } = draw(set({ items: [set().items[0]] }));
    const image = container.querySelector('img') as HTMLImageElement;
    Object.defineProperty(image, 'naturalWidth', { configurable: true, value: 0 });
    Object.defineProperty(image, 'naturalHeight', { configurable: true, value: 0 });

    fireEvent.load(image);

    expect(container.querySelector('figure')).not.toHaveAttribute('data-natural');
  });

  it('never tells a third-party host which page loaded its picture', () => {
    const { container } = draw(set());

    for (const image of container.querySelectorAll('img')) {
      expect(image).toHaveAttribute('referrerpolicy', 'no-referrer');
      expect(image).toHaveAttribute('loading', 'lazy');
    }
  });

  it('opens a picture in a lightbox that walks the pictures alone', () => {
    draw(set());

    fireEvent.click(screen.getAllByRole('button', { name: /^answer_media\.enlarge/ })[0]);

    const dialog = screen.getByRole('dialog');
    // Over the whole page, never inside the message: a bubble or a card that contains
    // its layout would otherwise hold the lightbox to its own box.
    expect(dialog.closest('.lia-media')).toBeNull();
    expect(within(dialog).getByRole('img')).toHaveAttribute('src', PHOTO);
    fireEvent.click(within(dialog).getByRole('button', { name: 'common.next' }));
    expect(within(dialog).getByRole('img')).toHaveAttribute('src', INLINE);
  });

  it('lets a picture that does not load leave, and says when none could', () => {
    const { container } = draw(
      set({ items: [{ kind: 'image', src: PHOTO, link: null, caption: 'Only' }] })
    );

    fireEvent.error(container.querySelector('img')!);

    expect(screen.queryByRole('button', { name: /^answer_media\.enlarge/ })).toBeNull();
    expect(screen.getByRole('status')).toHaveTextContent('answer_media.unavailable');
  });

  it('keeps a video whose thumbnail does not load: its link still works', () => {
    const { container } = draw(
      set({ items: [{ kind: 'video', src: POSTER, link: VIDEO, caption: 'Clip' }] })
    );

    fireEvent.error(container.querySelector('img')!);

    expect(screen.getByRole('link', { name: /youtube\.com/ })).toHaveAttribute('href', VIDEO);
    expect(container.querySelector('img')).toBeNull();
  });

  it('says what was left out and when the result could not be read whole', () => {
    draw(set({ omitted: 3, cut: true }));

    expect(screen.getByText('answer_media.omitted 3')).toBeInTheDocument();
    expect(screen.getByText('answer_media.cut')).toBeInTheDocument();
  });

  it('never hands the browser an address it should not follow, whatever the attribute says', () => {
    const { container } = draw(
      set({
        items: [
          {
            kind: 'image',
            src: 'http://images.example.test/a.jpg',
            link: null,
            caption: 'Plain http',
          },
          { kind: 'image', src: PHOTO, link: 'javascript:alert(1)', caption: 'Forged link' },
          { kind: 'video', src: null, link: 'javascript:alert(2)', caption: 'Forged video' },
        ],
      })
    );

    expect([...container.querySelectorAll('img')].map(image => image.getAttribute('src'))).toEqual([
      PHOTO,
    ]);
    for (const anchor of container.querySelectorAll('a')) {
      expect(anchor.getAttribute('href')).toMatch(/^https:/);
    }
    expect(screen.getByText('Forged link')).toBeInTheDocument();
  });

  it('leaves the static fallback when it cannot read the attribute, and says so', async () => {
    draw({ version: 1, items: [{ kind: 'audio', src: PHOTO, link: null, caption: null }] });

    expect(screen.getByText('Static fallback')).toBeInTheDocument();
    await vi.waitFor(() => expect(trackAnswerRefusal).toHaveBeenCalledOnce());
  });

  it('leaves the static fallback for an attribute that is no JSON', () => {
    draw('{not json');

    expect(screen.getByText('Static fallback')).toBeInTheDocument();
  });
});
