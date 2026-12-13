'use client';

import { useId, useState } from 'react';
import type { TFunction } from 'i18next';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Checkbox } from '@/components/ui/checkbox';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { LoadingSpinner } from '@/components/ui/loading-spinner';
import { RetryButton } from '@/components/ui/retry-button';
import { useApplicationAccountToast } from '@/hooks/useApplicationAccountToast';
import { useComposioActions, useComposioTools } from '@/hooks/useComposio';
import { composioFailureMessage, type ComposioTools } from '@/lib/composio';
import { Wrench } from '@/lib/icons';

const PREFIX = 'settings.mcp.composio';

interface Props {
  serverId: string;
  /** The toolkit's name (the title). */
  name: string;
  ownerId: string | undefined;
  onSaved: () => void;
  onClose: () => void;
  t: TFunction;
}

/**
 * Which tools of a Composio toolkit its server exposes to LIA: one box each, the tools
 * that only read badged, at most the server's cap. Saved, the server's session exposes
 * exactly these and its catalogue is read again (the person's own change, never told as
 * « the server changed its contract »). Mount it only while open.
 */
export function ComposioToolsDialog({ serverId, name, ownerId, onSaved, onClose, t }: Props) {
  const tools = useComposioTools(serverId);
  return (
    <Dialog open onOpenChange={open => !open && onClose()}>
      <DialogContent className="max-h-[90dvh] overflow-y-auto sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <Wrench className="h-5 w-5 text-primary" aria-hidden="true" />
            {t(`${PREFIX}.tools_title`, { name })}
          </DialogTitle>
          <DialogDescription>
            {t(`${PREFIX}.tools_description`, { cap: tools.data?.cap ?? 0 })}
          </DialogDescription>
        </DialogHeader>
        {tools.data ? (
          // Keyed by the answer: a re-read starts the choice from what the server exposes.
          <ToolChoice
            key={tools.data.tools.map(tool => `${tool.slug}:${tool.exposed}`).join(',')}
            serverId={serverId}
            name={name}
            ownerId={ownerId}
            answer={tools.data}
            onSaved={onSaved}
            onClose={onClose}
            t={t}
          />
        ) : tools.loading ? (
          <div className="flex justify-center py-8">
            <LoadingSpinner className="h-6 w-6" />
          </div>
        ) : (
          <div role="alert" className="space-y-3 py-4 text-sm">
            <p>{composioFailureMessage(tools.error, t)}</p>
            <RetryButton busy={tools.refreshing} onRetry={() => void tools.refetch()}>
              {t('common.retry')}
            </RetryButton>
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}

function ToolChoice({
  serverId,
  name,
  ownerId,
  answer,
  onSaved,
  onClose,
  t,
}: Omit<Props, 'serverId' | 'name'> & {
  serverId: string;
  name: string;
  answer: ComposioTools;
}) {
  const id = useId();
  const actions = useComposioActions();
  const toast = useApplicationAccountToast(ownerId);
  const [chosen, setChosen] = useState<ReadonlySet<string>>(
    () => new Set(answer.tools.filter(tool => tool.exposed).map(tool => tool.slug))
  );
  const [saving, setSaving] = useState(false);
  const overCap = chosen.size > answer.cap;
  const refused = chosen.size === 0 || overCap;

  const toggle = (slug: string) =>
    setChosen(current => {
      const next = new Set(current);
      if (next.has(slug)) next.delete(slug);
      else next.add(slug);
      return next;
    });
  const save = async () => {
    if (saving || refused) return;
    setSaving(true);
    try {
      // The picker's order is the toolkit's.
      await actions.chooseTools(
        serverId,
        answer.tools.filter(tool => chosen.has(tool.slug)).map(tool => tool.slug)
      );
      toast.success(t(`${PREFIX}.tools_saved`, { name }));
      onSaved();
    } catch (error) {
      toast.error(composioFailureMessage(error, t));
    } finally {
      setSaving(false);
    }
  };

  return (
    <>
      <p id={`${id}-count`} role="status" className="text-sm text-muted-foreground">
        {t(`${PREFIX}.tools_selected`, { count: chosen.size, cap: answer.cap })}
        {overCap && (
          <span className="ml-2 text-destructive">
            {t(`${PREFIX}.tools_over_cap`, { cap: answer.cap })}
          </span>
        )}
        {chosen.size === 0 && (
          <span className="ml-2 text-destructive">{t(`${PREFIX}.tools_none`)}</span>
        )}
      </p>
      <ul className="space-y-2" aria-describedby={`${id}-count`}>
        {answer.tools.map(tool => (
          <li key={tool.slug} className="flex items-start gap-3 rounded-lg border p-3">
            <Checkbox
              id={`${id}-${tool.slug}`}
              checked={chosen.has(tool.slug)}
              onChange={() => toggle(tool.slug)}
              aria-describedby={`${id}-${tool.slug}-about`}
              className="mt-0.5"
            />
            <div className="min-w-0 flex-1">
              <label
                htmlFor={`${id}-${tool.slug}`}
                className="block break-words text-sm font-medium"
              >
                {tool.name}
              </label>
              <p
                id={`${id}-${tool.slug}-about`}
                lang="en"
                className="line-clamp-2 text-xs text-muted-foreground"
              >
                {tool.description}
              </p>
            </div>
            {tool.read_only && (
              <Badge variant="default" className="shrink-0 text-xs">
                {t(`${PREFIX}.tools_read_only`)}
              </Badge>
            )}
          </li>
        ))}
      </ul>
      <DialogFooter>
        <Button variant="outline" onClick={onClose}>
          {t('common.cancel')}
        </Button>
        <Button isLoading={saving} aria-disabled={refused || undefined} onClick={() => void save()}>
          {t(`${PREFIX}.tools_save`)}
        </Button>
      </DialogFooter>
    </>
  );
}
