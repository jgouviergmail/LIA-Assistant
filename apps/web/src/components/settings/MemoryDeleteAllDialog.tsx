'use client';

/**
 * The confirmation of the bulk deletion of memories.
 *
 * It distinguishes « wipe everything » from « keep the pinned ones », with its own
 * wording: with no pinned memory there is one destructive choice, with some there
 * are two.
 */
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
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { Pin, Trash2 } from '@/lib/icons';

export interface MemoryDeleteAllDialogProps {
  lng: Language;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  /** How many of the listed memories are pinned. */
  pinnedCount: number;
  /** Delete every memory, or every unpinned one when `preservePinned`. */
  onDelete: (preservePinned: boolean) => void;
}

export function MemoryDeleteAllDialog({
  lng,
  open,
  onOpenChange,
  pinnedCount,
  onDelete,
}: MemoryDeleteAllDialogProps) {
  const { t } = useTranslation(lng);
  const deleteEverything = (
    <AlertDialogAction onClick={() => onDelete(false)} variant="destructive">
      <Trash2 className="h-4 w-4 mr-1" />
      {t('memories.delete_all_including_pinned')}
    </AlertDialogAction>
  );

  return (
    <AlertDialog open={open} onOpenChange={onOpenChange}>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>{t('memories.confirm_delete_all_title')}</AlertDialogTitle>
          <AlertDialogDescription>
            {pinnedCount > 0
              ? t('memories.confirm_delete_all_with_pinned', { count: pinnedCount })
              : t('memories.confirm_delete_all_description')}
          </AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel>{t('common.cancel')}</AlertDialogCancel>
          {pinnedCount > 0 ? (
            <div className="flex flex-col-reverse sm:flex-row gap-2">
              <AlertDialogAction onClick={() => onDelete(true)} variant="warning">
                <Pin className="h-4 w-4 mr-1" />
                {t('memories.delete_all_keep_pinned')}
              </AlertDialogAction>
              {deleteEverything}
            </div>
          ) : (
            deleteEverything
          )}
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}
