'use client';

import { useId, useState } from 'react';
import { useApiQuery } from '@/hooks/useApiQuery';
import { useAppConfig } from '@/hooks/useAppConfig';
import { workboardAvailable } from '@/lib/workboard/availability';
import { WORKBOARD_TICKETS_PATH } from '@/lib/workboard/api';
import { Button } from '@/components/ui/button';
import { ListSkeleton, Skeleton } from '@/components/ui/skeleton';
import { ListTodo } from '@/lib/icons';
import { Pagination } from '@/components/ui/pagination';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import type { BoardPage } from '@/types/workboard';
import type { TrainingSourcePreview } from '@/types/training';

/** Opening reads the native board; closing drops its candidates and their private previews. */
export function TheatreSourcePicker({
  lng,
  selected,
  onSelect,
}: {
  lng: Language;
  selected: TrainingSourcePreview | null;
  onSelect: (source: TrainingSourcePreview | null) => void;
}) {
  const { t } = useTranslation(lng);
  const hint = useId();
  const { config } = useAppConfig();
  const available = workboardAvailable(config);
  const [open, setOpen] = useState(false);
  return (
    <div className="space-y-3">
      <p className="flex items-center gap-2 text-sm font-medium">
        <ListTodo className="size-4 shrink-0 text-primary" aria-hidden="true" />
        {t('theatre.source_title')}
      </p>
      <p id={hint} className="text-sm leading-relaxed text-muted-foreground">
        {t('theatre.help.source')}
      </p>
      <div className="flex flex-wrap gap-2">
        <Button
          type="button"
          variant="outline"
          className="min-h-11"
          disabled={!available}
          aria-expanded={open}
          aria-describedby={hint}
          onClick={() => setOpen(!open)}
        >
          {t('theatre.choose_source')}
        </Button>
        {selected && (
          <Button type="button" variant="outline" onClick={() => onSelect(null)}>
            {t('theatre.remove_source')}
          </Button>
        )}
      </div>
      {open && available && (
        <SourceChoices
          lng={lng}
          onSelect={source => {
            onSelect(source);
            setOpen(false);
          }}
        />
      )}
    </div>
  );
}

/** Candidate selection owns no preparation: the preview's adoption click does. */
function SourceChoices({
  lng,
  onSelect,
}: {
  lng: Language;
  onSelect: (source: TrainingSourcePreview) => void;
}) {
  const { t } = useTranslation(lng);
  const [offset, setOffset] = useState(0);
  const [candidate, setCandidate] = useState<string | null>(null);
  const [trusted, setTrusted] = useState(false);
  const board = useApiQuery<BoardPage>(WORKBOARD_TICKETS_PATH, {
    componentName: 'TheatreSources',
    params: { limit: 20, offset },
    config: { cache: 'no-store' },
    onSuccess: () => setTrusted(true),
    onError: () => setTrusted(false),
  });
  return (
    <div className="space-y-3 border-t pt-3">
      {board.loading && !trusted && <ListSkeleton rows={2} label={t('theatre.loading')} />}
      {board.error && (
        <div className="space-y-2" role="alert">
          <p>{t('theatre.read_error')}</p>
          <Button type="button" variant="outline" onClick={() => void board.refetch()}>
            {t('theatre.refresh')}
          </Button>
        </div>
      )}
      {board.data && trusted && (
        <>
          <p className="text-sm text-muted-foreground">
            {t('theatre.source_count', { count: board.data.total })}
          </p>
          <ul className="space-y-2">
            {board.data.tickets.map(ticket => (
              <li key={ticket.id}>
                <Button
                  type="button"
                  variant="outline"
                  className="h-auto min-h-10 w-full justify-start whitespace-normal text-left"
                  aria-pressed={candidate === ticket.id}
                  onClick={() => setCandidate(ticket.id)}
                >
                  {ticket.title}
                </Button>
              </li>
            ))}
          </ul>
          <Pagination
            currentPage={Math.floor(offset / 20) + 1}
            totalPages={Math.ceil(board.data.total / 20)}
            onPageChange={page => setOffset((page - 1) * 20)}
          />
        </>
      )}
      {candidate && (
        <TicketPreview key={candidate} identity={candidate} lng={lng} onSelect={onSelect} />
      )}
    </div>
  );
}

/** A complete currently authorized preview precedes the explicit adoption. */
function TicketPreview({
  identity,
  lng,
  onSelect,
}: {
  identity: string;
  lng: Language;
  onSelect: (source: TrainingSourcePreview) => void;
}) {
  const { t } = useTranslation(lng);
  const [trusted, setTrusted] = useState(false);
  const preview = useApiQuery<TrainingSourcePreview>(
    '/training/theatre/ticket-preview/' + identity,
    {
      componentName: 'TheatrePreview',
      config: { cache: 'no-store' },
      onSuccess: () => setTrusted(true),
      onError: () => setTrusted(false),
    }
  );
  const source = trusted ? preview.data : undefined;
  return (
    <div className="space-y-3 border-t pt-3">
      {preview.loading && !trusted && (
        <Skeleton className="h-24 w-full" label={t('theatre.loading')} />
      )}
      {preview.error && (
        <div className="space-y-2" role="alert">
          <p>{t('theatre.source_unavailable')}</p>
          <Button type="button" variant="outline" onClick={() => void preview.refetch()}>
            {t('theatre.refresh')}
          </Button>
        </div>
      )}
      {source && (
        <>
          <p className="max-h-64 overflow-y-auto whitespace-pre-wrap break-words rounded-lg border bg-card p-3 text-sm leading-relaxed">
            {source.text}
          </p>
          <Button type="button" onClick={() => onSelect(source)}>
            {t('theatre.use_source')}
          </Button>
        </>
      )}
    </div>
  );
}
