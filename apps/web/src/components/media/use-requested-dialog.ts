'use client';

/**
 * A panel's dialog (Media): the item the panel opened itself, or the request another part of the
 * page made — an address, a pick of tonight's card — until that request is closed. One door for
 * the TV, cinema and Stream panels, which held three copies of it.
 *
 * Derived during render: a request is shown until its own number is closed, nothing is copied
 * from a prop into a state. A NEWER request makes whatever the panel had open give way, whatever
 * its kind: closing the requested dialog never uncovers an older one, and no dialog is left open
 * behind another tab when a request brings a dialog of another kind forward.
 */
import { useState } from 'react';

import type { MediaOpenRequest } from './open-request';

/** A request of one kind. */
export type RequestOf<K extends MediaOpenRequest['kind']> = Extract<MediaOpenRequest, { kind: K }>;

function isKind<K extends MediaOpenRequest['kind']>(
  request: MediaOpenRequest | null | undefined,
  kind: K
): request is RequestOf<K> {
  return request?.kind === kind;
}

export interface RequestedDialog<K extends MediaOpenRequest['kind'], T> {
  /** What the dialog shows, or null when it is closed. */
  target: T | null;
  /** The request shown, while one is (its extras: a country, a zone). */
  asked: RequestOf<K> | null;
  /** The panel opens an item of its own. */
  open: (item: T) => void;
  /** The dialog closes: the request shown is closed for good, or the panel's own item. */
  close: () => void;
}

/**
 * @param request - The page's last request, of any kind, or none.
 * @param kind - The kind of request this panel shows.
 * @param fromRequest - What the dialog shows of a request of that kind.
 * @param onClosed - Told when the person closes the dialog (the page may lead elsewhere then: a
 *   dialog the feed opened leads back to the feed). A dialog giving way to a newer request is
 *   not closed by the person: nothing is told.
 */
export function useRequestedDialog<K extends MediaOpenRequest['kind'], T>(
  request: MediaOpenRequest | null | undefined,
  kind: K,
  fromRequest: (asked: RequestOf<K>) => T,
  onClosed?: () => void
): RequestedDialog<K, T> {
  const [opened, setOpened] = useState<T | null>(null);
  const [closed, setClosed] = useState<number | null>(null);
  const [latest, setLatest] = useState<number | null>(request?.id ?? null);
  const id = request?.id ?? null;
  if (id !== latest) {
    // A newer request: what this panel had open gives way to it.
    setLatest(id);
    setOpened(null);
  }
  const asked = isKind(request, kind) && request.id !== closed ? request : null;
  return {
    target: asked ? fromRequest(asked) : opened,
    asked,
    open: setOpened,
    close: () => {
      if (asked) setClosed(asked.id);
      else setOpened(null);
      onClosed?.();
    },
  };
}
