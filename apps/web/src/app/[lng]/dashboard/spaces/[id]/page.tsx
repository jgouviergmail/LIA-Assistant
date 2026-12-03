'use client';

import { useCallback, useMemo, useState, use } from 'react';
import { useTranslation } from 'react-i18next';
import { useLocalizedRouter } from '@/hooks/useLocalizedRouter';
import { useSpaceDetail, useSpaces } from '@/hooks/useSpaces';
import { useSpaceDocuments } from '@/hooks/useSpaceDocuments';
import { useSpaceSources } from '@/hooks/useSpaceSources';
import { ArrowLeft, Pencil, Trash2, Library, FileText } from '@/lib/icons';
import { Button } from '@/components/ui/button';
import { EmptyState } from '@/components/ui/empty-state';
import { Badge } from '@/components/ui/badge';
import { LoadingSpinner } from '@/components/ui/loading-spinner';
import { Card, CardHeader } from '@/components/ui/card';
import { SpaceActivationToggle } from '@/components/spaces/SpaceActivationToggle';
import { DocumentUploadZone } from '@/components/spaces/DocumentUploadZone';
import { DocumentsSection } from '@/components/spaces/DocumentsSection';
import { DriveSourcesList } from '@/components/spaces/DriveSourcesList';
import { MailSourcesList } from '@/components/spaces/MailSourcesList';
import { EditSpaceDialog } from '@/components/spaces/EditSpaceDialog';
import { DeleteSpaceConfirm } from '@/components/spaces/DeleteSpaceConfirm';
import { FeatureErrorBoundary } from '@/components/errors';
import { useApiMutation } from '@/hooks/useApiMutation';
import { formatFileSize } from '@/lib/format';
import { toast } from 'sonner';
import type { RAGSpaceToggleResponse } from '@/types/rag-spaces';

interface SpaceDetailPageProps {
  params: Promise<{ lng: string; id: string }>;
}

export default function SpaceDetailPage({ params }: SpaceDetailPageProps) {
  const resolvedParams = use(params);
  const { t } = useTranslation();
  const router = useLocalizedRouter();
  const spaceId = resolvedParams.id;

  const { space, loading, refetch, setData } = useSpaceDetail(spaceId);

  const {
    uploads,
    uploadDocument,
    deleteDocument,
    dismissUpload,
    deleting,
    moveDocuments,
    bulkDeleteDocuments,
    moving,
    bulkDeleting,
    downloadHref,
    archiveHref,
  } = useSpaceDocuments({
    spaceId,
    documents: space?.documents ?? [],
    onDocumentReady: refetch,
  });
  // The other spaces a document may move to (ADR-259).
  const { spaces: allSpaces } = useSpaces();
  const otherSpaces = useMemo(
    () => allSpaces.filter(item => item.id !== spaceId),
    [allSpaces, spaceId]
  );

  // Space mutations
  const toggleMutation = useApiMutation<void, RAGSpaceToggleResponse>({
    method: 'PATCH',
    componentName: 'SpaceDetail',
  });

  const deleteMutation = useApiMutation<void, void>({
    method: 'DELETE',
    componentName: 'SpaceDetail',
  });

  const updateMutation = useApiMutation<{ name?: string; description?: string }, unknown>({
    method: 'PATCH',
    componentName: 'SpaceDetail',
  });

  const sources = useSpaceSources(spaceId, space, refetch);

  const [editOpen, setEditOpen] = useState(false);
  const [deleteOpen, setDeleteOpen] = useState(false);

  const handleToggle = useCallback(async () => {
    if (!space) return;
    try {
      const result = await toggleMutation.mutate(`/rag-spaces/${spaceId}/toggle`);
      if (result) {
        setData(prev => (prev ? { ...prev, is_active: result.is_active } : prev));
        toast.success(
          result.is_active
            ? t('spaces.toggle_activated', { name: space.name })
            : t('spaces.toggle_deactivated', { name: space.name })
        );
      }
    } catch {
      // The switch keeps the state the server holds; the failure is said.
      toast.error(t('spaces.toggle_error', { name: space.name }));
    }
  }, [space, spaceId, toggleMutation, setData, t]);

  const handleUpdate = useCallback(
    async (name?: string, description?: string) => {
      try {
        await updateMutation.mutate(`/rag-spaces/${spaceId}`, { name, description });
        toast.success(t('spaces.edit_success'));
        refetch();
      } catch {
        toast.error(t('spaces.edit_error'));
      }
    },
    [spaceId, updateMutation, refetch, t]
  );

  const handleDelete = useCallback(async () => {
    try {
      await deleteMutation.mutate(`/rag-spaces/${spaceId}`);
      toast.success(t('spaces.delete_success', { name: space?.name }));
      router.push('/dashboard/spaces');
    } catch {
      toast.error(t('spaces.delete_error'));
    }
  }, [spaceId, deleteMutation, space, router, t]);

  const handleDeleteDocument = useCallback(
    async (documentId: string) => {
      try {
        await deleteDocument(documentId);
        toast.success(t('spaces.documents.delete_success'));
      } catch {
        toast.error(t('spaces.documents.delete_error'));
      }
    },
    [deleteDocument, t]
  );

  const handleUpload = useCallback(
    async (file: File) => {
      const result = await uploadDocument(file);
      if (result.success) {
        toast.success(t('spaces.documents.upload_success', { name: file.name }));
      } else if (result.error) {
        toast.error(t('spaces.documents.upload_error', { name: file.name }));
      }
      return result;
    },
    [uploadDocument, t]
  );

  // Polling keeps the mounted page, selection and focus until new data arrives.
  if (loading && !space) {
    return (
      <div className="flex items-center justify-center py-20">
        <LoadingSpinner size="xl" />
      </div>
    );
  }

  if (!space) {
    return (
      <div className="text-center py-20">
        <p className="text-muted-foreground">{t('spaces.not_found')}</p>
        <Button variant="outline" className="mt-4" onClick={() => router.push('/dashboard/spaces')}>
          {t('common.back')}
        </Button>
      </div>
    );
  }

  return (
    <FeatureErrorBoundary feature="rag-spaces-detail">
      <div className="space-y-6">
        {/* Breadcrumb */}
        <Button
          variant="ghost"
          className="gap-2 -ml-3"
          onClick={() => router.push('/dashboard/spaces')}
        >
          <ArrowLeft className="h-4 w-4" />
          {t('spaces.back_to_spaces')}
        </Button>

        {/* Header */}
        <Card>
          <CardHeader className="space-y-3 p-4 sm:p-6">
            {/* The title's line is ONE line on every screen, a header never taking two
                (owner directive 2026-11-11): the name is what yields, truncated, whole for a
                screen reader and in the edit dialog; on a phone the tile and the gaps narrow
                to leave it more. Its controls stand level with it, at the card's right edge,
                the same space between their three drawings (the switch, then the glyph of
                each icon button, whose own box holds 12px around it). What is known of the
                space reads under that line, across the card: beside the controls a phone
                had no room for the count of documents on one line (owner report 2026-11-25). */}
            <div className="flex items-center gap-2 sm:gap-4">
              <div className="shrink-0 rounded-lg bg-primary/10 p-2 sm:p-3">
                <Library className="h-5 w-5 text-primary sm:h-6 sm:w-6" />
              </div>
              <h1 className="min-w-0 flex-1 truncate text-2xl font-bold">{space.name}</h1>
              <div className="-mr-3 flex shrink-0 items-center gap-1">
                <span className="mr-3 flex items-center">
                  <SpaceActivationToggle
                    isActive={space.is_active}
                    onToggle={handleToggle}
                    busy={toggleMutation.loading}
                  />
                </span>
                <Button
                  variant="ghost"
                  size="icon"
                  onClick={() => setEditOpen(true)}
                  aria-label={t('common.edit')}
                >
                  <Pencil className="h-4 w-4" />
                </Button>
                <Button
                  variant="ghost"
                  size="icon"
                  onClick={() => setDeleteOpen(true)}
                  aria-label={t('common.delete')}
                >
                  <Trash2 className="h-4 w-4 text-destructive" />
                </Button>
              </div>
            </div>
            <div className="min-w-0 space-y-3">
              {space.description && <p className="text-muted-foreground">{space.description}</p>}
              <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-muted-foreground">
                <Badge variant={space.is_active ? 'success' : 'outline'}>
                  {space.is_active ? t('common.active') : t('common.inactive')}
                </Badge>
                <span className="whitespace-nowrap">
                  {space.document_count}{' '}
                  {space.document_count === 1 ? t('spaces.doc_singular') : t('spaces.docs_plural')}
                </span>
                {space.total_size > 0 && (
                  <span className="whitespace-nowrap">
                    {formatFileSize(space.total_size, resolvedParams.lng)}
                  </span>
                )}
              </div>
            </div>
          </CardHeader>
        </Card>

        {/* Upload Zone */}
        <DocumentUploadZone
          onUpload={handleUpload}
          uploads={uploads}
          onDismissUpload={dismissUpload}
        />

        {/* Linked folders */}
        <DriveSourcesList
          spaceId={spaceId}
          sources={sources.driveSources}
          activeDrive={sources.activeDrive}
          onLink={sources.drive.handleLink}
          onUnlink={sources.drive.handleUnlink}
          onSync={sources.drive.handleSync}
          linking={sources.drive.linking}
          syncing={sources.drive.syncing}
        />

        {/* Gmail label sources (ADR-262) — only when the instance runs them. */}
        {sources.mailSyncEnabled && (
          <MailSourcesList
            spaceId={spaceId}
            sources={sources.mailSources}
            onLink={sources.mail.handleLink}
            onUnlink={sources.mail.handleUnlink}
            onSync={sources.mail.handleSync}
            linking={sources.mail.linking}
            syncing={sources.mail.syncing}
          />
        )}

        {/* Documents list */}
        {space.documents.length === 0 ? (
          <EmptyState icon={FileText} description={t('spaces.documents.empty')} />
        ) : (
          <DocumentsSection
            spaceId={spaceId}
            documents={space.documents}
            otherSpaces={otherSpaces}
            deleting={deleting}
            moving={moving}
            bulkDeleting={bulkDeleting}
            downloadHref={downloadHref}
            archiveHref={archiveHref}
            onDeleteDocument={handleDeleteDocument}
            moveDocuments={moveDocuments}
            bulkDeleteDocuments={bulkDeleteDocuments}
          />
        )}

        {/* Dialogs */}
        <EditSpaceDialog
          open={editOpen}
          onOpenChange={setEditOpen}
          space={space}
          onSubmit={handleUpdate}
          isLoading={updateMutation.loading}
        />

        <DeleteSpaceConfirm
          open={deleteOpen}
          onOpenChange={setDeleteOpen}
          spaceName={space.name}
          onConfirm={handleDelete}
        />
      </div>
    </FeatureErrorBoundary>
  );
}
