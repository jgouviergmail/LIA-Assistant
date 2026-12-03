'use client';

import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { InfoBox } from '@/components/ui/info-box';
import { OptionCard } from '@/components/ui/option-card';
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
} from '@/components/ui/dialog';
import { useNewsMutation } from '@/hooks/useNewsMutation';
import { generateUUID } from '@/lib/utils';
import { formatDate, formatNumber } from '@/lib/format';
import { languageOf } from '@/i18n/settings';
import type { NewsDiscovery, NewsLimits, NewsSource } from '@/types/news';
import { NewsError } from '../NewsError';

type SubscriptionCommand =
  | { receipt: string; command_id: string }
  | { receipt: string; expected_version: number };

/** A preview is a server proof, never a successful subscription or an implicit translation. */
export function NewsSourceDiscovery({
  replace,
  limits,
  onClose,
}: {
  replace?: NewsSource;
  limits: NewsLimits;
  onClose: () => void;
}) {
  const { t, i18n } = useTranslation();
  const [url, setUrl] = useState(replace?.url ?? '');
  const [preview, setPreview] = useState<NewsDiscovery | null>(null);
  const [choice, setChoice] = useState(() => ({ receipt: '', command: generateUUID() }));
  const discover = useNewsMutation<{ url: string }, NewsDiscovery>('POST', false);
  const subscribe = useNewsMutation<SubscriptionCommand, NewsSource>(replace ? 'PUT' : 'POST');
  const busy = discover.loading || subscribe.loading;
  const verify = async () => {
    if (busy) return;
    setPreview(null);
    subscribe.reset();
    const result = await discover.run('/news/sources/discover', { url });
    if (!result?.value) return;
    setPreview(result.value);
    setChoice({
      receipt: result.value.candidates.length === 1 ? result.value.candidates[0].receipt : '',
      command: generateUUID(),
    });
  };
  const save = async () => {
    if (busy || !choice.receipt) return;
    const result = replace
      ? await subscribe.run(`/news/sources/${replace.id}/address`, {
          receipt: choice.receipt,
          expected_version: replace.version,
        })
      : await subscribe.run('/news/sources', {
          receipt: choice.receipt,
          command_id: choice.command,
        });
    if (result) onClose();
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
          <DialogTitle>{t(replace ? 'news.sources.replace' : 'news.sources.add')}</DialogTitle>
          <DialogDescription>{t('news.sources.discovery_help')}</DialogDescription>
        </DialogHeader>
        <form
          className="space-y-3"
          onSubmit={event => {
            event.preventDefault();
            void verify();
          }}
        >
          <Input
            type="url"
            label={t('news.sources.address')}
            value={url}
            required
            maxLength={limits.source_url_characters}
            readOnly={busy}
            onChange={event => {
              setUrl(event.target.value);
              setPreview(null);
              setChoice({ receipt: '', command: generateUUID() });
            }}
          />
          <Button type="submit" isLoading={discover.loading || subscribe.loading}>
            {t('news.sources.verify')}
          </Button>
        </form>
        <NewsError error={discover.error ?? subscribe.error} />
        {preview && (
          <div className="space-y-3" aria-busy={subscribe.loading}>
            {!preview.candidates.length ? (
              <InfoBox role="status">{t(`news.discovery.${preview.status}`)}</InfoBox>
            ) : (
              <>
                <p>{t('news.sources.choose')}</p>
                <div className="space-y-2" role="group" aria-label={t('news.sources.choose')}>
                  {preview.candidates.map(candidate => (
                    <OptionCard
                      key={candidate.receipt}
                      selected={choice.receipt === candidate.receipt}
                      announce="current"
                      className="w-full break-words [overflow-wrap:anywhere]"
                      title={candidate.url}
                      aria-disabled={busy}
                      onClick={() => {
                        if (busy || choice.receipt === candidate.receipt) return;
                        subscribe.reset();
                        setChoice({ receipt: candidate.receipt, command: generateUUID() });
                      }}
                      description={
                        <>
                          {t(`news.kinds.${candidate.kind}`)} ·{' '}
                          {t('news.sources.preview_count', {
                            count: candidate.article_count,
                            number: formatNumber(
                              candidate.article_count,
                              languageOf(i18n.language)
                            ),
                          })}
                        </>
                      }
                    />
                  ))}
                </div>
                <ul className="space-y-2 text-sm">
                  {preview.candidates
                    .find(candidate => candidate.receipt === choice.receipt)
                    ?.samples.map((sample, index) => (
                      <li key={sample.url} className="min-w-0 break-words [overflow-wrap:anywhere]">
                        <a
                          href={sample.url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="text-primary transition-colors hover:text-foreground"
                        >
                          {t('news.sources.sample', {
                            number: formatNumber(index + 1, languageOf(i18n.language)),
                          })}
                          : {sample.url}
                        </a>
                        {sample.published_at && (
                          <time
                            className="block text-muted-foreground"
                            dateTime={sample.published_at}
                          >
                            {formatDate(sample.published_at, languageOf(i18n.language))}
                          </time>
                        )}
                      </li>
                    ))}
                </ul>
                <p className="text-sm text-muted-foreground">
                  {t('news.sources.preview_translation')}
                </p>
                {preview.limited && (
                  <InfoBox variant="warning">{t('news.sources.discovery_limited')}</InfoBox>
                )}
                <Button
                  onClick={() => void save()}
                  isLoading={subscribe.loading || discover.loading}
                  disabled={!choice.receipt}
                >
                  {t(replace ? 'common.save' : 'news.sources.subscribe')}
                </Button>
              </>
            )}
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}
