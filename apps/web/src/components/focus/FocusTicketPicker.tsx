'use client';

import { useState } from 'react';
import { useApiQuery } from '@/hooks/useApiQuery';
import { useAppConfig } from '@/hooks/useAppConfig';
import { workboardAvailable } from '@/lib/workboard/availability';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { WORKBOARD_TICKETS_PATH } from '@/lib/workboard/api';
import type { BoardPage } from '@/types/workboard';
import { Button } from '@/components/ui/button';
import { ListSkeleton } from '@/components/ui/skeleton';
import { ListTodo } from '@/lib/icons';

/** Optional manual selection pages the native visible board and states its exact total. */
export function FocusTicketPicker({
  lng,
  selected,
  onSelect,
}: {
  lng: Language;
  selected: string | null;
  onSelect: (id: string | null) => void;
}) {
  const { t } = useTranslation(lng);
  const { config } = useAppConfig();
  const available = workboardAvailable(config);
  const [open, setOpen] = useState(false);
  const [offset, setOffset] = useState(0);
  const { data, loading, error, refetch } = useApiQuery<BoardPage>(WORKBOARD_TICKETS_PATH, {
    componentName: 'FocusTicketPicker',
    enabled: open && available,
    params: { limit: 20, offset },
    config: { cache: 'no-store' },
  });
  return (
    <div className="space-y-2">
      <Button
        type="button"
        variant="outline"
        disabled={!available}
        onClick={() => setOpen(!open)}
        aria-expanded={open && available}
        className="h-auto min-h-11 w-full whitespace-normal text-left sm:w-auto"
      >
        <ListTodo className="size-4" aria-hidden="true" />
        {t('focus.ticket')}
      </Button>
      {selected && (
        <Button type="button" variant="ghost" onClick={() => onSelect(null)}>
          {t('focus.no_ticket')}
        </Button>
      )}
      {open && available && (
        <div className="space-y-2 rounded-lg border bg-background p-3">
          {loading && !data && <ListSkeleton rows={2} label={t('focus.loading')} />}
          {error && (
            <div role="alert" className="space-y-2 text-sm text-destructive">
              <p>{t('focus.ticket_read_error')}</p>
              <Button type="button" variant="outline" onClick={() => void refetch()}>
                {t('focus.refresh')}
              </Button>
            </div>
          )}
          {data && (
            <>
              <p className="text-xs text-muted-foreground">
                {t('focus.ticket_count', { shown: data.tickets.length, total: data.total })}
              </p>
              {data.tickets.map(ticket => (
                <Button
                  className="h-auto w-full whitespace-normal justify-start text-left"
                  type="button"
                  key={ticket.id}
                  variant={selected === ticket.id ? 'secondary' : 'outline'}
                  aria-pressed={selected === ticket.id}
                  onClick={() => onSelect(ticket.id)}
                >
                  {ticket.title}
                </Button>
              ))}
              <div className="flex gap-2">
                <Button
                  type="button"
                  variant="outline"
                  disabled={offset === 0}
                  onClick={() => setOffset(Math.max(0, offset - 20))}
                >
                  {t('focus.previous')}
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  disabled={offset + data.tickets.length >= data.total}
                  onClick={() => setOffset(offset + 20)}
                >
                  {t('focus.next')}
                </Button>
              </div>
            </>
          )}
        </div>
      )}
    </div>
  );
}
