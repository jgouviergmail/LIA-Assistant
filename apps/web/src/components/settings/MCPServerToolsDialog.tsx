'use client';

import type { TFunction } from 'i18next';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { Skeleton } from '@/components/ui/skeleton';
import { Switch } from '@/components/ui/switch';
import { useMCPServerBehavior } from '@/hooks/useMCPServerBehavior';
import { useMCPToolStateFlow } from '@/hooks/useMCPToolStateFlow';
import type { UserMCPServer } from '@/hooks/useUserMCPServers';
import { Wrench } from '@/lib/icons';
import { toolsCommon, type MCPToolBehavior } from '@/lib/mcp-behavior';
import { cn } from '@/lib/utils';
import { MCPToolBulkActions } from './MCPToolBulkActions';
import { ToolDisplayName } from './ToolDisplayName';

const PREFIX = 'settings.mcp.tools';

interface Props {
  server: Pick<UserMCPServer, 'id' | 'name' | 'managed_by'>;
  /** The account the switches belong to. */
  ownerId: string | undefined;
  /** Told once a tool was switched off or back on: the list re-reads its counts. */
  onToolStateChanged: () => void;
  /** A Composio server's own picker: which tools its session offers at all (ADR-413). */
  onChooseComposioTools?: () => void;
  onClose: () => void;
  t: TFunction;
}

function ToolSwitchRow({
  tool,
  busy,
  onEnabled,
  t,
}: {
  tool: MCPToolBehavior;
  busy: boolean;
  onEnabled: (enabled: boolean) => void;
  t: TFunction;
}) {
  return (
    <li className="space-y-1.5 rounded-lg border bg-background p-3">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0 space-y-1">
          <p
            className={cn(
              'break-words text-sm font-medium',
              !tool.enabled && 'text-muted-foreground'
            )}
          >
            <ToolDisplayName title={tool.title} name={tool.tool_name} />
          </p>
          {/* Grey says inactive (charter): offered to no run, in any mode. */}
          {!tool.enabled && (
            <Badge size="sm" variant="secondary">
              {t('settings.mcp.behavior.tool_state.off')}
            </Badge>
          )}
        </div>
        <div className="flex shrink-0 items-center gap-2">
          {/* What the switch decides, said beside it; its name says which tool. */}
          <span aria-hidden="true" className="text-xs text-muted-foreground">
            {t(`${PREFIX}.use`)}
          </span>
          <Switch
            checked={tool.enabled}
            busy={busy}
            onCheckedChange={onEnabled}
            aria-label={t('settings.mcp.behavior.tool_state.label', {
              name: tool.title ?? tool.tool_name,
            })}
          />
        </div>
      </div>
      {tool.description && (
        <p className="line-clamp-2 break-words text-xs text-muted-foreground">{tool.description}</p>
      )}
    </li>
  );
}

/**
 * Which tools of a saved server LIA may call (owner request 2026-12-09, ADR-413).
 *
 * One question per tool — may LIA call it? — answered by a switch the person reads
 * beside its words: a tool switched off is offered to no run, in any mode, until it is
 * switched back on, whatever the server later lists. The same switch stands in « What it
 * will do » among the confirmations; here it stands alone, where a person looks for a
 * server's tools. A Composio server also opens its picker from here: which tools its
 * session offers at all. Mount it only while open.
 */
export function MCPServerToolsDialog({
  server,
  ownerId,
  onToolStateChanged,
  onChooseComposioTools,
  onClose,
  t,
}: Props) {
  const { behavior, loading, error, refetch } = useMCPServerBehavior(server.id);
  const states = useMCPToolStateFlow(
    server.id,
    ownerId,
    () => {
      void refetch();
      onToolStateChanged();
    },
    t
  );
  const tools = behavior?.tools ?? [];
  const off = tools.filter(tool => !tool.enabled).length;

  return (
    <Dialog open onOpenChange={open => !open && onClose()}>
      <DialogContent className="max-h-[85dvh] overflow-y-auto sm:max-w-[560px]">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <Wrench className="h-5 w-5 shrink-0 text-primary" aria-hidden="true" />
            {t(`${PREFIX}.title`, { name: server.name })}
          </DialogTitle>
          <DialogDescription>{t(`${PREFIX}.description`)}</DialogDescription>
        </DialogHeader>
        <div className="min-w-0 space-y-3" aria-busy={states.busyTool !== null || states.busyAll}>
          {!behavior && loading && (
            <div className="space-y-2">
              <Skeleton className="h-14 w-full" label={t('settings.mcp.behavior.loading')} />
              <Skeleton className="h-14 w-full" />
            </div>
          )}
          {!behavior && !loading && error && (
            <p className="text-sm text-muted-foreground">
              {t('settings.mcp.behavior.load_failed')}
            </p>
          )}
          {behavior && tools.length === 0 && (
            <p className="text-sm text-muted-foreground">{t(`${PREFIX}.empty`)}</p>
          )}
          {tools.length > 0 && (
            <>
              <p role="status" className="text-sm text-muted-foreground">
                {t(`${PREFIX}.summary`, { off, count: tools.length })}
              </p>
              {/* Every tool at once (owner request 2026-12-18): one request, whole or not. */}
              <MCPToolBulkActions
                common={toolsCommon(tools)}
                onAllEnabled={enabled =>
                  states.setAll(
                    tools.map(tool => tool.tool_name),
                    enabled
                  )
                }
                busy={states.busyAll}
                t={t}
              />
              <ul className="space-y-2">
                {tools.map(tool => (
                  <ToolSwitchRow
                    key={tool.tool_name}
                    tool={tool}
                    busy={states.busyTool === tool.tool_name}
                    onEnabled={enabled => void states.toggle(tool.tool_name, enabled)}
                    t={t}
                  />
                ))}
              </ul>
            </>
          )}
        </div>
        <DialogFooter>
          {onChooseComposioTools && (
            <Button variant="outline" onClick={onChooseComposioTools}>
              {t(`${PREFIX}.composio`)}
            </Button>
          )}
          <Button variant="outline" onClick={onClose}>
            {t('common.close')}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
