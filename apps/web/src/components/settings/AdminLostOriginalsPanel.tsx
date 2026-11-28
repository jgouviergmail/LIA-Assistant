'use client';

/**
 * Lost originals (ADR-395 §7): how many personal documents no longer have
 * their stored file, and the one action that brings back what a source or a
 * record can. The survey walks every document, so it is read on demand; the
 * restoration runs on the server, and the next survey says what came back.
 */

import { useState } from 'react';
import { toast } from 'sonner';

import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { useLostOriginals } from '@/hooks/useLostOriginals';
import { useTranslation } from '@/i18n/client';
import { getApiErrorCode } from '@/lib/api-error';
import { ArchiveRestore, CheckCircle, FileWarning, RefreshCw } from '@/lib/icons';
import { SOURCE_TYPE_LABEL_KEYS, isDocumentSourceType } from '@/lib/rag-spaces/source-types';
import type { LostOriginalsSurvey } from '@/types/rag-spaces';
import type { BaseSettingsProps } from '@/types/settings';

const KEY = 'settings.admin.ragSpaces.lostOriginals';

/** The refusal a second restoration meets while one runs (`original_restoration`). */
const RUNNING_CODE = 'originals_restoration_running';

type Translate = ReturnType<typeof useTranslation>['t'];

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-lg border bg-card p-3">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="text-lg font-semibold tabular-nums">{value}</dd>
    </div>
  );
}

function SurveyFigures({
  survey,
  lng,
  t,
}: {
  survey: LostOriginalsSurvey;
  lng: string;
  t: Translate;
}) {
  const number = (value: number) => value.toLocaleString(lng);
  const lost = survey.restorable + survey.left_to_person;
  if (survey.checked === 0) {
    return <p className="text-sm text-muted-foreground">{t(`${KEY}.noDocuments`)}</p>;
  }
  if (lost === 0) {
    return (
      <p className="flex items-center gap-1.5 text-sm text-muted-foreground">
        <CheckCircle className="h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
        {t(`${KEY}.none`, { count: survey.checked, formatted: number(survey.checked) })}
      </p>
    );
  }
  const bySource = Object.entries(survey.lost_by_source).filter(
    (entry): entry is [string, number] => typeof entry[1] === 'number' && entry[1] > 0
  );
  return (
    <div className="space-y-3">
      <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <Stat label={t(`${KEY}.stats.checked`)} value={number(survey.checked)} />
        <Stat label={t(`${KEY}.stats.lost`)} value={number(lost)} />
        <Stat label={t(`${KEY}.stats.accounts`)} value={number(survey.accounts)} />
        <Stat label={t(`${KEY}.stats.restorable`)} value={number(survey.restorable)} />
      </dl>
      <ul aria-label={t(`${KEY}.bySource`)} className="flex flex-wrap gap-2">
        {bySource.map(([kind, count]) => (
          <li key={kind}>
            <Badge variant="outline" size="sm">
              {isDocumentSourceType(kind) ? t(SOURCE_TYPE_LABEL_KEYS[kind]) : kind}
              {' · '}
              <span className="tabular-nums">{number(count)}</span>
            </Badge>
          </li>
        ))}
      </ul>
      {survey.left_to_person > 0 && (
        <p className="text-sm text-muted-foreground">
          {t(`${KEY}.leftToPerson`, {
            count: survey.left_to_person,
            formatted: number(survey.left_to_person),
          })}
        </p>
      )}
    </div>
  );
}

export function AdminLostOriginalsPanel({ lng }: BaseSettingsProps) {
  const { t } = useTranslation(lng, 'translation');
  const { survey, checking, checkError, check, restore, restoring } = useLostOriginals();
  const [confirming, setConfirming] = useState(false);
  const running = survey?.running ?? false;

  const askToRestore = () => {
    // A running restoration keeps the button focusable (never `disabled` under
    // the focus); the guard is what refuses the second one.
    if (!running) setConfirming(true);
  };

  const startRestoration = async () => {
    setConfirming(false);
    try {
      const plan = await restore();
      if (plan && plan.from_sources + plan.from_records > 0) {
        toast.success(
          t(`${KEY}.restoreStarted`, {
            fromSources: plan.from_sources.toLocaleString(lng),
            fromRecords: plan.from_records.toLocaleString(lng),
          })
        );
      } else if (plan) {
        toast.info(t(`${KEY}.restoreNothing`));
      }
    } catch (error) {
      toast.error(
        t(getApiErrorCode(error) === RUNNING_CODE ? `${KEY}.restoreRunning` : `${KEY}.restoreError`)
      );
    }
    // The server's word on what runs and what is still lost — never a guess.
    await check();
  };

  return (
    <div className="space-y-4 rounded-lg border border-border bg-background p-4">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div className="flex-1 space-y-1">
          <h4 className="flex items-center gap-2 text-base font-medium">
            <FileWarning className="h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
            {t(`${KEY}.title`)}
          </h4>
          <p className="text-sm text-muted-foreground">{t(`${KEY}.description`)}</p>
        </div>
        <Button
          variant="outline"
          onClick={() => void check()}
          isLoading={checking}
          className="shrink-0"
        >
          <RefreshCw
            className={checking ? 'motion-safe:animate-spin' : undefined}
            aria-hidden="true"
          />
          {t(`${KEY}.check`)}
        </Button>
      </div>

      <div aria-live="polite" aria-busy={checking} className="space-y-3">
        {checkError && (
          <p role="alert" className="text-sm text-destructive">
            {t(`${KEY}.checkError`)}
          </p>
        )}
        {survey && <SurveyFigures survey={survey} lng={lng} t={t} />}
        {running && (
          <p className="flex items-center gap-1.5 text-sm text-foreground">
            <RefreshCw
              className="h-4 w-4 shrink-0 text-primary motion-safe:animate-spin"
              aria-hidden="true"
            />
            {t(`${KEY}.running`)}
          </p>
        )}
      </div>

      {survey && survey.restorable > 0 && (
        <div className="flex justify-end">
          <Button
            onClick={askToRestore}
            isLoading={restoring}
            aria-disabled={running || undefined}
            className="w-full sm:w-auto"
          >
            <ArchiveRestore aria-hidden="true" />
            {t(`${KEY}.restore`)}
          </Button>
        </div>
      )}

      <AlertDialog open={confirming} onOpenChange={setConfirming}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>{t(`${KEY}.confirmTitle`)}</AlertDialogTitle>
            <AlertDialogDescription asChild>
              <div className="space-y-2">
                <ul className="list-disc space-y-1 pl-4 text-sm">
                  <li>{t(`${KEY}.confirmSources`)}</li>
                  <li>{t(`${KEY}.confirmCost`)}</li>
                </ul>
              </div>
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>{t('common.cancel')}</AlertDialogCancel>
            <AlertDialogAction onClick={() => void startRestoration()}>
              {t(`${KEY}.confirmAction`)}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}
