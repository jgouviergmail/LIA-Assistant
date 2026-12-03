'use client';

/**
 * The person's drive — the Tools' Files — as a picker's source (owner request 2026-12-03).
 *
 * It opens at the top of the drive; a folder opens IN the list and the way back names where the
 * person stands; typing searches the whole drive (the Files' own search, in Drive's order). A file
 * a picker cannot take is listed with its reason, never ticked. Read through the Files' own listing
 * (`/workbench/files`), a page at a time, the next one read when asked: a drive states no total,
 * so none is said. The Tools' door is read here, where the reads are made (ADR-280), and whether
 * a drive is connected is the Tools' own availability, read when the dialog opens: a person with
 * none is told so, with the way to connect one.
 *
 * Shared by the chat's « + » (a file attached as a COPY) and Rédaction (a file opened as a draft):
 * what a picker DOES with a file, and which files it takes, are its own.
 */
import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { ChevronLeft, FileText, Folder, HardDrive, Unplug } from '@/lib/icons';

import { PickerReadError, PickerSkeleton } from '@/components/pickers/SourcePickerDialog';
import { Button } from '@/components/ui/button';
import { EmptyState } from '@/components/ui/empty-state';
import { useAppConfig } from '@/hooks/useAppConfig';
import type { NeedlePageState } from '@/hooks/useNeedlePage';
import { FILES_PATH } from '@/hooks/useWorkbenchFiles';
import { useWorkbenchAvailability } from '@/hooks/useWorkbenchAvailability';
import { useWorkbenchPage, type WorkbenchPageState } from '@/hooks/useWorkbenchPage';
import { fallbackLng, isLanguage } from '@/i18n/settings';
import { formatFileSize } from '@/lib/format';
import { settingsSectionHref } from '@/lib/settings-sections';
import { workbenchAvailable } from '@/lib/workbench/availability';
import { fileOf, folderOf } from '@/lib/workbench/files';
import { fileWord } from '@/lib/workbench/files-words';
import type { WorkbenchDriveItem, WorkbenchFileAncestor } from '@/lib/workbench/types';

/** Where the drive's reads stand before any row: what the dialog shows instead of them. */
type Door = 'unknown' | 'failed' | 'off' | 'none' | 'on';

/** Why the dialog reads no row: the configuration or the Tools not known yet, or no drive. */
function NoDrive({ door }: { door: Exclude<Door, 'on'> }) {
  const { t, i18n } = useTranslation();
  if (door === 'unknown') {
    return <PickerSkeleton label={t('chat.drive_picker.loading')} shape="open" />;
  }
  if (door === 'failed') return <PickerReadError text={t('chat.drive_picker.error')} />;
  if (door === 'off') {
    return (
      <EmptyState
        icon={HardDrive}
        description={t('chat.drive_picker.unavailable')}
        className="px-6"
      />
    );
  }
  const lng = isLanguage(i18n.language) ? i18n.language : fallbackLng;
  return (
    <EmptyState
      icon={Unplug}
      description={t('chat.drive_picker.not_connected')}
      action={{
        label: t('workbench.states.open_connectors'),
        href: settingsSectionHref(lng, 'connectors'),
      }}
      className="px-6"
    />
  );
}

/** The way back up, and the folder the list stands in. */
function FolderTrail({
  provider,
  trail,
  onBack,
}: {
  provider: string | null;
  trail: readonly WorkbenchFileAncestor[];
  onBack: () => void;
}) {
  const { t } = useTranslation();
  const back = useRef<HTMLButtonElement>(null);
  const here = trail.at(-1);
  const above = trail.at(-2)?.name ?? t(fileWord(provider, 'my_drive'));
  // The folder's button that was pressed is gone: the focus lands on the way back.
  useEffect(() => back.current?.focus(), [here?.id]);
  if (!here) return null;
  return (
    <div className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1">
      <Button
        ref={back}
        type="button"
        variant="ghost"
        size="sm"
        onClick={onBack}
        className="-ml-2 max-w-full"
        aria-label={t('chat.drive_picker.back', { folder: above })}
      >
        <ChevronLeft aria-hidden="true" />
        <span className="truncate">{above}</span>
      </Button>
      <span className="flex min-w-32 flex-1 items-center gap-1.5">
        <Folder className="h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
        <span className="min-w-0 truncate text-sm font-medium">{here.name}</span>
      </span>
    </div>
  );
}

/** A file's facts: its size where the drive says it (a Google document has none). */
function DriveMeta({ item }: { item: WorkbenchDriveItem }) {
  const { i18n } = useTranslation();
  if (item.size === null) return null;
  return <span>{formatFileSize(item.size, i18n.language)}</span>;
}

/** What a picker of the drive shows; its words, and what it does with a pick, are its own. */
export interface DriveSource {
  needle: string;
  onNeedleChange: (needle: string) => void;
  page: NeedlePageState<WorkbenchDriveItem>;
  searchKey: string;
  toolbar: ReactNode;
  stage: ReactNode;
  /** The dialog's open state, told to the source so a closing goes back to the top. */
  onOpenChange: (open: boolean) => void;
  icon: typeof HardDrive;
  itemIcon: typeof FileText;
  openIcon: typeof Folder;
  idOf: (item: WorkbenchDriveItem) => string;
  labelOf: (item: WorkbenchDriveItem) => string;
  metaOf: (item: WorkbenchDriveItem) => ReactNode;
  openOf: (item: WorkbenchDriveItem) => (() => void) | null;
  more: { onMore: () => void; loading: boolean } | undefined;
}

/** What the listing reads: a search over the whole drive, else the folder the person stands in. */
function listParams(q: string, here: string | undefined): Record<string, string> {
  if (q) return { q };
  return here ? { folder_id: here } : {};
}

/** The next page, offered where the drive says there is one: a drive states no total. */
function moreOf(list: WorkbenchPageState<WorkbenchDriveItem>): DriveSource['more'] {
  if (!list.nextToken) return undefined;
  return { onMore: () => void list.loadMore(), loading: list.loadingMore };
}

/** The way back while the list stands in a folder; nothing during a search, which stands nowhere. */
function trailOf(
  q: string,
  trail: readonly WorkbenchFileAncestor[],
  provider: string | null | undefined,
  onBack: () => void
): ReactNode {
  if (q !== '' || trail.length === 0) return undefined;
  return <FolderTrail provider={provider ?? null} trail={trail} onBack={onBack} />;
}

/**
 * The drive's id a picked row stands for: a shortcut stands for the file it points at.
 *
 * @param item - A row of the listing.
 * @returns The id to read, or null for a row that is no file.
 */
export function driveFileId(item: WorkbenchDriveItem): string | null {
  return fileOf(item);
}

/**
 * @param open - Whether the dialog is open: nothing is read while it is closed.
 * @param onOpenChange - The dialog's own open state, told after the source went back to the top.
 * @returns The source's pieces, for `SourcePickerDialog` or `AttachSourcePickerDialog`.
 */
export function useDriveSource(open: boolean, onOpenChange: (open: boolean) => void): DriveSource {
  const [needle, setNeedle] = useState('');
  const [trail, setTrail] = useState<WorkbenchFileAncestor[]>([]);
  // The Tools' switch, read where the reads are made (ADR-280); then whether a drive is there.
  const { config, error } = useAppConfig(open);
  const offered = config !== null && workbenchAvailable(config);
  const tools = useWorkbenchAvailability(open && offered);
  const files = tools.availability?.tools.find(tool => tool.tool === 'files');
  const door = doorOf(config !== null, error, offered, tools, files?.state);
  const q = needle.trim();
  const here = trail.at(-1)?.id;
  const reading = open && door === 'on';
  const list = useWorkbenchPage<WorkbenchDriveItem>(
    reading ? FILES_PATH : null,
    listParams(q, here)
  );

  const changeOpen = useCallback(
    (isOpen: boolean) => {
      if (!isOpen) setTrail([]);
      onOpenChange(isOpen);
    },
    [onOpenChange]
  );
  const openFolder = (item: WorkbenchDriveItem, id: string) => {
    setNeedle('');
    setTrail(current => [...current, { id, name: item.name }]);
  };

  return {
    needle,
    onNeedleChange: setNeedle,
    page: {
      items: list.items,
      // A drive states no total: the page shown is all that is said.
      total: list.items.length,
      loading: list.loading,
      error: list.error !== null,
    },
    searchKey: here ?? 'drive-top',
    toolbar: trailOf(q, trail, files?.provider, () => setTrail(current => current.slice(0, -1))),
    stage: door === 'on' ? undefined : <NoDrive door={door} />,
    onOpenChange: changeOpen,
    icon: HardDrive,
    itemIcon: FileText,
    openIcon: Folder,
    idOf: item => item.id,
    labelOf: item => item.name,
    metaOf: item => <DriveMeta item={item} />,
    openOf: item => {
      const folder = folderOf(item);
      return folder ? () => openFolder(item, folder) : null;
    },
    more: moreOf(list),
  };
}

/** Where the drive's reads stand, from the configuration to the Files tool's own state. */
function doorOf(
  known: boolean,
  configError: unknown,
  offered: boolean,
  tools: { loading: boolean; error: unknown },
  files: string | undefined
): Door {
  if (!known) return configError ? 'failed' : 'unknown';
  if (!offered) return 'off';
  if (tools.error) return 'failed';
  if (tools.loading || files === undefined) return tools.loading ? 'unknown' : 'none';
  return files === 'ready' ? 'on' : 'none';
}
