'use client';

import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useState } from 'react';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { RowSelect } from '@/components/ui/row-select';
import { SelectionBar } from '@/components/ui/selection-bar';
import { useConfirm } from '@/components/ui/use-confirm';
import { usePageSelection } from '@/hooks/usePageSelection';
import { usePressedButton } from '@/hooks/usePressedButton';
import { useWritingLifecycle, type WritingLifecycleAction } from '@/hooks/useWritingLifecycle';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { formatDate } from '@/lib/format';
import { Archive, ArchiveRestore, Copy, FilePenLine, Trash2 } from '@/lib/icons';
import type { WritingDocument } from '@/types/writing';
import { WritingDocumentActions } from './WritingDocumentActions';
import { WritingDestinations, type WritingCopyTarget } from './WritingDestinations';

interface Capabilities {
  write: boolean;
  word: boolean;
  knowledge: boolean;
}

function canEdit(doc: WritingDocument, settings: Capabilities) {
  return settings.write && (doc.format !== 'docx' || settings.word);
}

export function WritingDocumentList({
  lng,
  owner,
  root,
  page,
  rows,
  archived,
  capabilities,
  blocked,
  onBusy,
  onChange,
}: {
  lng: Language;
  owner: string;
  root: string;
  /** Which page `rows` are: its selection and its last report belong to it. */
  page: number;
  rows: readonly WritingDocument[];
  archived: boolean;
  capabilities: Capabilities;
  blocked: boolean;
  onBusy: (busy: boolean) => void;
  onChange: (removed: number) => void;
}) {
  const { t } = useTranslation(lng);
  const router = useRouter();
  const lifecycle = useWritingLifecycle(lng, owner, onBusy);
  const selection = usePageSelection(rows.map(row => row.id));
  const { confirm, confirmDialog } = useConfirm();
  const [report, setReport] = useState<LifeReport | null>(null);
  const [target, setTarget] = useState<WritingCopyTarget | null>(null);
  // Another page starts with no selection and no report, reset in place: remounted, the list
  // took with it the control holding the keyboard (the bar's page checkbox after a bulk act).
  const [madeOn, setMadeOn] = useState(page);
  if (madeOn !== page) {
    setMadeOn(page);
    setReport(null);
    selection.clear();
  }
  const chosen = rows.filter(row => selection.isSelected(row.id));
  const held = blocked || lifecycle.busy;

  async function act(
    action: WritingLifecycleAction,
    documents: readonly WritingDocument[],
    bulk: boolean
  ) {
    if (held || !documents.length) return;
    if (
      action === 'delete' &&
      !(await confirm({
        title: t(bulk ? 'writing.bulk.delete' : 'writing.delete'),
        description: bulk
          ? t('writing.bulk.confirmDelete', { count: documents.length })
          : t('writing.deletePrompt'),
        confirmLabel: t('writing.delete'),
      }))
    )
      return;
    setReport(null);
    const result = await lifecycle.run(action, documents);
    if (!result) return;
    if (bulk) {
      selection.clear();
      result.failed.forEach(selection.toggle);
    }
    const copyId = result.completed[0]?.copyId;
    if (!bulk && copyId) {
      router.push(`${root}/${copyId}`);
      return;
    }
    setReport({
      succeeded: result.completed.length,
      failed: result.failed.length,
      cause: result.refusal?.key ?? null,
    });
    onChange(action === 'duplicate' ? 0 : result.completed.length);
  }

  return (
    <div className="space-y-3">
      {rows.length > 0 && (
        <SelectionBar
          regionLabel={t('writing.bulk.region')}
          countLabel={t('writing.bulk.selected', { count: chosen.length })}
          selectAllLabel={t('writing.bulk.selectPage')}
          clearLabel={t('writing.bulk.clear')}
          pageState={selection.pageState}
          onSelectAll={selection.selectAll}
          onClear={() => {
            if (!held) selection.clear();
          }}
          showActions={chosen.length > 0}
          selectAllDisabled={held}
        >
          <WritingBulkActions
            lng={lng}
            archived={archived}
            busy={lifecycle.busy}
            blocked={blocked}
            duplicate={chosen.every(row => canEdit(row, capabilities))}
            onAction={action => act(action, chosen, true)}
          />
        </SelectionBar>
      )}
      {report && <WritingLifeReport lng={lng} report={report} />}
      {rows.length > 0 && (
        <ul className="divide-y rounded-surface border bg-card">
          {rows.map(doc => (
            <li key={doc.id} className="flex min-w-0 items-start gap-2 px-3 py-3 sm:px-4">
              <RowSelect
                checked={selection.isSelected(doc.id)}
                onToggle={() => {
                  if (!held) selection.toggle(doc.id);
                }}
                label={t('writing.selectDocument', { title: doc.title })}
                className="my-0 ml-0"
              />
              <WritingListIdentity lng={lng} doc={doc} href={`${root}/${doc.id}`} />
              <WritingDocumentActions
                lng={lng}
                doc={doc}
                layout="row"
                held={held}
                canDuplicate={canEdit(doc, capabilities)}
                canCopy={canEdit(doc, capabilities)}
                knowledge={capabilities.knowledge}
                onAction={action => void act(action, [doc], false)}
                onCopy={destination => setTarget({ head: doc, destination })}
              />
            </li>
          ))}
        </ul>
      )}
      {confirmDialog}
      {target && <WritingDestinations lng={lng} target={target} onClose={() => setTarget(null)} />}
    </div>
  );
}

function WritingListIdentity({
  lng,
  doc,
  href,
}: {
  lng: Language;
  doc: WritingDocument;
  href: string;
}) {
  const { t } = useTranslation(lng);
  const dates = [
    { label: t('writing.createdOn'), date: doc.created_at },
    { label: t('writing.modifiedOn'), date: doc.updated_at },
  ];
  return (
    <div className="min-w-0 flex-1 space-y-1">
      <div className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1">
        <Link
          href={href}
          className="flex max-w-full items-center gap-2 font-medium hover:underline focus-visible:outline-primary"
        >
          <FilePenLine className="size-5 shrink-0 text-primary" aria-hidden="true" />
          <span className="min-w-0 break-words">{doc.title}</span>
        </Link>
        <Badge variant="outline" size="sm">
          {doc.format.toUpperCase()}
        </Badge>
      </div>
      <div className="flex flex-wrap gap-x-3 gap-y-1 text-xs text-muted-foreground">
        {dates.map(({ label, date }) => (
          <span key={label}>
            {label}{' '}
            <time dateTime={date}>
              {formatDate(date, lng, { dateStyle: 'short', timeStyle: 'short' })}
            </time>
          </span>
        ))}
      </div>
    </div>
  );
}

function WritingBulkActions({
  lng,
  archived,
  busy,
  blocked,
  duplicate,
  onAction,
}: {
  lng: Language;
  archived: boolean;
  /** A lifecycle act of the selection is on its way: the pressed button says so. */
  busy: boolean;
  /** Another act holds the library: every button refuses. */
  blocked: boolean;
  duplicate: boolean;
  /** The act, whose promise settles once it is over (a dismissed confirmation included). */
  onAction: (action: WritingLifecycleAction) => Promise<unknown>;
}) {
  const { t } = useTranslation(lng);
  const press = usePressedButton<WritingLifecycleAction>(busy);
  const ArchiveIcon = archived ? ArchiveRestore : Archive;
  return (
    <>
      {duplicate && (
        <Button
          type="button"
          variant="outline"
          size="sm"
          {...press('duplicate', () => onAction('duplicate'), blocked)}
        >
          <Copy aria-hidden="true" />
          {t('writing.bulk.duplicate')}
        </Button>
      )}
      <Button
        type="button"
        variant="outline"
        size="sm"
        {...press('archive', () => onAction('archive'), blocked)}
      >
        <ArchiveIcon aria-hidden="true" />
        {t(archived ? 'writing.bulk.unarchive' : 'writing.bulk.archive')}
      </Button>
      <Button
        type="button"
        variant="destructive"
        size="sm"
        {...press('delete', () => onAction('delete'), blocked)}
      >
        <Trash2 aria-hidden="true" />
        {t('writing.bulk.delete')}
      </Button>
    </>
  );
}

/** What a lifecycle act did to a selection, and the cause its failures named, if any. */
interface LifeReport {
  succeeded: number;
  failed: number;
  /** i18n key of the cause (a ceiling, too many requests), or `null` when none was named. */
  cause: string | null;
}

function WritingLifeReport({ lng, report }: { lng: Language; report: LifeReport }) {
  const { t } = useTranslation(lng);
  return (
    <div className="space-y-1 text-sm">
      {report.succeeded > 0 && (
        <p role="status">{t('writing.bulk.completed', { count: report.succeeded })}</p>
      )}
      {report.failed > 0 && (
        <p role="alert">
          {t('writing.bulk.failed', { count: report.failed })}
          {report.cause && ` ${t(report.cause)}`}
        </p>
      )}
    </div>
  );
}
