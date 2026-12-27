'use client';

/**
 * « Ce que tu peux y essayer »: screens of the real application, each in a window frame, and
 * only those the demonstrator offers (`capturesOffered`). A screen opens full size in the shared
 * viewer (`ImageLightbox`: arrows move, Escape closes, the focus returns to the screen chosen).
 *
 * Every word and every file is prepared by the server (the captions in the page's language, the
 * pre-written WebP variants of ADR-330): the island only filters and opens.
 */

import { useState } from 'react';
import { createPortal } from 'react-dom';

import { ImageLightbox } from '@/components/ui/image-lightbox';
import { useDemoAvailability } from '@/hooks/useDemoAvailability';
import type { CaptureImage } from '@/lib/landing/capture-images';

import { capturesOffered } from './demo-captures';

/** One screen of the mosaic, as the server prepared it. */
export interface MosaicCapture extends CaptureImage {
  key: string;
  /** The capability that must be on; null for a screen every instance has. */
  requires: string | null;
  /** Its caption, in the page's language. */
  label: string;
  /** The tile's accessible name (« Agrandir : <caption> »). */
  name: string;
}

/** A tile is a third of the page's 72rem rail from `lg`, half of it from `sm`. */
const TILE_SIZES = '(min-width: 1024px) 24rem, (min-width: 640px) 50vw, 100vw';

export function DemoCaptureMosaic({ captures }: { captures: readonly MosaicCapture[] }) {
  const { capabilities } = useDemoAvailability();
  const offered = capturesOffered(captures, capabilities);
  const [opened, setOpened] = useState<number | null>(null);
  const shown = opened === null ? null : (offered[opened] ?? null);

  return (
    <>
      <ul className="grid grid-cols-1 gap-x-6 gap-y-8 sm:grid-cols-2 lg:grid-cols-3">
        {offered.map((capture, index) => (
          <li key={capture.key}>
            <button
              type="button"
              aria-label={capture.name}
              aria-haspopup="dialog"
              onClick={() => setOpened(index)}
              className="group flex w-full flex-col gap-3 rounded-surface text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            >
              <span className="block overflow-hidden rounded-lg border bg-card shadow-sm motion-safe:transition-transform group-hover:-translate-y-0.5">
                <span className="flex items-center gap-1.5 border-b px-3 py-2" aria-hidden="true">
                  <span className="size-2 rounded-full bg-muted-foreground/40" />
                  <span className="size-2 rounded-full bg-muted-foreground/40" />
                  <span className="size-2 rounded-full bg-muted-foreground/40" />
                </span>
                {/* eslint-disable-next-line @next/next/no-img-element -- pre-written WebP variants (ADR-330), never the optimizer */}
                <img
                  src={capture.stageSrc}
                  srcSet={capture.srcSet}
                  sizes={TILE_SIZES}
                  alt=""
                  width={capture.width}
                  height={capture.height}
                  loading="lazy"
                  decoding="async"
                  className="block aspect-[16/10] w-full object-cover object-top"
                />
              </span>
              <span className="text-sm leading-6 text-muted-foreground">{capture.label}</span>
            </button>
          </li>
        ))}
      </ul>

      {/* Mounted outside the page's sections: a scroll effect can make a fixed descendant
          relative to its section, the viewer must fill the screen. */}
      {shown &&
        opened !== null &&
        createPortal(
          <ImageLightbox
            src={shown.src}
            alt={shown.label}
            isOpen
            onClose={() => setOpened(null)}
            onPrev={() => setOpened((opened - 1 + offered.length) % offered.length)}
            onNext={() => setOpened((opened + 1) % offered.length)}
            position={{ current: opened + 1, total: offered.length }}
            caption={shown.label}
          />,
          document.body
        )}
    </>
  );
}
