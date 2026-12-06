'use client';

/**
 * RemindersTool — the reminders inside « Tools », right after the tasks (owner, 2026-12-02).
 *
 * The page is the reminders' own board (`RemindersBoard`): the same list, the same form, the
 * same hand-over from a mail. Only its heading follows the frame it stands in — the page's h1
 * for the outline and the ear, and the act it leads with at the end of the rail's row, as
 * tall as the search before it and at the row's right end on a phone too, as every tool draws
 * it (owner, 2026-12-05). The section spans the window; the reminders keep the width a page
 * reads at.
 */
import { RemindersBoard } from '@/components/reminders/RemindersBoard';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { cn } from '@/lib/utils';
import { WORKBENCH_HEADER_PRIMARY } from '@/lib/workbench/tools';

import { WorkbenchPageHeader } from '../WorkbenchToolHeader';

export function RemindersTool({ lng }: { lng: Language }) {
  const { t } = useTranslation(lng);
  return (
    <div className="mx-auto w-full max-w-page">
      <RemindersBoard
        lng={lng}
        heading={({ primary }) => (
          <WorkbenchPageHeader title={t('reminders.settings.title')} identity="reminders">
            <span className={cn(WORKBENCH_HEADER_PRIMARY, 'flex')}>{primary}</span>
          </WorkbenchPageHeader>
        )}
      />
    </div>
  );
}
