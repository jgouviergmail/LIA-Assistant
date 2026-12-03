'use client';

/**
 * SmsTool — the SMS inside « Tools », right after the mailbox (owner, 2026-12-01).
 *
 * The page is the SMS section's own (`SmsWorkspace`): the same views, the same writer.
 * Only its heading follows the frame it stands in — the page's h1 for the outline and the
 * ear, its actions at the end of the rail's row, the act it leads with last, as every tool
 * draws them. The section spans the window; the SMS keep the width a page reads at.
 */
import { SmsWorkspace } from '@/components/sms/SmsWorkspace';
import type { Language } from '@/i18n/settings';

import { WorkbenchPageHeader } from '../WorkbenchToolHeader';

export function SmsTool({ lng }: { lng: Language }) {
  return (
    <div className="mx-auto w-full max-w-page">
      <SmsWorkspace
        lng={lng}
        heading={({ title, primary, refresh }) => (
          <WorkbenchPageHeader title={title} identity="sms">
            {refresh}
            {primary}
          </WorkbenchPageHeader>
        )}
      />
    </div>
  );
}
