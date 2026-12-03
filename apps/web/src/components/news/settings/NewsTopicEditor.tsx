'use client';

import { useId, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Textarea } from '@/components/ui/textarea';
import { Checkbox } from '@/components/ui/checkbox';
import { Switch } from '@/components/ui/switch';
import { Label } from '@/components/ui/label';
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
} from '@/components/ui/dialog';
import { useNewsMutation } from '@/hooks/useNewsMutation';
import { generateUUID } from '@/lib/utils';
import type { NewsLimits, NewsSource, NewsTopic, NewsTopicRules } from '@/types/news';
import { NewsError } from '../NewsError';

const EMPTY: NewsTopicRules = {
  label: '',
  enabled: true,
  include: [],
  exclude: [],
  subscription_ids: [],
};
function lines(text: string) {
  return [
    ...new Set(
      text
        .split(/\r?\n/)
        .map(line => line.trim())
        .filter(Boolean)
    ),
  ];
}

export function NewsTopicEditor({
  topic,
  latest,
  limits,
  sources,
  onClose,
  onRefresh,
}: {
  topic?: NewsTopic;
  latest?: NewsTopic;
  limits: NewsLimits;
  sources: NewsSource[];
  onClose: () => void;
  onRefresh: () => Promise<boolean>;
}) {
  const { t } = useTranslation();
  const matchHelp = useId();
  const [baseVersion, setBaseVersion] = useState(topic?.version ?? 0);
  const [commandId] = useState(generateUUID);
  const [rules, setRules] = useState(topic?.rules ?? EMPTY);
  const [include, setInclude] = useState(rules.include.join('\n'));
  const [exclude, setExclude] = useState(rules.exclude.join('\n'));
  const writer = useNewsMutation<
    { expected_version: number; rules: NewsTopicRules; command_id?: string },
    NewsTopic
  >(topic ? 'PUT' : 'POST');
  const termsValid = [lines(include), lines(exclude)].every(
    terms =>
      terms.length <= limits.terms_per_topic &&
      terms.every(term => term.length <= limits.label_characters)
  );
  const save = async () => {
    if (writer.loading || !termsValid) return;
    const result = await writer.run(topic ? `/news/topics/${topic.id}` : '/news/topics', {
      expected_version: baseVersion,
      ...(!topic ? { command_id: commandId } : {}),
      rules: { ...rules, include: lines(include), exclude: lines(exclude) },
    });
    if (result) onClose();
    else await onRefresh();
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
          <DialogTitle>
            {t(topic ? 'news.topics.edit' : 'news.topics.add', { name: topic?.rules.label })}
          </DialogTitle>
          <DialogDescription>{t('news.topics.edit_help')}</DialogDescription>
        </DialogHeader>
        <form
          className="space-y-4"
          onSubmit={event => {
            event.preventDefault();
            void save();
          }}
        >
          <Input
            label={t('news.topics.label')}
            value={rules.label}
            required
            maxLength={limits.label_characters}
            readOnly={writer.loading}
            onChange={event => setRules({ ...rules, label: event.target.value })}
          />
          <div className="flex items-center justify-between gap-3">
            <Label htmlFor="news-topic-enabled">{t('news.topics.enabled')}</Label>
            <Switch
              id="news-topic-enabled"
              checked={rules.enabled}
              busy={writer.loading}
              onCheckedChange={enabled => setRules({ ...rules, enabled })}
            />
          </div>
          <Textarea
            label={t('news.topics.include')}
            value={include}
            rows={3}
            readOnly={writer.loading}
            aria-describedby={matchHelp}
            onChange={event => setInclude(event.target.value)}
          />
          {/* The rule the server matches with, its bound read from the limits it publishes. */}
          <p id={matchHelp} className="-mt-2 text-sm text-muted-foreground">
            {t('news.topics.match_help', { letters: limits.topic_whole_word_characters })}
          </p>
          <Textarea
            label={t('news.topics.exclude')}
            value={exclude}
            rows={2}
            readOnly={writer.loading}
            aria-describedby={matchHelp}
            onChange={event => setExclude(event.target.value)}
          />
          {!termsValid && (
            <p role="alert" className="text-sm text-destructive">
              {t('news.topics.terms_limit', {
                count: limits.terms_per_topic,
                length: limits.label_characters,
              })}
            </p>
          )}
          <fieldset className="space-y-2">
            <legend className="mb-2 text-sm font-medium">{t('news.topics.sources')}</legend>
            <p className="text-sm text-muted-foreground">{t('news.topics.sources_help')}</p>
            {sources.map(source => (
              <div key={source.id} className="flex items-start gap-2">
                <Checkbox
                  id={`news-topic-source-${source.id}`}
                  checked={rules.subscription_ids.includes(source.id)}
                  aria-disabled={writer.loading}
                  onChange={event =>
                    !writer.loading &&
                    setRules({
                      ...rules,
                      subscription_ids: event.target.checked
                        ? [...rules.subscription_ids, source.id]
                        : rules.subscription_ids.filter(id => id !== source.id),
                    })
                  }
                />
                <Label htmlFor={`news-topic-source-${source.id}`} className="break-words">
                  {source.label}
                </Label>
              </div>
            ))}
            {rules.subscription_ids
              .filter(id => !sources.some(source => source.id === id))
              .map(id => (
                <div key={id} className="flex items-center gap-2">
                  <Checkbox
                    id={`news-topic-missing-${id}`}
                    checked
                    aria-disabled={writer.loading}
                    onChange={() =>
                      !writer.loading &&
                      setRules({
                        ...rules,
                        subscription_ids: rules.subscription_ids.filter(value => value !== id),
                      })
                    }
                  />
                  <Label htmlFor={`news-topic-missing-${id}`}>
                    {t('news.topics.removed_source')}
                  </Label>
                </div>
              ))}
          </fieldset>
          <NewsError error={writer.error} />
          <div className="flex flex-wrap justify-end gap-2">
            {latest && latest.version !== baseVersion ? (
              <Button
                variant="outline"
                type="button"
                onClick={() => {
                  setBaseVersion(latest.version);
                  setRules(latest.rules);
                  setInclude(latest.rules.include.join('\n'));
                  setExclude(latest.rules.exclude.join('\n'));
                  writer.reset();
                }}
              >
                {t('news.settings.reload_changes')}
              </Button>
            ) : null}
            <Button variant="outline" type="button" onClick={onClose}>
              {t('common.cancel')}
            </Button>
            <Button
              type="submit"
              isLoading={writer.loading}
              aria-disabled={!termsValid || undefined}
            >
              {t('common.save')}
            </Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  );
}
