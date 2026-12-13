'use client';

/**
 * What LIA proposes for one analysed mail, each proposal a chip that opens the Tools' own form
 * prefilled with what the mail brings (`lib/workbench/mail-analysis-gestures`): the appointment
 * on its day, the task due that day, the reminder; an answer in the composer; a listed record,
 * where it lives, to change it. Nothing is written by a click (ADR-369): the person reads the
 * form and saves it, or not — and what they save keeps the mail as its source.
 *
 * Before an appointment the mail names a person for and no place opens, the address book is
 * asked for that person's address: the one contact the name finds gives the place, and none —
 * or several — leaves it empty; a read that fails is said, and the form opens all the same.
 * A proposal whose tool is not ready is not offered.
 */
import Link from 'next/link';
import { useState } from 'react';
import { toast } from 'sonner';

import { chipVariants, FilterChip } from '@/components/ui/filter-chip';
import { useMailAnalysisReads } from '@/hooks/useMailAnalysisReads';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import type { TextTranslator } from '@/i18n/types';
import {
  BellOff,
  BellPlus,
  BellRing,
  CalendarClock,
  CalendarPlus,
  CalendarX,
  FolderInput,
  ListChecks,
  ListPlus,
  ListX,
  Reply,
  Tag,
  type LucideIcon,
} from '@/lib/icons';
import { formatDate } from '@/lib/format';
import type { ApplicationHandoff, ApplicationHandoffKind } from '@/lib/workbench/handoff';
import type { ComposerTarget } from '@/lib/workbench/mail-compose';
import { proposalGesture, type ProposalGesture } from '@/lib/workbench/mail-analysis-gestures';
import type { MailSourceRef, RecordRef } from '@/lib/workbench/record-sources';
import { formatDay } from '@/lib/workbench/tasks';
import type { MailMessage } from '@/lib/workbench/types';
import type {
  MailAnalysisRow,
  MailItem,
  MailProposal,
  MailProposalKind,
  MailRecordKind,
} from '@/types/mail-analysis';

const PREFIX = 'workbench.mail.analysis.proposals';

/** The doors a proposal opens: the mail tool's own. */
export interface AnalysisGestures {
  /** Opens a form of the Tools on what a proposal brings. */
  go: (handoff: ApplicationHandoff) => void;
  /** Whether the form a kind of handoff opens in is ready. */
  offers: (kind: ApplicationHandoffKind) => boolean;
  /** Opens the composer on an answer to a mail, read whole. */
  reply: (message: MailMessage) => void;
  /** Opens the composer on a new message (the one a list asks for to unsubscribe). */
  compose: (target: ComposerTarget) => void;
  /** Leaves the mail a change comes from, for the edit of that record the person may save. */
  offerChange: (record: RecordRef, source: MailSourceRef) => void;
}

const ICONS: Readonly<Record<MailProposalKind, LucideIcon>> = {
  reply: Reply,
  event_create: CalendarPlus,
  task_create: ListPlus,
  reminder_create: BellPlus,
  event_update: CalendarClock,
  event_delete: CalendarX,
  task_update: ListChecks,
  task_delete: ListX,
  reminder_update: BellRing,
  reminder_delete: BellOff,
};

/** The form a record opens in, as a handoff kind names it (a reminder needs no tool). */
const RECORD_FORMS: Readonly<Record<MailRecordKind, ApplicationHandoffKind>> = {
  event: 'event',
  task: 'task',
  reminder: 'reminder',
};

/** An item's day, and its time on it, in the reader's language. */
function whenOf(item: MailItem, lng: Language, t: TextTranslator): string | null {
  if (!item.day) return null;
  const day = formatDay(item.day, lng);
  if (!item.at) return day;
  const time = formatDate(`2000-01-01T${item.at}Z`, lng, {
    hour: '2-digit',
    minute: '2-digit',
    timeZone: 'UTC',
  });
  return t(`${PREFIX}.when_at`, { day, time });
}

/** The words of one chip: what it shows, and its whole name. */
function chipWords(
  proposal: MailProposal,
  row: MailAnalysisRow,
  lng: Language,
  t: TextTranslator
): { label: string; name: string } {
  const { kind, item, record } = proposal;
  if (kind === 'reply') {
    const sender = row.sender_name || row.sender_address;
    return { label: t(`${PREFIX}.reply`), name: t(`${PREFIX}.reply_name`, { sender }) };
  }
  if (record) {
    const label = t(`${PREFIX}.${kind.endsWith('_delete') ? 'delete' : 'change'}`, {
      title: record.title,
    });
    return { label, name: label };
  }
  if (!item) {
    const label = t(`${PREFIX}.${kind}`);
    return { label, name: label };
  }
  const when = whenOf(item, lng, t);
  const form = kind.replace('_create', '');
  return {
    label: when ? `${item.title} · ${when}` : item.title,
    name: when
      ? t(`${PREFIX}.${form}_named_when`, { title: item.title, when })
      : t(`${PREFIX}.${form}_named`, { title: item.title }),
  };
}

/** Whether a gesture's form is ready to open: the tool behind it, or the composer here. */
function offered(gesture: ProposalGesture, proposal: MailProposal, gestures: AnalysisGestures) {
  if (gesture.kind === 'reply') return true;
  if (gesture.kind === 'create') return gestures.offers(gesture.handoff.kind);
  return proposal.record ? gestures.offers(RECORD_FORMS[proposal.record.kind]) : false;
}

/** The handoff with the place its person's address fills, when the address book has one. */
async function withPlace(
  handoff: ApplicationHandoff,
  person: string | null,
  addressOf: (person: string) => Promise<string | null>,
  unread: (person: string) => void
): Promise<ApplicationHandoff> {
  if (person === null || handoff.kind !== 'event' || !handoff.proposal) return handoff;
  try {
    const place = await addressOf(person);
    return place ? { ...handoff, proposal: { ...handoff.proposal, location: place } } : handoff;
  } catch {
    // The form opens all the same, its place empty — and the person is told why.
    unread(person);
    return handoff;
  }
}

export function RowProposals({
  row,
  lng,
  gestures,
  onFile = null,
  busy = false,
}: {
  row: MailAnalysisRow;
  lng: Language;
  gestures: AnalysisGestures | null;
  /** Files the mail under the label the analysis proposes; null when none is offered. */
  onFile?: (() => Promise<unknown>) | null;
  /** The row's act is on its way: the filing chip says so and takes no second press. */
  busy?: boolean;
}) {
  const { t } = useTranslation(lng);
  const reads = useMailAnalysisReads();
  const [pending, setPending] = useState<number | null>(null);
  const filing = row.label && onFile ? { label: row.label, onFile } : null;
  const shown = gestures
    ? row.proposals
        .map((proposal, index) => ({
          proposal,
          index,
          gesture: proposalGesture(proposal, row, { lng }),
        }))
        .filter(
          (entry): entry is typeof entry & { gesture: ProposalGesture } =>
            entry.gesture !== null && offered(entry.gesture, entry.proposal, gestures)
        )
    : [];
  if (shown.length === 0 && !filing) return null;

  const run = async (proposal: MailProposal, index: number) => {
    if (pending !== null || !gestures) return;
    const gesture = proposalGesture(proposal, row, { lng });
    if (!gesture || gesture.kind === 'open') return;
    setPending(index);
    try {
      if (gesture.kind === 'reply') {
        gestures.reply(await reads.readMessage(row.message_id));
        return;
      }
      const unread = (person: string) => toast.warning(t(`${PREFIX}.address_unread`, { person }));
      gestures.go(await withPlace(gesture.handoff, gesture.person, reads.addressOf, unread));
    } catch {
      toast.error(t(`${PREFIX}.reply_unread`));
    } finally {
      setPending(null);
    }
  };

  return (
    <div role="group" aria-label={t(`${PREFIX}.group`)} className="mt-2 flex flex-wrap gap-1.5">
      {shown.map(({ proposal, index, gesture }) => {
        const { label, name } = chipWords(proposal, row, lng, t);
        const Icon = ICONS[proposal.kind];
        if (gesture.kind === 'open' && proposal.record) {
          return (
            <Link
              key={index}
              href={gesture.href}
              aria-label={name}
              title={t(`${PREFIX}.opens_${proposal.record.kind}`)}
              className={chipVariants({ size: 'compact', tone: 'suggestion' })}
              onClick={() => gestures?.offerChange(gesture.record, gesture.source)}
            >
              <Icon aria-hidden="true" />
              {label}
            </Link>
          );
        }
        return (
          <FilterChip
            key={index}
            size="compact"
            tone="suggestion"
            icon={Icon}
            label={label}
            name={name}
            busy={pending === index}
            onClick={() => void run(proposal, index)}
          />
        );
      })}
      {filing && (
        // The analysis proposes; the person files, through the Tools' own act (ADR-369).
        <FilterChip
          size="compact"
          tone="suggestion"
          icon={filing.label.kind === 'folder' ? FolderInput : Tag}
          label={t(`${PREFIX}.file_${filing.label.kind}`, { name: filing.label.name })}
          name={t(`${PREFIX}.file_${filing.label.kind}_name`, {
            name: filing.label.name,
            sender: row.sender_name || row.sender_address,
          })}
          busy={busy}
          onClick={() => void filing.onFile()}
        />
      )}
    </div>
  );
}
