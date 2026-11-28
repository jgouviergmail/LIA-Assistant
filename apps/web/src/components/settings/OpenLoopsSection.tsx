'use client';

/**
 * OpenLoopsSection — consult/close view of the commitments ledger
 * (UXR Lot 7, B5; ADR-139). Settings surface (arbitration 4a), grouped by
 * direction, one-tap actions:
 *
 * - Fait → POST close {action: done} (closed_reason=api);
 * - Relancer → chat prefilled with the existing direction-aware intent
 *   (QW-9 `?draft=` — never auto-sent);
 * - Plus d'actualité → POST close {action: dismissed};
 * - Modifier → PATCH the subject/deadline the extractor got wrong
 *   (2026-08-02) — correcting is not creating, so the ledger stays
 *   automatic while ceasing to be wrong.
 *
 * No source column (arbitration 5a — single-conversation model) and no
 * manual creation (the ledger's value is being automatic). Renders nothing
 * when the instance flag is off or the surface is unavailable.
 */

import { Check, CircleSlash, ListTodo, Pencil, Send } from '@/lib/icons';
import { useState } from 'react';
import { toast } from 'sonner';

import { CommitmentEditor } from '@/components/commitments/CommitmentEditor';
import { RetryButton } from '@/components/ui/retry-button';
import { RowActions } from '@/components/ui/row-actions';
import { Card } from '@/components/ui/card';
import { SettingsSection } from '@/components/settings/SettingsSection';
import { haptic } from '@/lib/haptics';
import { useAppConfig } from '@/hooks/useAppConfig';
import { capabilityAvailable } from '@/lib/capability-availability';
import {
  daysOpen,
  groupLoops,
  useOpenLoops,
  type OpenLoop,
  type OpenLoopPatch,
} from '@/hooks/useOpenLoops';
import { useTranslation } from '@/i18n/client';
import { chatDraftHref } from '@/lib/chat-href';
import { openChatDeepLink } from '@/lib/chat-deep-link';
import type { Language } from '@/i18n/settings';
import type { BaseSettingsProps } from '@/types/settings';

export function OpenLoopsSection({ lng }: BaseSettingsProps) {
  const { t } = useTranslation(lng);
  const { config } = useAppConfig();
  const flagOn = capabilityAvailable(config, 'open_loops');
  const { loops, loading, refreshing, unavailable, loadError, refetch, close, update } =
    useOpenLoops(flagOn);

  if (!flagOn || unavailable) return null;

  const groups = groupLoops(loops);

  const content = (
    <div className="space-y-4">
      {loadError ? (
        // Transient failure (network, 5xx) — same retry affordance as the
        // sibling settings sections, never a silently vanished feature.
        <div className="flex items-center gap-3">
          <p className="text-sm text-muted-foreground">{t('common.error')}</p>
          {/* Room on the right for the spinner its read shows. */}
          <RetryButton
            variant="link"
            className="h-auto p-0 pr-3"
            busy={loading || refreshing}
            onRetry={refetch}
          >
            {t('common.retry')}
          </RetryButton>
        </div>
      ) : loops.length === 0 ? (
        <p className="text-sm italic text-muted-foreground">{t('settings.open_loops.empty')}</p>
      ) : (
        <>
          <LoopGroup
            titleKey="settings.open_loops.owed_title"
            loops={groups.owed}
            lng={lng}
            close={close}
            update={update}
          />
          <LoopGroup
            titleKey="settings.open_loops.waiting_title"
            loops={groups.waiting}
            lng={lng}
            close={close}
            update={update}
          />
        </>
      )}
    </div>
  );

  return (
    <SettingsSection
      value="open-loops"
      title={t('settings.open_loops.title')}
      description={t('settings.open_loops.description')}
      icon={ListTodo}
    >
      {content}
    </SettingsSection>
  );
}

function LoopGroup({
  titleKey,
  loops,
  lng,
  close,
  update,
}: {
  titleKey: string;
  loops: OpenLoop[];
  lng: Language;
  close: (id: string, action: 'done' | 'dismissed') => Promise<boolean>;
  update: (id: string, patch: OpenLoopPatch) => Promise<boolean>;
}) {
  const { t, i18n } = useTranslation(lng);
  // Hooks BEFORE any early return: a group that empties would otherwise change
  // the hook order between renders (react-hooks/rules-of-hooks).
  // One row at a time: two open editors would compete for the same list.
  const [editingId, setEditingId] = useState<string | null>(null);
  const [savingId, setSavingId] = useState<string | null>(null);

  const handleClose = async (loop: OpenLoop, action: 'done' | 'dismissed') => {
    const ok = await close(loop.id, action);
    // Confirmed only once the server accepted: a buzz on the optimistic press
    // would acknowledge something that may still fail.
    if (ok) haptic('confirm');
    else toast.error(t('common.error'));
  };

  if (loops.length === 0) return null;

  const handleSave = async (loop: OpenLoop, patch: OpenLoopPatch) => {
    setSavingId(loop.id);
    const ok = await update(loop.id, patch);
    setSavingId(null);
    if (!ok) {
      toast.error(t('common.error'));
      return;
    }
    setEditingId(null);
    toast.success(t('settings.open_loops.edit_saved'));
  };

  const relaunch = (loop: OpenLoop) => {
    const intent = t(
      loop.direction === 'waiting_on_other'
        ? 'dashboard.briefing.intents.loop_waiting'
        : 'dashboard.briefing.intents.loop_owed',
      { subject: loop.subject }
    );
    openChatDeepLink(chatDraftHref(lng, intent));
  };

  return (
    <Card surface="nested" variant="flat" className="space-y-2 p-3">
      <p className="text-xs font-semibold uppercase tracking-wide text-muted-foreground mb-1">
        {t(titleKey)}
      </p>
      <ul className="space-y-1" role="list">
        {loops.map(loop => (
          <li key={loop.id}>
            <Card
              surface="primary"
              variant="flat"
              className="flex items-center gap-2 border-border px-3 py-2"
            >
              {editingId === loop.id ? (
                <div className="min-w-0 flex-1">
                  <CommitmentEditor
                    lng={lng}
                    subject={loop.subject}
                    dueHint={loop.due_hint ?? null}
                    saving={savingId === loop.id}
                    onCancel={() => setEditingId(null)}
                    onSave={patch => void handleSave(loop, patch)}
                  />
                </div>
              ) : (
                <>
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-sm font-medium" title={loop.subject}>
                      {loop.subject}
                    </p>
                    <p className="text-px-11 text-muted-foreground">
                      {loop.counterparty ? `${loop.counterparty} · ` : ''}
                      {loop.due_hint
                        ? new Intl.DateTimeFormat(i18n.language, {
                            day: '2-digit',
                            month: 'short',
                          }).format(new Date(loop.due_hint)) + ' · '
                        : ''}
                      {t('dashboard.briefing.cards.for_you.days_open', {
                        count: daysOpen(loop.created_at, new Date()),
                      })}
                    </p>
                  </div>
                  {/* ADR-208 (owner request 2026-08-05): the ONE row-action
                    grammar — ghost icons from `sm` up, a right-aligned named
                    "⋮" menu on phones, like the interests rows. The four
                    hand-rolled bordered buttons (with their raw green/orange
                    hover codes) predated the pattern and crowded a 390px row. */}
                  <RowActions
                    menuLabel={t('common.actions_for', { name: loop.subject })}
                    actions={[
                      {
                        key: 'edit',
                        label: t('settings.open_loops.edit_label'),
                        icon: Pencil,
                        onSelect: () => setEditingId(loop.id),
                      },
                      {
                        key: 'done',
                        label: t('settings.open_loops.done_label'),
                        icon: Check,
                        onSelect: () => void handleClose(loop, 'done'),
                      },
                      {
                        key: 'relaunch',
                        label: t('settings.open_loops.relaunch_label'),
                        icon: Send,
                        onSelect: () => relaunch(loop),
                      },
                      {
                        key: 'dismiss',
                        label: t('settings.open_loops.dismiss_label'),
                        icon: CircleSlash,
                        onSelect: () => void handleClose(loop, 'dismissed'),
                      },
                    ]}
                  />
                </>
              )}
            </Card>
          </li>
        ))}
      </ul>
    </Card>
  );
}
