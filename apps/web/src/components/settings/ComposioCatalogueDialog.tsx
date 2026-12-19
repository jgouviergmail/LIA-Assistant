'use client';

import { useId, useState } from 'react';
import type { TFunction } from 'i18next';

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
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { EmptyState } from '@/components/ui/empty-state';
import { FilterChip } from '@/components/ui/filter-chip';
import { ListChoice, ListControls, ListFilters, ListSearch } from '@/components/ui/list-toolbar';
import { LoadingSpinner } from '@/components/ui/loading-spinner';
import { Pagination } from '@/components/ui/pagination';
import { RetryButton } from '@/components/ui/retry-button';
import { useApplicationAccountToast } from '@/hooks/useApplicationAccountToast';
import {
  COMPOSIO_CATALOGUE_PAGE_SIZE,
  COMPOSIO_CATALOGUE_START,
  useComposioActions,
  useComposioCatalogue,
  type ComposioCatalogueCriteria,
} from '@/hooks/useComposio';
import { usePressedButton, type PressedButtonProps } from '@/hooks/usePressedButton';
import type { Language } from '@/i18n/settings';
import {
  composioFailureMessage,
  composioRefusalOf,
  type ComposioToolkit,
  type ComposioToolkitState,
} from '@/lib/composio';
import { formatNumber } from '@/lib/format';
import { Blocks, LayoutGrid, Tags } from '@/lib/icons';
import { navigateToAuthorizationUrl } from '@/lib/safe-navigation';
import { composioStateTone } from '@/lib/status-tone';

import { ComposioLogo } from './ComposioLogo';
import { ComposioSetupDialog } from './ComposioSetupDialog';
import { ComposioToolsDialog } from './ComposioToolsDialog';

const PREFIX = 'settings.mcp.composio';

/** The states a chip narrows to, in the catalogue's reading order. */
const STATE_CHIPS: readonly Exclude<ComposioToolkitState, 'available'>[] = [
  'connected',
  'pending',
  'error',
  'disabled',
];

type Act = 'connect' | 'verify' | 'repair';

interface Props {
  ownerId: string | undefined;
  /** The page's language (numbers are written in it). */
  lng: Language;
  /** The person's servers changed: LIA's list is read again. */
  onChanged: () => void;
  onClose: () => void;
  t: TFunction;
}

/**
 * The person's Composio catalogue: every app of their Composio project, searchable,
 * narrowed by category and by where they stand with it, a page at a time with its exact
 * total. Connecting one makes it one of their MCP servers; a server switched off in
 * LIA's list stays here, switched off, until connected again or disconnected.
 * Descriptions are the vendor's, in English (`lang="en"`). Mount it only while open.
 */
export function ComposioCatalogueDialog({ ownerId, lng, onChanged, onClose, t }: Props) {
  const [criteria, setCriteria] = useState<ComposioCatalogueCriteria>(COMPOSIO_CATALOGUE_START);
  const [revision, setRevision] = useState(0);
  const [busy, setBusy] = useState(false);
  const [disconnecting, setDisconnecting] = useState<ComposioToolkit | null>(null);
  const [picking, setPicking] = useState<ComposioToolkit | null>(null);
  // A toolkit whose project lacks its auth config: LIA asks for it, then resumes the act
  // that met the refusal (ADR-413).
  const [settingUp, setSettingUp] = useState<SetupResumption | null>(null);
  const catalogue = useComposioCatalogue(criteria, true, revision);
  const actions = useComposioActions();
  const toast = useApplicationAccountToast(ownerId);
  const press = usePressedButton<string>(busy);
  const page = catalogue.data;
  const narrowed = criteria.q.trim() !== '' || criteria.category !== '' || criteria.state !== 'all';

  const narrow = (change: Partial<ComposioCatalogueCriteria>) =>
    setCriteria(current => ({ ...current, ...change, page: 1 }));
  const changed = () => {
    setRevision(current => current + 1);
    onChanged();
  };
  /**
   * Run an act, its refusal said; one refused for a missing project auth config opens the
   * form instead, which resumes it — once: met again after the form, the refusal is said.
   */
  const run = async (act: () => Promise<void>, setup?: SetupResumption) => {
    setBusy(true);
    try {
      await act();
    } catch (error) {
      if (setup && composioRefusalOf(error) === 'COMPOSIO_SETUP_REQUIRED') setSettingUp(setup);
      else toast.error(composioFailureMessage(error, t));
    } finally {
      setBusy(false);
    }
  };

  const connect = (kit: ComposioToolkit, resumed = false): Promise<void> =>
    run(
      async () => {
        const result = await actions.connect(kit.slug);
        if (result.status === 'authorize') {
          // The vendor's page authorizes it (a native shell opens it in the system
          // browser); the return lands on these settings.
          navigateToAuthorizationUrl(result.redirect_url, 'composio');
          return;
        }
        if (result.status === 'connected') {
          toast.success(t(`${PREFIX}.connected`, { name: kit.name }));
        } else {
          toast.info(t(`${PREFIX}.pending`, { name: kit.name }));
        }
        changed();
      },
      resumed ? undefined : { kit, resume: () => connect(kit, true) }
    );
  const verify = (kit: ComposioToolkit, serverId: string) =>
    run(async () => {
      const status = await actions.verify(serverId);
      // Authorized and read; not authorized yet; or authorized but its tools unread.
      if (status === 'active') toast.success(t(`${PREFIX}.connected`, { name: kit.name }));
      else if (status === 'auth_required')
        toast.info(t(`${PREFIX}.not_authorized`, { name: kit.name }));
      else toast.error(t(`${PREFIX}.unreadable`, { name: kit.name }));
      changed();
    });
  const repair = (kit: ComposioToolkit, serverId: string, resumed = false): Promise<void> =>
    run(
      async () => {
        await actions.repair(serverId);
        toast.success(t(`${PREFIX}.repaired`, { name: kit.name }));
        changed();
      },
      resumed ? undefined : { kit, resume: () => repair(kit, serverId, true) }
    );
  const disconnect = (kit: ComposioToolkit, serverId: string) =>
    run(async () => {
      const cleared = await actions.disconnect(serverId);
      toast[cleared ? 'success' : 'info'](
        t(cleared ? `${PREFIX}.disconnected` : `${PREFIX}.disconnected_local`, { name: kit.name })
      );
      setDisconnecting(null);
      changed();
    });

  const handlers: TileHandlers = {
    press: (kit, act, run) => press(`${kit.slug}:${act}`, run),
    connect,
    verify,
    repair,
    askDisconnect: setDisconnecting,
    pickTools: setPicking,
  };

  return (
    <Dialog open onOpenChange={open => !open && onClose()}>
      <DialogContent className="max-h-[90dvh] overflow-y-auto sm:max-w-3xl lg:max-w-5xl">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <LayoutGrid className="h-5 w-5 text-primary" aria-hidden="true" />
            {t(`${PREFIX}.title`)}
          </DialogTitle>
          <DialogDescription>{t(`${PREFIX}.description`)}</DialogDescription>
        </DialogHeader>

        <div className="space-y-3">
          <ListSearch
            query={criteria.q}
            onQuery={q => narrow({ q })}
            searchLabel={t(`${PREFIX}.search`)}
            debounceMs={300}
            loading={catalogue.refreshing}
          />
          <ListFilters
            active={[
              ...(criteria.category ? [criteria.category] : []),
              ...(criteria.state !== 'all' ? [t(`${PREFIX}.states.${criteria.state}`)] : []),
            ]}
            surface="nested"
          >
            <ListControls
              chips={STATE_CHIPS.map(state => (
                <FilterChip
                  key={state}
                  active={criteria.state === state}
                  label={t(`${PREFIX}.states.${state}`)}
                  onToggle={() => narrow({ state: criteria.state === state ? 'all' : state })}
                />
              ))}
            >
              <ListChoice
                icon={Tags}
                label={t(`${PREFIX}.category`)}
                value={criteria.category}
                options={[
                  { value: '', label: t(`${PREFIX}.category_all`) },
                  ...(page?.categories ?? []).map(category => ({
                    value: category.name,
                    label: `${category.name} (${formatNumber(category.count, lng)})`,
                  })),
                ]}
                onChange={category => narrow({ category })}
              />
            </ListControls>
          </ListFilters>
        </div>

        <CatalogueBody
          catalogue={catalogue}
          criteria={criteria}
          narrowed={narrowed}
          lng={lng}
          handlers={handlers}
          onClear={() => setCriteria(COMPOSIO_CATALOGUE_START)}
          onPage={page => setCriteria(current => ({ ...current, page }))}
          t={t}
        />

        {settingUp && (
          <ComposioSetupDialog
            key={settingUp.kit.slug}
            slug={settingUp.kit.slug}
            name={settingUp.kit.name}
            ownerId={ownerId}
            onReady={() => {
              setSettingUp(null);
              void settingUp.resume();
            }}
            onClose={() => setSettingUp(null)}
            t={t}
          />
        )}
        {picking?.server_id && (
          <ComposioToolsDialog
            serverId={picking.server_id}
            name={picking.name}
            ownerId={ownerId}
            onSaved={() => {
              setPicking(null);
              changed();
            }}
            onClose={() => setPicking(null)}
            t={t}
          />
        )}

        <AlertDialog
          open={disconnecting !== null}
          onOpenChange={open => !open && setDisconnecting(null)}
        >
          <AlertDialogContent>
            <AlertDialogHeader>
              <AlertDialogTitle>
                {t(`${PREFIX}.disconnect_title`, { name: disconnecting?.name ?? '' })}
              </AlertDialogTitle>
              <AlertDialogDescription>
                {t(`${PREFIX}.disconnect_description`)}
              </AlertDialogDescription>
            </AlertDialogHeader>
            <AlertDialogFooter>
              <AlertDialogCancel>{t('common.cancel')}</AlertDialogCancel>
              <AlertDialogAction
                variant="destructive"
                // Busy, never disabled: the focused confirm keeps the keyboard, the guard refuses.
                aria-disabled={busy || undefined}
                onClick={event => {
                  event.preventDefault();
                  if (busy || !disconnecting?.server_id) return;
                  void disconnect(disconnecting, disconnecting.server_id);
                }}
              >
                {busy && <LoadingSpinner className="mr-2 h-4 w-4" />}
                {t(`${PREFIX}.actions.disconnect`)}
              </AlertDialogAction>
            </AlertDialogFooter>
          </AlertDialogContent>
        </AlertDialog>
      </DialogContent>
    </Dialog>
  );
}

/** The act a missing project auth config interrupted, resumed once the form is done. */
interface SetupResumption {
  kit: ComposioToolkit;
  resume: () => Promise<void>;
}

interface TileHandlers {
  press: (kit: ComposioToolkit, act: Act, run: () => Promise<void>) => PressedButtonProps;
  connect: (kit: ComposioToolkit) => Promise<void>;
  verify: (kit: ComposioToolkit, serverId: string) => Promise<void>;
  repair: (kit: ComposioToolkit, serverId: string) => Promise<void>;
  askDisconnect: (kit: ComposioToolkit) => void;
  pickTools: (kit: ComposioToolkit) => void;
}

/** The catalogue's list, its first load, its failure, its emptiness and its pages. */
function CatalogueBody({
  catalogue,
  criteria,
  narrowed,
  lng,
  handlers,
  onClear,
  onPage,
  t,
}: {
  catalogue: ReturnType<typeof useComposioCatalogue>;
  criteria: ComposioCatalogueCriteria;
  narrowed: boolean;
  lng: Language;
  handlers: TileHandlers;
  onClear: () => void;
  onPage: (page: number) => void;
  t: TFunction;
}) {
  const page = catalogue.data;
  if (!page && catalogue.loading) {
    return (
      <div className="flex justify-center py-8">
        <LoadingSpinner className="h-6 w-6" />
      </div>
    );
  }
  if (!page) {
    return (
      <div role="alert" className="space-y-3 py-4 text-sm">
        <p>{composioFailureMessage(catalogue.error, t)}</p>
        <RetryButton busy={catalogue.refreshing} onRetry={() => void catalogue.refetch()}>
          {t('common.retry')}
        </RetryButton>
      </div>
    );
  }
  if (page.items.length === 0) {
    return (
      <EmptyState
        variant="section"
        reason={narrowed ? 'no-match' : 'no-data'}
        icon={Blocks}
        title={t(`${PREFIX}.empty`)}
        description={t(`${PREFIX}.empty_hint`)}
        action={narrowed ? { label: t(`${PREFIX}.clear`), onClick: onClear } : undefined}
      />
    );
  }
  const pages = Math.max(1, Math.ceil(page.total / COMPOSIO_CATALOGUE_PAGE_SIZE));
  return (
    <div className="space-y-4" aria-busy={catalogue.refreshing || undefined}>
      <p className="text-sm text-muted-foreground" role="status">
        {t(`${PREFIX}.count`, { count: page.total, formatted: formatNumber(page.total, lng) })}
      </p>
      <ul className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {page.items.map(kit => (
          <ToolkitTile key={kit.slug} kit={kit} lng={lng} handlers={handlers} t={t} />
        ))}
      </ul>
      {pages > 1 && (
        <Pagination
          currentPage={criteria.page}
          totalPages={pages}
          onPageChange={onPage}
          totalItems={page.total}
        />
      )}
    </div>
  );
}

/** One app: its logo, name, how it connects, its tools, where the person stands, its acts. */
function ToolkitTile({
  kit,
  lng,
  handlers,
  t,
}: {
  kit: ComposioToolkit;
  lng: Language;
  handlers: TileHandlers;
  t: TFunction;
}) {
  const id = useId();
  const setup = kit.connection === 'setup' && kit.state === 'available';
  return (
    <li
      aria-labelledby={`${id}-name`}
      className="flex h-full flex-col gap-2 rounded-lg border bg-card p-3"
    >
      <div className="flex items-start gap-3">
        <ComposioLogo url={kit.logo} />
        <div className="min-w-0 flex-1">
          <p id={`${id}-name`} className="break-words font-medium">
            {kit.name}
          </p>
          <p className="text-xs text-muted-foreground">
            {t(`${PREFIX}.connection.${kit.connection}`)}
            {' · '}
            {t(`${PREFIX}.tools_count`, {
              count: kit.tools_count,
              formatted: formatNumber(kit.tools_count, lng),
            })}
          </p>
        </div>
        {kit.state !== 'available' && (
          <Badge variant={composioStateTone(kit.state)} className="shrink-0 text-xs">
            {t(`${PREFIX}.states.${kit.state}`)}
          </Badge>
        )}
      </div>
      {kit.description && (
        <p lang="en" className="line-clamp-3 text-xs text-muted-foreground">
          {kit.description}
        </p>
      )}
      {setup && <p className="text-xs text-warning">{t(`${PREFIX}.setup_hint`)}</p>}
      <TileActions kit={kit} handlers={handlers} t={t} />
    </li>
  );
}

/** What the person can do with an app, from where they stand with it. */
function TileActions({
  kit,
  handlers,
  t,
}: {
  kit: ComposioToolkit;
  handlers: TileHandlers;
  t: TFunction;
}) {
  const serverId = kit.server_id;
  const label = (act: string) => t(`${PREFIX}.actions.${act}`);
  const connectLabel =
    kit.state === 'disabled' ? 'enable' : kit.state === 'pending' ? 'continue' : 'connect';
  return (
    <div className="mt-auto flex flex-wrap gap-2 pt-1">
      {kit.state !== 'connected' && kit.state !== 'error' && (
        <Button size="sm" {...handlers.press(kit, 'connect', () => handlers.connect(kit))}>
          {label(connectLabel)}
        </Button>
      )}
      {serverId && kit.state === 'pending' && (
        <Button
          size="sm"
          variant="outline"
          {...handlers.press(kit, 'verify', () => handlers.verify(kit, serverId))}
        >
          {label('verify')}
        </Button>
      )}
      {serverId && kit.state === 'error' && (
        <Button size="sm" {...handlers.press(kit, 'repair', () => handlers.repair(kit, serverId))}>
          {label('repair')}
        </Button>
      )}
      {serverId && kit.state === 'connected' && (
        <Button size="sm" variant="outline" onClick={() => handlers.pickTools(kit)}>
          {label('tools')}
        </Button>
      )}
      {serverId && (
        <Button
          size="sm"
          variant="ghost"
          className="text-destructive"
          onClick={() => handlers.askDisconnect(kit)}
        >
          {label('disconnect')}
        </Button>
      )}
    </div>
  );
}
