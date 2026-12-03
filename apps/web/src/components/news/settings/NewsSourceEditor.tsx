'use client';

/**
 * A source's own choices: the name the person gives it, and how often it is read — as the
 * account's other sources, or at its own pace.
 *
 * A record edited in a dialog is saved by its button (a name being typed is not a choice
 * yet); the frequency is a list within the published bounds, as in the section.
 */

import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { NativeSelect } from '@/components/ui/native-select';
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
} from '@/components/ui/dialog';
import { useNewsMutation } from '@/hooks/useNewsMutation';
import type { NewsLimits, NewsSource, NewsSourcePatch } from '@/types/news';
import { NewsError } from '../NewsError';
import { REFRESH_MINUTES, intervalOf, offered } from './news-choices';

/** The list value standing for « as my other sources ». */
const INHERIT = 'inherit';

export function NewsSourceEditor({
  source,
  latest,
  limits,
  onClose,
  onRefresh,
}: {
  source: NewsSource;
  latest: NewsSource | undefined;
  limits: NewsLimits;
  onClose: () => void;
  onRefresh: () => Promise<boolean>;
}) {
  const { t } = useTranslation();
  const [draft, setDraft] = useState(source);
  const writer = useNewsMutation<{ expected_version: number; patch: NewsSourcePatch }, NewsSource>(
    'PATCH'
  );
  const save = async () => {
    if (writer.loading) return;
    const result = await writer.run(`/news/sources/${source.id}`, {
      expected_version: draft.version,
      patch: { label: draft.label, frequency_minutes: draft.frequency_minutes },
    });
    if (result) onClose();
    else await onRefresh();
  };
  const minutes = offered(
    REFRESH_MINUTES,
    draft.frequency_minutes ?? limits.frequency_default_minutes,
    limits.frequency_min_minutes,
    limits.frequency_max_minutes
  );
  const every = (value: number) => {
    const { unit, count } = intervalOf(value);
    return t(`news.settings.every.${unit}`, { count });
  };
  return (
    <Dialog
      open
      onOpenChange={open => {
        if (!open) onClose();
      }}
    >
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{t('news.sources.edit', { name: source.label })}</DialogTitle>
          <DialogDescription>{t('news.sources.edit_help')}</DialogDescription>
        </DialogHeader>
        <form
          className="space-y-4"
          onSubmit={event => {
            event.preventDefault();
            void save();
          }}
        >
          <Input
            label={t('news.sources.label')}
            value={draft.label}
            maxLength={limits.label_characters}
            readOnly={writer.loading}
            onChange={event => setDraft({ ...draft, label: event.target.value })}
          />
          <NativeSelect
            label={t('news.sources.frequency')}
            value={draft.frequency_minutes ?? INHERIT}
            aria-disabled={writer.loading || undefined}
            onChange={event => {
              if (writer.loading) return;
              setDraft({
                ...draft,
                frequency_minutes:
                  event.target.value === INHERIT ? null : Number(event.target.value),
              });
            }}
          >
            <option value={INHERIT}>{t('news.sources.inherit_frequency')}</option>
            {minutes.map(value => (
              <option key={value} value={value}>
                {every(value)}
              </option>
            ))}
          </NativeSelect>
          <NewsError error={writer.error} />
          <div className="flex flex-wrap justify-end gap-2">
            {latest && latest.version !== draft.version ? (
              <Button
                variant="outline"
                type="button"
                onClick={() => {
                  setDraft(latest);
                  writer.reset();
                }}
              >
                {t('news.settings.reload_changes')}
              </Button>
            ) : null}
            <Button variant="outline" type="button" onClick={onClose}>
              {t('common.cancel')}
            </Button>
            <Button type="submit" isLoading={writer.loading}>
              {t('common.save')}
            </Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  );
}
