'use client';
import { createContext, useContext, useEffect, useRef, useState } from 'react';
import { Trash2 } from '@/lib/icons';
import { useTranslation } from 'react-i18next';
import { Button } from '@/components/ui/button';
import { civilDateInstant } from '@/lib/civil-date-instant';
import { cn } from '@/lib/utils';

export type SmsEraseScope =
  | { message_ids: [string] }
  | { sender_id: string }
  | { from_ts: string; to_ts: string };
interface SmsErasureActions {
  busy: boolean;
  /** One message is erased at once, and settles when it was; a group is reviewed first. */
  request: (scope: SmsEraseScope) => void | Promise<unknown>;
}
const SmsErasureContext = createContext<SmsErasureActions | undefined>(undefined);
export const SmsErasureProvider = SmsErasureContext.Provider;

/** Whether the page erases a message from its row (its button, its slide). */
export function useSmsErasureOffered(): boolean {
  return useContext(SmsErasureContext) !== undefined;
}

/**
 * How a message's row erases it when a finger slides it aside (owner, 2026-12-05): the act of its
 * erase button, where the page offers one, none elsewhere or while an erasure is on its way.
 *
 * @param messageId - The message the row shows.
 * @param erasable - Whether its button is offered (a sent SMS being handed over is not).
 * @returns The act, or null: the row does not slide.
 */
export function useSmsMessageSlide(
  messageId: string,
  erasable: boolean
): (() => void | Promise<unknown>) | null {
  const actions = useContext(SmsErasureContext);
  if (!actions || !erasable || actions.busy) return null;
  return () => actions.request({ message_ids: [messageId] });
}

/** Only personal settings supplies the existing server-scoped mutation flow. */
export function SmsEraseButton({
  kind,
  target,
  scope,
  className,
}: {
  kind: 'message' | 'sender' | 'day';
  target: string;
  scope: () => SmsEraseScope;
  /** Placement within the caller's layout; the control itself stays the same. */
  className?: string;
}) {
  const actions = useContext(SmsErasureContext);
  const { t } = useTranslation();
  const [invalid, setInvalid] = useState(false);
  // Where the focus returns once this button is gone: the button, then the
  // summary of every disclosure around it, nearest first. A grouped erasure
  // (sender, day) closes its dialog while the button still exists, so the
  // dialog hands the focus back to it — and the refresh then removes the group
  // with the button. Only this unmount can still act, and only when the focus
  // fell to the document: a control the person chose in between is kept.
  const returnTargets = useRef<HTMLElement[]>([]);
  useEffect(
    () => () => {
      const targets = returnTargets.current;
      queueMicrotask(() => {
        if (document.activeElement === document.body && !targets[0]?.isConnected)
          targets.find(target => target.isConnected)?.focus();
      });
    },
    []
  );
  if (!actions) return null;
  const label = t(`sms.erase_${kind}`);
  return (
    <span className={cn('inline-flex flex-wrap items-center gap-2', className)}>
      <Button
        type="button"
        variant={kind === 'message' ? 'ghost' : 'outline'}
        size={kind === 'message' ? 'icon' : 'sm'}
        className={
          kind === 'message' ? 'text-destructive hover:text-destructive' : 'gap-2 font-normal'
        }
        aria-label={`${label} · ${target}`}
        title={kind === 'message' ? label : undefined}
        aria-disabled={actions.busy}
        onClick={event => {
          if (actions.busy) return;
          try {
            const selected = scope();
            const targets: HTMLElement[] = [event.currentTarget];
            for (let node = event.currentTarget.parentElement; node; node = node.parentElement) {
              if (node instanceof HTMLDetailsElement) {
                const summary = node.querySelector<HTMLElement>(':scope > summary');
                if (summary) targets.push(summary);
              }
            }
            returnTargets.current = targets;
            setInvalid(false);
            void actions.request(selected);
          } catch {
            setInvalid(true);
          }
        }}
      >
        <Trash2 className="h-4 w-4" aria-hidden="true" />
        {kind !== 'message' && label}
      </Button>
      {invalid && (
        <span role="alert" className="text-xs text-destructive">
          {t('common.error')}
        </span>
      )}
    </span>
  );
}

/** Half-open civil day; DST days deliberately need not last 24 hours. */
export function smsDayEraseScope(day: string, timezone: string): SmsEraseScope {
  const next = new Date(`${day}T00:00:00.000Z`);
  next.setUTCDate(next.getUTCDate() + 1);
  return {
    from_ts: civilDateInstant(day, timezone),
    to_ts: civilDateInstant(next.toISOString().slice(0, 10), timezone),
  };
}
