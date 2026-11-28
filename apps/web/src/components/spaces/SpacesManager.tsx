'use client';

/**
 * SpacesManager — the ONE management screen of the knowledge spaces.
 *
 * It is mounted by two doors: the `/dashboard/spaces` page and the settings
 * section « Knowledge spaces ». The settings section used to render an
 * intermediate list (a switch per space and a link to the page) that the
 * owner found useless (2026-10-03): the section now IS the screen, and a
 * single implementation serves both, so the two can never drift.
 *
 * The `variant` only decides the chrome around the grid:
 * - `page`: the route's H1 and subtitle beside the create button, and the
 *   page's three-column grid on wide screens;
 * - `section`: the settings card already carries the title, so the create
 *   button sits alone on the section's toolbar and the grid stops at two
 *   columns (the settings pane is narrower than a page).
 *
 * A card opens the space's detail at `/dashboard/spaces/{id}`; activation,
 * rename and deletion are on the card itself. A change re-reads the list IN
 * PLACE: the cards stay, the keyboard stays on its control (owner report
 * 2026-11-26), and only the control whose change is being saved is busy.
 */

import { useCallback, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Library, Plus } from '@/lib/icons';
import { toast } from 'sonner';

import { FeatureErrorBoundary } from '@/components/errors';
import { SectionToolbar } from '@/components/settings/SectionToolbar';
import { CreateSpaceDialog } from '@/components/spaces/CreateSpaceDialog';
import { DeleteSpaceConfirm } from '@/components/spaces/DeleteSpaceConfirm';
import { EditSpaceDialog } from '@/components/spaces/EditSpaceDialog';
import { SpaceCard } from '@/components/spaces/SpaceCard';
import { SpaceCardList } from '@/components/spaces/SpaceCardList';
import { SpaceListToolbar } from '@/components/spaces/SpaceListToolbar';
import { Button } from '@/components/ui/button';
import { EmptyState } from '@/components/ui/empty-state';
import { RetryButton } from '@/components/ui/retry-button';
import { SectionHeader } from '@/components/ui/section-header';
import { useLocalizedRouter } from '@/hooks/useLocalizedRouter';
import { useSpaces } from '@/hooks/useSpaces';
import { useAuth } from '@/hooks/useAuth';
import { useDebounce } from '@/hooks/useDebounce';
import { useFocusKeeper } from '@/hooks/useFocusKeeper';
import { SEARCH_DEBOUNCE_MS } from '@/lib/constants';
import { cn } from '@/lib/utils';
import type { RAGSpace, SpaceListQuery } from '@/types/rag-spaces';

export interface SpacesManagerProps {
  /** Which door mounted the screen: the standalone page or the settings card. */
  variant: 'page' | 'section';
}

const GRID_CLASSES: Record<SpacesManagerProps['variant'], string> = {
  page: 'grid-cols-1 sm:grid-cols-2 lg:grid-cols-3',
  section: 'grid-cols-1 md:grid-cols-2',
};

export function SpacesManager({ variant }: SpacesManagerProps) {
  const { user } = useAuth();
  return <SpaceList key={user?.id ?? 'anonymous'} variant={variant} />;
}

function SpaceListHeader({ variant, onCreate }: SpacesManagerProps & { onCreate: () => void }) {
  const { t } = useTranslation();
  if (variant === 'page') {
    return (
      <SectionHeader
        level={1}
        icon={Library}
        title={t('spaces.title')}
        description={t('spaces.subtitle')}
        actions={
          <Button onClick={onCreate}>
            <Plus className="h-4 w-4" aria-hidden="true" />
            {t('spaces.create_button')}
          </Button>
        }
      />
    );
  }
  return (
    <SectionToolbar
      count=""
      menuLabel={t('common.more_actions')}
      primary={{ key: 'create', label: t('spaces.create_button'), icon: Plus, onSelect: onCreate }}
    />
  );
}

/**
 * The spaces whose change of one kind is being saved: each control is busy
 * alone, and two spaces may be saved at once (a mutation's own flag is shared).
 */
function useSavingIds() {
  const [ids, setIds] = useState<ReadonlySet<string>>(() => new Set());
  const whileSaving = useCallback(async <T,>(id: string, save: () => Promise<T>): Promise<T> => {
    setIds(current => new Set(current).add(id));
    try {
      return await save();
    } finally {
      setIds(current => {
        const next = new Set(current);
        next.delete(id);
        return next;
      });
    }
  }, []);
  return [ids, whileSaving] as const;
}

function SpaceList({ variant }: SpacesManagerProps) {
  const { t } = useTranslation();
  const router = useLocalizedRouter();
  const [criteria, setCriteria] = useState<SpaceListQuery>({ q: '', field: 'name', sort: 'name' });
  const query = useDebounce(criteria.q, SEARCH_DEBOUNCE_MS);
  const [onlyManaged, setOnlyManaged] = useState(false);
  const [onlyActive, setOnlyActive] = useState(false);
  const filtering = Boolean(query.trim() || onlyManaged || onlyActive);
  const {
    spaces,
    loading,
    refreshing,
    error,
    refetch,
    createSpace,
    updateSpace,
    deleteSpace,
    toggleSpace,
    creating,
    updating,
  } = useSpaces({ ...criteria, q: query });
  const [togglingIds, whileToggling] = useSavingIds();
  const [favoritingIds, whileFavoriting] = useSavingIds();

  const [createOpen, setCreateOpen] = useState(false);
  const [editSpace, setEditSpace] = useState<RAGSpace | null>(null);
  const [deleteConfirmSpace, setDeleteConfirmSpace] = useState<RAGSpace | null>(null);
  const listRef = useRef<HTMLDivElement>(null);
  const onlyActiveRef = useRef<HTMLButtonElement>(null);
  const visible = spaces.filter(
    space => (!onlyManaged || space.kind != null) && (!onlyActive || space.is_active)
  );

  // A re-read may reorder the cards, move one into the favorites band or take
  // it out of the « active only » view: the keyboard stays on its control, else
  // the one now at its place, else the filter that emptied the view (folded away
  // on a phone), else the action clearing the filters, else the screen's first
  // control — never the search, whose focus would raise a phone's keyboard.
  useFocusKeeper(listRef, {
    fallbacks: () => [
      onlyActive ? onlyActiveRef.current : null,
      listRef.current?.querySelector<HTMLElement>('[data-reason="no-match"] button'),
      listRef.current,
    ],
  });

  const handleFavorite = async (space: RAGSpace) => {
    try {
      await whileFavoriting(space.id, () =>
        updateSpace(space.id, { is_favorite: !space.is_favorite })
      );
    } catch {
      toast.error(t('spaces.favorite_error'));
    }
  };

  const handleCreate = useCallback(
    async (name: string, description?: string) => {
      try {
        await createSpace({ name, description });
        toast.success(t('spaces.create_success', { name }));
      } catch {
        toast.error(t('spaces.create_error'));
      }
    },
    [createSpace, t]
  );

  const handleUpdate = useCallback(
    async (name?: string, description?: string) => {
      if (!editSpace) return;
      try {
        await updateSpace(editSpace.id, { name, description });
        toast.success(t('spaces.edit_success'));
        setEditSpace(null);
      } catch {
        toast.error(t('spaces.edit_error'));
      }
    },
    [editSpace, updateSpace, t]
  );

  const handleDelete = useCallback(async () => {
    if (!deleteConfirmSpace) return;
    try {
      await deleteSpace(deleteConfirmSpace.id);
      toast.success(t('spaces.delete_success', { name: deleteConfirmSpace.name }));
    } catch {
      toast.error(t('spaces.delete_error'));
    }
    setDeleteConfirmSpace(null);
  }, [deleteConfirmSpace, deleteSpace, t]);

  const handleToggle = useCallback(
    async (space: RAGSpace) => {
      try {
        const result = await whileToggling(space.id, () => toggleSpace(space.id));
        if (result) {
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
    },
    [toggleSpace, whileToggling, t]
  );

  const openCreate = () => setCreateOpen(true);
  const grid = cn('grid gap-4', GRID_CLASSES[variant]);

  return (
    <FeatureErrorBoundary feature="rag-spaces">
      <div ref={listRef} className={variant === 'page' ? 'space-y-6' : 'space-y-4'}>
        <SpaceListHeader variant={variant} onCreate={openCreate} />

        <SpaceListToolbar
          onlyActive={onlyActive}
          onToggleActive={() => setOnlyActive(value => !value)}
          onlyActiveRef={onlyActiveRef}
          value={criteria}
          onChange={setCriteria}
          onlyManaged={onlyManaged}
          onToggleManaged={() => setOnlyManaged(value => !value)}
          surface={variant === 'page' ? 'primary' : 'nested'}
        />

        {error ? (
          <div role="alert" className="space-y-2">
            <p>{t('spaces.list.load_error')}</p>
            <RetryButton
              busy={loading || refreshing}
              onRetry={() => {
                void refetch().catch(() => {});
              }}
            >
              {t('common.retry')}
            </RetryButton>
          </div>
        ) : loading ? (
          <div className={grid}>
            {[1, 2, 3].map(i => (
              <div key={i} className="h-40 rounded-lg border bg-muted/50 animate-pulse" />
            ))}
          </div>
        ) : visible.length === 0 ? (
          <EmptyState
            // Creation remains in the page header, including an empty collection.
            variant="section"
            reason={filtering ? 'no-match' : 'no-data'}
            icon={Library}
            title={t(filtering ? 'spaces.list.no_matches' : 'spaces.empty_title')}
            description={t(filtering ? 'spaces.list.no_matches_hint' : 'spaces.empty_description')}
            action={
              filtering
                ? {
                    label: t('spaces.list.clear'),
                    onClick: () => {
                      setCriteria(current => ({ ...current, q: '' }));
                      setOnlyManaged(false);
                      setOnlyActive(false);
                    },
                  }
                : undefined
            }
          />
        ) : (
          <SpaceCardList spaces={visible} gridClassName={grid} busy={refreshing}>
            {space => (
              <SpaceCard
                key={space.id}
                surface={variant === 'page' ? 'primary' : 'nested'}
                space={space}
                onClick={() => router.push(`/dashboard/spaces/${space.id}`)}
                onEdit={() => setEditSpace(space)}
                onDelete={() => setDeleteConfirmSpace(space)}
                onToggle={() => void handleToggle(space)}
                onToggleFavorite={() => void handleFavorite(space)}
                favoriting={favoritingIds.has(space.id)}
                toggling={togglingIds.has(space.id)}
              />
            )}
          </SpaceCardList>
        )}

        <CreateSpaceDialog
          open={createOpen}
          onOpenChange={setCreateOpen}
          onSubmit={handleCreate}
          isLoading={creating}
        />

        <EditSpaceDialog
          open={!!editSpace}
          onOpenChange={open => !open && setEditSpace(null)}
          space={editSpace}
          onSubmit={handleUpdate}
          isLoading={updating}
        />

        <DeleteSpaceConfirm
          open={!!deleteConfirmSpace}
          onOpenChange={open => !open && setDeleteConfirmSpace(null)}
          spaceName={deleteConfirmSpace?.name || ''}
          onConfirm={handleDelete}
        />
      </div>
    </FeatureErrorBoundary>
  );
}
