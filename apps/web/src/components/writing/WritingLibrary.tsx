'use client';

import { useRouter } from 'next/navigation';
import { useRef, useState, type FormEvent } from 'react';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { useAuth } from '@/hooks/useAuth';
import { useAppConfig } from '@/hooks/useAppConfig';
import { useApplicationAccountLifetime } from '@/hooks/useApplicationAccountLifetime';
import { usePressedButton, type PressedButtonProps } from '@/hooks/usePressedButton';
import { useWritingLibrary, WRITING_API } from '@/hooks/useWriting';
import { Button } from '@/components/ui/button';
import { LeavingButton } from '@/components/ui/leaving-button';
import { RetryButton } from '@/components/ui/retry-button';
import { FilterChip } from '@/components/ui/filter-chip';
import { EmptyState } from '@/components/ui/empty-state';
import { Input } from '@/components/ui/input';
import { NativeSelect } from '@/components/ui/native-select';
import { SectionHeader } from '@/components/ui/section-header';
import { Skeleton } from '@/components/ui/skeleton';
import { LoadingAnnouncement } from '@/components/ui/loading-announcement';
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu';
import { Archive, Check, FilePenLine, HardDrive, Library, Plus, Upload } from '@/lib/icons';
import { generateUUID } from '@/lib/utils';
import { writingAvailable, writingExtensions } from '@/lib/writing/availability';
import { writingSourceRefusal, type WritingSourceRefusal } from '@/lib/writing/source-refusal';
import { ragSpacesAvailable } from '@/lib/rag-spaces/availability';
import { workbenchAvailable } from '@/lib/workbench/availability';
import type { WritingCreate, WritingFormat, WritingSnapshot } from '@/types/writing';
import { WritingDocumentList } from './WritingDocumentList';
import {
  WritingDrivePicker,
  WritingKnowledgePicker,
  type WritingImportPick,
} from './WritingImportPickers';

/** A creation or an import, and what it says when it fails without naming a cause. */
interface SourceRequest {
  act: () => Promise<WritingSnapshot | undefined>;
  failure: WritingSourceRefusal;
}

const CREATE_FAILED: WritingSourceRefusal = {
  key: 'writing.sourceRefusal.createFailed',
  retryable: true,
};
const IMPORT_FAILED: WritingSourceRefusal = {
  key: 'writing.sourceRefusal.importFailed',
  retryable: true,
};

export function WritingLibrary({ lng }: { lng: Language }) {
  const { user } = useAuth();
  return user?.is_active ? <OwnedLibrary key={user.id} lng={lng} owner={user.id} /> : null;
}

function OwnedLibrary({ lng, owner }: { lng: Language; owner: string }) {
  const { t } = useTranslation(lng);
  const { config } = useAppConfig();
  const router = useRouter();
  const { isCurrent } = useApplicationAccountLifetime(owner);
  const [archived, setArchived] = useState(false);
  const [offset, setOffset] = useState(0);
  const [creating, setCreating] = useState(false);
  const [refusal, setRefusal] = useState<WritingSourceRefusal | null>(null);
  const [busy, setBusy] = useState(false);
  const [managing, setManaging] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);
  const pending = useRef<SourceRequest | null>(null);
  const locked = useRef(false);
  const { page, create, upload, copy } = useWritingLibrary(archived, offset);
  const canWrite = writingAvailable(config);
  const word = config?.features?.writing_docx_enabled === true;
  // What a copy can come from besides the device: each door read where it is offered (ADR-280).
  const sources = {
    knowledge: ragSpacesAvailable(config),
    drive: workbenchAvailable(config),
  };
  const root = `/${lng}/dashboard/writing`;
  const blocked = busy || managing;

  /** `again`: the refused act tried once more — its refusal stays said until the answer lands. */
  const submit = async (request: SourceRequest, again = false) => {
    if (!canWrite || managing || locked.current || !isCurrent()) return;
    locked.current = true;
    pending.current = request;
    setBusy(true);
    if (!again) setRefusal(null);
    try {
      const result = await request.act();
      if (isCurrent() && result) {
        pending.current = null;
        setRefusal(null);
        router.push(`${root}/${result.document.id}`);
      }
    } catch (error) {
      // A ceiling or a file the readers refused is said as such, never as a broken file.
      if (isCurrent()) setRefusal(writingSourceRefusal(error) ?? request.failure);
    } finally {
      locked.current = false;
      if (isCurrent()) setBusy(false);
    }
  };

  const importDocument = (file: File | undefined) => {
    if (!file) return;
    const body = new FormData();
    body.set('command_id', generateUUID());
    body.set('file', file);
    void submit({ act: () => upload(`${WRITING_API}/import`, body), failure: IMPORT_FAILED });
  };

  /** A copy of what the person holds: one command, replayed as is when it is tried again. */
  const importPick = ({ source, ...fields }: WritingImportPick) => {
    const path =
      source === 'knowledge'
        ? `${WRITING_API}/from-knowledge-document`
        : `${WRITING_API}/from-drive`;
    const body = { ...fields, command_id: generateUUID() };
    void submit({ act: () => copy(path, body), failure: IMPORT_FAILED });
  };

  const filter = (next: boolean) => {
    setArchived(next);
    setOffset(0);
  };

  return (
    <section className="w-full min-w-0 space-y-5 pb-8">
      <SectionHeader
        level={1}
        icon={FilePenLine}
        title={t('writing.title')}
        actions={
          canWrite && (
            <>
              {/* Never `disabled`: a button holding the focus as the library turns busy would lose it. */}
              <Button
                aria-disabled={blocked || undefined}
                onClick={() => {
                  if (!blocked) setCreating(true);
                }}
              >
                <Plus aria-hidden="true" />
                {t('writing.new')}
              </Button>
              <ImportAction
                lng={lng}
                blocked={blocked}
                sources={sources}
                onDevice={() => fileInput.current?.click()}
                onImport={importPick}
              />
            </>
          )
        }
      />
      <input
        ref={fileInput}
        hidden
        type="file"
        aria-label={t('writing.import')}
        accept={writingExtensions(config).join(',')}
        onChange={event => {
          importDocument(event.currentTarget.files?.[0]);
          event.currentTarget.value = '';
        }}
      />
      {canWrite && creating && (
        <WritingCreateForm
          lng={lng}
          word={word}
          busy={blocked}
          onCreate={body =>
            void submit({ act: () => create(WRITING_API, body), failure: CREATE_FAILED })
          }
          onCancel={() => setCreating(false)}
        />
      )}
      {refusal && (
        <SourceRefusalNotice
          lng={lng}
          refusal={refusal}
          retrying={busy}
          blocked={managing}
          onRetry={() => {
            if (pending.current) void submit(pending.current, true);
          }}
        />
      )}
      {!canWrite && config && (
        <p className="text-sm text-muted-foreground">{t('writing.readOnly')}</p>
      )}
      {/* Refused, never `disabled`: a chip holding the keyboard as the library turns busy keeps it. */}
      <fieldset className="flex flex-wrap gap-2">
        <legend className="sr-only">{t('writing.title')}</legend>
        <FilterChip
          icon={Check}
          label={t('writing.active')}
          active={!archived}
          aria-disabled={blocked || undefined}
          onToggle={() => {
            if (!blocked) filter(false);
          }}
        />
        <FilterChip
          icon={Archive}
          label={t('writing.archived')}
          active={archived}
          aria-disabled={blocked || undefined}
          onToggle={() => {
            if (!blocked) filter(true);
          }}
        />
      </fieldset>
      <DocumentResults
        // Another filter starts over; another page renews its list alone, under a pager that
        // stays with the keyboard on the button pressed (owner rule 2026-11-26).
        key={String(archived)}
        lng={lng}
        owner={owner}
        root={root}
        archived={archived}
        page={page}
        offset={offset}
        onPage={setOffset}
        capabilities={{ write: canWrite, word, knowledge: ragSpacesAvailable(config) }}
        blocked={blocked}
        onBusy={setManaging}
      />
    </section>
  );
}

/**
 * « Import »: the device's own picker in one press where it is the only source; a menu as soon as
 * a knowledge space or the drive can give a copy too, each opening its picker (owner request
 * 2026-12-03), whose ONE pick the library imports. Refused, never `disabled`, while the library
 * is busy: the button keeps the keyboard.
 */
function ImportAction({
  lng,
  blocked,
  sources,
  onDevice,
  onImport,
}: {
  lng: Language;
  blocked: boolean;
  sources: { knowledge: boolean; drive: boolean };
  onDevice: () => void;
  onImport: (pick: WritingImportPick) => void;
}) {
  const { t } = useTranslation(lng);
  const [picker, setPicker] = useState<WritingImportPick['source'] | null>(null);
  const trigger = (
    <Button
      variant="outline"
      aria-disabled={blocked || undefined}
      onClick={
        sources.knowledge || sources.drive
          ? undefined
          : () => {
              if (!blocked) onDevice();
            }
      }
    >
      <Upload aria-hidden="true" />
      {t('writing.import')}
    </Button>
  );
  if (!sources.knowledge && !sources.drive) return trigger;
  const entries = [
    { key: 'device', icon: Upload, label: t('writing.importFrom.device'), act: onDevice },
    ...(sources.knowledge
      ? [
          {
            key: 'knowledge',
            icon: Library,
            label: t('writing.importFrom.knowledge'),
            act: () => setPicker('knowledge'),
          },
        ]
      : []),
    ...(sources.drive
      ? [
          {
            key: 'drive',
            icon: HardDrive,
            label: t('writing.importFrom.drive'),
            act: () => setPicker('drive'),
          },
        ]
      : []),
  ];
  return (
    <>
      <DropdownMenu>
        <DropdownMenuTrigger asChild>{trigger}</DropdownMenuTrigger>
        <DropdownMenuContent align="end">
          {entries.map(({ key, icon: Icon, label, act }) => (
            <DropdownMenuItem
              key={key}
              onSelect={() => {
                if (blocked) return;
                // The task boundary the native file chooser needs, as the chat's « + » keeps it.
                setTimeout(act, 0);
              }}
            >
              <Icon className="mr-2 h-4 w-4" aria-hidden="true" />
              {label}
            </DropdownMenuItem>
          ))}
        </DropdownMenuContent>
      </DropdownMenu>
      {sources.knowledge && (
        <WritingKnowledgePicker
          open={picker === 'knowledge'}
          onOpenChange={open => setPicker(open ? 'knowledge' : null)}
          onPick={onImport}
        />
      )}
      {sources.drive && (
        <WritingDrivePicker
          open={picker === 'drive'}
          onOpenChange={open => setPicker(open ? 'drive' : null)}
          onPick={onImport}
        />
      )}
    </>
  );
}

/** Why a creation or an import failed, and a way to try again only where trying can succeed. */
function SourceRefusalNotice({
  lng,
  refusal,
  retrying,
  blocked,
  onRetry,
}: {
  lng: Language;
  refusal: WritingSourceRefusal;
  /** The refused act is on its way again. */
  retrying: boolean;
  /** A row's act holds the library. */
  blocked: boolean;
  onRetry: () => void;
}) {
  const { t } = useTranslation(lng);
  return (
    <div className="space-y-2">
      <p role="alert">{t(refusal.key)}</p>
      {refusal.retryable && (
        <RetryButton busy={retrying} refused={blocked} onRetry={onRetry}>
          {t('writing.retry')}
        </RetryButton>
      )}
    </div>
  );
}

function WritingCreateForm({
  lng,
  word,
  busy,
  onCreate,
  onCancel,
}: {
  lng: Language;
  word: boolean;
  busy: boolean;
  onCreate: (body: WritingCreate) => void;
  onCancel: () => void;
}) {
  const { t } = useTranslation(lng);

  function create(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    const title = fields.get('title');
    if (typeof title !== 'string' || !title.trim()) return;
    const requested = fields.get('format');
    const format: WritingFormat =
      requested === 'txt' || (word && requested === 'docx') ? requested : 'md';
    onCreate({ command_id: generateUUID(), title: title.trim(), format });
  }

  return (
    <form
      onSubmit={create}
      className="flex flex-wrap items-end gap-3 rounded-surface border bg-card p-4"
    >
      <div className="min-w-40 flex-1">
        <Input label={t('writing.documentTitle')} name="title" required autoComplete="off" />
      </div>
      <div className="min-w-24">
        <NativeSelect label={t('writing.format')} name="format" defaultValue="md">
          <option value="md">Markdown</option>
          <option value="txt">TXT</option>
          {word && <option value="docx">Word (.docx)</option>}
        </NativeSelect>
      </div>
      <Button type="submit" isLoading={busy}>
        {t('writing.create')}
      </Button>
      <Button type="button" variant="outline" onClick={onCancel}>
        {t('writing.cancel')}
      </Button>
    </form>
  );
}

/**
 * A pager button. It leaves with the page it reaches (the first one, the last one), holding the
 * keyboard: it hands it to the other one.
 */
/** A pager button: reaching an end, it leaves and hands the keyboard on (`LeavingButton`). */
function PageButton({ label, ...pressed }: PressedButtonProps & { label: string }) {
  return (
    <LeavingButton variant="outline" {...pressed}>
      {label}
    </LeavingButton>
  );
}

/**
 * The page on screen: the one asked for, once its read landed. Until then the rows and the pager
 * are the shown page's, its pressed button saying the next one is on its way; a read that failed
 * never landed, so they stay the shown page's while its Retry reads the page asked again.
 */
function useShownOffset(
  offset: number,
  page: Pick<ReturnType<typeof useWritingLibrary>['page'], 'loading' | 'error'>
): number {
  const [shown, setShown] = useState(offset);
  if (!page.loading && !page.error && shown !== offset) setShown(offset);
  return shown;
}

function DocumentResults({
  lng,
  owner,
  root,
  archived,
  page,
  offset,
  onPage,
  capabilities,
  blocked,
  onBusy,
}: {
  lng: Language;
  owner: string;
  root: string;
  archived: boolean;
  page: ReturnType<typeof useWritingLibrary>['page'];
  offset: number;
  onPage: (offset: number) => void;
  capabilities: { write: boolean; word: boolean; knowledge: boolean };
  blocked: boolean;
  onBusy: (busy: boolean) => void;
}) {
  const { t } = useTranslation(lng);
  // Only the pressed one says its page is on its way.
  const pager = usePressedButton<'previous' | 'next'>(page.loading);
  const data = page.data;
  const shown = useShownOffset(offset, page);
  // Toward the page asked whose read failed, a pager button reads it again, as its Retry does.
  const turn = (target: number) => (target === offset ? page.refetch() : onPage(target));
  // Any read in flight: a new page, or a re-read after a row's act.
  const reading = page.loading || page.refreshing;
  return (
    <>
      <div aria-busy={reading}>
        {page.loading && !page.data && (
          <>
            <LoadingAnnouncement />
            <Skeleton className="h-36 rounded-lg" />
          </>
        )}
        {page.error && (
          <div className="space-y-2">
            <p role="alert">{t('writing.loadError')}</p>
            <RetryButton busy={reading} onRetry={() => void page.refetch()}>
              {t('writing.retry')}
            </RetryButton>
          </div>
        )}
        {data?.documents.length === 0 && (
          <EmptyState
            icon={FilePenLine}
            description={t(archived ? 'writing.emptyArchive' : 'writing.empty')}
          />
        )}
        {data && (
          <WritingDocumentList
            // Never remounted by another page: the control holding the keyboard stays.
            lng={lng}
            owner={owner}
            root={root}
            page={shown}
            rows={data.documents}
            archived={archived}
            capabilities={capabilities}
            blocked={blocked || reading}
            onBusy={onBusy}
            onChange={removed => {
              const lastPageEmptied =
                shown > 0 &&
                removed >= data.documents.length &&
                shown + data.documents.length >= data.total;
              if (lastPageEmptied) onPage(Math.max(0, shown - data.page_size));
              else void page.refetch();
            }}
          />
        )}
      </div>
      {data && (
        <div className="flex flex-wrap gap-2">
          {shown > 0 && (
            <PageButton
              label={t('writing.previous')}
              // Another act holds the library: the pager refuses, focusable.
              {...pager('previous', () => turn(Math.max(0, shown - data.page_size)), blocked)}
            />
          )}
          {shown + data.documents.length < data.total && (
            <PageButton
              label={t('writing.next')}
              {...pager('next', () => turn(shown + data.page_size), blocked)}
            />
          )}
        </div>
      )}
    </>
  );
}
