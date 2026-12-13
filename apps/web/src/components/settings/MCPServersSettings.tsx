'use client';

import { useCallback, useContext, useRef, type ReactNode, type Ref } from 'react';
import type { TFunction } from 'i18next';
import { useApplicationAccountState } from '@/hooks/useApplicationAccountState';
import { Plug, Server } from '@/lib/icons';
import { LoadingSpinner } from '@/components/ui/loading-spinner';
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
import { type Language } from '@/i18n/settings';
import { SettingsSection } from '@/components/settings/SettingsSection';
import { EmptyState } from '@/components/ui/empty-state';
import { useFocusKeeper } from '@/hooks/useFocusKeeper';
import { AppConfigSeedContext } from '@/hooks/useAppConfig';
import { useMCPIconLookups } from '@/hooks/useMCPIconLookups';
import { capabilityAvailable } from '@/lib/capability-availability';
import { visibleMCPServers, type MCPServerListCriteria } from '@/lib/mcp-server-list';
import { useUserMCPServers, type UserMCPServer } from '@/hooks/useUserMCPServers';
import { useApplicationAccountToast } from '@/hooks/useApplicationAccountToast';
import { mcpOAuthFailureMessage } from '@/lib/mcp-oauth-failure';
import { mcpTestFailureMessage } from '@/lib/mcp-test-result';

import { MCPServerCard } from './MCPServerCard';
import { useCapabilitySharing } from '@/hooks/useCapabilitySharing';
import { blockedRecipients } from '@/lib/capability-sharing';
import { CapabilitySharingDialog } from '@/components/peers/CapabilitySharingDialog';
import { MCPConfirmationStrategy } from './MCPConfirmationStrategy';
import { MCPServerBehaviorDialog, type MCPServerInspection } from './MCPServerBehaviorDialog';
import { ComposioToolsDialog } from './ComposioToolsDialog';
import { MCPServerCreation } from './MCPServerCreation';
import { MCPServerFormDialog } from './MCPServerFormDialog';
import {
  MCPServerListFilters,
  MCPServerListSearch,
  type MCPServerStateCounts,
} from './MCPServerListToolbar';
import { MCPServerToolsDialog } from './MCPServerToolsDialog';

const ALL_SERVERS: MCPServerListCriteria = { q: '', state: 'all', sort: 'name' };

interface MCPServersSettingsProps {
  lng: Language;
}

/**
 * The person's MCP servers: their confirmation strategy, the servers, and what each
 * one will do (spec 2026-10-30). The create / edit form lives in its own dialog
 * (MCPServerFormDialog), mounted per server so it starts from the row it edits.
 */
export function MCPServersSettings({ lng }: MCPServersSettingsProps) {
  const { t } = useTranslation(lng);
  const mcp = useUserMCPServers();
  const {
    servers,
    loading,
    defaults,
    platforms,
    refetch,
    deleteServer,
    toggleServer,
    testConnection,
    initiateOAuth,
    disconnectOAuth,
    deleting,
    disconnecting,
    ownerId,
    lookUpIcon,
  } = mcp;
  // Each server's product icon is looked up once, when the listing says it is due.
  useMCPIconLookups(servers, lookUpIcon);
  const toast = useApplicationAccountToast(ownerId);
  // The operator's switch: a Composio server's picker is offered only while it is on.
  const composioOn = capabilityAvailable(useContext(AppConfigSeedContext), 'composio');
  const sharing = useCapabilitySharing(ownerId);
  const sharingEnabled = sharing.enabled;

  // Dialog state (creation lives in MCPServerCreation)
  const [editingServer, setEditingServer] = useApplicationAccountState<UserMCPServer | null>(
    ownerId,
    null
  );
  const [deletingServerId, setDeletingServerId] = useApplicationAccountState<string | null>(
    ownerId,
    null
  );
  // What a server will do: from its card, or after its connection test.
  const [inspection, setInspection] = useApplicationAccountState<MCPServerInspection | null>(
    ownerId,
    null
  );
  const [testingServerId, setTestingServerId] = useApplicationAccountState<string | null>(
    ownerId,
    null
  );
  // Which tools of a server LIA may call (owner request 2026-12-09); a Composio server's
  // picker opens from there.
  const [toolsServer, setToolsServer] = useApplicationAccountState<UserMCPServer | null>(
    ownerId,
    null
  );
  const [composioTools, setComposioTools] = useApplicationAccountState<UserMCPServer | null>(
    ownerId,
    null
  );
  // The list as the page narrows it — search, the state chips, the order — read from the
  // servers the API listed (nothing fetched again).
  const [criteria, setCriteria] = useApplicationAccountState<MCPServerListCriteria>(
    ownerId,
    ALL_SERVERS
  );
  const visible = visibleMCPServers(servers, criteria);
  // What each state chip keeps, for the words searched: the list's only count.
  const counts = {
    active: visibleMCPServers(servers, { ...criteria, state: 'active' }).length,
    inactive: visibleMCPServers(servers, { ...criteria, state: 'inactive' }).length,
  };
  const narrowed = criteria.q.trim() !== '' || criteria.state !== 'all';
  const listRef = useRef<HTMLDivElement>(null);
  const activeChipRef = useRef<HTMLButtonElement>(null);
  // A server switched off under « active » leaves the view: the keyboard goes to the chip
  // that emptied it, else the action clearing the filters, else the list itself.
  useFocusKeeper(listRef, {
    fallbacks: () => [
      criteria.state === 'active' ? activeChipRef.current : null,
      listRef.current?.querySelector<HTMLElement>('[data-reason="no-match"] button'),
      listRef.current,
    ],
  });

  // ADR-225 arbitrage F: a plugin's server leaves through the plugin
  // uninstall — the guard (not a disabled attribute) prevents the action and
  // explains where to go, so keyboard focus is never dropped.
  const requestDelete = useCallback(
    (server: UserMCPServer) => {
      if (server.plugin_id) {
        toast.info(t('settings.plugins.component_locked', { name: server.name }));
        return;
      }
      // A Composio server leaves through « MCP Composio », which tells Composio too.
      if (server.managed_by) {
        toast.info(t('settings.mcp.composio.managed_locked', { name: server.name }));
        return;
      }
      setDeletingServerId(server.id);
    },
    [t, toast, setDeletingServerId]
  );

  // Delete
  const handleDelete = useCallback(async () => {
    if (!deletingServerId) return;
    const acted = deletingServerId;
    try {
      await deleteServer(acted);
      toast.success(t('settings.mcp.server_deleted'));
      // A confirmation opened meanwhile for another server stays open: only this one is done.
      setDeletingServerId(current => (current === acted ? null : current));
    } catch (err) {
      toast.error(err instanceof Error ? err.message : t('common.error'));
    }
  }, [deletingServerId, deleteServer, t, toast, setDeletingServerId]);

  // Toggle
  const handleToggle = useCallback(
    async (server: UserMCPServer) => {
      try {
        await toggleServer(server.id);
      } catch (err) {
        toast.error(err instanceof Error ? err.message : t('common.error'));
      }
    },
    [toggleServer, t, toast]
  );

  // Test connection (from list view): the result opens what the server will do.
  const handleTestFromList = useCallback(
    async (server: UserMCPServer) => {
      setTestingServerId(server.id);
      try {
        const result = await testConnection(server.id);
        if (result) {
          setInspection({ server, test: result });
          if (result.success) {
            toast.success(t('settings.mcp.test_success', { count: result.tool_count }));
          } else {
            toast.error(mcpTestFailureMessage(result, t));
          }
        }
      } catch (err) {
        toast.error(err instanceof Error ? err.message : t('settings.mcp.test_failed'));
      } finally {
        setTestingServerId(null);
      }
    },
    [testConnection, t, toast, setTestingServerId, setInspection]
  );

  // OAuth
  const handleOAuth = useCallback(
    async (server: UserMCPServer) => {
      try {
        await initiateOAuth(server.id);
      } catch (err) {
        // The reason the API names, in the person's language; never the error's own text.
        toast.error(mcpOAuthFailureMessage(err, t));
      }
    },
    [initiateOAuth, t, toast]
  );

  // Disconnect OAuth
  const handleDisconnectOAuth = useCallback(
    async (server: UserMCPServer) => {
      try {
        await disconnectOAuth(server.id);
        toast.success(t('settings.mcp.oauth_disconnected'));
      } catch (err) {
        toast.error(err instanceof Error ? err.message : t('common.error'));
      }
    },
    [disconnectOAuth, t, toast]
  );

  return (
    <SettingsSection
      value="mcp-servers"
      title={t('settings.mcp.title')}
      description={t('settings.mcp.description')}
      icon={Server}
    >
      {/* What the servers inherit when they never chose (spec 2026-10-30 § 1). */}
      <div className="mb-6 border-b pb-6">
        <MCPConfirmationStrategy ownerId={ownerId} defaults={defaults} onSaved={refetch} t={t} />
      </div>

      <ServerListHeader
        listed={servers.length > 0}
        criteria={criteria}
        onCriteria={setCriteria}
        counts={counts}
        activeChipRef={activeChipRef}
        creation={
          <MCPServerCreation
            ownerId={ownerId}
            lng={lng}
            servers={servers}
            platforms={platforms}
            defaults={defaults}
            actions={mcp}
            onPlatformChanged={() => void refetch()}
            t={t}
          />
        }
        t={t}
      />

      {/* Loading */}
      {loading && servers.length === 0 && (
        <div className="flex justify-center py-8">
          <LoadingSpinner className="h-6 w-6" />
        </div>
      )}

      {/* Empty state */}
      {!loading && servers.length === 0 && (
        <div className="flex flex-col items-center justify-center py-8 text-center">
          <Plug className="h-10 w-10 text-muted-foreground mb-3" />
          <p className="text-sm text-muted-foreground">{t('settings.mcp.empty')}</p>
        </div>
      )}

      <div ref={listRef} tabIndex={-1} className="space-y-4 outline-none">
        {servers.length > 0 && visible.length === 0 && (
          <EmptyState
            variant="section"
            reason={narrowed ? 'no-match' : 'no-data'}
            icon={Plug}
            title={t('settings.mcp.list.no_matches')}
            description={t('settings.mcp.list.no_matches_hint')}
            action={{
              label: t('settings.mcp.list.clear'),
              onClick: () => setCriteria(ALL_SERVERS),
            }}
          />
        )}
        {/* Server list — two columns from `md`, like the knowledge spaces; each
          card holds at half width (see MCPServerCard). */}
        {visible.length > 0 && (
          <ul className="grid grid-cols-1 gap-3 md:grid-cols-2">
            {visible.map(server => (
              <MCPServerCard
                key={server.id}
                server={server}
                lng={lng}
                testing={testingServerId === server.id}
                disconnecting={disconnecting}
                onToggle={handleToggle}
                onTest={handleTestFromList}
                onInspect={server => setInspection({ server, test: null })}
                onTools={setToolsServer}
                onEdit={setEditingServer}
                onDelete={requestDelete}
                onConnectOAuth={handleOAuth}
                onDisconnectOAuth={handleDisconnectOAuth}
                onShare={
                  sharingEnabled
                    ? server =>
                        sharing.share({
                          kind: 'mcp',
                          id: server.id,
                          name: server.name,
                          blockedRecipientIds: blockedRecipients(server.shared_with),
                        })
                    : undefined
                }
              />
            ))}
          </ul>
        )}
      </div>

      <CapabilitySharingDialog sharing={sharing} ownerId={ownerId} enabled={sharingEnabled} />
      {editingServer && (
        <MCPServerFormDialog
          key={editingServer.id}
          server={editingServer}
          defaults={defaults}
          ownerId={ownerId}
          actions={mcp}
          onClose={() => setEditingServer(null)}
          t={t}
        />
      )}
      <ServerToolsDialogs
        toolsServer={toolsServer}
        composioTools={composioTools}
        composioOn={composioOn}
        ownerId={ownerId}
        onToolsServer={setToolsServer}
        onComposioTools={setComposioTools}
        onChanged={() => void refetch()}
        t={t}
      />
      {inspection && (
        <MCPServerBehaviorDialog
          key={inspection.server.id}
          inspection={inspection}
          ownerId={ownerId}
          onToolStateChanged={() => void refetch()}
          onClose={() => setInspection(null)}
          t={t}
        />
      )}

      <DeleteServerConfirm
        open={deletingServerId !== null}
        deleting={deleting}
        onConfirm={() => void handleDelete()}
        onClose={() => setDeletingServerId(null)}
        t={t}
      />
    </SettingsSection>
  );
}

/**
 * The search beside the ways to add a server; the order and the state filters on the line
 * below (owner request 2026-12-09), both shown once a server is listed. The creation keeps
 * its place whether the search shows or not: a dialog it holds open survives the first
 * server.
 */
function ServerListHeader({
  listed,
  criteria,
  onCriteria,
  counts,
  activeChipRef,
  creation,
  t,
}: {
  listed: boolean;
  criteria: MCPServerListCriteria;
  onCriteria: (criteria: MCPServerListCriteria) => void;
  counts: MCPServerStateCounts;
  activeChipRef: Ref<HTMLButtonElement>;
  creation: ReactNode;
  t: TFunction;
}) {
  return (
    <div className="mb-4 space-y-3">
      <div className="flex flex-col gap-3 sm:flex-row sm:flex-wrap sm:items-center">
        {listed && (
          <div className="min-w-0 sm:flex-1">
            <MCPServerListSearch value={criteria} onChange={onCriteria} t={t} />
          </div>
        )}
        <div className="sm:ml-auto">{creation}</div>
      </div>
      {listed && (
        <MCPServerListFilters
          value={criteria}
          onChange={onCriteria}
          counts={counts}
          activeChipRef={activeChipRef}
          t={t}
        />
      )}
    </div>
  );
}

/**
 * Which tools of a server LIA may call (owner request 2026-12-09), and a Composio server's
 * picker opened from there — offered only while the operator's switch is on and the
 * platform is usable.
 */
function ServerToolsDialogs({
  toolsServer,
  composioTools,
  composioOn,
  ownerId,
  onToolsServer,
  onComposioTools,
  onChanged,
  t,
}: {
  toolsServer: UserMCPServer | null;
  composioTools: UserMCPServer | null;
  composioOn: boolean;
  ownerId: string | undefined;
  onToolsServer: (server: UserMCPServer | null) => void;
  onComposioTools: (server: UserMCPServer | null) => void;
  onChanged: () => void;
  t: TFunction;
}) {
  const picker = (server: UserMCPServer) =>
    composioOn && server.managed_by === 'composio' && server.platform_available
      ? () => {
          onComposioTools(server);
          onToolsServer(null);
        }
      : undefined;
  return (
    <>
      {toolsServer && (
        <MCPServerToolsDialog
          key={toolsServer.id}
          server={toolsServer}
          ownerId={ownerId}
          onToolStateChanged={onChanged}
          onChooseComposioTools={picker(toolsServer)}
          onClose={() => onToolsServer(null)}
          t={t}
        />
      )}
      {composioOn && composioTools && (
        <ComposioToolsDialog
          key={composioTools.id}
          serverId={composioTools.id}
          name={composioTools.name}
          ownerId={ownerId}
          onSaved={() => {
            onComposioTools(null);
            onChanged();
          }}
          onClose={() => onComposioTools(null)}
          t={t}
        />
      )}
    </>
  );
}

/** Deleting a server asks first; the confirm is busy, never disabled, while it runs. */
function DeleteServerConfirm({
  open,
  deleting,
  onConfirm,
  onClose,
  t,
}: {
  open: boolean;
  deleting: boolean;
  onConfirm: () => void;
  onClose: () => void;
  t: TFunction;
}) {
  return (
    <AlertDialog open={open} onOpenChange={next => !next && onClose()}>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>{t('settings.mcp.confirm_delete_title')}</AlertDialogTitle>
          <AlertDialogDescription>
            {t('settings.mcp.confirm_delete_description')}
          </AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel>{t('common.cancel')}</AlertDialogCancel>
          <AlertDialogAction
            // Busy, never disabled: the focused confirm keeps the keyboard, the guard refuses.
            aria-disabled={deleting || undefined}
            onClick={event => {
              if (deleting) {
                event.preventDefault();
                return;
              }
              onConfirm();
            }}
            variant="destructive"
          >
            {deleting && <LoadingSpinner className="mr-2 h-4 w-4" />}
            {t('common.delete')}
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}
