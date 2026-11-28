'use client';

/**
 * « Mes fichiers générés » — what LIA produced, kept where a person can find it
 * (ADR-279).
 *
 * Images and documents used to live in the conversation that produced them and
 * nowhere else: nothing listed them, nothing let one be downloaded back a day
 * later, and resetting the conversation deleted the lot. Three galleries now
 * hold them — images, documents, browser screenshots — each with a search, two
 * date windows, an ordering, and the EXACT total behind the page (ADR-185).
 *
 * The shape follows the section conventions already in place:
 *
 * - the filters FOLD below `lg`, like the workboard's (the reader came to look
 *   at their files, not at the controls) and the folded summary says what it
 *   holds — the count and the words of the controls;
 * - every expiry is STATED rather than implied: a file's deadline is on its
 *   card, because a file that vanishes without warning is the defect the
 *   expiry notice was written for;
 * - a bulk delete reports what it removed AND what it skipped: a file that
 *   expired between the listing and the click must not be counted as deleted;
 * - a file may be KEPT past its deadline (ADR-319), one at a time or as a
 *   selection, within ceilings the section states before a click is refused.
 */

import { useMemo, useState } from 'react';
import { useSearchParams } from 'next/navigation';
import {
  Bookmark,
  Camera,
  FileText,
  FolderOpen,
  ImageIcon,
  Pin,
  PinOff,
  Trash2,
} from '@/lib/icons';
import { toast } from 'sonner';

import { BookmarkList } from '@/components/settings/generated-assets/BookmarkList';
import { GeneratedAssetGrid } from '@/components/settings/generated-assets/GeneratedAssetGrid';
import { GeneratedAssetFiltersBar } from '@/components/settings/generated-assets/GeneratedAssetFiltersBar';
import { SettingsSection } from '@/components/settings/SettingsSection';
import { Button } from '@/components/ui/button';
import { EmptyState } from '@/components/ui/empty-state';
import { LoadingAnnouncement } from '@/components/ui/loading-announcement';
import { Skeleton } from '@/components/ui/skeleton';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { useConfirm } from '@/components/ui/use-confirm';
import { useApiMutation } from '@/hooks/useApiMutation';
import { useAppConfig } from '@/hooks/useAppConfig';
import { bookmarksReadable } from '@/lib/bookmarks/availability';
import { PeersAvailabilityProvider } from '@/lib/peers/availability-context';
import { EmailShareAvailabilityProvider } from '@/lib/email-share/availability-context';
import { emailShareAvailable } from '@/lib/email-share/share';
import { peersAvailable } from '@/lib/peers/image-share';
import { useGeneratedAssets } from '@/hooks/useGeneratedAssets';
import { useMediaQuery } from '@/hooks/useMediaQuery';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { refusalSentence } from '@/lib/api-error';
import { formatFileSize } from '@/lib/format';
import { isKept, keepOffered } from '@/lib/generated-assets/display';
import { activeAssetFilterCount } from '@/lib/generated-assets/filters';
import type {
  GeneratedAsset,
  GeneratedAssetFamily,
  GeneratedAssetTab,
  GeneratedAssetFilters,
  GeneratedAssetKeepUsage,
  GeneratedAssetsDeleteResult,
  GeneratedAssetsKeepResult,
} from '@/types/generated-assets';

const FAMILIES: readonly { key: GeneratedAssetFamily; icon: typeof ImageIcon }[] = [
  { key: 'images', icon: ImageIcon },
  { key: 'documents', icon: FileText },
  { key: 'screenshots', icon: Camera },
];

/** The fourth tab (ADR-282): kept answers, a record of its own, in this section. */
const BOOKMARKS_TAB = 'bookmarks';

/** Every tab this section can open. */
type SectionTab = GeneratedAssetTab;

function isSectionTab(value: string | null): value is SectionTab {
  return value === BOOKMARKS_TAB || FAMILIES.some(family => family.key === value);
}

const NO_FILTERS: GeneratedAssetFilters = {};

export interface GeneratedAssetsSettingsProps {
  lng: Language;
  /** Explicit host input wins over unrelated URL query parameters, on first mount only. */
  initialTab?: GeneratedAssetTab;
}

export function GeneratedAssetsSettings({ lng, initialTab }: GeneratedAssetsSettingsProps) {
  const { t } = useTranslation(lng);
  const { config } = useAppConfig();
  // The deployment ceiling, not the operator's switch: switching keeping off
  // leaves what was kept readable, deletable and exportable here (ADR-280).
  const bookmarksEnabled = bookmarksReadable(config);
  // `?tab=` is read ONCE, on arrival: the capability map sends a reader
  // straight to their bookmarks. The rest of the time the tab is local state.
  const requested = useSearchParams().get('tab');
  const [tab, setTab] = useState<SectionTab>(
    () => initialTab ?? (isSectionTab(requested) ? requested : 'images')
  );
  const shown: SectionTab = tab === BOOKMARKS_TAB && !bookmarksEnabled ? 'images' : tab;
  const columns = bookmarksEnabled ? 'grid-cols-4' : 'grid-cols-3';

  return (
    <SettingsSection
      value="generated-assets"
      title={t('settings.generated_assets.title')}
      description={t('settings.generated_assets.description')}
      icon={FolderOpen}
    >
      {/* A generated image may be shared with a connection (ADR-316): read
          ONCE here from the configuration, never by every card. */}
      <PeersAvailabilityProvider available={peersAvailable(config)}>
        <EmailShareAvailabilityProvider available={emailShareAvailable(config)}>
          <Tabs value={shown} onValueChange={value => setTab(value as SectionTab)}>
            <TabsList className={`grid w-full ${columns}`}>
              {/* Equal columns are ~60-80 px each at 320 px: the mark yields to
              the word below `sm` (the `SkillGuideModal` precedent), because a
              tab reading « Docu… » names nothing. */}
              {FAMILIES.map(({ key, icon: Icon }) => (
                <TabsTrigger
                  key={key}
                  value={key}
                  className="gap-1.5 px-2 text-xs sm:px-3 sm:text-sm"
                >
                  <Icon className="hidden h-4 w-4 shrink-0 sm:block" aria-hidden="true" />
                  <span className="truncate">{t(`settings.generated_assets.family.${key}`)}</span>
                </TabsTrigger>
              ))}
              {bookmarksEnabled && (
                <TabsTrigger
                  value={BOOKMARKS_TAB}
                  className="gap-1.5 px-2 text-xs sm:px-3 sm:text-sm"
                  data-testid="bookmarks-tab"
                >
                  <Bookmark className="hidden h-4 w-4 shrink-0 sm:block" aria-hidden="true" />
                  <span className="truncate">
                    {t('settings.generated_assets.family.bookmarks')}
                  </span>
                </TabsTrigger>
              )}
            </TabsList>
            {FAMILIES.map(({ key, icon: Icon }) => (
              <TabsContent key={key} value={key} className="mt-4">
                {/* Mounted only while its tab is open: four lists fetching at
                once would open four pages nobody is looking at. */}
                {shown === key && <Gallery lng={lng} family={key} icon={Icon} />}
              </TabsContent>
            ))}
            {bookmarksEnabled && (
              <TabsContent value={BOOKMARKS_TAB} className="mt-4">
                {shown === BOOKMARKS_TAB && <BookmarkList lng={lng} />}
              </TabsContent>
            )}
          </Tabs>
        </EmailShareAvailabilityProvider>
      </PeersAvailabilityProvider>
    </SettingsSection>
  );
}

/** What a family holds, what the account keeps, and what to do with a selection. */
function GalleryToolbar({
  lng,
  total,
  totalBytes,
  keep,
  chosen,
  onKeep,
  onRelease,
  onDelete,
}: {
  lng: Language;
  total: number;
  totalBytes: number;
  keep: GeneratedAssetKeepUsage | null;
  chosen: readonly GeneratedAsset[];
  onKeep: (assets: readonly GeneratedAsset[]) => void;
  onRelease: (assets: readonly GeneratedAsset[]) => void;
  onDelete: () => void;
}) {
  const { t } = useTranslation(lng);
  const offered = keepOffered(keep);
  const toKeep = chosen.filter(asset => !isKept(asset));
  const toRelease = chosen.filter(isKept);
  return (
    <div className="flex flex-wrap items-center justify-between gap-2">
      <div className="space-y-0.5">
        <p className="text-sm text-muted-foreground">
          {/* Both figures are EXACT over the whole filtered set, never over the
              page: a gallery says how many files it holds and how much room
              they take (ADR-185). */}
          {t('settings.generated_assets.total', { count: total })}
          {totalBytes > 0 && ` · ${formatFileSize(totalBytes, lng)}`}
        </p>
        {keep && offered && (
          // The ceilings are STATED before a click is refused (ADR-184).
          <p className="text-xs text-muted-foreground" data-testid="generated-assets-keep-usage">
            {t('settings.generated_assets.keep_usage', {
              kept: keep.kept_files,
              max: keep.max_files,
              size: formatFileSize(keep.kept_bytes, lng),
              maxSize: formatFileSize(keep.max_bytes, lng),
            })}
          </p>
        )}
      </div>
      {chosen.length > 0 && (
        <div className="flex flex-wrap items-center gap-2">
          {offered && toKeep.length > 0 && (
            <Button size="sm" onClick={() => onKeep(toKeep)}>
              <Pin className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
              {t('settings.generated_assets.keep_selected', { count: toKeep.length })}
            </Button>
          )}
          {toRelease.length > 0 && (
            <Button variant="outline" size="sm" onClick={() => onRelease(toRelease)}>
              <PinOff className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
              {t('settings.generated_assets.release_selected', { count: toRelease.length })}
            </Button>
          )}
          <Button variant="destructive" size="sm" onClick={onDelete}>
            <Trash2 className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
            {t('settings.generated_assets.delete_selected', { count: chosen.length })}
          </Button>
        </div>
      )}
    </div>
  );
}

/** One family: its filters, its page, and what it holds. */
function Gallery({
  lng,
  family,
  icon,
}: {
  lng: Language;
  family: GeneratedAssetFamily;
  /** The family's own mark, so an empty documents gallery is not headed by a
      picture — the tab and the empty state name the same thing. */
  icon: typeof ImageIcon;
}) {
  const { t } = useTranslation(lng);
  const { confirm, confirmDialog } = useConfirm();
  const wide = useMediaQuery('(min-width: 1024px)');
  const [filters, setFilters] = useState<GeneratedAssetFilters>(NO_FILTERS);
  const [selected, setSelected] = useState<ReadonlySet<string>>(() => new Set());
  const gallery = useGeneratedAssets(family, filters, true);
  const { mutate: removeMany, loading: removing } = useApiMutation<
    { ids: string[] },
    GeneratedAssetsDeleteResult
  >({ method: 'POST', componentName: 'GeneratedAssetsSettings' });
  const { mutate: changeKeep, loading: keeping } = useApiMutation<
    { ids: string[]; kept: boolean },
    GeneratedAssetsKeepResult
  >({ method: 'POST', componentName: 'GeneratedAssetsSettings' });

  const activeCount = useMemo(() => activeAssetFilterCount(filters), [filters]);
  const chosenAssets = useMemo(
    () => gallery.items.filter(item => selected.has(item.id)),
    [gallery.items, selected]
  );
  const chosen = useMemo(() => chosenAssets.map(item => item.id), [chosenAssets]);

  /** Keep files past their deadline, or release them — and say what changed. */
  const setKept = async (assets: readonly GeneratedAsset[], kept: boolean) => {
    if (assets.length === 0 || keeping) return;
    let result: GeneratedAssetsKeepResult | undefined;
    try {
      result = await changeKeep('/generated-assets/keep', {
        ids: assets.map(asset => asset.id),
        kept,
      });
    } catch (error) {
      // A ceiling refusal carries the server's translated sentence (ADR-319).
      toast.error(refusalSentence(error, t('settings.generated_assets.keep_error')));
      return;
    }
    if (!result) return;
    if (result.updated.length > 0) {
      const key = kept ? 'kept_toast' : 'released_toast';
      toast.success(t(`settings.generated_assets.${key}`, { count: result.updated.length }));
    }
    if (result.skipped.length > 0) {
      toast.info(t('settings.generated_assets.skipped', { count: result.skipped.length }));
    }
    gallery.refetch();
  };

  const deleteChosen = async () => {
    if (chosen.length === 0 || removing) return;
    const ok = await confirm({
      title: t('settings.generated_assets.confirm_delete_title'),
      description: t('settings.generated_assets.confirm_delete_description', {
        count: chosen.length,
      }),
      confirmLabel: t('settings.generated_assets.delete_selected', { count: chosen.length }),
      destructive: true,
    });
    if (!ok) return;
    let result: GeneratedAssetsDeleteResult | undefined;
    try {
      result = await removeMany('/generated-assets/delete', { ids: chosen });
    } catch (error) {
      // The mutation REJECTS on failure (it never resolves to null): without
      // this catch a refused delete was an unhandled rejection and no toast.
      toast.error(refusalSentence(error, t('common.error')));
      return;
    }
    if (!result) return;
    setSelected(new Set());
    // What actually went, and what did not: a file the cleanup removed between
    // the listing and the click is skipped, never counted as deleted.
    if (result.deleted.length > 0) {
      toast.success(t('settings.generated_assets.deleted', { count: result.deleted.length }));
    }
    if (result.skipped.length > 0) {
      toast.info(t('settings.generated_assets.skipped', { count: result.skipped.length }));
    }
    gallery.refetch();
  };

  return (
    <div className="space-y-4">
      {confirmDialog}

      {/* Below `lg` the block folds behind a summary saying what it holds: the
          reader came to look at their files, not at four fields and a button. */}
      <GeneratedAssetFiltersBar filters={filters} onChange={setFilters} collapsible={!wide} />

      <GalleryToolbar
        lng={lng}
        total={gallery.total}
        totalBytes={gallery.totalBytes}
        keep={gallery.keep}
        chosen={chosenAssets}
        onKeep={assets => void setKept(assets, true)}
        onRelease={assets => void setKept(assets, false)}
        onDelete={() => void deleteChosen()}
      />

      {gallery.firstLoad ? (
        <>
          <LoadingAnnouncement />
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3">
            {[0, 1, 2].map(index => (
              <Skeleton key={index} className="h-40 w-full" />
            ))}
          </div>
        </>
      ) : gallery.error ? (
        <EmptyState icon={icon} description={t('settings.generated_assets.load_error')} />
      ) : gallery.total === 0 ? (
        <EmptyState
          icon={icon}
          reason={activeCount > 0 ? 'no-match' : 'no-data'}
          title={
            activeCount > 0
              ? t('settings.generated_assets.empty.filtered_title')
              : t(`settings.generated_assets.empty.${family}_title`)
          }
          description={
            activeCount > 0
              ? t('settings.generated_assets.empty.filtered_description')
              : t(`settings.generated_assets.empty.${family}_description`)
          }
        />
      ) : (
        <GeneratedAssetGrid
          lng={lng}
          items={gallery.items}
          selected={selected}
          onToggle={id =>
            setSelected(previous => {
              const next = new Set(previous);
              if (next.has(id)) next.delete(id);
              else next.add(id);
              return next;
            })
          }
          page={gallery.page}
          totalPages={gallery.totalPages}
          onPage={gallery.setPage}
          onDeleted={gallery.refetch}
          keepOffered={keepOffered(gallery.keep)}
          onKeepToggle={asset => void setKept([asset], !isKept(asset))}
        />
      )}
    </div>
  );
}
