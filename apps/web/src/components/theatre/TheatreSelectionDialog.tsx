'use client';

import { useId, useState } from 'react';
import { Bookmark, MessageSquare } from '@/lib/icons';
import { LimitedTextarea } from '@/components/ui/textarea';
import { Button } from '@/components/ui/button';
import { Checkbox } from '@/components/ui/checkbox';
import { DescribedField } from '@/components/ui/described-field';
import { FormSection } from '@/components/ui/form-section';
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
  DialogFooter,
} from '@/components/ui/dialog';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import type { TrainingOutcomesController } from '@/hooks/useTrainingOutcomes';
import type { TrainingSelectedWords, TrainingWorkspace } from '@/types/training';
import {
  selectedWords,
  selectionIsValid,
  type SelectionDraft,
  type SelectionWord,
} from '@/lib/training-selection';
import { TrainingCommandStatus } from './TrainingCommandStatus';

const WORDS: SelectionWord[] = ['overall_assessment', 'wording', 'next_goal', 'notes'];

/** The opening snapshot owns this editor. Polling never replaces the person's choices. */
export function TheatreSelectionDialog({
  initial,
  open,
  onOpenChange,
  onSave,
  bounds,
  commands,
  lng,
}: {
  initial: SelectionDraft;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onSave: (words: TrainingSelectedWords) => void;
  bounds: TrainingWorkspace['bounds'];
  commands: TrainingOutcomesController['commands'];
  lng: Language;
}) {
  const { t } = useTranslation(lng);
  const [draft, setDraft] = useState(initial);
  const id = useId();
  const busy = commands.status === 'busy' || commands.status === 'uncertain';
  const valid = selectionIsValid(draft);
  const limits: Record<SelectionWord, number> = {
    overall_assessment: bounds.feedback_chars,
    wording: bounds.message_chars,
    next_goal: bounds.goal_chars,
    notes: bounds.notes_chars,
  };
  const changeObservation = (
    index: number,
    patch: Partial<SelectionDraft['observations'][number]>
  ) => {
    if (busy) return;
    setDraft(current => ({
      ...current,
      observations: current.observations.map((item, i) =>
        i === index ? { ...item, ...patch } : item
      ),
    }));
  };
  const changeWord = (
    key: SelectionWord,
    patch: Partial<SelectionDraft['words'][SelectionWord]>
  ) => {
    if (busy) return;
    setDraft(current => ({
      ...current,
      words: { ...current.words, [key]: { ...current.words[key], ...patch } },
    }));
  };
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-2xl">
        <DialogHeader>
          <DialogTitle>{t('theatre.saved.choose')}</DialogTitle>
          <DialogDescription>{t('theatre.saved.choose_hint')}</DialogDescription>
        </DialogHeader>
        <form
          className="space-y-6"
          onSubmit={event => {
            event.preventDefault();
            if (!busy && valid) onSave(selectedWords(draft));
          }}
        >
          {!!draft.observations.length && (
            <FormSection icon={MessageSquare} title={t('theatre.saved.observations')}>
              <ul className="divide-y divide-border">
                {draft.observations.map((item, index) => (
                  <li key={index} className="space-y-3 py-3 first:pt-0">
                    <label className="flex min-h-11 items-center gap-3 text-sm font-medium">
                      <Checkbox
                        checked={item.selected}
                        aria-disabled={busy}
                        onChange={event =>
                          changeObservation(index, { selected: event.target.checked })
                        }
                      />
                      {t('theatre.saved.observation', { number: index + 1 })} ·{' '}
                      {t(`theatre.criteria.${item.criterion}`)}
                    </label>
                    {item.selected && (
                      <>
                        <DescribedField
                          label={t('theatre.saved.comment')}
                          description={t('theatre.saved.comment_hint')}
                        >
                          {hint => (
                            <LimitedTextarea
                              id={`${hint}-control`}
                              aria-describedby={hint}
                              value={item.comment}
                              readOnly={busy}
                              maxLength={bounds.feedback_chars}
                              required
                              rows={3}
                              onChange={event =>
                                changeObservation(index, { comment: event.target.value })
                              }
                            />
                          )}
                        </DescribedField>
                        {!!item.originalQuote && (
                          <>
                            <label className="flex min-h-11 items-center gap-3 text-sm">
                              <Checkbox
                                checked={item.keepQuote}
                                aria-disabled={busy}
                                onChange={event =>
                                  changeObservation(index, { keepQuote: event.target.checked })
                                }
                              />
                              {t('theatre.saved.keep_quote')}
                            </label>
                            {item.keepQuote && (
                              <DescribedField
                                label={t('theatre.saved.quote')}
                                description={t('theatre.saved.quote_hint', {
                                  max: bounds.saved_quote_chars,
                                })}
                              >
                                {hint => (
                                  <LimitedTextarea
                                    id={`${hint}-control`}
                                    aria-describedby={hint}
                                    value={item.quote}
                                    readOnly={busy}
                                    maxLength={bounds.saved_quote_chars}
                                    required
                                    rows={2}
                                    onChange={event =>
                                      changeObservation(index, { quote: event.target.value })
                                    }
                                  />
                                )}
                              </DescribedField>
                            )}
                          </>
                        )}
                      </>
                    )}
                  </li>
                ))}
              </ul>
            </FormSection>
          )}
          <FormSection icon={Bookmark} title={t('theatre.saved.words')}>
            {WORDS.map(key => (
              <div key={key} className="space-y-2">
                <label
                  htmlFor={`${id}-${key}`}
                  className="flex min-h-11 items-center gap-3 text-sm font-medium"
                >
                  <Checkbox
                    id={`${id}-${key}`}
                    checked={draft.words[key].selected}
                    aria-disabled={busy}
                    onChange={event => changeWord(key, { selected: event.target.checked })}
                  />
                  {t(`theatre.saved.${key}`)}
                </label>
                {draft.words[key].selected && (
                  <DescribedField
                    label={t(`theatre.saved.${key}`)}
                    description={t(`theatre.saved.${key}_hint`)}
                  >
                    {hint => (
                      <LimitedTextarea
                        id={`${hint}-control`}
                        aria-describedby={hint}
                        value={draft.words[key].text}
                        readOnly={busy}
                        maxLength={limits[key]}
                        rows={3}
                        onChange={event => changeWord(key, { text: event.target.value })}
                      />
                    )}
                  </DescribedField>
                )}
              </div>
            ))}
          </FormSection>
          <TrainingCommandStatus commands={commands} lng={lng} />
          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>
              {t('common.close')}
            </Button>
            <Button
              type="submit"
              isLoading={commands.status === 'busy'}
              aria-disabled={busy || !valid}
            >
              {t('theatre.saved.save')}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
