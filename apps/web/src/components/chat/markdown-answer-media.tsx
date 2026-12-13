'use client';

/**
 * The pictures and videos an answer places, drawn where the response model put them
 * (`<div class="lia-media" data-media-set="…">`, owner rules 2026-12-11).
 *
 * The server finds them in the turn's results (`data_registry/media.py`), the model places
 * them by marker and the server writes each marker as this block (`display/answer_media.py`);
 * the page draws a picture as a tile that opens the lightbox and a video as its thumbnail,
 * opened on its own site in a new tab — never embedded. A picture that does not load leaves
 * its tile; what was left out, and a result too long to read whole, are said. An attribute
 * the page cannot read leaves the server's static fallback in place, and the refusal is
 * reported (ADR-411). A marker still being written (no set yet) draws nothing.
 */

import {
  useCallback,
  useMemo,
  useState,
  type ComponentPropsWithoutRef,
  type CSSProperties,
  type SyntheticEvent,
} from 'react';
import { createPortal } from 'react-dom';
import type { ExtraProps } from 'react-markdown';
import { useTranslation } from 'react-i18next';
import { ImageLightbox } from '@/components/ui/image-lightbox';
import { useAnswerPart } from '@/hooks/useAnswerPart';
import { CONVERSATION_MESSAGES } from '@/lib/answer-origins';
import { Play } from '@/lib/icons';
import {
  ANSWER_MEDIA_MAX_CHARS,
  httpsAddress,
  linkHost,
  mediaSetSchema,
  pictureSource,
  type MediaSet,
  type Medium,
} from '@/lib/answer-media';
import { jsonText } from '@/lib/server-answer';
import { hasSearchMatch } from './markdown-search-matches';

type Props = ComponentPropsWithoutRef<'div'> & ExtraProps & { 'data-media-set'?: string };

/** A medium the page may draw: every address it hands the browser checked here. */
type Tile =
  | { kind: 'image'; src: string; link: string | null; caption: string | null }
  | { kind: 'video'; src: string | null; link: string; caption: string | null };

function tileOf(medium: Medium): Tile | null {
  const link = httpsAddress(medium.link);
  if (medium.kind === 'video') {
    return link
      ? { kind: 'video', src: pictureSource(medium.src), link, caption: medium.caption }
      : null;
  }
  const src = pictureSource(medium.src);
  return src ? { kind: 'image', src, link, caption: medium.caption } : null;
}

export function MarkdownAnswerMedia({
  node,
  children,
  style,
  'data-media-set': wire,
  ...props
}: Props) {
  const media = useAnswerPart(
    mediaSetSchema,
    useMemo(() => jsonText(wire, ANSWER_MEDIA_MAX_CHARS), [wire]),
    { ...CONVERSATION_MESSAGES, part: 'answer_media' }
  );
  // A lone picture's proportions belong to the block: beside words, it is as wide as the
  // picture it shows. Learnt for this set only: another answer's set starts unknown.
  const [learnt, setLearnt] = useState<{ wire: string | undefined; natural: Natural }>({
    wire: undefined,
    natural: null,
  });
  const single = media?.items.length === 1;
  const natural = single && learnt.wire === wire ? learnt.natural : null;
  const learn = useCallback((found: Natural) => setLearnt({ wire, natural: found }), [wire]);
  return (
    <div
      {...props}
      data-natural={natural ? '' : undefined}
      style={natural ? { ...style, ...naturalStyle(natural) } : style}
    >
      {media && !hasSearchMatch(node) ? (
        <AnswerMediaGrid key={wire} media={media} onNatural={single ? learn : undefined} />
      ) : (
        children
      )}
    </div>
  );
}

function AnswerMediaGrid({
  media,
  onNatural,
}: {
  media: MediaSet;
  onNatural?: (natural: Natural) => void;
}) {
  const tiles = useMemo(() => media.items.flatMap(medium => tileOf(medium) ?? []), [media]);
  const [failed, setFailed] = useState<ReadonlySet<string>>(() => new Set());
  const [opened, setOpened] = useState<number | null>(null);
  const shown = tiles.filter(tile => tile.kind === 'video' || !failed.has(tile.src));
  const pictures = shown.filter(
    (tile): tile is Extract<Tile, { kind: 'image' }> => tile.kind === 'image'
  );
  const fail = useCallback((src: string) => setFailed(before => new Set(before).add(src)), []);
  return (
    <>
      {shown.length > 0 ? (
        <ul className="lia-media__grid">
          {shown.map(tile => (
            <li key={`${tile.kind}:${tile.kind === 'video' ? tile.link : tile.src}`}>
              {tile.kind === 'video' ? (
                <VideoTile tile={tile} />
              ) : (
                <PictureTile
                  tile={tile}
                  onOpen={() => setOpened(pictures.indexOf(tile))}
                  onError={() => fail(tile.src)}
                  onNatural={onNatural}
                />
              )}
            </li>
          ))}
        </ul>
      ) : null}
      <MediaNotes
        omitted={media.omitted}
        cut={media.cut}
        unavailable={tiles.length > 0 && shown.length === 0}
      />
      <PictureLightbox pictures={pictures} opened={opened} onMove={setOpened} />
    </>
  );
}

function MediaCaption({ caption, link }: { caption: string | null; link: string | null }) {
  if (!caption && !link) return null;
  return (
    <figcaption className="lia-media__caption">
      {link ? (
        <a href={link} target="_blank" rel="noopener noreferrer">
          {caption ?? linkHost(link)}
        </a>
      ) : (
        caption
      )}
    </figcaption>
  );
}

/** A picture's own proportions, learnt when it loads: none until then, or when it has none. */
type Natural = { width: number; height: number } | null;

/**
 * The style that hands a loaded picture's proportions to the stylesheet, which shows a
 * picture whole at them when the block says so (never more than twice its own pixels); a
 * cropped picture keeps the block's frame.
 */
function naturalStyle(natural: Natural): CSSProperties | undefined {
  return natural
    ? {
        ['--lia-media-natural-ratio' as string]: String(natural.width / natural.height),
        ['--lia-media-natural-w' as string]: `${natural.width}px`,
      }
    : undefined;
}

function PictureTile({
  tile,
  onOpen,
  onError,
  onNatural,
}: {
  tile: Extract<Tile, { kind: 'image' }>;
  onOpen: () => void;
  onError: () => void;
  onNatural?: (natural: Natural) => void;
}) {
  const { t } = useTranslation();
  // A picture alone hands its proportions to its block (`onNatural`); in a group each tile
  // keeps its own. Said once, where the stylesheet reads it.
  const [natural, setNatural] = useState<Natural>(null);
  const learn = useCallback(
    (event: SyntheticEvent<HTMLImageElement>) => {
      const { naturalWidth: width, naturalHeight: height } = event.currentTarget;
      const found = width > 0 && height > 0 ? { width, height } : null;
      if (onNatural) onNatural(found);
      else setNatural(found);
    },
    [onNatural]
  );
  return (
    <figure
      className="lia-media__tile"
      data-natural={natural ? '' : undefined}
      style={naturalStyle(natural)}
    >
      <button
        type="button"
        className="lia-media__frame"
        onClick={onOpen}
        aria-label={t('answer_media.enlarge', {
          caption: tile.caption ?? t('answer_media.picture'),
        })}
      >
        {/* eslint-disable-next-line @next/next/no-img-element -- a third-party picture or an inline WebP: never through the optimizer, which would fetch it from the server */}
        <img
          className="lia-media__picture"
          src={tile.src}
          alt=""
          loading="lazy"
          decoding="async"
          referrerPolicy="no-referrer"
          onLoad={learn}
          onError={onError}
        />
      </button>
      <MediaCaption caption={tile.caption} link={tile.link} />
    </figure>
  );
}

function VideoTile({ tile }: { tile: Extract<Tile, { kind: 'video' }> }) {
  const { t } = useTranslation();
  const [posterFailed, setPosterFailed] = useState(false);
  const label = t('answer_media.watch', {
    caption: tile.caption ?? t('answer_media.video'),
    host: linkHost(tile.link),
  });
  return (
    <figure className="lia-media__tile lia-media__tile--video">
      <a
        className="lia-media__frame"
        href={tile.link}
        target="_blank"
        rel="noopener noreferrer"
        aria-label={label}
      >
        {tile.src && !posterFailed ? (
          // eslint-disable-next-line @next/next/no-img-element -- a third-party thumbnail: never through the optimizer, which would fetch it from the server
          <img
            className="lia-media__picture"
            src={tile.src}
            alt=""
            loading="lazy"
            decoding="async"
            referrerPolicy="no-referrer"
            onError={() => setPosterFailed(true)}
          />
        ) : (
          <span className="lia-media__blank" aria-hidden="true" />
        )}
        <span className="lia-media__play" aria-hidden="true">
          <Play />
        </span>
      </a>
      <MediaCaption caption={tile.caption} link={null} />
    </figure>
  );
}

/** What the set could not show, said in one region that stays, so a change is announced. */
function MediaNotes({
  omitted,
  cut,
  unavailable,
}: {
  omitted: number;
  cut: boolean;
  unavailable: boolean;
}) {
  const { t } = useTranslation();
  const notes = [
    unavailable ? t('answer_media.unavailable') : null,
    omitted > 0 ? t('answer_media.omitted', { count: omitted }) : null,
    cut ? t('answer_media.cut') : null,
  ].filter((note): note is string => note !== null);
  return (
    <div role="status" className="lia-media__notes">
      {notes.map(note => (
        <p key={note}>{note}</p>
      ))}
    </div>
  );
}

function PictureLightbox({
  pictures,
  opened,
  onMove,
}: {
  pictures: ReadonlyArray<Extract<Tile, { kind: 'image' }>>;
  opened: number | null;
  onMove: (index: number | null) => void;
}) {
  const { t } = useTranslation();
  const current = opened === null ? undefined : pictures[opened];
  if (opened === null || current === undefined || typeof document === 'undefined') return null;
  const total = pictures.length;
  const several = total > 1;
  // Over the whole page: the message and its cards contain their layout, which would
  // otherwise hold a fixed lightbox to their own box (as the place gallery does).
  return createPortal(
    <ImageLightbox
      src={current.src}
      alt={current.caption ?? t('answer_media.picture')}
      isOpen
      onClose={() => onMove(null)}
      onPrev={several ? () => onMove((opened - 1 + total) % total) : undefined}
      onNext={several ? () => onMove((opened + 1) % total) : undefined}
      position={several ? { current: opened + 1, total } : undefined}
      caption={
        current.link ? (
          <a href={current.link} target="_blank" rel="noopener noreferrer">
            {current.caption ?? linkHost(current.link)}
          </a>
        ) : (
          (current.caption ?? undefined)
        )
      }
    />,
    document.body
  );
}
