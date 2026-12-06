'use client';

/**
 * SmsTool — the SMS inside « Tools », right after the mailbox (owner, 2026-12-01).
 *
 * The page is the SMS section's own (`SmsWorkspace`): the same views, the same writer.
 * Only its heading follows the frame it stands in — the page's h1 for the outline and the
 * ear, its actions at the end of the rail's row: the re-reads as squares at the row's start,
 * « By day » and « By sender » right of them, « New SMS » at its right end, on a phone too, as
 * every tool draws them (owner, 2026-12-05).
 * The section spans the window; the SMS keep the width a page reads at.
 */
import { SmsWorkspace } from '@/components/sms/SmsWorkspace';
import type { Language } from '@/i18n/settings';
import { cn } from '@/lib/utils';
import { WORKBENCH_HEADER_PRIMARY } from '@/lib/workbench/tools';

import { WorkbenchPageHeader } from '../WorkbenchToolHeader';

export function SmsTool({ lng }: { lng: Language }) {
  return (
    <div className="mx-auto w-full max-w-page">
      <SmsWorkspace
        lng={lng}
        heading={({ title, primary, refresh, views }) => (
          <WorkbenchPageHeader title={title} identity="sms">
            {refresh}
            {views}
            {/* Empty while sending is not offered: it then takes no room on the row. */}
            <span className={cn(WORKBENCH_HEADER_PRIMARY, 'flex empty:hidden')}>{primary}</span>
          </WorkbenchPageHeader>
        )}
      />
    </div>
  );
}
