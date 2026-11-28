'use client';

import { Button } from '@/components/ui/button';
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu';
import { RowActions, type RowAction } from '@/components/ui/row-actions';
import { writingFileUrl } from '@/hooks/useWriting';
import type { WritingLifecycleAction } from '@/hooks/useWritingLifecycle';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import {
  Archive,
  ArchiveRestore,
  ChevronDown,
  Copy,
  Download,
  HardDrive,
  LibraryBig,
  Settings2,
  Trash2,
  type LucideIcon,
} from '@/lib/icons';
import { cn } from '@/lib/utils';
import type { WritingDocument, WritingExportReceipt } from '@/types/writing';

export type WritingDestination = WritingExportReceipt['destination'];

interface FoldedAction {
  key: WritingLifecycleAction;
  label: string;
  icon: LucideIcon;
}

interface ManageMenuProps {
  lng: Language;
  doc: WritingDocument;
  layout: 'row' | 'detail';
  held: boolean;
  canCopy: boolean;
  knowledge: boolean;
  onCopy: (destination: WritingDestination) => void;
}

const DETAIL_BUTTON = 'h-auto min-h-11 min-w-0 whitespace-normal px-3';

export function WritingDocumentActions({
  canDuplicate,
  onAction,
  ...menu
}: ManageMenuProps & {
  canDuplicate: boolean;
  onAction: (action: WritingLifecycleAction) => void;
}) {
  const { lng, doc, layout, held } = menu;
  const { t } = useTranslation(lng);
  const lifecycle = [
    ...(canDuplicate
      ? ([{ key: 'duplicate', label: t('writing.duplicate'), icon: Copy }] as const)
      : []),
    {
      key: 'archive',
      label: t(doc.archived ? 'writing.unarchive' : 'writing.archive'),
      icon: doc.archived ? ArchiveRestore : Archive,
    },
    {
      key: 'delete',
      label: t(layout === 'row' ? 'writing.delete' : 'common.delete'),
      icon: Trash2,
    },
  ] as const;

  if (layout === 'detail') {
    // On a phone, « Duplicate » and « Archive » are entries of « Manage » (owner request
    // 2026-11-25): beside it stands the deletion alone. From `sm` they stay buttons.
    const folded = lifecycle.filter(item => item.key !== 'delete');
    return (
      <div className="grid grid-cols-2 gap-2 sm:flex sm:flex-wrap lg:justify-end">
        <WritingManageMenu {...menu} folded={folded} onAction={onAction} />
        {lifecycle.map(({ key, label, icon: Icon }) => (
          <Button
            key={key}
            type="button"
            variant={key === 'delete' ? 'destructive' : 'outline'}
            className={cn(
              DETAIL_BUTTON,
              'aria-disabled:opacity-60',
              key !== 'delete' && 'hidden sm:inline-flex'
            )}
            aria-disabled={held || undefined}
            onClick={() => {
              if (!held) onAction(key);
            }}
          >
            <Icon aria-hidden="true" />
            {label}
          </Button>
        ))}
      </div>
    );
  }

  const actions: RowAction[] = lifecycle.map(item => ({
    ...item,
    label: t('writing.namedAction', { action: item.label, title: doc.title }),
    menuText: item.label,
    disabled: held,
    onSelect: () => onAction(item.key),
    tone: item.key === 'delete' ? 'destructive' : 'default',
  }));
  return (
    <div className="flex shrink-0 items-center gap-1">
      <WritingManageMenu {...menu} />
      <RowActions
        actions={actions}
        menuLabel={t('writing.documentActions', { title: doc.title })}
      />
    </div>
  );
}

function WritingManageMenu({
  lng,
  doc,
  layout,
  held,
  canCopy,
  knowledge,
  onCopy,
  folded = [],
  onAction,
}: ManageMenuProps & {
  /** The acts a phone reaches here instead of by a button of their own. */
  folded?: readonly FoldedAction[];
  onAction?: (action: WritingLifecycleAction) => void;
}) {
  const { t } = useTranslation(lng);
  const row = layout === 'row';
  const iconLabel = row ? t('writing.manageNamed', { title: doc.title }) : undefined;
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button
          type="button"
          variant={row ? 'ghost' : 'default'}
          size={row ? 'icon' : 'default'}
          className={row ? undefined : DETAIL_BUTTON}
          aria-label={iconLabel}
          title={iconLabel}
        >
          <Settings2 aria-hidden="true" />
          {!row && (
            <>
              {t('writing.manage')}
              <ChevronDown aria-hidden="true" />
            </>
          )}
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end">
        {doc.has_original && (
          <WritingDownloadItem
            href={writingFileUrl(doc.id, doc.revision, true)}
            label={t('writing.downloadOriginal')}
          />
        )}
        <WritingDownloadItem
          href={writingFileUrl(doc.id, doc.revision)}
          label={t('writing.manageDownload')}
        />
        {canCopy && (
          <>
            <DropdownMenuSeparator />
            {knowledge && (
              <DropdownMenuItem disabled={held} onSelect={() => onCopy('knowledge')}>
                <LibraryBig aria-hidden="true" />
                {t('writing.toKnowledge')}
              </DropdownMenuItem>
            )}
            <DropdownMenuItem disabled={held} onSelect={() => onCopy('drive')}>
              <HardDrive aria-hidden="true" />
              {t('writing.toDrive')}
            </DropdownMenuItem>
          </>
        )}
        {folded.length > 0 && (
          <>
            <DropdownMenuSeparator className="sm:hidden" />
            {folded.map(({ key, label, icon: Icon }) => (
              <DropdownMenuItem
                key={key}
                className="sm:hidden"
                disabled={held}
                onSelect={() => onAction?.(key)}
              >
                <Icon aria-hidden="true" />
                {label}
              </DropdownMenuItem>
            ))}
          </>
        )}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

function WritingDownloadItem({ href, label }: { href: string; label: string }) {
  return (
    <DropdownMenuItem asChild>
      <a href={href}>
        <Download aria-hidden="true" />
        {label}
      </a>
    </DropdownMenuItem>
  );
}
