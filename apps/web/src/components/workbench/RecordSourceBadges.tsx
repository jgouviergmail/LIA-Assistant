'use client';

/**
 * The « Source » badges of a record of the Tools: the mail it was created or changed from
 * (owner, 2026-11-25; `lib/workbench/record-sources`). The record keeps no link to the mail; a
 * badge finds the mail where it is NOW and opens it in the mail tool. A mail in the trash opens
 * all the same, said; a mail gone, or in a mailbox LIA no longer reads, is said in plain words,
 * and the badge stays: the record still came from it.
 */
import { useRouter } from 'next/navigation';
import { useState } from 'react';
import { toast } from 'sonner';

import { FilterChip } from '@/components/ui/filter-chip';
import { useFollowRecordSource } from '@/hooks/useRecordSources';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import type { TextTranslator } from '@/i18n/types';
import { Mail } from '@/lib/icons';
import type { MailWayBack, RecordSource } from '@/lib/workbench/record-sources';
import { toolHref } from '@/lib/workbench/search';

const PREFIX = 'workbench.sources';

/** The badge's whole name: what the mail did, its subject, who wrote it. */
function nameOf(source: RecordSource, t: TextTranslator): string {
  const subject = source.subject || t(`${PREFIX}.no_subject`);
  const key = source.act === 'created' ? 'open_created' : 'open_modified';
  return source.sender
    ? t(`${PREFIX}.${key}_from`, { subject, sender: source.sender })
    : t(`${PREFIX}.${key}`, { subject });
}

/** Why a mail was not opened: each says it in its own words (`workbench.sources.<why>`). */
type NotOpened = Exclude<MailWayBack['status'], 'here' | 'trash'>;

export function RecordSourceBadges({
  lng,
  sources,
}: {
  lng: Language;
  sources: readonly RecordSource[];
}) {
  const { t } = useTranslation(lng);
  const router = useRouter();
  const follow = useFollowRecordSource();
  const [pending, setPending] = useState<string | null>(null);
  if (sources.length === 0) return null;

  const open = async (source: RecordSource) => {
    if (pending !== null) return;
    setPending(source.id);
    try {
      const found = await follow(source.id);
      if ((found.status === 'here' || found.status === 'trash') && found.message_id) {
        if (found.status === 'trash') toast.info(t(`${PREFIX}.in_trash`));
        router.push(`${toolHref('mail', lng)}?${new URLSearchParams({ id: found.message_id })}`);
        return;
      }
      // Found, yet named by no id: the mailbox could not tell where it is.
      const why: NotOpened =
        found.status === 'here' || found.status === 'trash' ? 'unread' : found.status;
      toast.warning(t(`${PREFIX}.${why}`));
    } catch {
      toast.warning(t(`${PREFIX}.unread`));
    } finally {
      setPending(null);
    }
  };

  return (
    <div role="group" aria-label={t(`${PREFIX}.group`)} className="flex flex-wrap gap-1.5">
      {sources.map(source => (
        <FilterChip
          key={source.id}
          size="compact"
          icon={Mail}
          label={t(`${PREFIX}.badge`)}
          name={nameOf(source, t)}
          title={nameOf(source, t)}
          busy={pending === source.id}
          onClick={() => void open(source)}
        />
      ))}
    </div>
  );
}
