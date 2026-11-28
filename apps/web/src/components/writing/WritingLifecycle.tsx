'use client';

import { useState } from 'react';
import { useRouter } from 'next/navigation';
import { useAppConfig } from '@/hooks/useAppConfig';
import { useWritingLifecycle, type WritingLifecycleAction } from '@/hooks/useWritingLifecycle';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { useConfirm } from '@/components/ui/use-confirm';
import { ragSpacesAvailable } from '@/lib/rag-spaces/availability';
import { needsWordReview } from '@/lib/writing/availability';
import type { WritingSnapshot } from '@/types/writing';
import { WritingDocumentActions } from './WritingDocumentActions';
import { WritingDestinations, type WritingCopyTarget } from './WritingDestinations';

export function WritingLifecycle({
  lng,
  owner,
  snapshot,
  ready,
  canWrite,
  onBusy,
}: {
  lng: Language;
  owner: string;
  snapshot: WritingSnapshot;
  ready: boolean;
  canWrite: boolean;
  onBusy: (busy: boolean) => void;
}) {
  const { t } = useTranslation(lng);
  const { config } = useAppConfig();
  const router = useRouter();
  const { confirm, confirmDialog } = useConfirm();
  const lifecycle = useWritingLifecycle(lng, owner, onBusy);
  const [failure, setFailure] = useState<string | null>(null);
  const [target, setTarget] = useState<WritingCopyTarget | null>(null);
  const doc = snapshot.document;
  const wordReviewPending = needsWordReview(snapshot);
  const library = `/${lng}/dashboard/writing`;
  const held = !ready || lifecycle.busy;

  async function act(action: WritingLifecycleAction) {
    if (held) return;
    if (
      action === 'delete' &&
      !(await confirm({
        title: t('writing.delete'),
        description: t('writing.deletePrompt'),
        confirmLabel: t('writing.delete'),
      }))
    )
      return;
    setFailure(null);
    const report = await lifecycle.run(action, [doc]);
    if (!report) return;
    const result = report.completed[0];
    if (!result) {
      // A full library is said as such; only a refusal naming no cause points at the version.
      setFailure(report.refusal?.key ?? 'writing.changeError');
      return;
    }
    router.push(result.copyId ? `${library}/${result.copyId}` : library);
  }

  return (
    <div className="space-y-2">
      <WritingDocumentActions
        lng={lng}
        doc={doc}
        layout="detail"
        held={held}
        canDuplicate={canWrite}
        canCopy={canWrite && !wordReviewPending}
        knowledge={ragSpacesAvailable(config)}
        onAction={action => void act(action)}
        onCopy={destination => setTarget({ head: doc, destination, wordReviewPending })}
      />
      {failure && (
        <p role="alert" className="text-sm">
          {t(failure)}
        </p>
      )}
      {confirmDialog}
      {target && <WritingDestinations lng={lng} target={target} onClose={() => setTarget(null)} />}
    </div>
  );
}
