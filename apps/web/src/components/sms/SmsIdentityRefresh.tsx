'use client';

import { useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { BookUser } from '@/lib/icons';
import { toast } from 'sonner';
import { Button } from '@/components/ui/button';
import { useAuth } from '@/hooks/useAuth';
import { useApiMutation } from '@/hooks/useApiMutation';
import { useApplicationAccountLifetime } from '@/hooks/useApplicationAccountLifetime';
import { publishApplicationResources } from '@/lib/application-resources';
import { cn } from '@/lib/utils';
import { WORKBENCH_HEADER_WORDED_ICON, WORKBENCH_HEADER_WORDS } from '@/lib/workbench/tools';

/**
 * Refresh data and refresh names are separate, explicit operations. On a tool's header row
 * (`compact`) the act is a square, its words for the ear and from `xl` for the eye.
 */
export function SmsIdentityRefresh({ compact = false }: { compact?: boolean } = {}) {
  const { t } = useTranslation();
  const { user } = useAuth();
  const { isCurrent } = useApplicationAccountLifetime(user?.id);
  const inFlight = useRef(false);
  const [busy, setBusy] = useState(false);
  const { mutate } = useApiMutation<void, void>({
    method: 'POST',
    componentName: 'SmsIdentityRefresh',
    retainResponse: false,
  });
  const refresh = async () => {
    if (inFlight.current || !isCurrent() || !user) return;
    inFlight.current = true;
    setBusy(true);
    try {
      await mutate('/sms/identities/refresh');
      if (isCurrent()) publishApplicationResources(user.id, new Set(['sms']));
    } catch {
      if (isCurrent()) toast.error(t('sms.unavailable'));
    } finally {
      inFlight.current = false;
      if (isCurrent()) setBusy(false);
    }
  };
  const label = t('sms.refresh_names');
  return (
    <Button
      variant="outline"
      size={compact ? 'sm' : 'default'}
      className={compact ? WORKBENCH_HEADER_WORDED_ICON : undefined}
      title={compact ? label : undefined}
      aria-disabled={busy}
      aria-busy={busy}
      onClick={() => void refresh()}
    >
      <BookUser className={cn('h-4 w-4', busy && 'motion-safe:animate-pulse')} aria-hidden="true" />
      <span className={compact ? WORKBENCH_HEADER_WORDS : undefined}>{label}</span>
    </Button>
  );
}
