'use client';

import { useEffect, useRef, useState } from 'react';
import { toast } from 'sonner';
import { AlertTriangle, CheckCircle, Database, LibraryBig, RefreshCw } from '@/lib/icons';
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
import { InfoBox } from '@/components/ui/info-box';
import { AdminLostOriginalsPanel } from '@/components/settings/AdminLostOriginalsPanel';
import { SettingsSection } from '@/components/settings/SettingsSection';
import { useApiMutation } from '@/hooks/useApiMutation';
import { useAppConfig } from '@/hooks/useAppConfig';
import { useTranslation } from '@/i18n/client';
import { ApiError } from '@/lib/api-client';
import { getApiErrorFields } from '@/lib/api-error';

import type { BaseSettingsProps } from '@/types/settings';

// API endpoint constants
const REINDEX_ENDPOINT = '/rag-spaces/admin/reindex';
const REINDEX_STATUS_ENDPOINT = '/rag-spaces/admin/reindex/status';
const SYSTEM_SPACES_ENDPOINT = '/rag-spaces/admin/system-spaces';
const SYSTEM_STALENESS_ENDPOINT = (name: string) =>
  `/rag-spaces/admin/system-spaces/${name}/staleness`;
const SYSTEM_REINDEX_ENDPOINT = (name: string) => `/rag-spaces/admin/system-spaces/${name}/reindex`;

/**
 * The refusal of a reindex that would purge the passages of documents whose
 * original is gone (ADR-395): it carries how many, so the toast can say it.
 */
const REINDEX_ORIGINALS_MISSING = 'reindex_originals_missing';

interface ReindexResponse {
  message: string;
  total_documents: number;
  model_from: string | null;
  model_to: string;
}

/** Live status of the global reindex. Exported for contract-typed fixtures. */
export interface ReindexStatus {
  in_progress: boolean;
  started_at: string | null;
  model_from: string | null;
  model_to: string | null;
  total_documents: number;
  processed_documents: number;
  failed_documents: number;
}

/** A system-managed RAG space. Exported for contract-typed fixtures. */
export interface SystemSpace {
  id: string;
  name: string;
  description: string | null;
  is_active: boolean;
  content_hash: string | null;
  document_count: number;
  chunk_count: number;
  created_at: string;
  updated_at: string;
}

/** Whether a system space's index still matches its source. Exported for tests. */
export interface SystemStaleness {
  space_name: string;
  is_stale: boolean;
  stored_hash: string | null;
  current_hash: string;
}

/** Polling interval for reindex status (5 seconds). */
const REINDEX_POLL_INTERVAL_MS = 5000;

export default function AdminRAGSpacesSection({ lng }: BaseSettingsProps) {
  const { t } = useTranslation(lng, 'translation');
  const { config: appConfig } = useAppConfig(true);
  const [showReindexConfirm, setShowReindexConfirm] = useState(false);
  const [reindexStatus, setReindexStatus] = useState<ReindexStatus | null>(null);
  const pollingRef = useRef<ReturnType<typeof setInterval> | null>(null);

  // System spaces state
  const [systemSpaces, setSystemSpaces] = useState<SystemSpace[]>([]);
  const [staleness, setStaleness] = useState<Record<string, SystemStaleness>>({});
  const [systemReindexing, setSystemReindexing] = useState<Record<string, boolean>>({});

  const embeddingModel =
    appConfig?.features?.rag_spaces_embedding_model ?? 'text-embedding-3-small';

  // Mutation for triggering reindex
  const { mutate: triggerReindex, loading: reindexing } = useApiMutation<void, ReindexResponse>({
    method: 'POST',
    componentName: 'AdminRAGSpacesSection.reindex',
  });

  const fetchReindexStatus = async () => {
    try {
      const { default: apiClient } = await import('@/lib/api-client');
      const status = await apiClient.get<ReindexStatus>(REINDEX_STATUS_ENDPOINT);
      setReindexStatus(status);
      return status;
    } catch {
      // Silently fail — polling will retry
      return null;
    }
  };

  // Start polling for reindex status
  const startPolling = () => {
    if (pollingRef.current) return;
    pollingRef.current = setInterval(async () => {
      const status = await fetchReindexStatus();
      if (status && !status.in_progress) {
        stopPolling();
      }
    }, REINDEX_POLL_INTERVAL_MS);
  };

  const stopPolling = () => {
    if (pollingRef.current) {
      clearInterval(pollingRef.current);
      pollingRef.current = null;
    }
  };

  // Fetch system spaces and staleness
  const fetchSystemSpaces = async () => {
    try {
      const { default: apiClient } = await import('@/lib/api-client');
      const result = await apiClient.get<{ spaces: SystemSpace[] }>(SYSTEM_SPACES_ENDPOINT);
      setSystemSpaces(result.spaces || []);

      // Check staleness for each space
      for (const space of result.spaces || []) {
        try {
          const stalenessResult = await apiClient.get<SystemStaleness>(
            SYSTEM_STALENESS_ENDPOINT(space.name)
          );
          setStaleness(prev => ({ ...prev, [space.name]: stalenessResult }));
        } catch {
          // Silently fail for individual staleness checks
        }
      }
    } catch {
      // Silently fail — not critical
    }
  };

  const handleSystemReindex = async (spaceName: string) => {
    setSystemReindexing(prev => ({ ...prev, [spaceName]: true }));
    try {
      const { default: apiClient } = await import('@/lib/api-client');
      const result = await apiClient.post<{ chunks_created: number; status: string }>(
        SYSTEM_REINDEX_ENDPOINT(spaceName)
      );
      // A corpus that was already current is not a rebuild: announcing
      // "reindexed (0 chunks)" told an admin work had happened when none had.
      if (result.status === 'skipped') {
        toast.info(t('settings.admin.ragSpaces.systemSpaces.reindexUpToDate'));
      } else {
        toast.success(
          t('settings.admin.ragSpaces.systemSpaces.reindexSuccess', {
            count: result.chunks_created,
          })
        );
      }
      // Refresh system spaces and staleness
      await fetchSystemSpaces();
    } catch (error) {
      // 409: another worker holds the reindex claim, so nothing ran — telling
      // the admin it failed is truthful, telling them it succeeded is not.
      const conflict = error instanceof ApiError && error.status === 409;
      toast.error(
        t(
          conflict
            ? 'settings.admin.ragSpaces.systemSpaces.reindexInProgress'
            : 'settings.admin.ragSpaces.systemSpaces.reindexError'
        )
      );
    } finally {
      setSystemReindexing(prev => ({ ...prev, [spaceName]: false }));
    }
  };

  // Check initial reindex status and system spaces on mount
  useEffect(() => {
    const lifetime = new AbortController();
    // Like useApiQuery: an unmounted/Strict Mode setup sends no external read.
    queueMicrotask(() => {
      if (lifetime.signal.aborted) return;
      void fetchReindexStatus().then(status => {
        if (!lifetime.signal.aborted && status?.in_progress) startPolling();
      });
      void fetchSystemSpaces();
    });
    return () => {
      lifetime.abort();
      stopPolling();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleReindex = async () => {
    setShowReindexConfirm(false);
    try {
      const result = await triggerReindex(REINDEX_ENDPOINT);
      if (result) {
        toast.success(
          t('settings.admin.ragSpaces.reindexStarted', {
            count: result.total_documents,
          })
        );
        // Start polling for status
        await fetchReindexStatus();
        startPolling();
      }
    } catch (error) {
      const refusal = getApiErrorFields(error);
      if (refusal?.code === REINDEX_ORIGINALS_MISSING && typeof refusal.count === 'number') {
        toast.error(
          t('settings.admin.ragSpaces.reindexOriginalsMissing', { count: refusal.count })
        );
        return;
      }
      toast.error(t('settings.admin.ragSpaces.reindexError'));
    }
  };

  const progressPercent =
    reindexStatus?.in_progress && reindexStatus.total_documents > 0
      ? Math.round((reindexStatus.processed_documents / reindexStatus.total_documents) * 100)
      : 0;

  const content = (
    <div className="space-y-6">
      {/* System Knowledge Spaces */}
      <div className="p-4 border border-border rounded-lg bg-background [--lia-field-background:var(--color-card)] space-y-4">
        <div className="space-y-1">
          <div className="text-base font-medium">
            {t('settings.admin.ragSpaces.systemSpaces.title')}
          </div>
          <div className="text-sm text-muted-foreground">
            {t('settings.admin.ragSpaces.systemSpaces.description')}
          </div>
        </div>

        {systemSpaces.length === 0 ? (
          <div className="text-sm text-muted-foreground italic">
            {t('settings.admin.ragSpaces.systemSpaces.noSpaces')}
          </div>
        ) : (
          <div className="space-y-3">
            {systemSpaces.map(space => {
              const spaceStale = staleness[space.name];
              const isReindexing = systemReindexing[space.name] ?? false;
              return (
                <div
                  key={space.id}
                  className="flex flex-col gap-3 rounded-lg border bg-card p-3 sm:flex-row sm:items-center sm:justify-between"
                >
                  <div className="flex-1 space-y-1">
                    <div className="flex items-center gap-2">
                      <Database className="h-4 w-4 text-muted-foreground" />
                      <span className="font-medium">{space.name}</span>
                      {spaceStale?.is_stale ? (
                        <Badge variant="warning">
                          {t('settings.admin.ragSpaces.systemSpaces.stale')}
                        </Badge>
                      ) : spaceStale ? (
                        <Badge variant="success">
                          <CheckCircle className="h-3 w-3 mr-1" />
                          {t('settings.admin.ragSpaces.systemSpaces.upToDate')}
                        </Badge>
                      ) : null}
                    </div>
                    {space.description && (
                      <div className="text-sm text-muted-foreground">{space.description}</div>
                    )}
                    <div className="text-xs text-muted-foreground">
                      {t('settings.admin.ragSpaces.systemSpaces.chunks', {
                        count: space.chunk_count,
                      })}
                      {space.updated_at && (
                        <>
                          {' · '}
                          {t('settings.admin.ragSpaces.systemSpaces.lastIndexed', {
                            date: new Date(space.updated_at).toLocaleDateString(lng),
                          })}
                        </>
                      )}
                    </div>
                  </div>
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => handleSystemReindex(space.name)}
                    isLoading={isReindexing}
                    className="shrink-0"
                  >
                    <RefreshCw className="h-3.5 w-3.5 mr-1.5" />
                    {isReindexing
                      ? t('settings.admin.ragSpaces.systemSpaces.reindexing')
                      : t('settings.admin.ragSpaces.systemSpaces.reindexButton')}
                  </Button>
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* Embedding Model */}
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between p-4 border border-border rounded-lg bg-background">
        <div className="flex-1 space-y-1">
          <div className="text-base font-medium">
            {t('settings.admin.ragSpaces.embeddingModel')}
          </div>
          <div className="text-sm text-muted-foreground">
            {t('settings.admin.ragSpaces.embeddingModelDescription')}
          </div>
          <div className="mt-1">
            <Badge className="font-mono text-xs">{embeddingModel}</Badge>
          </div>
        </div>
      </div>

      {/* Lost originals: the reindex that changes the dimension waits for them */}
      <AdminLostOriginalsPanel lng={lng} />

      {/* Reindex Section */}
      <div className="p-4 border border-border rounded-lg bg-background [--lia-field-background:var(--color-card)] space-y-4">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex-1 space-y-1">
            <div className="text-base font-medium">
              {t('settings.admin.ragSpaces.reindexTitle')}
            </div>
            <div className="text-sm text-muted-foreground">
              {t('settings.admin.ragSpaces.reindexDescription')}
            </div>
          </div>
          {/* Busy, never disabled, while the reindex runs: the confirmation closing on the
              press that starts it hands the focus back to this button. */}
          <Button
            onClick={() => setShowReindexConfirm(true)}
            isLoading={reindexing || Boolean(reindexStatus?.in_progress)}
            className="shrink-0"
          >
            <RefreshCw className="h-4 w-4 mr-2" />
            {t('settings.admin.ragSpaces.reindexButton')}
          </Button>
        </div>

        {/* Reindex Progress */}
        {reindexStatus?.in_progress && (
          <div className="space-y-2">
            <div className="flex items-center justify-between text-sm">
              <span className="text-muted-foreground">
                {t('settings.admin.ragSpaces.reindexProgress', {
                  processed: reindexStatus.processed_documents,
                  total: reindexStatus.total_documents,
                })}
              </span>
              <span className="font-medium">{progressPercent}%</span>
            </div>
            <div className="h-2 rounded-full bg-muted overflow-hidden">
              <div
                className="h-full rounded-full bg-primary transition-all duration-500"
                style={{ width: `${progressPercent}%` }}
              />
            </div>
            {reindexStatus.failed_documents > 0 && (
              <div className="flex items-center gap-1.5 text-sm text-destructive">
                <AlertTriangle className="h-3.5 w-3.5" />
                {t('settings.admin.ragSpaces.reindexFailed', {
                  count: reindexStatus.failed_documents,
                })}
              </div>
            )}
          </div>
        )}
      </div>

      {/* Info Box */}
      <InfoBox className="p-4">
        <div className="text-sm text-muted-foreground">
          <p>
            <strong className="text-foreground">{t('settings.admin.ragSpaces.whatItDoes')}:</strong>{' '}
            {t('settings.admin.ragSpaces.description')}
          </p>
        </div>
      </InfoBox>

      {/* Reindex Confirmation Dialog */}
      <AlertDialog open={showReindexConfirm} onOpenChange={setShowReindexConfirm}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>{t('settings.admin.ragSpaces.reindexConfirmTitle')}</AlertDialogTitle>
            <AlertDialogDescription asChild>
              <div className="space-y-2">
                <p>{t('settings.admin.ragSpaces.reindexConfirmWarning')}</p>
                <ul className="list-disc pl-4 text-sm space-y-1">
                  <li>{t('settings.admin.ragSpaces.reindexConfirmCost')}</li>
                  <li>{t('settings.admin.ragSpaces.reindexConfirmDowntime')}</li>
                </ul>
              </div>
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>{t('common.cancel')}</AlertDialogCancel>
            <AlertDialogAction onClick={handleReindex}>
              {t('settings.admin.ragSpaces.reindexConfirmAction')}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );

  return (
    <SettingsSection
      value="rag-spaces-admin"
      icon={LibraryBig}
      title={t('settings.admin.ragSpaces.title')}
      description={t('settings.admin.ragSpaces.subtitle')}
    >
      {content}
    </SettingsSection>
  );
}
