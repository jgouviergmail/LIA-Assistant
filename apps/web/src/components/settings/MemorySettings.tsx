'use client';

import { useMemo, useState, useRef } from 'react';
import {
  AlertTriangle,
  BookUser,
  Brain,
  Download,
  Pin,
  Plus,
  Save,
  Trash2,
  Upload,
  X,
} from '@/lib/icons';
import { LoadingSpinner } from '@/components/ui/loading-spinner';
import { EmptyState } from '@/components/ui/empty-state';
import { ListSkeleton } from '@/components/ui/skeleton';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { InfoBox } from '@/components/ui/info-box';
import { Switch } from '@/components/ui/switch';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { apiEndpointUrl } from '@/lib/api-client';
import { formatNumber } from '@/lib/format';
import { useTranslation } from '@/i18n/client';
import { useNow } from '@/components/media/use-now';
import { ExchangeHistorySettings } from '@/components/settings/ExchangeHistorySettings';
import { MemoryDeleteAllDialog } from '@/components/settings/MemoryDeleteAllDialog';
import { MemoryParts, type MemoryRowActs } from '@/components/settings/MemoryParts';
import { MemorySearch } from '@/components/settings/MemorySearch';
import { SettingsSection } from '@/components/settings/SettingsSection';
import { SectionToolbar } from '@/components/settings/SectionToolbar';
import {
  EMPTY_MEMORY_FORM,
  MemoryFormFields,
  isMemoryFormSavable,
  memoryFormPayload,
  type MemoryFormData,
} from '@/components/settings/MemoryFormFields';
import { useMemories, type MemoryCategory, type Memory } from '@/hooks/useMemories';
import { useMemoryLifetimes } from '@/hooks/useMemoryLifetimes';
import { useAuth } from '@/hooks/useAuth';
import { useApplicationAccountToast } from '@/hooks/useApplicationAccountToast';
import { useMemoryCreateForm } from './useMemoryCreateForm';
import { useMemoryImportAction } from './useMemoryImportAction';
import apiClient from '@/lib/api-client';
import { isRefusedInput } from '@/lib/memories/text-bounds';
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
import type { BaseSettingsProps } from '@/types/settings';
import type { ForgottenMemory } from '@/lib/memories/lifetimes';

/** How often a row re-reads the present to tell a day ahead from one passed. */
const FADE_CLOCK_STEP_MS = 60_000;

/**
 * What changes when the person's directives may have: the lifetimes are then read
 * again in place, so how the directives are read stays the API's own answer.
 */
function directivesKeyOf(memories: Memory[]): string {
  return memories
    .filter(memory => memory.category === 'procedural')
    .map(memory => `${memory.id}:${memory.content.length}`)
    .join('|');
}

export function MemorySettings({ lng }: BaseSettingsProps) {
  const { user } = useAuth();
  return <AccountMemorySettings key={user?.id ?? 'signed-out'} lng={lng} />;
}

function AccountMemorySettings({ lng }: BaseSettingsProps) {
  const { t } = useTranslation(lng);
  const { user, refreshUser } = useAuth();
  const toast = useApplicationAccountToast(user?.id);
  const {
    memories,
    total,
    parts,
    limits,
    searchBounds,
    loading,
    deleting,
    updating,
    deletingAll,
    createMemory,
    deleteMemory,
    updateMemory,
    deleteAllMemories,
    togglePin,
    importing,
    importMemories,
    refetch,
  } = useMemories();
  const importInput = useRef<HTMLInputElement>(null);
  const importPicked = useMemoryImportAction(importMemories, limits, toast, t);

  // Lifetimes (ADR-415): the person's count of days, their directives, the trail.
  const {
    lifetimes,
    failed: lifetimesFailed,
    retrying: retryingLifetimes,
    retry: retryLifetimes,
    forgotten,
    forgottenTotal,
    saving,
    setRetentionDays,
    restore,
    rereadForgotten,
  } = useMemoryLifetimes(directivesKeyOf(memories));
  const nowMs = useNow(FADE_CLOCK_STEP_MS);
  const [restoringId, setRestoringId] = useState<string | null>(null);

  // The days the rows show are the API's: a new count, or a fact back among the
  // memories, is read again in place. A re-read that fails leaves the list as it is.
  const rereadMemories = () => refetch().catch(() => undefined);

  const handleSaveRetention = async (days: number) => {
    try {
      await setRetentionDays(days);
      toast.success(t('memories.lifetimes.saved'));
      await rereadMemories();
    } catch {
      toast.error(t('memories.lifetimes.save_error'));
    }
  };

  const handleRestore = async (memory: ForgottenMemory) => {
    setRestoringId(memory.id);
    try {
      await restore(memory.id);
      toast.success(t('memories.forgotten.restored'));
      await rereadMemories();
    } catch {
      toast.error(t('memories.forgotten.restore_error'));
    } finally {
      setRestoringId(null);
    }
  };

  // State for memory enabled toggle
  const [updatingMemoryEnabled, setUpdatingMemoryEnabled] = useState(false);

  // State for pin toggle loading
  const [togglingPin, setTogglingPin] = useState<string | null>(null);

  // What the search over every memory reads again: the memories the page lists, and every
  // act — a search finds memories past the page's cut, whose acts the page does not see.
  const [acted, setActed] = useState(0);
  const searchRevision = useMemo(
    () =>
      `${acted}|${total}|` +
      memories.map(m => `${m.id}:${m.pinned ? 1 : 0}:${m.category}:${m.content}`).join('|'),
    [acted, total, memories]
  );
  const actedOn = () => setActed(count => count + 1);

  // Controlled confirm for the mass deletion (opened from the toolbar).
  const [confirmDeleteAllOpen, setConfirmDeleteAllOpen] = useState(false);

  // State for pinned memory delete confirmation
  const [memoryPendingDelete, setMemoryPendingDelete] = useState<Memory | null>(null);

  const handleTogglePin = async (memory: Memory) => {
    setTogglingPin(memory.id);
    try {
      await togglePin(memory.id, !memory.pinned);
      actedOn();
      toast.success(memory.pinned ? t('memories.unpin_success') : t('memories.pin_success'));
    } catch {
      toast.error(t('memories.pin_error'));
    } finally {
      setTogglingPin(null);
    }
  };

  const handleToggleMemoryEnabled = async (enabled: boolean) => {
    if (!user || updatingMemoryEnabled) return;

    setUpdatingMemoryEnabled(true);
    try {
      await apiClient.patch('/auth/me/memory-preference', {
        memory_enabled: enabled,
      });
      await refreshUser();
      toast.success(enabled ? t('memories.enabled_success') : t('memories.disabled_success'));
      // Nothing fades while memory is off, and every count starts again when it comes
      // back: the days the rows show are read again (ADR-415).
      await rereadMemories();
    } catch {
      toast.error(t('common.error'));
    } finally {
      setUpdatingMemoryEnabled(false);
    }
  };

  // Edit dialog state
  const [editDialogOpen, setEditDialogOpen] = useState(false);
  const [editingMemoryId, setEditingMemoryId] = useState<string | null>(null);
  const [editForm, setEditForm] = useState<MemoryFormData>(EMPTY_MEMORY_FORM);

  const {
    open: createDialogOpen,
    form: createForm,
    setForm: setCreateForm,
    start: handleOpenCreate,
    close: handleCloseCreate,
    save: handleSaveCreate,
    saving: creating,
    onOpenChange: setCreateDialogOpen,
  } = useMemoryCreateForm(lng, createMemory, loading, editDialogOpen, limits);

  const handleOpenEdit = (memory: Memory) => {
    setEditingMemoryId(memory.id);
    setEditForm({
      content: memory.content,
      category: memory.category,
      usage_nuance: memory.usage_nuance || '',
      emotional_weight: memory.emotional_weight ?? 0,
      importance: memory.importance ?? 0.7,
      trigger_topic: memory.trigger_topic || '',
    });
    setEditDialogOpen(true);
  };

  const handleCloseEdit = () => {
    setEditDialogOpen(false);
    setEditingMemoryId(null);
    setEditForm(EMPTY_MEMORY_FORM);
  };

  const handleSaveEdit = async () => {
    if (!editingMemoryId) return;
    try {
      await updateMemory(editingMemoryId, memoryFormPayload(editForm));
      actedOn();
      toast.success(t('memories.update_success'));
      handleCloseEdit();
    } catch (error) {
      toast.error(t(isRefusedInput(error) ? 'memories.text_refused' : 'memories.update_error'));
    }
  };

  const handleDeleteMemory = async (memoryId: string) => {
    try {
      await deleteMemory(memoryId);
      actedOn();
      toast.success(t('memories.delete_success'));
    } catch {
      toast.error(t('memories.delete_error'));
    }
  };

  // Handler for delete button click - shows confirmation for pinned memories
  const handleDeleteClick = (memory: Memory) => {
    if (memory.pinned) {
      setMemoryPendingDelete(memory);
    } else {
      handleDeleteMemory(memory.id);
    }
  };

  // Confirm deletion of pinned memory
  const handleConfirmDeletePinned = async () => {
    if (memoryPendingDelete) {
      const acted = memoryPendingDelete;
      await handleDeleteMemory(acted.id);
      // A confirmation opened meanwhile for another memory stays open: only this one is done.
      setMemoryPendingDelete(current => (current?.id === acted.id ? null : current));
    }
  };

  const handleDeleteAll = async (preservePinned: boolean = false) => {
    try {
      await deleteAllMemories(preservePinned);
      if (preservePinned) {
        toast.success(t('memories.delete_all_keep_pinned_success'));
      } else {
        toast.success(t('memories.delete_all_success'));
      }
      // The faded facts went with them (none is pinned): the trail is read again.
      await rereadForgotten();
    } catch {
      toast.error(t('memories.delete_all_error'));
    }
  };

  // What lasts — the directives and the pinned facts — at the API's exact sizes; the
  // rows of the page alone when it stated none.
  const pinnedCount = parts
    ? parts.directives + parts.lasting
    : memories.filter(m => m.pinned).length;

  const handleExport = () => {
    window.open(apiEndpointUrl('/memories/export'), '_blank');
  };

  // Get localized category label
  const getCategoryLabel = (category: MemoryCategory): string => {
    return t(`memories.categories.${category}`) || category;
  };

  // What the person can do on a memory's row, in its part or where the search found it.
  const rowActs: MemoryRowActs = {
    pinBusyId: togglingPin,
    editBusy: updating,
    deleteBusy: deleting,
    onTogglePin: target => void handleTogglePin(target),
    onEdit: handleOpenEdit,
    onDelete: handleDeleteClick,
  };

  const content = (
    <div className="space-y-4">
      {loading ? (
        <ListSkeleton rows={4} label={t('common.loading')} />
      ) : (
        <>
          {/* Global Toggle */}
          <Card surface="nested" variant="flat" className="flex items-center justify-between p-3">
            <div className="flex-1">
              <p className="text-sm font-medium">{t('memories.enable_memory')}</p>
              <p className="text-xs text-muted-foreground">{t('memories.enable_description')}</p>
            </div>
            <Switch
              checked={user?.memory_enabled ?? true}
              onCheckedChange={handleToggleMemoryEnabled}
              busy={updatingMemoryEnabled}
              aria-label={t('memories.enable_memory')}
            />
          </Card>

          {/* Stats and Actions — the unified section toolbar: labelled CTA at
              every size, export present on phones too (it was `hidden lg:flex`
              — amputated on mobile AND tablet). */}
          <SectionToolbar
            count={t('memories.count', { count: total })}
            menuLabel={t('common.more_actions')}
            primary={{
              key: 'create',
              label: t('memories.create'),
              icon: Plus,
              onSelect: handleOpenCreate,
            }}
            secondary={[
              {
                key: 'export',
                label: t('memories.export'),
                icon: Download,
                disabled: total === 0,
                onSelect: handleExport,
                // Visible on phones too (owner request 2026-08-05): folded
                // into "⋯" it read as absent.
                pinned: true,
              },
              {
                // What Export wrote comes back here: beside it, and offered on
                // an empty account — that is when an export is brought back.
                // Busy while a file is read, never `disabled`: the person is
                // back on this very control when the picker closes.
                key: 'import',
                label: t('memories.import'),
                icon: Upload,
                loading: importing,
                onSelect: () => importInput.current?.click(),
                pinned: true,
              },
            ]}
            destructive={{
              key: 'delete-all',
              label: t('memories.delete_all'),
              icon: Trash2,
              // Busy, never disabled, while the deletion runs: the confirmation
              // hands the focus back to this control as it closes. Nothing left to
              // delete — what that very deletion brings — is refused, never disabled.
              blocked: total === 0,
              loading: deletingAll,
              onSelect: () => {
                if (total > 0) setConfirmDeleteAllOpen(true);
              },
            }}
          />
          {/* The Import action opens it: out of the page for every reader, so
              that ONE control imports (the chat composer's picker pattern). */}
          <input
            ref={importInput}
            type="file"
            accept=".csv,.json"
            aria-label={t('memories.import_file')}
            className="hidden"
            onChange={importPicked}
          />
          <MemoryDeleteAllDialog
            lng={lng}
            open={confirmDeleteAllOpen}
            onOpenChange={setConfirmDeleteAllOpen}
            pinnedCount={pinnedCount}
            onDelete={preservePinned => void handleDeleteAll(preservePinned)}
          />

          {/* A new account: how its memories come to be, above the parts they will fill. */}
          {total === 0 && (
            <EmptyState
              icon={Brain}
              title={t('memories.empty')}
              description={t('memories.empty_hint')}
            />
          )}

          {/* An API that states no part size cannot say which part its page cut: the cut
              is then said once, for the whole list, with the two figures it did give. */}
          {parts === undefined && memories.length < total && (
            <p className="text-xs text-muted-foreground">
              {t('memories.forgotten.shown_of_total', {
                shown: formatNumber(memories.length, lng),
                total: formatNumber(total, lng),
              })}
            </p>
          )}

          {/* One search over every memory replaces the parts while words are searched
              (owner request 2026-12-12). The four memories, from the strongest to the
              weakest: the rules and directives, the facts that last, the facts that pass
              (ADR-415), then what was said, kept beyond its discussion (ADR-416). ONE list:
              its four parts follow one another at the same step. */}
          <MemorySearch
            lng={lng}
            bounds={searchBounds}
            revision={searchRevision}
            nowMs={nowMs}
            acts={rowActs}
          >
            <div className="space-y-2">
              <MemoryParts
                lng={lng}
                memories={memories}
                parts={parts}
                whole={memories.length >= total}
                nowMs={nowMs}
                acts={rowActs}
                lifetime={{
                  lng,
                  lifetimes,
                  paused: user?.memory_enabled === false,
                  failed: lifetimesFailed,
                  retrying: retryingLifetimes,
                  onRetry: retryLifetimes,
                  saving,
                  onSave: days => void handleSaveRetention(days),
                }}
                trail={{
                  items: forgotten,
                  total: forgottenTotal,
                  retentionDays: lifetimes?.forgotten_retention_days ?? 0,
                  restoringId,
                  onRestore: memory => void handleRestore(memory),
                }}
              />
              <ExchangeHistorySettings lng={lng} />
            </div>
          </MemorySearch>

          {/* Info box */}
          <InfoBox>
            <div className="flex items-start gap-2">
              <AlertTriangle className="h-4 w-4 text-muted-foreground mt-0.5 shrink-0" />
              <div className="text-xs text-muted-foreground space-y-1">
                <p>{t('memories.privacy_note')}</p>
                <p>{t('memories.gdpr_note')}</p>
              </div>
            </div>
          </InfoBox>

          {/* Edit Dialog */}
          <Dialog open={editDialogOpen} onOpenChange={setEditDialogOpen}>
            <DialogContent className="sm:max-w-[500px] max-h-[90dvh] overflow-y-auto">
              <DialogHeader>
                <DialogTitle>{t('memories.edit_title')}</DialogTitle>
                <DialogDescription>{t('memories.edit_description')}</DialogDescription>
              </DialogHeader>
              <MemoryFormFields
                lng={lng}
                idPrefix="edit"
                form={editForm}
                onChange={setEditForm}
                limits={limits}
                contentLabel={t('memories.field_content')}
                categoryLabel={getCategoryLabel}
              />
              <DialogFooter>
                <Button variant="outline" onClick={handleCloseEdit} disabled={updating}>
                  <X className="h-4 w-4 mr-1" />
                  {t('common.cancel')}
                </Button>
                <Button
                  onClick={handleSaveEdit}
                  disabled={!isMemoryFormSavable(editForm, limits)}
                  isLoading={updating}
                >
                  <Save className="h-4 w-4 mr-1" />
                  {t('common.save')}
                </Button>
              </DialogFooter>
            </DialogContent>
          </Dialog>

          {/* Create Dialog */}
          <Dialog open={createDialogOpen} onOpenChange={setCreateDialogOpen}>
            <DialogContent className="sm:max-w-[500px] max-h-[90dvh] overflow-y-auto">
              <DialogHeader>
                <DialogTitle>{t('memories.create_title')}</DialogTitle>
                <DialogDescription>{t('memories.create_description')}</DialogDescription>
              </DialogHeader>
              <MemoryFormFields
                lng={lng}
                idPrefix="create"
                form={createForm}
                onChange={setCreateForm}
                limits={limits}
                contentLabel={`${t('memories.field_content')} *`}
                categoryLabel={getCategoryLabel}
                autoFocusContent
              />
              <DialogFooter>
                <Button variant="outline" onClick={handleCloseCreate} disabled={creating}>
                  <X className="h-4 w-4 mr-1" />
                  {t('common.cancel')}
                </Button>
                <Button
                  onClick={handleSaveCreate}
                  disabled={!isMemoryFormSavable(createForm, limits)}
                  isLoading={creating}
                >
                  <Plus className="h-4 w-4 mr-1" />
                  {t('memories.create_button')}
                </Button>
              </DialogFooter>
            </DialogContent>
          </Dialog>

          {/* Pinned Memory Delete Confirmation */}
          <AlertDialog
            open={memoryPendingDelete !== null}
            onOpenChange={open => {
              // Prevent closing while deletion is in progress
              if (!open && !deleting) {
                setMemoryPendingDelete(null);
              }
            }}
          >
            <AlertDialogContent>
              <AlertDialogHeader>
                <AlertDialogTitle className="flex items-center gap-2">
                  <Pin className="h-4 w-4 text-primary" />
                  {t('memories.confirm_delete_pinned_title')}
                </AlertDialogTitle>
                <AlertDialogDescription>
                  {t('memories.confirm_delete_pinned_description')}
                  {memoryPendingDelete && (
                    <span className="block mt-2 p-2 bg-card rounded-lg text-foreground text-sm">
                      {memoryPendingDelete.content}
                    </span>
                  )}
                </AlertDialogDescription>
              </AlertDialogHeader>
              <AlertDialogFooter>
                <AlertDialogCancel disabled={deleting}>{t('common.cancel')}</AlertDialogCancel>
                <AlertDialogAction
                  // Busy, never disabled: the focused confirm keeps the keyboard, the guard refuses.
                  aria-disabled={deleting || undefined}
                  onClick={event => {
                    if (deleting) {
                      event.preventDefault();
                      return;
                    }
                    void handleConfirmDeletePinned();
                  }}
                  variant="destructive"
                >
                  {deleting ? (
                    <LoadingSpinner size="default" className="mr-1" />
                  ) : (
                    <Trash2 className="h-4 w-4 mr-1" />
                  )}
                  {t('memories.delete')}
                </AlertDialogAction>
              </AlertDialogFooter>
            </AlertDialogContent>
          </AlertDialog>
        </>
      )}
    </div>
  );

  return (
    <SettingsSection
      value="memories"
      title={t('memories.settings.title')}
      description={t('memories.settings.description')}
      icon={BookUser}
    >
      {content}
    </SettingsSection>
  );
}
