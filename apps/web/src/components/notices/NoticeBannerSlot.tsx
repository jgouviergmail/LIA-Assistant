'use client';

/**
 * Where the notice banner stands (ADR-406): first under the dashboard header, sticky, on
 * every page — mounted once by the dashboard layout.
 *
 * It reads the unread notices while the instance offers the banner, shows nothing while
 * none is unread, and publishes its MEASURED height (`--notice-banner-h`): what sticks
 * below it (the recording banner, the radio's bar) and whatever reads the stacked bars
 * (`--dashboard-bars-h`, `globals.css`) keeps its arithmetic true, and the `0px` fallback
 * keeps everything as it was while no banner shows.
 *
 * Its live region outlives the banner: the press that read the last notice is still said.
 */

import { useEffect, useRef, useState } from 'react';

import { NoticeBanner } from '@/components/notices/NoticeBanner';
import { useNotices } from '@/hooks/useNotices';
import type { Language } from '@/i18n/settings';

/** The height the banner occupies, on the document root, while it shows. */
export const NOTICE_BANNER_HEIGHT_VAR = '--notice-banner-h';

export interface NoticeBannerSlotProps {
  lng: Language;
  /** Whether this instance offers the banner (`features.notification_banner_enabled`). */
  enabled: boolean;
  /** Whether the SMS route is mounted. */
  smsOffered: boolean;
}

export function NoticeBannerSlot({ lng, enabled, smsOffered }: NoticeBannerSlotProps) {
  const { page, dismiss, dismissAll } = useNotices(enabled);
  const [said, setSaid] = useState('');
  const wrapper = useRef<HTMLDivElement>(null);
  const visible = enabled && page !== undefined && page.items.length > 0;

  useEffect(() => {
    const element = wrapper.current;
    const root = document.documentElement;
    // jsdom has no ResizeObserver; the variable then stays unset, read as `0px`.
    if (!visible || !element || typeof ResizeObserver === 'undefined') return;
    const observer = new ResizeObserver(() => {
      root.style.setProperty(NOTICE_BANNER_HEIGHT_VAR, `${element.offsetHeight}px`);
    });
    observer.observe(element);
    return () => {
      observer.disconnect();
      // The banner leaves: the height it claimed goes with it.
      root.style.removeProperty(NOTICE_BANNER_HEIGHT_VAR);
    };
  }, [visible]);

  if (!enabled) return null;
  return (
    <>
      <p aria-live="polite" className="sr-only">
        {said}
      </p>
      {visible && (
        // The padding keeps the gap under the banner inside the published height.
        <div ref={wrapper} className="sticky top-16 z-40 pb-3">
          <NoticeBanner
            lng={lng}
            page={page}
            smsOffered={smsOffered}
            dismiss={dismiss}
            dismissAll={dismissAll}
            say={setSaid}
          />
        </div>
      )}
    </>
  );
}
