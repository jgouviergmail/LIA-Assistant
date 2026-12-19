'use client';

/**
 * One configured MCP server, as a card of the two-column settings grid.
 *
 * The list used to stack full-width rows whose actions were revealed by hover
 * (invisible to a keyboard user), whose card was a tap-anywhere handler gated
 * on `window.innerWidth`, and whose phone path was a dialog of its own — the
 * three patterns ADR-208 retired in favour of `RowActions`. The server's
 * DESCRIPTION — the text the router reads to decide when the server is worth
 * calling — was only visible inside the edit form; it now leads the card,
 * clamped to three lines with the whole text one tap away.
 *
 * The card must hold at HALF width (two columns from `md`, like the knowledge
 * spaces): the name truncates against the switch alone, the badges wrap on a
 * line of their own, the URL truncates (full text in `title`), and the row
 * actions sit in the footer where they never compete with the name.
 */

import { ExpandableDescription } from '@/components/ui/expandable-description';
import { focusKeyProps } from '@/hooks/useFocusKeeper';
import type { TFunction } from 'i18next';
import {
  AlertTriangle,
  CircleOff,
  Info,
  Pencil,
  Plug,
  ScanSearch,
  Trash2,
  Unplug,
  Wrench,
  Zap,
  Send,
} from '@/lib/icons';
import { CapabilityProvenance } from '@/components/peers/CapabilityProvenance';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { RowActions, type RowAction } from '@/components/ui/row-actions';
import { Switch } from '@/components/ui/switch';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import type { UserMCPAuthType, UserMCPServer } from '@/hooks/useUserMCPServers';
import { formatInstant } from '@/lib/format-instant';
import { lifecycleTone, type BadgeTone } from '@/lib/status-tone';
import { MCPServerBehaviorView } from './MCPServerBehaviorView';
import { MCPServerIcon } from './MCPServerIcon';

/**
 * Whether the card shows its state at all: only a server switched on that is not working
 * (an error, an authorization to give, never connected). Connected or switched off, the
 * card's switch already says it (owner request 2026-12-09).
 */
function stateNeedsSaying(server: UserMCPServer): boolean {
  return server.is_enabled && server.status !== 'active';
}

/**
 * Tone of a server's state pill, from the shared lifecycle table: `error` and
 * `auth_required` look the same here as on scheduled actions, Drive sources, documents
 * and calls.
 */
function getStatusBadgeVariant(server: UserMCPServer): BadgeTone {
  return lifecycleTone(server.status);
}

function getStatusLabel(server: UserMCPServer, t: TFunction): string {
  switch (server.status) {
    case 'error':
      return t('settings.mcp.status_error');
    case 'auth_required':
      return t('settings.mcp.status_auth_required');
    case 'inactive':
      return t('settings.mcp.status_inactive');
    default:
      return server.status;
  }
}

function getAuthTypeLabel(authType: UserMCPAuthType, t: TFunction): string {
  switch (authType) {
    case 'none':
      return t('settings.mcp.auth_none');
    case 'api_key':
      return t('settings.mcp.auth_api_key');
    case 'bearer':
      return t('settings.mcp.auth_bearer');
    case 'oauth2':
      return t('settings.mcp.auth_oauth2');
    case 'managed':
      return t('settings.mcp.auth_managed');
    default:
      return authType;
  }
}

export interface MCPServerCardProps {
  server: UserMCPServer;
  lng: Language;
  /** True while THIS server's connection test runs. */
  testing: boolean;
  disconnecting: boolean;
  onToggle: (server: UserMCPServer) => void;
  onTest: (server: UserMCPServer) => void;
  /** Opens what the server will do (spec 2026-10-30 § 4). */
  onInspect: (server: UserMCPServer) => void;
  /** Opens which of its tools LIA may call (owner request 2026-12-09). */
  onTools: (server: UserMCPServer) => void;
  onEdit: (server: UserMCPServer) => void;
  onDelete: (server: UserMCPServer) => void;
  onConnectOAuth: (server: UserMCPServer) => void;
  onDisconnectOAuth: (server: UserMCPServer) => void;
  onShare?: (server: UserMCPServer) => void;
}

/**
 * The OAuth call to action the server's state asks for, or nothing.
 *
 * An OAuth server that is not working (`auth_required`, or `error`, whatever caused it)
 * always offers its authorization: it is the one remedy the card can give, and a server
 * left in `error` without it had no way back but deleting it (2026-11-13).
 */
function OAuthAction({
  server,
  t,
  disconnecting,
  onConnectOAuth,
  onDisconnectOAuth,
}: Pick<MCPServerCardProps, 'server' | 'disconnecting' | 'onConnectOAuth' | 'onDisconnectOAuth'> & {
  t: TFunction;
}) {
  if (server.auth_type !== 'oauth2') return null;
  if (server.status === 'auth_required' || server.status === 'error') {
    return (
      <Button size="sm" variant="outline" onClick={() => onConnectOAuth(server)}>
        <Plug className="mr-1 h-3.5 w-3.5" aria-hidden="true" />
        {t('settings.mcp.connect_oauth')}
      </Button>
    );
  }
  if (server.status === 'active') {
    return (
      // `aria-disabled` + guard, not `disabled`: the control holds the focus
      // the click just gave it, and `disabled` would blur it to `<body>`.
      <Button
        size="sm"
        variant="outline"
        aria-disabled={disconnecting || undefined}
        onClick={() => {
          if (!disconnecting) onDisconnectOAuth(server);
        }}
      >
        <Unplug className="mr-1 h-3.5 w-3.5" aria-hidden="true" />
        {t('settings.mcp.disconnect_oauth')}
      </Button>
    );
  }
  return null;
}

/** Secondary facts: authentication, tool count, last connection, last use, last error. */
function ServerFacts({ server, lng, t }: { server: UserMCPServer; lng: Language; t: TFunction }) {
  return (
    <div className="space-y-1 text-xs text-muted-foreground">
      {/* The URL has no break opportunity: truncated, whole in `title`. A platform's
          server shows none: its address is the platform's session, never the person's. */}
      {!server.managed_by && (
        <p className="truncate" title={server.url}>
          {server.url}
        </p>
      )}
      <p className="flex flex-wrap gap-x-2 gap-y-0.5">
        {/* Named, never bare: « Aucune » alone said nothing about what it was. */}
        <span>
          {t('settings.mcp.field_auth_type')}
          {t('common.label_separator')}
          {getAuthTypeLabel(server.auth_type, t)}
        </span>
        {server.tool_count > 0 && (
          <span>· {t('settings.mcp.tools_count', { count: server.tool_count })}</span>
        )}
      </p>
      {server.last_connected_at && (
        <p>
          {t('settings.mcp.last_connected', {
            date: formatInstant(server.last_connected_at, lng, 'short'),
          })}
        </p>
      )}
      {/* What the « last used » order reads (owner request 2026-12-18): said when known. */}
      {server.last_used_at && (
        <p>
          {t('settings.mcp.last_used', {
            date: formatInstant(server.last_used_at, lng, 'short'),
          })}
        </p>
      )}
      {server.last_error && (
        <div className="flex items-start gap-1.5 text-destructive">
          <AlertTriangle className="mt-0.5 h-3 w-3 shrink-0" aria-hidden="true" />
          <span className="line-clamp-2 break-words" title={server.last_error}>
            {server.last_error}
          </span>
        </div>
      )}
    </div>
  );
}

/**
 * The card's acts, in the owner's reading order (2026-12-09): share (when offered), test,
 * tools, edit, what it will do, delete. A platform's server is never shared: its key is
 * the person's (ADR-413).
 */
function cardActions(props: MCPServerCardProps, t: TFunction): RowAction[] {
  const { server, testing, onShare } = props;
  const share: RowAction[] =
    onShare && !server.managed_by
      ? [
          {
            key: 'share',
            label: t('settings.capability_share.action', { name: server.name }),
            icon: Send,
            onSelect: () => onShare(server),
          },
        ]
      : [];
  return [
    ...share,
    {
      key: 'test',
      label: t('settings.mcp.test_connection'),
      icon: Zap,
      onSelect: () => props.onTest(server),
      loading: testing,
    },
    {
      key: 'tools',
      label: t('settings.mcp.tools.action'),
      icon: Wrench,
      onSelect: () => props.onTools(server),
    },
    { key: 'edit', label: t('common.edit'), icon: Pencil, onSelect: () => props.onEdit(server) },
    {
      key: 'behavior',
      label: t('settings.mcp.behavior.action'),
      icon: ScanSearch,
      onSelect: () => props.onInspect(server),
    },
    {
      key: 'delete',
      label: t('common.delete'),
      icon: Trash2,
      tone: 'destructive',
      onSelect: () => props.onDelete(server),
    },
  ];
}

/** Where the server comes from, then a state only when it asks for a fix, then its name. */
function ServerTitle({ server, t }: { server: UserMCPServer; t: TFunction }) {
  return (
    <div className="flex flex-wrap items-center gap-2">
      {server.managed_by === 'composio' && (
        <Badge variant="default">{t('settings.mcp.composio.badge')}</Badge>
      )}
      {server.plugin_id && <Badge variant="outline">{t('settings.plugins.via_plugin')}</Badge>}
      {stateNeedsSaying(server) && (
        <Badge variant={getStatusBadgeVariant(server)}>{getStatusLabel(server, t)}</Badge>
      )}
      <h4 className="min-w-0 break-words font-medium leading-8" title={server.name}>
        {server.name}
      </h4>
    </div>
  );
}

export function MCPServerCard(props: MCPServerCardProps) {
  const { server, lng, onToggle } = props;
  const { t } = useTranslation(lng);
  // A copy received from a connection arrives off: until it is switched on, its card
  // shows what it would do, so it is activated knowing that (spec 2026-10-30 D3).
  const receivedAndOff = Boolean(server.shared_origin) && !server.is_enabled;
  const actions = cardActions(props, t);

  return (
    <li className="flex h-full min-w-0 flex-col gap-3 rounded-surface border bg-background p-4">
      <div className="flex items-start gap-3">
        <MCPServerIcon server={server} />
        <div className="min-w-0 flex-1 space-y-1.5">
          <ServerTitle server={server} t={t} />
        </div>
        <Switch
          className="mt-1.5 shrink-0"
          checked={server.is_enabled}
          disabled={!server.is_enabled && server.status !== 'active'}
          onCheckedChange={() => onToggle(server)}
          aria-label={t('settings.mcp.toggle_server', { name: server.name })}
          {...focusKeyProps('switch', server.id)}
        />
      </div>

      {server.domain_description && <ExpandableDescription text={server.domain_description} />}
      {!server.is_enabled && server.status !== 'active' && (
        <p className="text-xs text-foreground/80">{t('settings.capability_share.readiness')}</p>
      )}
      {(server.disabled_tool_count ?? 0) > 0 && (
        <p className="flex items-start gap-1.5 text-xs text-muted-foreground">
          <CircleOff className="mt-0.5 h-3 w-3 shrink-0" aria-hidden="true" />
          <span>
            {t('settings.mcp.behavior.disabled_on_card', { count: server.disabled_tool_count })}
          </span>
        </p>
      )}
      {server.suspended_tool_choices > 0 && (
        <p className="flex items-start gap-1.5 text-xs text-warning">
          <AlertTriangle className="mt-0.5 h-3 w-3 shrink-0" aria-hidden="true" />
          <span>
            {t('settings.mcp.behavior.suspended_on_card', {
              count: server.suspended_tool_choices,
            })}
          </span>
        </p>
      )}
      {/* An authorization server that answers on another host is followed, and said
          (owner request 2026-11-18): the person reads which host their sign-in goes through. */}
      {(server.oauth_redirections ?? []).map(redirection => (
        <p
          key={`${redirection.asked_host}>${redirection.contacted_host}`}
          role="note"
          className="flex items-start gap-1.5 text-xs text-foreground/80"
        >
          <Info className="mt-0.5 h-3 w-3 shrink-0 text-primary" aria-hidden="true" />
          <span className="min-w-0 break-words">
            {t('settings.mcp.oauth_redirection', {
              asked: redirection.asked_host,
              contacted: redirection.contacted_host,
            })}
          </span>
        </p>
      ))}
      {receivedAndOff && <MCPServerBehaviorView serverId={server.id} t={t} />}

      {/* `mt-auto`: in a grid row the footers line up whatever each card holds. */}
      <div className="mt-auto space-y-3 border-t pt-3">
        {/* Who it came from, whom it went to: under the rule (owner request 2026-10-24). */}
        <CapabilityProvenance
          origin={server.shared_origin}
          sharedWith={server.shared_with}
          lng={lng}
        />
        <ServerFacts server={server} lng={lng} t={t} />
        <div className="flex flex-wrap items-center justify-between gap-2">
          <OAuthAction
            server={server}
            t={t}
            disconnecting={props.disconnecting}
            onConnectOAuth={props.onConnectOAuth}
            onDisconnectOAuth={props.onDisconnectOAuth}
          />
          <RowActions
            className="ml-auto"
            actions={actions}
            menuLabel={t('common.actions_for', { name: server.name })}
          />
        </div>
      </div>
    </li>
  );
}
