'use client';

import { useState } from 'react';
import { BookMarked, Languages, NotebookPen, StickyNote, Tags, Text } from '@/lib/icons';
import { LimitedTextarea } from '@/components/ui/textarea';
import { Button } from '@/components/ui/button';
import { DescribedField } from '@/components/ui/described-field';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { InfoBox } from '@/components/ui/info-box';
import { Input } from '@/components/ui/input';
import { NativeSelect } from '@/components/ui/native-select';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { languageRefusalKey } from '@/lib/language-quarter/refusal';
import type { EntryWords, NotebookBounds, NotebookEntry, NotebookKind } from '@/types/language';
import type { PracticeLanguage, TrainingExchangeLanguage } from '@/types/training';

const KINDS: readonly NotebookKind[] = ['word', 'expression', 'grammar', 'culture'];

/** What an entry form sends: its kind and its words. */
export type EntryDraft = EntryWords & { kind: NotebookKind };

interface DialogProps {
  lng: Language;
  /** The practised language, the term's and the example's. */
  language: PracticeLanguage;
  /** The explanations' language, the gloss's and the note's. */
  explanation: TrainingExchangeLanguage;
  bounds: NotebookBounds;
  /** The entry changed; `new` adds one; null keeps the dialog closed. */
  editing: NotebookEntry | 'new' | null;
  busy: boolean;
  /** Why the last save did not go through, until the next one. */
  refusal: unknown;
  /** Saves; answers whether it went through, the dialog then closing. */
  onSave: (draft: EntryDraft) => Promise<boolean>;
  onClose: () => void;
}

/** Add an entry by hand, or change one: its kind, the words, an example, a note. */
export function NotebookEntryDialog(props: DialogProps) {
  const { lng, editing, onClose } = props;
  const { t } = useTranslation(lng);
  const entry = editing === 'new' ? null : editing;
  return (
    <Dialog open={editing !== null} onOpenChange={open => !open && onClose()}>
      <DialogContent className="max-h-[calc(100dvh-1.5rem)] overflow-y-auto">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <NotebookPen className="size-5 text-primary" aria-hidden="true" />
            {entry
              ? t('languageQuarter.notebook.editTitle', { term: entry.term })
              : t('languageQuarter.notebook.addTitle')}
          </DialogTitle>
          <DialogDescription>{t('languageQuarter.notebook.formIntro')}</DialogDescription>
        </DialogHeader>
        {editing !== null && <EntryForm key={entry?.id ?? 'new'} {...props} entry={entry} />}
      </DialogContent>
    </Dialog>
  );
}

/** One draft per opening: a page read meanwhile never overwrites what the person typed. */
function EntryForm({
  lng,
  language,
  explanation,
  bounds,
  entry,
  busy,
  refusal,
  onSave,
  onClose,
}: Omit<DialogProps, 'editing'> & { entry: NotebookEntry | null }) {
  const { t, i18n } = useTranslation(lng);
  const [draft, setDraft] = useState<EntryDraft>(() => ({
    kind: entry?.kind ?? 'word',
    term: entry?.term ?? '',
    gloss: entry?.gloss ?? '',
    example: entry?.example ?? '',
    note: entry?.note ?? '',
  }));
  const change = (next: Partial<EntryDraft>) => setDraft(current => ({ ...current, ...next }));
  return (
    <form
      className="space-y-5"
      onSubmit={event => {
        event.preventDefault();
        if (busy || !draft.term.trim() || !draft.gloss.trim()) return;
        void onSave({
          kind: draft.kind,
          term: draft.term.trim(),
          gloss: draft.gloss.trim(),
          example: draft.example.trim(),
          note: draft.note.trim(),
        }).then(saved => saved && onClose());
      }}
    >
      <DescribedField
        icon={Tags}
        label={t('languageQuarter.notebook.kind')}
        description={t('languageQuarter.notebook.kindHint')}
      >
        {hint => (
          <NativeSelect
            id={`${hint}-control`}
            aria-describedby={hint}
            value={draft.kind}
            onChange={event => {
              const kind = KINDS.find(item => item === event.target.value);
              if (kind) change({ kind });
            }}
          >
            {KINDS.map(kind => (
              <option key={kind} value={kind}>
                {t(`languageQuarter.notebook.kinds.${kind}`)}
              </option>
            ))}
          </NativeSelect>
        )}
      </DescribedField>
      <DescribedField
        icon={Languages}
        label={t('languageQuarter.notebook.term', {
          language: t(`languageQuarter.names.${language}`),
        })}
        description={t('languageQuarter.notebook.termHint')}
      >
        {hint => (
          <Input
            id={`${hint}-control`}
            aria-describedby={hint}
            lang={language}
            required
            value={draft.term}
            maxLength={bounds.term_chars}
            onChange={event => change({ term: event.target.value })}
          />
        )}
      </DescribedField>
      <DescribedField
        icon={BookMarked}
        label={t('languageQuarter.notebook.gloss')}
        description={t('languageQuarter.notebook.glossHint')}
      >
        {hint => (
          <Input
            id={`${hint}-control`}
            aria-describedby={hint}
            lang={explanation}
            required
            value={draft.gloss}
            maxLength={bounds.gloss_chars}
            onChange={event => change({ gloss: event.target.value })}
          />
        )}
      </DescribedField>
      <DescribedField
        icon={Text}
        label={t('languageQuarter.notebook.example')}
        description={t('languageQuarter.notebook.exampleHint')}
      >
        {hint => (
          <LimitedTextarea
            id={`${hint}-control`}
            aria-describedby={hint}
            lang={language}
            rows={2}
            value={draft.example}
            maxLength={bounds.example_chars}
            onChange={event => change({ example: event.target.value })}
          />
        )}
      </DescribedField>
      <DescribedField
        icon={StickyNote}
        label={t('languageQuarter.notebook.note')}
        description={t('languageQuarter.notebook.noteHint')}
      >
        {hint => (
          <LimitedTextarea
            id={`${hint}-control`}
            aria-describedby={hint}
            lang={explanation}
            rows={2}
            value={draft.note}
            maxLength={bounds.note_chars}
            onChange={event => change({ note: event.target.value })}
          />
        )}
      </DescribedField>
      {refusal != null && (
        <InfoBox variant="error" role="alert" className="bg-card text-sm text-destructive">
          {t(languageRefusalKey(refusal, key => i18n.exists(key)))}
        </InfoBox>
      )}
      <DialogFooter className="gap-2">
        <Button type="button" variant="outline" onClick={onClose}>
          {t('common.cancel')}
        </Button>
        <Button type="submit" isLoading={busy}>
          {t(entry ? 'languageQuarter.notebook.save' : 'languageQuarter.notebook.add')}
        </Button>
      </DialogFooter>
    </form>
  );
}
