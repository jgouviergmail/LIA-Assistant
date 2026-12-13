'use client';

/**
 * The inbox analysis as cards, below `lg` (mock-up « Téléphone, déplié », owner adjustments
 * 2026-11-27): one card per mail. Its head is one line: the category's icon, as tall as the two
 * lines of the sender beside it (the name over the address, an address alone centred on it), a
 * bill's amount between them, when it arrived, and the gestures — folded in a « ⋮ » on a phone,
 * centred on the time like every mark of the line. On a phone a bill's sender takes the line
 * under the head, the amount keeping the place beside the icon. The day the mail asks something
 * by opens what to remember, in up to six lines. The bills and the noise follow under their own
 * heading. A finger slides a card aside, either way, to put its mail in the trash (owner,
 * 2026-12-05): the delete its « ⋮ » holds, still there for the keyboard (`ui/swipe-row`).
 */
import { useId, useState } from 'react';

import { Badge, type BadgeProps } from '@/components/ui/badge';
import { RowActions } from '@/components/ui/row-actions';
import { SwipeRow } from '@/components/ui/swipe-row';
import { focusKeyProps } from '@/hooks/useFocusKeeper';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { cn } from '@/lib/utils';
import { receivedParts } from '@/lib/workbench/mail-analysis';
import type { MailAnalysisRow, MailBill } from '@/types/mail-analysis';

import {
  CategoryMark,
  RowSummary,
  SenderContext,
  SenderIdentity,
  rowGestures,
  type RowContext,
} from './AnalysisRowParts';
import { RowProposals } from './AnalysisProposals';
import {
  NoiseActs,
  SectionHead,
  amountOf,
  type AnalysisSectionsProps,
  type SectionGroupActs,
} from './AnalysisTable';

const PREFIX = 'workbench.mail.analysis';

/** The mark a bill's direction puts before its amount: what the colour says, said again. */
const DIRECTION_SIGN: Readonly<Record<NonNullable<MailBill['direction']>, string>> = {
  credit: '+',
  debit: '−',
};

/** The badge a bill's direction takes: green coming in, red going out, neutral unsaid. */
const DIRECTION_TONE = {
  credit: 'success',
  debit: 'destructive',
  unknown: 'outline',
} as const satisfies Record<NonNullable<MailBill['direction']> | 'unknown', BadgeProps['variant']>;

/**
 * A bill's amount beside its icon: green coming in, red going out, the sign saying it again
 * for whoever does not see the colour; neutral when the mail does not say which.
 */
function AmountBadge({ bill, lng }: { bill: MailBill; lng: Language }) {
  const amount = amountOf(bill, lng);
  const signed = /^[+\-−]/.test(amount);
  const sign = bill.direction && !signed ? DIRECTION_SIGN[bill.direction] : '';
  return (
    <Badge
      // The state tints the contrast guard holds, in both themes (a 15 % ground read 4.41:1 in
      // dark, measured by axe).
      variant={DIRECTION_TONE[bill.direction ?? 'unknown']}
      className="shrink-0 whitespace-nowrap tabular-nums"
    >
      {sign}
      {amount}
    </Badge>
  );
}

function Card({ row, context }: { row: MailAnalysisRow; context: RowContext }) {
  const { t } = useTranslation(context.lng);
  const { time, day } = receivedParts(row.received_at, context.now, context.zone, context.lng);
  const sender = row.sender_name || row.sender_address;
  // On a phone a bill's amount takes the place beside the icon, and its sender a line of its own
  // under the head: beside a long amount a phone left the sender no width at all (measured at
  // 320 px, « −1 234.56 € »). From `sm` they stand side by side.
  const billed = Boolean(row.bill?.amount);
  return (
    <SwipeRow
      {...focusKeyProps('mail', row.id)}
      // Not while its last act is on its way: the slide would ask the same mail again.
      onSwipe={context.busy ? null : context.onDelete}
      className="border-b last:border-b-0"
      surfaceClassName={cn(
        'flex flex-col gap-1.5 px-3.5 py-3',
        row.answered_at ? 'bg-background' : 'bg-card'
      )}
    >
      <div
        className={cn(
          'flex items-center gap-2.5',
          // A bill's line holds the icon, the amount, when and the « ⋮ »: tighter on a phone, where
          // « 02:32 AM » beside « −1 234.56 € » left 2 px short at 320 px (measured).
          billed && 'max-sm:flex-wrap max-sm:gap-x-2 max-sm:gap-y-1.5'
        )}
      >
        <CategoryMark row={row} context={context} labelled={false} tall />
        {row.bill?.amount && <AmountBadge bill={row.bill} lng={context.lng} />}
        <SenderIdentity row={row} className={cn(billed && 'max-sm:order-last max-sm:basis-full')} />
        {/* When and the « ⋮ » travel together: the menu is centred on the time, whatever wraps. */}
        <div className="ml-auto flex shrink-0 items-center gap-2.5">
          <span className="text-right">
            <span className="block text-sm font-semibold leading-5 tabular-nums">{time}</span>
            <span className="block whitespace-nowrap text-xs leading-4 text-muted-foreground">
              {day}
            </span>
          </span>
          <RowActions
            actions={rowGestures(row, context, t)}
            menuLabel={t(`${PREFIX}.row_actions`, { sender })}
            className="-mr-2"
          />
        </div>
      </div>
      <SenderContext row={row} lng={context.lng} />
      <RowSummary row={row} context={context} lines={6} deadline />
      <RowProposals
        row={row}
        lng={context.lng}
        gestures={context.gestures}
        onFile={context.onFile}
        busy={context.busy}
      />
    </SwipeRow>
  );
}

function Cards({
  rows,
  contextOf,
}: {
  rows: MailAnalysisRow[];
  contextOf: AnalysisSectionsProps['contextOf'];
}) {
  return (
    <ul>
      {rows.map(row => (
        <Card key={row.id} row={row} context={contextOf(row)} />
      ))}
    </ul>
  );
}

function GroupedCards({
  lng,
  category,
  rows,
  total,
  contextOf,
  group = null,
}: {
  lng: Language;
  category: 'billing' | 'noise';
  rows: MailAnalysisRow[];
  total: number;
  contextOf: AnalysisSectionsProps['contextOf'];
  group?: SectionGroupActs | null;
}) {
  // Folded as the table's sections are, with the same head (owner report 2026-11-25).
  const [open, setOpen] = useState(true);
  const id = useId();
  const headingId = `${id}-title`;
  return (
    <section aria-labelledby={headingId} {...focusKeyProps('section', category)}>
      <SectionHead
        lng={lng}
        category={category}
        total={total}
        open={open}
        controls={id}
        headingId={headingId}
        onToggle={() => setOpen(current => !current)}
      />
      {open ? (
        <div id={id}>
          {/* Under the head on a phone: two labelled acts do not fit beside a section's name. */}
          {group && (
            <NoiseActs lng={lng} rows={rows} group={group} className="border-b px-3.5 py-2" />
          )}
          <Cards rows={rows} contextOf={contextOf} />
        </div>
      ) : (
        <div id={id} hidden />
      )}
    </section>
  );
}

export function AnalysisCards({ lng, sections, totals, contextOf, group }: AnalysisSectionsProps) {
  return (
    <div>
      {sections.main.length > 0 && <Cards rows={sections.main} contextOf={contextOf} />}
      {sections.billing.length > 0 && (
        <GroupedCards
          lng={lng}
          category="billing"
          rows={sections.billing}
          total={totals.billing}
          contextOf={contextOf}
        />
      )}
      {sections.noise.length > 0 && (
        <GroupedCards
          lng={lng}
          category="noise"
          rows={sections.noise}
          total={totals.noise}
          contextOf={contextOf}
          group={group}
        />
      )}
    </div>
  );
}
