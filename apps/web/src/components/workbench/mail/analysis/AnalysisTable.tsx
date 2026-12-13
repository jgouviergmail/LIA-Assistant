'use client';

/**
 * The inbox analysis as a table, from `lg` (mock-ups « Analyse dépliée » and « Le tableau
 * complet »): what calls for the reader in one table, the bills and the noise each in a section
 * of its own, which folds. Columns are sized to their data — a time, a sender read whole, the
 * words that take the rest, the gestures, which start under their heading — and a row is read in
 * up to four lines.
 */
import { useId, useState, type ReactNode } from 'react';

import { Button } from '@/components/ui/button';
import { focusKeyProps } from '@/hooks/useFocusKeeper';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { Check, ChevronDown, ChevronRight, Trash2 } from '@/lib/icons';
import { cn } from '@/lib/utils';
import {
  currencyMark,
  receivedParts,
  type MailAnalysisSection,
} from '@/lib/workbench/mail-analysis';
import type { MailAnalysisRow, MailBill, MailCategory } from '@/types/mail-analysis';

import {
  CategoryMark,
  RowGestures,
  RowSummary,
  SenderLines,
  type RowContext,
} from './AnalysisRowParts';
import { useToolConfirm } from '../../ToolForm';

import { RowProposals } from './AnalysisProposals';
import { CATEGORY_LOOK } from './category-look';

const PREFIX = 'workbench.mail.analysis';

/** What a section of unneeded mails offers on every row it shows, in one act each. */
export interface SectionGroupActs {
  /** Removes rows from the analysis. */
  dismiss: (rowIds: string[]) => void;
  /** Puts rows' mails in the trash, through the Tools' own act. */
  trash: (rowIds: string[]) => void;
}

export interface AnalysisSectionsProps {
  lng: Language;
  sections: Record<MailAnalysisSection, MailAnalysisRow[]>;
  /** How many rows each grouped category holds in all, not only on this page. */
  totals: Record<MailCategory, number>;
  contextOf: (row: MailAnalysisRow) => RowContext;
  /** The unneeded section's acts on every row it shows; null where none is offered. */
  group: SectionGroupActs | null;
}

/**
 * Removing every unneeded mail shown, or deleting them, asked first: the count said is the
 * rows SHOWN, those the act is done on — never the section's total.
 */
export function NoiseActs({
  lng,
  rows,
  group,
  className,
}: {
  lng: Language;
  rows: MailAnalysisRow[];
  group: SectionGroupActs;
  className?: string;
}) {
  const { t } = useTranslation(lng);
  const { confirm, confirmDialog } = useToolConfirm();
  const count = rows.length;
  const ids = rows.map(row => row.id);
  const ask = async (act: 'dismiss' | 'trash') => {
    const confirmed = await confirm({
      title: t(`${PREFIX}.group.${act}_title`, { count }),
      description: t(`${PREFIX}.group.${act}_description`),
      confirmLabel: t(`${PREFIX}.group.${act}_confirm`),
      destructive: act === 'trash',
    });
    if (confirmed) group[act](ids);
  };
  return (
    <div className={cn('flex items-center gap-2', className)}>
      <Button size="sm" onClick={() => void ask('dismiss')}>
        <Check aria-hidden="true" />
        {t(`${PREFIX}.group.dismiss`, { count })}
      </Button>
      <Button size="sm" variant="destructive" onClick={() => void ask('trash')}>
        <Trash2 aria-hidden="true" />
        {t(`${PREFIX}.group.trash`, { count })}
      </Button>
      {confirmDialog}
    </div>
  );
}

/**
 * The width of a row's actions: 40 px a button, 2 px between two, the cell's own 20 px. Five
 * for a mail of the main table or an unneeded one (open, class, a way out of a list or analyse
 * again, remove, delete), four for a bill.
 */
const ACTIONS_OF_FIVE = 'w-[14.25rem]';
const ACTIONS_OF_FOUR = 'w-[11.75rem]';

function Th({ children, className }: { children?: ReactNode; className?: string }) {
  return (
    <th
      scope="col"
      className={cn(
        'h-7 border-b bg-card px-2.5 text-left text-[11px] font-semibold uppercase tracking-wide text-muted-foreground',
        className
      )}
    >
      {children}
    </th>
  );
}

function Td({ children, className }: { children: ReactNode; className?: string }) {
  return <td className={cn('border-b px-2.5 py-2.5 align-top', className)}>{children}</td>;
}

/** When the mail arrived: its time, then the day in words. */
function ReceivedCell({ row, context }: { row: MailAnalysisRow; context: RowContext }) {
  const { time, day } = receivedParts(row.received_at, context.now, context.zone, context.lng);
  return (
    <Td>
      <span className="block text-sm font-semibold tabular-nums">{time}</span>
      <span className="block whitespace-nowrap text-xs text-muted-foreground">{day}</span>
    </Td>
  );
}

function rowTone(row: MailAnalysisRow): string | undefined {
  return row.answered_at ? 'bg-background' : undefined;
}

function MainTable({
  lng,
  rows,
  contextOf,
}: {
  lng: Language;
  rows: MailAnalysisRow[];
  contextOf: AnalysisSectionsProps['contextOf'];
}) {
  const { t } = useTranslation(lng);
  return (
    <table className="w-full table-fixed border-collapse">
      <colgroup>
        <col className="w-40" />
        <col className="w-[5.75rem]" />
        <col className="w-52" />
        <col />
        <col className={ACTIONS_OF_FIVE} />
      </colgroup>
      <thead>
        <tr>
          <Th>{t(`${PREFIX}.columns.category`)}</Th>
          <Th>{t(`${PREFIX}.columns.received`)}</Th>
          <Th>{t(`${PREFIX}.columns.sender`)}</Th>
          <Th>{t(`${PREFIX}.columns.summary`)}</Th>
          <Th>{t(`${PREFIX}.columns.actions`)}</Th>
        </tr>
      </thead>
      <tbody>
        {rows.map(row => {
          const context = contextOf(row);
          return (
            <tr key={row.id} {...focusKeyProps('mail', row.id)} className={rowTone(row)}>
              <Td>
                <CategoryMark row={row} context={context} />
              </Td>
              <ReceivedCell row={row} context={context} />
              <Td>
                <SenderLines row={row} lng={lng} />
              </Td>
              <Td>
                <RowSummary row={row} context={context} />
                <RowProposals
                  row={row}
                  lng={lng}
                  gestures={context.gestures}
                  onFile={context.onFile}
                  busy={context.busy}
                />
              </Td>
              <Td>
                <RowGestures row={row} context={context} />
              </Td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

/**
 * A grouped section's head: its fold, its name and how many rows it holds in all. The table's
 * and the phone's cards' alike: a section folds at every width (owner report 2026-11-25).
 */
export function SectionHead({
  lng,
  category,
  total,
  open,
  controls,
  headingId,
  onToggle,
  acts,
}: {
  lng: Language;
  category: 'billing' | 'noise';
  total: number;
  open: boolean;
  controls: string;
  headingId: string;
  onToggle: () => void;
  /** The section's own acts, at its right. */
  acts?: ReactNode;
}) {
  const { t } = useTranslation(lng);
  const label = t(`${PREFIX}.categories.${category}`);
  const Icon = CATEGORY_LOOK[category].icon;
  const Fold = open ? ChevronDown : ChevronRight;
  return (
    <div className="flex h-11 items-center gap-2.5 border-y bg-background px-2">
      <Button
        variant="ghost"
        size="icon"
        aria-expanded={open}
        aria-controls={controls}
        aria-label={t(open ? `${PREFIX}.section_fold` : `${PREFIX}.section_unfold`, {
          section: label,
        })}
        onClick={onToggle}
      >
        <Fold aria-hidden="true" />
      </Button>
      <Icon className="size-4 text-primary" aria-hidden="true" />
      <h3 id={headingId} className="text-sm font-semibold">
        {label}
      </h3>
      <span className="rounded-lg bg-muted px-2 text-xs font-semibold tabular-nums text-muted-foreground">
        {total}
      </span>
      {acts && <div className="ml-auto">{acts}</div>}
    </div>
  );
}

/** The money a bill states, as it writes it, with its currency's mark. */
export function amountOf(bill: MailBill, lng: Language): string {
  if (!bill.amount) return '';
  return bill.currency ? `${bill.amount} ${currencyMark(bill.currency, lng)}` : bill.amount;
}

function Tag({ children, tone }: { children: ReactNode; tone?: 'credit' }) {
  return (
    <span
      className={cn(
        'inline-flex h-6 items-center whitespace-nowrap rounded-lg border px-2 text-xs font-semibold',
        tone === 'credit'
          ? 'border-success/25 bg-success/15 text-success'
          : 'border-border bg-background'
      )}
    >
      {children}
    </span>
  );
}

function BillsTable({
  lng,
  rows,
  contextOf,
  id,
}: {
  lng: Language;
  rows: MailAnalysisRow[];
  contextOf: AnalysisSectionsProps['contextOf'];
  id: string;
}) {
  const { t } = useTranslation(lng);
  return (
    <table id={id} className="w-full table-fixed border-collapse">
      <colgroup>
        <col className="w-12" />
        <col className="w-[5.75rem]" />
        <col className="w-56" />
        <col className="w-40" />
        <col />
        <col className="w-24" />
        <col className="w-28" />
        <col className="w-28" />
        <col className={ACTIONS_OF_FOUR} />
      </colgroup>
      <thead>
        <tr>
          <Th>
            <span className="sr-only">{t(`${PREFIX}.columns.category`)}</span>
          </Th>
          <Th>{t(`${PREFIX}.columns.received`)}</Th>
          <Th>{t(`${PREFIX}.columns.sender`)}</Th>
          <Th>{t(`${PREFIX}.columns.merchant`)}</Th>
          <Th>{t(`${PREFIX}.columns.object`)}</Th>
          <Th>{t(`${PREFIX}.columns.direction`)}</Th>
          <Th className="text-right">{t(`${PREFIX}.columns.amount`)}</Th>
          <Th>{t(`${PREFIX}.columns.recurrence`)}</Th>
          <Th>{t(`${PREFIX}.columns.actions`)}</Th>
        </tr>
      </thead>
      <tbody>
        {rows.map(row => {
          const context = contextOf(row);
          const bill = row.bill;
          return (
            <tr key={row.id} {...focusKeyProps('mail', row.id)} className={rowTone(row)}>
              <Td>
                <CategoryMark row={row} context={context} labelled={false} />
              </Td>
              <ReceivedCell row={row} context={context} />
              <Td>
                <SenderLines row={row} lng={lng} />
              </Td>
              <Td className="truncate text-sm">{bill?.merchant ?? ''}</Td>
              <Td>
                <span className="line-clamp-2 text-sm">{bill?.subject || row.summary}</span>
              </Td>
              <Td>
                {bill?.direction && (
                  <Tag tone={bill.direction === 'credit' ? 'credit' : undefined}>
                    {t(`${PREFIX}.direction.${bill.direction}`)}
                  </Tag>
                )}
              </Td>
              <Td className="whitespace-nowrap text-right text-sm font-semibold tabular-nums">
                {bill ? amountOf(bill, lng) : ''}
              </Td>
              <Td>
                {bill?.recurrence && <Tag>{t(`${PREFIX}.recurrence.${bill.recurrence}`)}</Tag>}
              </Td>
              <Td>
                <RowGestures row={row} context={context} />
              </Td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

function NoiseTable({
  lng,
  rows,
  contextOf,
  id,
}: {
  lng: Language;
  rows: MailAnalysisRow[];
  contextOf: AnalysisSectionsProps['contextOf'];
  id: string;
}) {
  const { t } = useTranslation(lng);
  return (
    <table id={id} className="w-full table-fixed border-collapse">
      <colgroup>
        <col className="w-12" />
        <col className="w-[5.75rem]" />
        <col className="w-64" />
        <col />
        <col className={ACTIONS_OF_FIVE} />
      </colgroup>
      <thead>
        <tr>
          <Th>
            <span className="sr-only">{t(`${PREFIX}.columns.category`)}</span>
          </Th>
          <Th>{t(`${PREFIX}.columns.received`)}</Th>
          <Th>{t(`${PREFIX}.columns.sender`)}</Th>
          <Th>{t(`${PREFIX}.columns.brief`)}</Th>
          <Th>{t(`${PREFIX}.columns.actions`)}</Th>
        </tr>
      </thead>
      <tbody>
        {rows.map(row => {
          const context = contextOf(row);
          return (
            <tr key={row.id} {...focusKeyProps('mail', row.id)} className={rowTone(row)}>
              <Td>
                <CategoryMark row={row} context={context} labelled={false} />
              </Td>
              <ReceivedCell row={row} context={context} />
              <Td>
                <SenderLines row={row} lng={lng} />
              </Td>
              <Td>
                <RowSummary row={row} context={context} lines={1} />
              </Td>
              <Td>
                <RowGestures row={row} context={context} />
              </Td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

/** A grouped section: its head, then its table unless it is folded. */
function Grouped({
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
  const [open, setOpen] = useState(true);
  const id = useId();
  const headingId = `${id}-title`;
  const Table = category === 'billing' ? BillsTable : NoiseTable;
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
        acts={group && <NoiseActs lng={lng} rows={rows} group={group} />}
      />
      {open ? (
        <Table lng={lng} rows={rows} contextOf={contextOf} id={id} />
      ) : (
        <div id={id} hidden />
      )}
    </section>
  );
}

export function AnalysisTable({ lng, sections, totals, contextOf, group }: AnalysisSectionsProps) {
  return (
    <div>
      {sections.main.length > 0 && (
        <MainTable lng={lng} rows={sections.main} contextOf={contextOf} />
      )}
      {sections.billing.length > 0 && (
        <Grouped
          lng={lng}
          category="billing"
          rows={sections.billing}
          total={totals.billing}
          contextOf={contextOf}
        />
      )}
      {sections.noise.length > 0 && (
        <Grouped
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
