'use client';

/**
 * ContactGroupsShown — the groups a contact is in, said beside its portrait (owner request 2026-11-26).
 *
 * Read-only: a contact's groups are chosen in its form and saved with it. Read again in place after a
 * save (`version`), so what is on screen stays until the new answer lands; a read that failed says so.
 */
import { useEffect, useMemo, useRef } from 'react';

import { useWorkbenchItem } from '@/hooks/useWorkbenchItem';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import type { WorkbenchContactGroup } from '@/lib/workbench/types';

export interface ContactGroupsShownProps {
  lng: Language;
  contactId: string;
  /** Moves after each save of this contact: its groups are read again. */
  version: number;
}

export function ContactGroupsShown({ lng, contactId, version }: ContactGroupsShownProps) {
  const { t } = useTranslation(lng);
  const params = useMemo(() => ({ id: contactId }), [contactId]);
  const member = useWorkbenchItem<{ groups: WorkbenchContactGroup[] }>(
    '/workbench/contacts/member-of',
    params
  );
  const { refresh } = member;
  const seen = useRef(version);
  useEffect(() => {
    if (seen.current === version) return;
    seen.current = version;
    void refresh();
  }, [version, refresh]);

  const groups = member.item?.groups;
  if (groups === undefined) {
    return member.error ? (
      <p className="text-xs text-muted-foreground">{t('workbench.contacts.groups.unreadable')}</p>
    ) : null;
  }
  if (groups.length === 0) return null;
  return (
    <ul aria-label={t('workbench.contacts.groups.title')} className="flex flex-wrap gap-2">
      {/* The chips of the form's group field (`ContactGroupsPicker`), with nothing to press. */}
      {groups.map(group => (
        <li
          key={group.id}
          className="min-w-0 truncate rounded-full border bg-card px-3 py-1 text-sm"
        >
          {group.name}
        </li>
      ))}
    </ul>
  );
}
