'use client';

import { useEffect, useRef, useState } from 'react';
import { useApiQuery } from '@/hooks/useApiQuery';
import { useApiMutation } from '@/hooks/useApiMutation';
import { useAppConfig } from '@/hooks/useAppConfig';
import { WRITING_API, WRITING_PRIVATE } from '@/hooks/useWriting';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { generateUUID } from '@/lib/utils';
import { workbenchAvailable } from '@/lib/workbench/availability';
import { needsWordReview } from '@/lib/writing/availability';
import { HardDrive, LibraryBig } from '@/lib/icons';
import { FolderPicker } from '@/components/workbench/files/FolderPicker';
import { Button } from '@/components/ui/button';
import { RetryButton } from '@/components/ui/retry-button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import type { WritingDocument, WritingExportReceipt, WritingSnapshot } from '@/types/writing';
import type { WritingDestination } from './WritingDocumentActions';
import { WritingSpaces } from './WritingSpaces';

type Choice =
  | { destination: 'knowledge'; space_id: string }
  | { destination: 'drive'; drive_binding: string; folder_id: string | null };
type ExportCommand = Choice & { command_id: string; revision: number };

export interface WritingCopyTarget {
  head: WritingDocument;
  destination: WritingDestination;
  wordReviewPending?: boolean;
}

export function WritingDestinations({
  lng,
  target,
  onClose,
}: {
  lng: Language;
  target: WritingCopyTarget;
  onClose: () => void;
}) {
  const { t } = useTranslation(lng);
  const { head, destination, wordReviewPending } = target;
  const inspect = head.format === 'docx' && wordReviewPending === undefined;
  const check = useApiQuery<WritingSnapshot>(`${WRITING_API}/${head.id}`, {
    componentName: 'WritingCopySource',
    config: WRITING_PRIVATE,
    params: { revision: head.revision },
    enabled: inspect,
  });
  const blocked = wordReviewPending ?? (check.data ? needsWordReview(check.data) : false);
  const Icon = destination === 'knowledge' ? LibraryBig : HardDrive;

  return (
    <Dialog
      open
      onOpenChange={open => {
        if (!open) onClose();
      }}
    >
      <DialogContent>
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <Icon className="size-5 shrink-0 text-primary" aria-hidden="true" />
            {t(destination === 'knowledge' ? 'writing.toKnowledge' : 'writing.toDrive')}
          </DialogTitle>
          <DialogDescription>
            {head.title} · {t('writing.version', { number: head.revision })}
          </DialogDescription>
        </DialogHeader>
        {blocked ? (
          <p role="status" className="text-sm">
            {t('writing.wordReviewPending')}
          </p>
        ) : (
          <CopyTargetContent
            lng={lng}
            target={target}
            loading={inspect && !check.data}
            failed={!!check.error}
            retry={check.refetch}
            retrying={check.loading || check.refreshing}
          />
        )}
      </DialogContent>
    </Dialog>
  );
}

function CopyTargetContent({
  lng,
  target,
  loading,
  failed,
  retry,
  retrying,
}: {
  lng: Language;
  target: WritingCopyTarget;
  loading: boolean;
  failed: boolean;
  retry: () => Promise<void>;
  /** The retry's read is on its way. */
  retrying: boolean;
}) {
  const { t } = useTranslation(lng);
  if (failed)
    return (
      <div className="space-y-3">
        <p role="alert">{t('writing.loadError')}</p>
        <RetryButton busy={retrying} onRetry={() => void retry()}>
          {t('writing.retry')}
        </RetryButton>
      </div>
    );
  if (loading)
    return (
      <p role="status" className="text-sm">
        {t('common.loading')}
      </p>
    );
  return <WritingCopyForm lng={lng} head={target.head} destination={target.destination} />;
}

function WritingCopyForm({
  lng,
  head,
  destination,
}: {
  lng: Language;
  head: WritingDocument;
  destination: WritingDestination;
}) {
  const { t } = useTranslation(lng);
  const { config } = useAppConfig();
  const [space, setSpace] = useState('');
  const [receipt, setReceipt] = useState<WritingExportReceipt | null>(null);
  const attempt = useRef<{ key: string; payload: ExportCommand } | null>(null);
  const posting = useRef(false);
  const endpoint = `${WRITING_API}/${head.id}`;
  const publish = useApiMutation<ExportCommand, WritingExportReceipt>({
    method: 'POST',
    componentName: 'WritingExport',
    config: WRITING_PRIVATE,
  });
  const active = useExportProgress(endpoint, destination, head.revision, receipt);

  async function send(choice: Choice): Promise<boolean> {
    if (posting.current) return false;
    const fields = { ...choice, revision: head.revision };
    const key = JSON.stringify(fields);
    const payload =
      attempt.current?.key === key
        ? attempt.current.payload
        : { ...fields, command_id: generateUUID() };
    attempt.current = { key, payload };
    posting.current = true;
    try {
      const next = await publish.mutate(`${endpoint}/exports`, payload);
      if (!next?.id) return false;
      attempt.current = null;
      setReceipt(next);
      return true;
    } catch {
      return false;
    } finally {
      posting.current = false;
    }
  }

  return (
    <div className="space-y-3">
      {!receipt && destination === 'knowledge' && (
        <>
          <WritingSpaces lng={lng} value={space} onChange={setSpace} />
          <Button
            isLoading={publish.loading}
            disabled={!space}
            onClick={() => void send({ destination: 'knowledge', space_id: space })}
          >
            {t('writing.copyVersion', { number: head.revision })}
          </Button>
        </>
      )}
      {!receipt && destination === 'drive' && (
        <DriveCopyControls
          lng={lng}
          endpoint={endpoint}
          revision={head.revision}
          publishing={publish.loading}
          chooseFolder={workbenchAvailable(config)}
          onCopy={send}
        />
      )}
      {active && (
        <p role="status" className="text-sm text-muted-foreground">
          {t(`writing.exportState.${active.indexing ?? active.state}`, { number: active.revision })}
        </p>
      )}
      {publish.error && (
        <p role="alert" className="text-sm">
          {t('writing.changeError')}
        </p>
      )}
    </div>
  );
}

function useExportProgress(
  endpoint: string,
  destination: WritingDestination,
  revision: number,
  receipt: WritingExportReceipt | null
) {
  const history = useApiQuery<WritingExportReceipt[]>(`${endpoint}/exports`, {
    componentName: 'WritingExportHistory',
    config: WRITING_PRIVATE,
  });
  const current =
    receipt ??
    history.data?.find(item => item.destination === destination && item.revision === revision);
  const { data, refetch } = useApiQuery<WritingExportReceipt>(
    `${endpoint}/exports/${current?.id ?? ''}`,
    { componentName: 'WritingExportProgress', config: WRITING_PRIVATE, enabled: !!current }
  );
  const active = data?.id === current?.id ? data : current;
  const pending =
    active?.state === 'running' ||
    active?.indexing === 'pending' ||
    active?.indexing === 'processing';

  useEffect(() => {
    if (!pending) return;
    const interval = window.setInterval(() => void refetch(), 2500);
    return () => window.clearInterval(interval);
  }, [pending, refetch]);

  return active;
}

function DriveCopyControls({
  lng,
  endpoint,
  revision,
  publishing,
  chooseFolder,
  onCopy,
}: {
  lng: Language;
  endpoint: string;
  revision: number;
  publishing: boolean;
  chooseFolder: boolean;
  onCopy: (choice: Choice) => Promise<boolean>;
}) {
  const { t } = useTranslation(lng);
  const [choosingFolder, setChoosingFolder] = useState(false);
  const drive = useApiQuery<{ provider: string; binding: string } | null>(`${endpoint}/drive`, {
    componentName: 'WritingDrive',
    config: WRITING_PRIVATE,
  });
  if (drive.loading && !drive.data) return null;
  if (!drive.data)
    return (
      <p role="status" className="text-sm">
        {t('writing.driveUnavailable')}
      </p>
    );

  const { provider, binding } = drive.data;
  const submitLabel = t('writing.copyVersion', { number: revision });
  const copyTo = (folder_id: string | null) =>
    onCopy({ destination: 'drive', drive_binding: binding, folder_id });
  return (
    <>
      <div className="flex flex-wrap gap-2">
        <Button isLoading={publishing} onClick={() => void copyTo(null)}>
          {submitLabel}
        </Button>
        {chooseFolder && (
          <Button variant="outline" onClick={() => setChoosingFolder(true)}>
            {t('writing.chooseFolder')}
          </Button>
        )}
      </div>
      {choosingFolder && (
        <FolderPicker
          lng={lng}
          provider={provider}
          trail={[]}
          leaving={[]}
          title={t('writing.chooseFolder')}
          submitLabel={submitLabel}
          onClose={() => setChoosingFolder(false)}
          onPick={copyTo}
        />
      )}
    </>
  );
}
