'use client';

import { useEffect, useEffectEvent, useRef } from 'react';
import { useRouter } from 'next/navigation';
import type { WritingDraft } from './useWritingDraft';

function destination(event: MouseEvent): string | null {
  if (event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey)
    return null;
  const link = event.target instanceof Element ? event.target.closest('a[href]') : null;
  if (!(link instanceof HTMLAnchorElement) || link.download || link.target === '_blank')
    return null;
  const url = new URL(link.href, location.href);
  if (
    url.origin !== location.origin ||
    (url.pathname === location.pathname && url.search === location.search)
  )
    return null;
  return url.pathname + url.search + url.hash;
}

/**
 * Keep internal link navigation behind the acknowledgement of the latest draft. A draft that
 * could not be saved holds the link too, but as a question: leaving it is the person's choice.
 */
export function useWritingNavigation(
  {
    dirty,
    status,
    save,
  }: Pick<WritingDraft, 'dirty' | 'status'> & { save: () => Promise<unknown> },
  confirmLeave: () => Promise<boolean>,
  held = false
) {
  const router = useRouter();
  const pending = useRef<string | null>(null);
  // The latest draft is saved, whatever render installed the listeners (a keystroke renders a
  // new `save`, and must not take the listeners down and up again).
  const checkpoint = useEffectEvent(() => void save());

  useEffect(() => {
    if (status !== 'saving' && status !== 'saved') pending.current = null;
    if (dirty || status !== 'saved' || !pending.current) return;
    const href = pending.current;
    pending.current = null;
    router.push(href);
  }, [dirty, status, router]);

  useEffect(() => {
    if (!dirty && status !== 'saving' && !held) return;
    const navigate = (event: MouseEvent) => {
      const href = destination(event);
      if (!href) return;
      event.preventDefault();
      event.stopImmediatePropagation();
      // Work held outside the draft (a modified proposal) is never saved by a link: asked.
      if (!held && (status === 'saved' || status === 'saving')) {
        pending.current = href;
        if (status === 'saved') checkpoint();
        return;
      }
      // The save failed: the link is neither followed over the draft nor silently dead.
      pending.current = null;
      void confirmLeave().then(leave => {
        if (leave) router.push(href);
      });
    };
    const background = () => {
      if (document.visibilityState === 'hidden' && status === 'saved') checkpoint();
    };
    document.addEventListener('click', navigate, true);
    document.addEventListener('visibilitychange', background);
    return () => {
      document.removeEventListener('click', navigate, true);
      document.removeEventListener('visibilitychange', background);
    };
  }, [dirty, status, confirmLeave, router, held]);
}
