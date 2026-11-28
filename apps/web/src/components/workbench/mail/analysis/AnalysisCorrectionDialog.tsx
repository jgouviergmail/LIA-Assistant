'use client';

/**
 * AnalysisCorrectionDialog — the person classes a mail themselves.
 *
 * One of the six categories, and, when they say so, every mail of its sender, present and to
 * come: a sender's rule (a sender called unneeded is then no longer analysed). What the person
 * chose wins over the analysis wherever the mail is shown; nothing is asked of a model. Where
 * the mail now stands, and the counts, are read again from the API.
 */
import { useId, useState } from 'react';
import { toast } from 'sonner';

import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogDescription, DialogTitle } from '@/components/ui/dialog';
import { OptionCard } from '@/components/ui/option-card';
import type { MailAnalysisState } from '@/hooks/useMailAnalysis';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { cn } from '@/lib/utils';
import { MAIL_CATEGORIES, type MailAnalysisRow, type MailCategory } from '@/types/mail-analysis';

import { CancelButton, ToolActions, ToolDialogHeader } from '../../ToolForm';
import { SettingSwitch } from './AnalysisSettingsForm';
import { CATEGORY_LOOK } from './category-look';
import { refusalWords } from './refusal-words';

const PREFIX = 'workbench.mail.analysis';

export interface AnalysisCorrectionDialogProps {
  lng: Language;
  row: MailAnalysisRow;
  analysis: MailAnalysisState;
  onClose: () => void;
}

export function AnalysisCorrectionDialog({
  lng,
  row,
  analysis,
  onClose,
}: AnalysisCorrectionDialogProps) {
  const { t } = useTranslation(lng);
  const descriptionId = useId();
  const [category, setCategory] = useState<MailCategory | null>(row.category);
  const [remember, setRemember] = useState(false);
  const [saving, setSaving] = useState(false);
  const sender = row.sender_name || row.sender_address;

  const save = async () => {
    // The guard, not the attribute, stops a second save: the button keeps its focus.
    if (saving || category === null) return;
    setSaving(true);
    const outcome = await analysis.correct(row.id, category, remember);
    setSaving(false);
    if (!outcome.done) {
      toast.error(refusalWords(t, outcome.error));
      return;
    }
    const shown = t(`${PREFIX}.categories.${category}`);
    toast.success(
      remember
        ? t(`${PREFIX}.correct.done_sender`, { category: shown, sender })
        : t(`${PREFIX}.correct.done`, { category: shown })
    );
    onClose();
  };

  return (
    <Dialog open onOpenChange={open => !open && onClose()}>
      <DialogContent className="sm:max-w-lg" aria-describedby={descriptionId}>
        <ToolDialogHeader>
          <DialogTitle>{t(`${PREFIX}.correct.title`)}</DialogTitle>
          <DialogDescription id={descriptionId} className="break-words">
            {t(`${PREFIX}.correct.description`, { sender, subject: row.subject })}
          </DialogDescription>
        </ToolDialogHeader>
        <div
          role="group"
          aria-label={t(`${PREFIX}.correct.choices`)}
          className="grid gap-2 sm:grid-cols-2"
        >
          {MAIL_CATEGORIES.map(value => {
            const { icon: Icon, ink } = CATEGORY_LOOK[value];
            return (
              <OptionCard
                key={value}
                selected={category === value}
                announce="current"
                icon={<Icon className={cn('size-4', ink)} aria-hidden="true" />}
                title={t(`${PREFIX}.categories.${value}`)}
                onClick={() => category !== value && setCategory(value)}
              />
            );
          })}
        </div>
        <SettingSwitch
          label={t(`${PREFIX}.correct.remember`, { sender })}
          hint={t(`${PREFIX}.correct.remember_hint`)}
          checked={remember}
          busy={false}
          onChange={setRemember}
        />
        <ToolActions>
          <CancelButton lng={lng} onClick={onClose} />
          <Button
            isLoading={saving}
            aria-disabled={category === null || undefined}
            onClick={() => void save()}
          >
            {t(`${PREFIX}.correct.save`)}
          </Button>
        </ToolActions>
      </DialogContent>
    </Dialog>
  );
}
