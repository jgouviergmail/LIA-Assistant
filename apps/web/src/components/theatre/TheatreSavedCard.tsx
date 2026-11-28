'use client';

import { useState } from 'react';
import {
  Bookmark,
  ListChecks,
  MessageSquareQuote,
  NotebookPen,
  Pencil,
  Sparkles,
  Target,
  type LucideIcon,
} from '@/lib/icons';
import { Card, CardContent } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { SectionHeader } from '@/components/ui/section-header';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import type { TheatreController } from '@/hooks/useTheatre';
import type { TrainingOutcomesController } from '@/hooks/useTrainingOutcomes';
import type { TheatrePreparationSeed, TrainingSavedOutcome } from '@/types/training';
import { selectionFromSaved } from '@/lib/training-selection';
import { preparationFromSavedGoal } from '@/lib/training-preparation';
import { TheatreSavedActions } from './TheatreSavedActions';
import { TheatreSelectionDialog } from './TheatreSelectionDialog';
import { TheatreUsage } from './TheatreUsage';
import { TrainingCommandStatus } from './TrainingCommandStatus';
import { TheatreMailExport } from './TheatreMailExport';

/**
 * The acts closing a rehearsal card, on equal tracks: side by side while the
 * card has the room, the card's whole width once it makes them stack. A label
 * longer than its track wraps inside the button, it is never cut.
 */
export const TRAINING_ACTIONS_ROW =
  'grid grid-cols-[repeat(auto-fill,minmax(14rem,1fr))] gap-2 ' +
  '[&>button]:h-auto [&>button]:min-h-11 [&>button]:whitespace-normal';

/** The glyph each retained text wears, the one its source wears in the review. */
const SAVED_FIELDS: readonly (readonly [
  'overall_assessment' | 'wording' | 'next_goal' | 'notes',
  LucideIcon,
])[] = [
  ['overall_assessment', Sparkles],
  ['wording', MessageSquareQuote],
  ['next_goal', Target],
  ['notes', NotebookPen],
];

export function TheatreSavedCard({
  saved,
  outcomes,
  theatre,
  lng,
  onContinue,
  onRemoved,
  showUsage = true,
}: {
  saved: TrainingSavedOutcome;
  outcomes: TrainingOutcomesController;
  theatre: TheatreController;
  lng: Language;
  onContinue: (seed: TheatrePreparationSeed) => void;
  onRemoved?: () => void;
  showUsage?: boolean;
}) {
  const { t } = useTranslation(lng);
  const [editor, setEditor] = useState<TrainingSavedOutcome | null>(null);
  const [open, setOpen] = useState(false);
  return (
    <Card>
      <CardContent className="space-y-5 p-4 sm:p-6">
        <SectionHeader
          level={2}
          icon={Bookmark}
          title={t('theatre.saved.title')}
          description={t('theatre.saved.retention')}
          className="border-b pb-4"
          accessory={
            <TheatreSavedActions
              identity={saved.id}
              revision={saved.revision}
              title={saved.content.title}
              outcomes={outcomes}
              lng={lng}
              onRemoved={onRemoved}
              actions={[
                {
                  key: 'edit',
                  icon: Pencil,
                  label: t('theatre.saved.edit'),
                  onSelect: () => {
                    if (!editor) setEditor(saved);
                    setOpen(true);
                  },
                },
              ]}
            />
          }
        />
        <p className="break-words text-lg font-semibold leading-snug">{saved.content.title}</p>
        {!!saved.content.observations.length && (
          <section className="space-y-3">
            <h3 className="flex items-center gap-2 text-sm font-semibold">
              <ListChecks className="size-4 shrink-0 text-primary" aria-hidden="true" />
              {t('theatre.review_details.observations')}
            </h3>
            <ul className="space-y-3">
              {saved.content.observations.map((item, index) => (
                <li key={index} className="space-y-2 rounded-lg border bg-background p-4">
                  <h4 className="text-sm font-semibold">
                    {t(`theatre.criteria.${item.criterion}`)}
                  </h4>
                  {item.quote && (
                    <blockquote className="border-l-2 border-primary/30 pl-3 text-sm leading-relaxed whitespace-pre-wrap break-words">
                      {item.quote}
                    </blockquote>
                  )}
                  <p className="max-w-reading text-sm leading-relaxed whitespace-pre-wrap break-words">
                    {item.comment}
                  </p>
                </li>
              ))}
            </ul>
          </section>
        )}
        {SAVED_FIELDS.map(
          ([key, Icon]) =>
            saved.content[key] && (
              <section key={key} className="space-y-2 border-t pt-4">
                <h3 className="flex items-center gap-2 text-sm font-semibold">
                  <Icon className="size-4 shrink-0 text-primary" aria-hidden="true" />
                  {t(`theatre.saved.${key}`)}
                </h3>
                <p className="max-w-reading text-sm leading-relaxed whitespace-pre-wrap break-words">
                  {saved.content[key]}
                </p>
              </section>
            )
        )}
        <TrainingCommandStatus commands={outcomes.commands} lng={lng} />
        <div className={`${TRAINING_ACTIONS_ROW} border-t pt-4`}>
          {saved.content.next_goal && theatre.workspace.data?.can_create && (
            <Button
              disabled={!!theatre.workspace.data.unfinished_live}
              onClick={() => onContinue(preparationFromSavedGoal(saved))}
            >
              <Target className="size-4" aria-hidden="true" />
              {t('theatre.saved.continue')}
            </Button>
          )}
          <TheatreMailExport
            source={{ kind: 'saved', value: saved }}
            ownerId={theatre.ownerId}
            maxChars={theatre.workspace.data!.bounds.mail_body_chars}
            lng={lng}
          />
        </div>
        {showUsage && (
          <div className="border-t pt-4">
            <TheatreUsage usage={saved.usage} lng={lng} />
          </div>
        )}
        {editor && (
          <TheatreSelectionDialog
            initial={selectionFromSaved(editor)}
            open={open}
            onOpenChange={setOpen}
            bounds={theatre.workspace.data!.bounds}
            commands={outcomes.commands}
            lng={lng}
            onSave={words => {
              void outcomes.edit(editor, words, () => {
                setEditor(null);
                setOpen(false);
              });
            }}
          />
        )}
      </CardContent>
    </Card>
  );
}
