'use client';

import { useId, useRef } from 'react';
import { FileText, Trash2 } from '@/lib/icons';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Disclosure } from '@/components/ui/disclosure';
import { RowActions } from '@/components/ui/row-actions';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import type { useTrainingDocuments } from '@/hooks/useTrainingDocuments';
import type { TrainingWorkspace } from '@/types/training';

/** Generic preparation material: the reader can inspect exactly what the actor receives. */
export function TheatreDocuments({
  lng,
  documents,
  bounds,
  inherited,
}: {
  lng: Language;
  documents: ReturnType<typeof useTrainingDocuments>;
  bounds: TrainingWorkspace['bounds'];
  inherited: boolean;
}) {
  const { t } = useTranslation(lng);
  const id = useId();
  const input = useRef<HTMLInputElement>(null);
  return (
    <div className="space-y-3" aria-busy={documents.busy}>
      <Label htmlFor={id}>{t('theatre.documents.title')}</Label>
      <p id={`${id}-hint`} className="text-sm leading-relaxed text-muted-foreground">
        {t('theatre.documents.help', {
          count: bounds.documents_count,
          size: bounds.document_bytes / 1024 / 1024,
          chars: bounds.document_chars,
          total: bounds.documents_chars,
        })}
      </p>
      <Input
        ref={input}
        id={id}
        type="file"
        multiple
        accept={bounds.document_extensions.join(',')}
        aria-describedby={`${id}-hint`}
        aria-disabled={documents.busy}
        disabled={inherited}
        onChange={event => {
          if (!documents.busy) void documents.add(Array.from(event.target.files ?? []));
          event.target.value = '';
        }}
      />
      {documents.busy && (
        <p role="status" className="text-sm text-muted-foreground">
          {t('theatre.documents.reading')}
        </p>
      )}
      {documents.error && (
        <p role="alert" className="text-sm text-destructive">
          {t(`theatre.documents.errors.${documents.error}`)}
        </p>
      )}
      <ul className="space-y-2">
        {documents.documents.map((document, index) => (
          <li key={`${index}-${document.name}`} className="flex min-w-0 items-start gap-2">
            <Disclosure
              icon={FileText}
              title={document.name}
              description={t('theatre.documents.preview')}
              className="min-w-0 flex-1"
            >
              <p className="max-h-64 overflow-y-auto whitespace-pre-wrap break-words text-sm leading-relaxed">
                {document.text}
              </p>
            </Disclosure>
            {!inherited && (
              <RowActions
                menuLabel={t('theatre.documents.actions', { name: document.name })}
                actions={[
                  {
                    key: 'remove',
                    icon: Trash2,
                    label: t('theatre.documents.remove', { name: document.name }),
                    menuText: t('theatre.remove_source'),
                    tone: 'destructive',
                    loading: documents.busy,
                    onSelect: () => {
                      documents.remove(index);
                      input.current?.focus();
                    },
                  },
                ]}
              />
            )}
          </li>
        ))}
      </ul>
    </div>
  );
}
